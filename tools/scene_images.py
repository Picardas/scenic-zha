# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow>=11"]
# ///
"""Fetch and convert 16:10 WebP scene tiles for Scenic-ZHA."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from http.client import HTTPMessage
from importlib import import_module
from importlib.util import find_spec
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import IO, Final, TypedDict, override
from urllib.error import HTTPError
from urllib.parse import quote, urlparse, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
DEFAULT_PALETTES_PATH: Final[Path] = (
    REPO_ROOT / "custom_components" / "scenic_zha" / "palettes.json"
)

BUILTIN_STATIC_KEYS: Final[frozenset[str]] = frozenset(
    {
        "dimmed",
        "relax",
        "read",
        "bright",
        "nightlight",
        "concentrate",
        "energize",
        "rest",
        "cool_bright",
        "daylight_bright",
    }
)
BUILTIN_SMART_KEYS: Final[frozenset[str]] = frozenset(
    {
        "natural_light",
        "golden_hours",
        "natures_colours",
    }
)
_BUILTIN_SKIP_KEYS: Final[frozenset[str]] = BUILTIN_STATIC_KEYS | BUILTIN_SMART_KEYS

TILE_WIDTH: Final[int] = 512
TILE_HEIGHT: Final[int] = 320
WEBP_QUALITY: Final[int] = 80
WEBP_METHOD: Final[int] = 6
UNSPLASH_DELAY_SECONDS: Final[float] = 1.2
DEFAULT_TIMEOUT_SECONDS: Final[float] = 30.0
MAX_DOWNLOAD_BYTES: Final[int] = 25 * 1024 * 1024

SCENE_IMAGE_EXTENSIONS: Final[tuple[str, ...]] = (".webp", ".avif", ".jpg", ".jpeg", ".png")
CONVERT_BASE_EXTENSIONS: Final[frozenset[str]] = frozenset(SCENE_IMAGE_EXTENSIONS)

HTTP_NOT_FOUND: Final[int] = 404
HTTP_TOO_MANY_REQUESTS: Final[int] = 429

_UNSPLASH_ID_LEN: Final[int] = 11
_MIN_UNSPLASH_PARTS: Final[int] = 2
_VALID_STEM_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9_-]+$")
_UNSPLASH_ID_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9_-]{8,16}$")
_PEXELS_PATH_RE: Final[re.Pattern[str]] = re.compile(r"^/photo/(?:[A-Za-z0-9-]+-)?(\d+)/?$")
_FLICKR_PATH_RE: Final[re.Pattern[str]] = re.compile(r"^/photos/[^/]+/\d+(?:/.*)?$")
_HEADERS: Final[dict[str, str]] = {"User-Agent": "scenic-zha-scene-images/1.0"}


@dataclass(frozen=True, slots=True)
class SourcePlan:
    """Offline HTTPS download plan for a scene image source URL."""

    provider: str
    source_url: str
    candidate_urls: tuple[str, ...] = ()
    oembed_url: str | None = None


@dataclass(frozen=True, slots=True)
class _ExtraTarget:
    """Resolved download plan and optional attribution overrides for `fetch`."""

    plan: SourcePlan
    metadata: dict[str, str]


class StatusReport(TypedDict):
    """Structured status report returned by `compute_status`."""

    total_palettes: int
    with_image_source: int
    without_image_source: int
    present: list[str]
    present_count: int
    missing: list[str]
    missing_count: int
    present_sourced: list[str]
    missing_sourced: list[str]
    extra: list[str]
    files: dict[str, str]


def validate_https_url(url: str) -> str:
    """Validate that `url` is a non-empty HTTPS URL with a hostname."""
    if not url or any(ch.isspace() for ch in url):
        raise ValueError(f"Invalid URL: {url!r}")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"Expected https:// URL, got {url!r}")
    return url


def normalize_stem(stem: str) -> str | None:
    """Normalize an image stem to a lowercase `<scene_key>`, or return None if invalid."""
    cleaned = stem.replace(":", "_").lower()
    if not cleaned or cleaned.endswith("_original") or not _VALID_STEM_RE.fullmatch(cleaned):
        return None
    return cleaned


def should_skip_key(key: str, *, include_builtin_static: bool = False) -> bool:
    """Return True when `key` is a built-in static or 24hr key skipped by default."""
    if include_builtin_static:
        return False
    return key.lower() in _BUILTIN_SKIP_KEYS


def _plan_unsplash(source_url: str, path: str) -> SourcePlan:
    """Build an Unsplash `SourcePlan` from `source_url` and URL `path`."""
    parts = [part for part in path.split("/") if part]
    if len(parts) < _MIN_UNSPLASH_PARTS or parts[0] != "photos":
        raise ValueError(f"Cannot parse Unsplash photo path from {source_url!r}")
    slug = parts[1]
    pid = (
        slug[-_UNSPLASH_ID_LEN:]
        if len(slug) > _UNSPLASH_ID_LEN and slug[-(_UNSPLASH_ID_LEN + 1)] == "-"
        else slug
    )
    if not _UNSPLASH_ID_RE.fullmatch(pid):
        raise ValueError(f"Invalid Unsplash photo ID in {source_url!r}")
    return SourcePlan(
        provider="unsplash",
        source_url=source_url,
        candidate_urls=(f"https://unsplash.com/photos/{pid}/download?force=true&w=800",),
    )


def plan_source(source_url: str) -> SourcePlan:
    """Build an offline HTTPS `SourcePlan` for an Unsplash, Pexels, or Flickr URL."""
    validate_https_url(source_url)
    parsed = urlparse(source_url)
    host = (parsed.hostname or "").lower().removeprefix("www.")

    if host == "unsplash.com":
        return _plan_unsplash(source_url, parsed.path)

    if host == "pexels.com":
        match = _PEXELS_PATH_RE.fullmatch(parsed.path)
        if match is None:
            raise ValueError(f"Cannot parse Pexels photo ID from {source_url!r}")
        pid = match.group(1)
        pexels_url = (
            f"https://images.pexels.com/photos/{pid}/pexels-photo-{pid}.jpeg"
            "?auto=compress&cs=tinysrgb&w=800"
        )
        return SourcePlan(
            provider="pexels",
            source_url=source_url,
            candidate_urls=(
                pexels_url,
                f"https://www.pexels.com/photo/{pid}/download/",
            ),
        )

    if host == "flickr.com":
        if _FLICKR_PATH_RE.fullmatch(parsed.path) is None:
            raise ValueError(f"Cannot parse Flickr photo path from {source_url!r}")
        oembed_url = (
            f"https://www.flickr.com/services/oembed/?format=json&url={quote(source_url, safe='')}"
        )
        return SourcePlan(
            provider="flickr",
            source_url=source_url,
            oembed_url=oembed_url,
        )

    raise ValueError(f"Unsupported scene image host {host!r} in {source_url!r}")


def load_palette_sources(
    palettes_path: Path = DEFAULT_PALETTES_PATH,
) -> tuple[list[str], dict[str, str]]:
    """Load `(all_palette_ids, {palette_id: image_source})` from `palettes.json`."""
    raw = json.loads(palettes_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"Expected a JSON array in {palettes_path}")
    all_ids: list[str] = []
    sourced: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise TypeError(f"Expected palette object in {palettes_path}")
        palette_id = item.get("palette_id")
        if not isinstance(palette_id, str) or not palette_id:
            raise ValueError(f"Invalid palette_id in {palettes_path}")
        all_ids.append(palette_id)
        image_source = item.get("image_source")
        if isinstance(image_source, str) and image_source:
            sourced[palette_id] = image_source
    return all_ids, sourced


def _match_image_entry(entry: Path) -> tuple[str, tuple[int, bool, str], str] | None:
    """Return `(scene_key, priority, filename)` when `entry` is a valid scene tile."""
    if entry.name.startswith(".") or not entry.is_file():
        return None
    ext_low = entry.suffix.lower()
    if ext_low not in SCENE_IMAGE_EXTENSIONS or ":" in entry.stem:
        return None
    stem_key = normalize_stem(entry.stem)
    if stem_key is None:
        return None
    rank = SCENE_IMAGE_EXTENSIONS.index(ext_low)
    return (stem_key, (rank, entry.name != entry.name.lower(), entry.name), entry.name)


def _is_within_root(entry: Path, root: Path) -> bool:
    """Return whether `entry` resolves inside `root` without raising on broken symlinks."""
    try:
        return entry.resolve().is_relative_to(root)
    except OSError:
        return False


def _scan_image_files(image_dir: Path) -> dict[str, str]:
    """Scan `image_dir` for valid `<scene_key>.<ext>` tiles ranked by preferred extension."""
    if not image_dir.is_dir():
        return {}
    try:
        root = image_dir.resolve()
    except OSError:
        return {}
    best: dict[str, tuple[tuple[int, bool, str], str]] = {}
    for entry in image_dir.iterdir():
        if not _is_within_root(entry, root):
            continue
        matched = _match_image_entry(entry)
        if matched is None:
            continue
        stem_key, priority, filename = matched
        if stem_key not in best or priority < best[stem_key][0]:
            best[stem_key] = (priority, filename)
    return {key: name for key, (_, name) in sorted(best.items())}


def compute_status(
    all_ids: list[str],
    sourced: dict[str, str],
    image_dir: Path | None = None,
) -> StatusReport:
    """Compute palette source counts and optional directory tile coverage."""
    sourced_ids = [pid for pid in all_ids if pid in sourced]
    found_files = _scan_image_files(image_dir) if image_dir is not None else {}
    all_id_set = set(all_ids)
    present = [pid for pid in all_ids if pid in found_files]
    missing = [pid for pid in all_ids if pid not in found_files]
    present_sourced = [pid for pid in sourced_ids if pid in found_files]
    missing_sourced = [pid for pid in sourced_ids if pid not in found_files]
    extra = sorted(key for key in found_files if key not in all_id_set)
    return {
        "total_palettes": len(all_ids),
        "with_image_source": len(sourced_ids),
        "without_image_source": len(all_ids) - len(sourced_ids),
        "present": present,
        "present_count": len(present),
        "missing": missing,
        "missing_count": len(missing),
        "present_sourced": present_sourced,
        "missing_sourced": missing_sourced,
        "extra": extra,
        "files": found_files,
    }


def _write_bytes_atomic(dst_path: Path, payload: bytes) -> None:
    """Write `payload` to `dst_path` atomically via a temp file in the target directory."""
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{dst_path.name}.",
        suffix=".tmp",
        dir=dst_path.parent,
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        tmp_path.write_bytes(payload)
        tmp_path.replace(dst_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def encode_webp_tile(src_path_or_bytes: Path | bytes, dst_path: Path) -> None:
    """Center-crop `src_path_or_bytes` to 512x320 (16:10), strip metadata, and write WebP."""
    from PIL import Image, ImageOps  # noqa: PLC0415

    raw = src_path_or_bytes
    source: Path | io.BytesIO = io.BytesIO(raw) if isinstance(raw, bytes) else raw
    try:
        with Image.open(source) as raw_im:
            transposed = ImageOps.exif_transpose(raw_im)
            rgb = transposed.convert("RGB")
            cropped = ImageOps.fit(
                rgb,
                (TILE_WIDTH, TILE_HEIGHT),
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
            clean = Image.frombytes("RGB", cropped.size, cropped.tobytes())
    except Image.DecompressionBombError as exc:
        raise ValueError(str(exc)) from exc

    buf = io.BytesIO()
    clean.save(buf, format="WEBP", quality=WEBP_QUALITY, method=WEBP_METHOD)
    _write_bytes_atomic(dst_path, buf.getvalue())


class _HttpsRedirectHandler(HTTPRedirectHandler):
    """Redirect handler that rejects any non-HTTPS hop before connecting."""

    @override
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        validate_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _https_get_bytes(url: str, *, timeout: float) -> bytes:
    """Download raw bytes from a validated HTTPS URL, rejecting non-HTTPS redirects."""
    validate_https_url(url)
    opener = build_opener(_HttpsRedirectHandler())
    with opener.open(Request(url, headers=_HEADERS), timeout=timeout) as resp:  # noqa: S310
        final_url = resp.geturl()
        if isinstance(final_url, str) and final_url:
            validate_https_url(final_url)
        data: bytes = resp.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError(
            f"Response from {url!r} exceeds maximum size of {MAX_DOWNLOAD_BYTES} bytes"
        )
    return data


def _flickr_meta_from_oembed(
    scene_key: str,
    source_url: str,
    image_url: str,
    info: Mapping[str, object],
) -> dict[str, str]:
    """Build attribution metadata dictionary from a Flickr oEmbed response."""
    meta: dict[str, str] = {
        "scene_key": scene_key,
        "source_url": source_url,
        "image_url": image_url,
        "author": str(info.get("author_name") or "Unknown (Flickr)"),
        "license": str(info.get("license") or "UNKNOWN"),
    }
    for src_key, dst_key in (("title", "title"), ("license_url", "license_url")):
        val = info.get(src_key)
        if isinstance(val, str) and val:
            meta[dst_key] = val
    return meta


def _download_flickr_plan(
    scene_key: str,
    target: _ExtraTarget,
    *,
    timeout: float,
) -> tuple[bytes, dict[str, str]]:
    """Resolve Flickr oEmbed metadata and download the HTTPS photo bytes."""
    plan = target.plan
    if plan.oembed_url is None:
        raise ValueError(f"Missing Flickr oEmbed URL for {scene_key}")
    info = json.loads(_https_get_bytes(plan.oembed_url, timeout=timeout).decode("utf-8"))
    if not isinstance(info, dict):
        raise TypeError(f"Invalid Flickr oEmbed payload for {scene_key}")
    raw_image_url = info.get("url")
    if not isinstance(raw_image_url, str) or not raw_image_url:
        raise ValueError(f"Flickr oEmbed missing image URL for {scene_key}")
    validate_https_url(raw_image_url)
    image_host = (urlsplit(raw_image_url).hostname or "").lower()
    if image_host != "staticflickr.com" and not image_host.endswith(".staticflickr.com"):
        raise ValueError(f"Unexpected Flickr image host {image_host!r} for {scene_key}")
    data = _https_get_bytes(raw_image_url, timeout=timeout)
    meta = _flickr_meta_from_oembed(scene_key, plan.source_url, raw_image_url, info)
    meta.update(target.metadata)
    return data, meta


def _download_from_plan(
    scene_key: str,
    target: _ExtraTarget,
    *,
    timeout: float,
) -> tuple[bytes, dict[str, str]]:
    """Execute `target.plan` and return `(image_bytes, attribution_entry)`."""
    plan = target.plan
    if plan.provider == "flickr":
        return _download_flickr_plan(scene_key, target, timeout=timeout)

    last_not_found: HTTPError | None = None
    for index, candidate_url in enumerate(plan.candidate_urls):
        try:
            data = _https_get_bytes(candidate_url, timeout=timeout)
        except HTTPError as exc:
            is_last = index + 1 >= len(plan.candidate_urls)
            if exc.code == HTTP_NOT_FOUND and not is_last:
                last_not_found = exc
                continue
            raise
        else:
            default_author, default_license = _default_attribution(plan.provider)
            meta = {
                "scene_key": scene_key,
                "source_url": plan.source_url,
                "image_url": candidate_url,
                "author": default_author,
                "license": default_license,
            }
            meta.update(target.metadata)
            return data, meta

    if last_not_found is not None:
        raise last_not_found
    raise ValueError(f"No download candidate URLs resolved for {scene_key}")


def _default_attribution(provider: str) -> tuple[str, str]:
    """Return `(author, license)` fallback labels for `provider`."""
    if provider == "unsplash":
        return ("Unknown (Unsplash)", "Unsplash License")
    if provider == "pexels":
        return ("Unknown (Pexels)", "Pexels License")
    return ("Unknown", "Custom")


def _extract_extra_metadata(entry: Mapping[object, object]) -> dict[str, str]:
    """Extract optional string attribution fields from an extra-source mapping."""
    metadata: dict[str, str] = {}
    for field in ("author", "license", "license_url", "title", "source_url"):
        val = entry.get(field)
        if isinstance(val, str) and val:
            metadata[field] = val
    return metadata


def _parse_extra_mapping(scene_key: str, raw_entry: Mapping[object, object]) -> _ExtraTarget:
    """Parse an `--extra-sources` mapping entry into `_ExtraTarget`."""
    metadata = _extract_extra_metadata(raw_entry)
    raw_image = raw_entry.get("image_url")
    raw_source = raw_entry.get("source_url")
    if isinstance(raw_image, str) and raw_image:
        validate_https_url(raw_image)
        src = raw_image
        if isinstance(raw_source, str) and raw_source:
            src = validate_https_url(raw_source)
        plan = SourcePlan(provider="direct", source_url=src, candidate_urls=(raw_image,))
        return _ExtraTarget(plan=plan, metadata=metadata)
    if isinstance(raw_source, str) and raw_source:
        return _ExtraTarget(plan=plan_source(raw_source), metadata=metadata)
    raise ValueError(f"Invalid extra source mapping for {scene_key!r}")


def _parse_extra_target(scene_key: str, raw_entry: object) -> _ExtraTarget:
    """Parse one `--extra-sources` value (`url_str` or metadata dict) into `_ExtraTarget`."""
    if isinstance(raw_entry, str) and raw_entry:
        validate_https_url(raw_entry)
        try:
            plan = plan_source(raw_entry)
        except ValueError:
            plan = SourcePlan(provider="direct", source_url=raw_entry, candidate_urls=(raw_entry,))
        return _ExtraTarget(plan=plan, metadata={})
    if isinstance(raw_entry, Mapping):
        return _parse_extra_mapping(scene_key, raw_entry)
    raise ValueError(f"Invalid extra source entry for {scene_key!r}")


def _load_fetch_targets(
    sourced: Mapping[str, str],
    extra_sources_path: Path | None,
) -> dict[str, _ExtraTarget]:
    """Build ordered `{scene_key: _ExtraTarget}` map from `palettes.json` and extra JSON."""
    targets: dict[str, _ExtraTarget] = {
        key: _ExtraTarget(plan=plan_source(url), metadata={}) for key, url in sourced.items()
    }
    if extra_sources_path is None:
        return targets
    raw_extra = json.loads(extra_sources_path.read_text(encoding="utf-8"))
    if not isinstance(raw_extra, dict):
        raise TypeError(f"Expected JSON object in {extra_sources_path}")
    for raw_key, raw_entry in raw_extra.items():
        if not isinstance(raw_key, str) or (norm := normalize_stem(raw_key)) is None:
            raise ValueError(f"Invalid scene key {raw_key!r} in {extra_sources_path}")
        targets[norm] = _parse_extra_target(norm, raw_entry)
    return targets


def _load_existing_attribution(
    attribution_path: Path | None,
    *,
    overwrite: bool,
) -> dict[str, dict[str, str]]:
    """Load existing attribution records when appending without `--overwrite`."""
    if attribution_path is None or overwrite or not attribution_path.is_file():
        return {}
    loaded = json.loads(attribution_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return {}
    return {
        str(key): {str(mk): str(mv) for mk, mv in val.items()}
        for key, val in loaded.items()
        if isinstance(val, dict)
    }


def _save_attribution(
    attribution_path: Path | None,
    attribution: Mapping[str, Mapping[str, str]],
) -> None:
    """Write sorted attribution JSON atomically when `attribution_path` is provided."""
    if attribution_path is None:
        return
    ordered = {key: dict(val) for key, val in sorted(attribution.items())}
    payload = (json.dumps(ordered, indent=2) + "\n").encode("utf-8")
    _write_bytes_atomic(attribution_path, payload)


def _fetch_one_tile(
    scene_key: str,
    target: _ExtraTarget,
    dst_path: Path,
    *,
    timeout: float,
) -> tuple[dict[str, str] | None, bool]:
    """Download and encode one tile, returning `(attribution_or_none, hit_rate_limit)`."""
    try:
        data, meta = _download_from_plan(scene_key, target, timeout=timeout)
        encode_webp_tile(data, dst_path)
    except HTTPError as exc:
        hit_limit = target.plan.provider == "unsplash" and exc.code == HTTP_TOO_MANY_REQUESTS
        print(f"FAIL {scene_key}: HTTP {exc.code} ({target.plan.source_url})")
        return (None, hit_limit)
    except (OSError, TypeError, ValueError) as exc:
        print(f"FAIL {scene_key}: {exc}")
        return (None, False)
    meta["file"] = dst_path.name
    print(f"OK   {scene_key} -> {dst_path.name}")
    return (meta, False)


def _run_fetch(args: argparse.Namespace) -> int:
    """Execute the `fetch` CLI subcommand."""
    output_dir: Path = args.output
    overwrite: bool = args.overwrite

    _, sourced = load_palette_sources(args.palettes)
    targets = _load_fetch_targets(sourced, args.extra_sources)
    output_dir.mkdir(parents=True, exist_ok=True)
    attribution = _load_existing_attribution(args.attribution, overwrite=overwrite)

    fetched = 0
    skipped = 0
    failures = 0
    unsplash_requests = 0
    unsplash_limited = False

    for scene_key, target in targets.items():
        dst_path = output_dir / f"{scene_key}.webp"
        if dst_path.exists() and not overwrite:
            skipped += 1
            print(f"SKIP {scene_key} (exists: {dst_path.name})")
            continue

        if target.plan.provider == "unsplash":
            if unsplash_limited:
                failures += 1
                print(f"SKIP {scene_key} (Unsplash 429 cooldown)")
                continue
            if unsplash_requests > 0:
                time.sleep(UNSPLASH_DELAY_SECONDS)
            unsplash_requests += 1

        meta, hit_limit = _fetch_one_tile(scene_key, target, dst_path, timeout=args.timeout)
        if meta is None:
            failures += 1
            unsplash_limited = unsplash_limited or hit_limit
        else:
            fetched += 1
            attribution[scene_key] = meta

    _save_attribution(args.attribution, attribution)
    print(f"Summary: fetched={fetched} skipped={skipped} failed={failures}")
    return 1 if failures else 0


def _register_optional_heif() -> frozenset[str]:
    """Register `pillow_heif` opener when available and return supported extensions."""
    exts = set(CONVERT_BASE_EXTENSIONS)
    if find_spec("pillow_heif") is not None:
        heif_mod = import_module("pillow_heif")
        register = getattr(heif_mod, "register_heif_opener", None)
        if callable(register):
            register()
        exts.update({".heic", ".heif"})
    return frozenset(exts)


def _iter_source_images(input_dir: Path, supported_exts: frozenset[str]) -> list[Path]:
    """Return sorted non-hidden files in `input_dir` matching `supported_exts`."""
    try:
        root = input_dir.resolve()
    except OSError:
        return []
    return [
        entry
        for entry in sorted(input_dir.iterdir(), key=lambda p: p.name)
        if not entry.name.startswith(".")
        and _is_within_root(entry, root)
        and entry.is_file()
        and entry.suffix.lower() in supported_exts
    ]


def _run_convert(args: argparse.Namespace) -> int:
    """Execute the `convert` CLI subcommand."""
    input_dir: Path = args.input_dir
    output_dir: Path = args.output
    overwrite: bool = args.overwrite
    include_builtin_static: bool = args.include_builtin_static

    if not input_dir.is_dir():
        print(f"Input directory does not exist: {input_dir}", file=sys.stderr)
        return 2

    supported_exts = _register_optional_heif()
    output_dir.mkdir(parents=True, exist_ok=True)

    converted = 0
    skipped = 0
    failures = 0

    for entry in _iter_source_images(input_dir, supported_exts):
        scene_key = normalize_stem(entry.stem)
        if scene_key is None:
            skipped += 1
            continue
        if should_skip_key(scene_key, include_builtin_static=include_builtin_static):
            skipped += 1
            print(f"SKIP {scene_key} (built-in static/24hr scene)")
            continue
        dst_path = output_dir / f"{scene_key}.webp"
        if dst_path.exists() and not overwrite:
            skipped += 1
            print(f"SKIP {scene_key} (exists: {dst_path.name})")
            continue
        try:
            encode_webp_tile(entry, dst_path)
        except (OSError, TypeError, ValueError) as exc:
            failures += 1
            print(f"FAIL {entry.name}: {exc}")
        else:
            converted += 1
            print(f"OK   {entry.name} -> {dst_path.name}")

    print(f"Summary: converted={converted} skipped={skipped} failed={failures}")
    return 1 if failures else 0


def _run_status(args: argparse.Namespace) -> int:
    """Execute the `status` CLI subcommand."""
    image_dir: Path | None = args.image_dir
    all_ids, sourced = load_palette_sources(args.palettes)
    report = compute_status(all_ids, sourced, image_dir)

    total = report["total_palettes"]
    with_src = report["with_image_source"]
    without_src = report["without_image_source"]
    print(
        f"Dynamic palettes: {total} total "
        f"({with_src} with image_source, {without_src} without image_source)"
    )

    if image_dir is not None:
        files = report["files"]
        present = report["present"]
        missing = report["missing"]
        present_sourced = report["present_sourced"]
        extra = report["extra"]
        print(f"Directory: {image_dir}")
        print(
            f"Coverage: {len(present)}/{total} dynamic palettes "
            f"({len(present_sourced)}/{with_src} with image_source)"
        )
        present_names = [files[pid] for pid in present]
        missing_names = [f"{pid}.webp" for pid in missing]
        print(f"Present ({len(present_names)}): {', '.join(present_names) or 'none'}")
        print(f"Missing ({len(missing_names)}): {', '.join(missing_names) or 'none'}")
        if extra:
            extra_names = [files[key] for key in extra]
            print(f"Extra tiles ({len(extra_names)}): {', '.join(extra_names)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for `scene_images.py`."""
    parser = argparse.ArgumentParser(
        prog="scene_images.py",
        description="Fetch and convert 512x320 (16:10) WebP scene tiles for Scenic-ZHA.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    fetch_parser = subparsers.add_parser(
        "fetch",
        help="Download sourced dynamic palette photos and encode 512x320 WebP tiles.",
    )
    fetch_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Output directory for <scene_key>.webp tiles.",
    )
    fetch_parser.add_argument(
        "--attribution",
        type=Path,
        default=None,
        help="Optional path to write attribution JSON metadata.",
    )
    fetch_parser.add_argument(
        "--extra-sources",
        type=Path,
        default=None,
        help="Optional JSON mapping {scene_key: url_or_dict} for additional scenes.",
    )
    fetch_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Re-download and overwrite existing <scene_key>.webp tiles.",
    )
    fetch_parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Per-request HTTPS timeout in seconds (default: 30).",
    )
    fetch_parser.add_argument(
        "--palettes",
        type=Path,
        default=DEFAULT_PALETTES_PATH,
        help=argparse.SUPPRESS,
    )

    convert_parser = subparsers.add_parser(
        "convert",
        help="Convert local images in a folder to 512x320 WebP scene tiles.",
    )
    convert_parser.add_argument(
        "input_dir",
        type=Path,
        help="Directory containing source images (.jpg, .jpeg, .png, .webp, .avif).",
    )
    convert_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Output directory for <scene_key>.webp tiles.",
    )
    convert_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing <scene_key>.webp files in the output directory.",
    )
    convert_parser.add_argument(
        "--include-builtin-static",
        action="store_true",
        help="Also convert built-in static white and 24hr schedule scene keys.",
    )

    status_parser = subparsers.add_parser(
        "status",
        help="Show palette image_source counts and optional folder coverage.",
    )
    status_parser.add_argument(
        "-d",
        "--dir",
        dest="image_dir",
        type=Path,
        default=None,
        help="Optional scene images directory to check for present/missing tiles.",
    )
    status_parser.add_argument(
        "--palettes",
        type=Path,
        default=DEFAULT_PALETTES_PATH,
        help=argparse.SUPPRESS,
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the `scene_images.py` CLI and return an exit status code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command == "fetch":
        return _run_fetch(args)
    if args.command == "convert":
        return _run_convert(args)
    return _run_status(args)


if __name__ == "__main__":
    raise SystemExit(main())
