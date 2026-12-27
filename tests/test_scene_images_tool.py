"""Pure-stdlib unit tests for `tools/scene_images.py`."""

from __future__ import annotations

from collections import Counter
from email.message import Message
from importlib.util import module_from_spec, spec_from_file_location
import io
import json
from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from custom_components.scenic_zha.dashboard_store import SCENE_IMAGE_EXTENSIONS
from custom_components.scenic_zha.models import SMART_SCENE_KEYS, STANDARD_SCENE_KEYS

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "scene_images.py"


def _load_tool() -> ModuleType:
    spec = spec_from_file_location("scenic_zha_scene_images_tool", TOOL_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SCENE_IMAGES = _load_tool()


def test_builtin_key_sets_match_models() -> None:
    assert set(STANDARD_SCENE_KEYS) == SCENE_IMAGES.BUILTIN_STATIC_KEYS
    assert set(SMART_SCENE_KEYS) == SCENE_IMAGES.BUILTIN_SMART_KEYS


def test_palettes_json_sources_resolve_to_valid_https_plans() -> None:
    all_ids, sourced = SCENE_IMAGES.load_palette_sources()
    assert len(all_ids) == 133
    assert len(sourced) == 68

    providers: Counter[str] = Counter()
    for palette_id, source_url in sourced.items():
        assert palette_id in all_ids
        plan = SCENE_IMAGES.plan_source(source_url)
        providers[plan.provider] += 1
        urls = SCENE_IMAGES.resolve_source_urls(source_url)
        assert urls
        for url in urls:
            assert url.startswith("https://")
        if plan.provider == "flickr":
            assert plan.oembed_url is not None
            assert plan.oembed_url.startswith(
                "https://www.flickr.com/services/oembed/?format=json&url="
            )
            assert urls == [plan.oembed_url]
        else:
            assert plan.oembed_url is None
            assert urls == list(plan.candidate_urls)

    assert providers == Counter({"unsplash": 52, "pexels": 8, "flickr": 8})
    expected_adrift = (
        "https://images.pexels.com/photos/33545/pexels-photo-33545.jpeg"
        "?auto=compress&cs=tinysrgb&w=800"
    )
    assert SCENE_IMAGES.resolve_source_urls(sourced["adrift"]) == [
        expected_adrift,
        "https://www.pexels.com/photo/33545/download/",
    ]


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "http://unsplash.com/photos/8V-5Y_Mdbn4",
        "http://www.pexels.com/photo/rocks-on-water-2261500/",
        "file:///etc/passwd",
        "ftp://unsplash.com/photos/8V-5Y_Mdbn4",
        "https://example.com/photo/12345",
        "https://evilunsplash.com/photos/8V-5Y_Mdbn4",
        "https://unsplash.com/collections/12345",
        "https://www.pexels.com/videos/ocean-33545/",
        "https://www.flickr.com/groups/scenic/",
        "https://unsplash.com/photos/bad space",
    ],
)
def test_non_https_and_unsupported_urls_raise_value_error(bad_url: str) -> None:
    with pytest.raises(ValueError, match=r"Invalid|Expected https|Unsupported|Cannot parse"):
        SCENE_IMAGES.resolve_source_urls(bad_url)


@pytest.mark.parametrize(
    ("raw_stem", "expected"),
    [
        ("Savanna_Sunset", "savanna_sunset"),
        ("candle:2", "candle_2"),
        ("EFFECT:01JABCDEF", "effect_01jabcdef"),
        ("my-custom_scene-1", "my-custom_scene-1"),
        ("", None),
        ("adrift_original", None),
        ("ADRIFT_ORIGINAL", None),
        ("_original", None),
        ("has space", None),
        ("scene.extra", None),
        ("../adrift", None),
    ],
)
def test_normalize_stem(raw_stem: str, expected: str | None) -> None:
    assert SCENE_IMAGES.normalize_stem(raw_stem) == expected


def test_should_skip_key() -> None:
    for key in (*STANDARD_SCENE_KEYS, *SMART_SCENE_KEYS):
        assert SCENE_IMAGES.should_skip_key(key) is True
        assert SCENE_IMAGES.should_skip_key(key.upper()) is True
        assert SCENE_IMAGES.should_skip_key(key, include_builtin_static=True) is False

    assert SCENE_IMAGES.should_skip_key("savanna_sunset") is False
    assert SCENE_IMAGES.should_skip_key("candle_2") is False
    assert SCENE_IMAGES.should_skip_key("savanna_sunset", include_builtin_static=True) is False


def test_compute_status_counts_and_ignores_originals_and_hidden(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "adrift.webp").write_bytes(b"webp")
    (tmp_path / "arise.jpg").write_bytes(b"jpg")
    (tmp_path / "adrift_original.webp").write_bytes(b"orig")
    (tmp_path / "savanna_sunset_original.webp").write_bytes(b"orig")
    (tmp_path / ".hidden.webp").write_bytes(b"hidden")
    (tmp_path / ".DS_Store").write_bytes(b"ds")
    (tmp_path / "notes.txt").write_text("ignore", encoding="utf-8")
    (tmp_path / "custom_scene.webp").write_bytes(b"custom")

    all_ids, sourced = SCENE_IMAGES.load_palette_sources()
    status = SCENE_IMAGES.compute_status(all_ids, sourced, tmp_path)

    assert status["total_palettes"] == 133
    assert status["with_image_source"] == 68
    assert status["without_image_source"] == 65
    assert status["present"] == ["adrift", "arise"]
    assert status["present_count"] == 2
    assert status["missing_count"] == 131
    assert "savanna_sunset" in status["missing"]
    assert status["present_sourced"] == ["adrift"]
    assert len(status["missing_sourced"]) == 67
    assert status["extra"] == ["custom_scene"]

    rc = SCENE_IMAGES.main(["status", "-d", str(tmp_path)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "133 total (68 with image_source, 65 without image_source)" in out
    assert "adrift.webp" in out
    assert "arise.jpg" in out


def test_cli_skip_paths_run_without_pillow_or_network(tmp_path: Path) -> None:
    adrift_url = "https://www.pexels.com/photo/blue-and-white-boat-on-body-of-water-33545/"
    palettes_data = [{"palette_id": "adrift", "image_source": adrift_url}]
    palettes_file = tmp_path / "palettes.json"
    palettes_file.write_text(json.dumps(palettes_data), encoding="utf-8")

    extra_data = {
        "arise": {
            "image_url": "https://upload.wikimedia.org/wikipedia/commons/a/a0/Arise.jpg",
            "author": "Test",
            "license": "CC BY 4.0",
        },
    }
    extra_file = tmp_path / "extra.json"
    extra_file.write_text(json.dumps(extra_data), encoding="utf-8")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "adrift.webp").write_bytes(b"existing-adrift")
    (out_dir / "arise.webp").write_bytes(b"existing-arise")

    fetch_args = [
        "fetch",
        "-o",
        str(out_dir),
        "--palettes",
        str(palettes_file),
        "--extra-sources",
        str(extra_file),
    ]
    assert SCENE_IMAGES.main(fetch_args) == 0

    in_dir = tmp_path / "in"
    in_dir.mkdir()
    (in_dir / "dimmed.jpg").write_bytes(b"static")
    (in_dir / "natural_light.png").write_bytes(b"smart")
    (in_dir / "adrift_original.jpg").write_bytes(b"orig")
    (in_dir / "adrift.jpg").write_bytes(b"already-in-out")

    assert SCENE_IMAGES.main(["convert", str(in_dir), "-o", str(out_dir)]) == 0


def test_https_redirect_handler_blocks_non_https_before_connecting() -> None:
    handler = SCENE_IMAGES._HttpsRedirectHandler()
    req = Request("https://example.com/start")
    headers = Message()
    for bad_url in ("http://example.com/downgrade", "ftp://example.com/file"):
        with pytest.raises(ValueError, match="https://"):
            handler.redirect_request(req, io.BytesIO(b""), 302, "Found", headers, bad_url)
    redirected = handler.redirect_request(
        req, io.BytesIO(b""), 302, "Found", headers, "https://example.com/next"
    )
    assert redirected is not None
    assert redirected.full_url == "https://example.com/next"


def test_pexels_download_falls_back_on_404() -> None:
    source_url = "https://www.pexels.com/photo/blue-and-white-boat-on-body-of-water-33545/"
    target = SCENE_IMAGES._ExtraTarget(plan=SCENE_IMAGES.plan_source(source_url), metadata={})
    calls: list[str] = []

    def fake_get(url: str, *, timeout: float) -> bytes:
        calls.append(url)
        if len(calls) == 1:
            raise HTTPError(url, 404, "Not Found", Message(), None)
        return b"pexels-fallback-bytes"

    with patch.object(SCENE_IMAGES, "_https_get_bytes", side_effect=fake_get):
        data, meta = SCENE_IMAGES._download_from_plan("adrift", target, timeout=5.0)

    assert data == b"pexels-fallback-bytes"
    expected_first = (
        "https://images.pexels.com/photos/33545/pexels-photo-33545.jpeg"
        "?auto=compress&cs=tinysrgb&w=800"
    )
    assert calls == [
        expected_first,
        "https://www.pexels.com/photo/33545/download/",
    ]
    assert meta["image_url"] == "https://www.pexels.com/photo/33545/download/"


def test_flickr_oembed_rejects_non_https_image_url() -> None:
    source_url = "https://www.flickr.com/photos/deivis/1381943367/"
    target = SCENE_IMAGES._ExtraTarget(plan=SCENE_IMAGES.plan_source(source_url), metadata={})
    payload = json.dumps({"url": "http://live.staticflickr.com/insecure.jpg"}).encode("utf-8")

    def fake_get(url: str, *, timeout: float) -> bytes:
        if "oembed" in url:
            return payload
        SCENE_IMAGES.validate_https_url(url)
        raise AssertionError(f"unexpected fetch: {url}")

    with (
        patch.object(SCENE_IMAGES, "_https_get_bytes", side_effect=fake_get),
        pytest.raises(ValueError, match="https://"),
    ):
        SCENE_IMAGES._download_flickr_plan("scene", target, timeout=5.0)


def test_fetch_enters_unsplash_429_cooldown(tmp_path: Path) -> None:
    palettes_file = tmp_path / "palettes.json"
    palettes_file.write_text(
        json.dumps(
            [
                {
                    "palette_id": "first_scene",
                    "image_source": "https://unsplash.com/photos/one-11111111111",
                },
                {
                    "palette_id": "second_scene",
                    "image_source": "https://unsplash.com/photos/two-22222222222",
                },
            ]
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    calls: list[str] = []

    def fake_download(scene_key: str, target: object, *, timeout: float) -> tuple[bytes, dict]:
        calls.append(scene_key)
        raise HTTPError("https://unsplash.com", 429, "Too Many Requests", Message(), None)

    with (
        patch.object(SCENE_IMAGES, "_download_from_plan", side_effect=fake_download),
        patch.object(SCENE_IMAGES.time, "sleep") as sleep_mock,
    ):
        rc = SCENE_IMAGES.main(["fetch", "-o", str(out_dir), "--palettes", str(palettes_file)])

    assert rc != 0
    assert calls == ["first_scene"]
    sleep_mock.assert_not_called()


def test_scene_image_extensions_match_dashboard_store() -> None:
    assert SCENE_IMAGES.SCENE_IMAGE_EXTENSIONS == SCENE_IMAGE_EXTENSIONS
    assert frozenset(SCENE_IMAGE_EXTENSIONS) <= SCENE_IMAGES.CONVERT_BASE_EXTENSIONS


def test_convert_continues_after_value_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    (in_dir / "bad_scene.jpg").write_bytes(b"oversized")
    (in_dir / "good_scene.png").write_bytes(b"valid")
    out_dir = tmp_path / "out"

    def fake_encode(src: Path | bytes, dst: Path) -> None:
        assert isinstance(src, Path)
        if src.name == "bad_scene.jpg":
            raise ValueError("Image size exceeds limit")
        dst.write_bytes(b"webp-tile")

    with patch.object(SCENE_IMAGES, "encode_webp_tile", side_effect=fake_encode):
        rc = SCENE_IMAGES.main(["convert", str(in_dir), "-o", str(out_dir)])

    assert rc == 1
    assert not (out_dir / "bad_scene.webp").exists()
    assert (out_dir / "good_scene.webp").read_bytes() == b"webp-tile"
    out = capsys.readouterr().out
    assert "FAIL bad_scene.jpg: Image size exceeds limit" in out
    assert "OK   good_scene.png -> good_scene.webp" in out
    assert "Summary: converted=1 skipped=0 failed=1" in out
