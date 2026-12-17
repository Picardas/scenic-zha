"""Proactive inspection of routine blueprint automations for missing zone scenes."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components.automation.const import (
    DATA_COMPONENT as AUTOMATION_DATA_COMPONENT,
    DOMAIN as AUTOMATION_DOMAIN,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

from .const import DOMAIN, EVENT_ROUTINE, SERVICE_ACTIVATE, SERVICE_FIRE_ROUTINE_EVENT
from .models import ZoneConfig

if TYPE_CHECKING:
    from .manager import ZhaScenesManager

ROUTINE_WARNING_ISSUE_PREFIX: Final = "routine_missing_scene_"
_ACTIVATE_ACTION: Final = f"{DOMAIN}.{SERVICE_ACTIVATE}"
_FIRE_EVENT_ACTION: Final = f"{DOMAIN}.{SERVICE_FIRE_ROUTINE_EVENT}"
_CUSTOM_SCENE_SENTINEL: Final = "custom_scene"


@dataclass(frozen=True, slots=True)
class _BlueprintSpec:
    """Scene requirements for one ZHA Scenes routine blueprint."""

    zone_vars: tuple[str, ...]
    scene_var: str | None = None
    custom_scene_var: str | None = None
    default_scene: str | None = None
    fixed_scenes: tuple[str, ...] = ()


_BLUEPRINT_SPECS: Final[dict[str, _BlueprintSpec]] = {
    "evening_lights.yaml": _BlueprintSpec(
        zone_vars=("zones_input",),
        scene_var="scene_key",
        custom_scene_var="custom_scene",
        default_scene="natural_light",
    ),
    "coming_home.yaml": _BlueprintSpec(
        zone_vars=("zones_input",),
        scene_var="scene_key",
        custom_scene_var="custom_scene",
        default_scene="natural_light",
    ),
    "away.yaml": _BlueprintSpec(
        zone_vars=("mimic_zones_input",),
        scene_var="mimic_scene",
        custom_scene_var="mimic_custom_scene",
        default_scene="natural_light",
    ),
    "bedtime.yaml": _BlueprintSpec(
        zone_vars=("nightlight_zones_input",),
        fixed_scenes=("nightlight",),
    ),
    "wake_up.yaml": _BlueprintSpec(
        zone_vars=("zones_input",),
        scene_var="after_wake",
        custom_scene_var="after_wake_custom_scene",
        default_scene="keep",
        fixed_scenes=("nightlight", "rest", "relax", "energize"),
    ),
}


def _config_references_zha_scenes(node: object) -> bool:
    """Return whether a raw automation config references ZHA Scenes events or activation."""
    if isinstance(node, Mapping):
        if (
            node.get("event") == EVENT_ROUTINE
            or node.get("action") in (_ACTIVATE_ACTION, _FIRE_EVENT_ACTION)
            or node.get("service") in (_ACTIVATE_ACTION, _FIRE_EVENT_ACTION)
        ):
            return True
        return any(_config_references_zha_scenes(value) for value in node.values())
    if isinstance(node, Sequence) and not isinstance(node, str | bytes):
        return any(_config_references_zha_scenes(item) for item in node)
    return False


def _extract_zone_selects(variables: Mapping[str, Any], zone_vars: tuple[str, ...]) -> list[str]:
    """Normalize configured zone select entity IDs from automation blueprint variables."""
    selects: list[str] = []
    for var_name in zone_vars:
        value = variables.get(var_name)
        if isinstance(value, str):
            stripped = value.strip()
            if stripped:
                selects.append(stripped)
        elif isinstance(value, Sequence) and not isinstance(value, str | bytes):
            selects.extend(
                stripped for item in value if isinstance(item, str) and (stripped := item.strip())
            )
    return list(dict.fromkeys(selects))


def _resolve_custom_scene(
    hass: HomeAssistant,
    entities: er.EntityRegistry,
    manager: ZhaScenesManager,
    raw_custom: object,
) -> tuple[str, str | None]:
    """Resolve a custom scene entity picker value into `(required_key, fallback_label)`."""
    entity_id = raw_custom.strip() if isinstance(raw_custom, str) else ""
    if not entity_id:
        return _CUSTOM_SCENE_SENTINEL, None
    entry = entities.async_get(entity_id)
    if entry is not None and entry.domain == "scene" and entry.platform == DOMAIN:
        prefix, sep, key = entry.unique_id.partition("_")
        owner = (
            next((zone for zone in manager.zones.values() if zone.unique_id == prefix), None)
            if sep and key
            else None
        )
        if owner is not None:
            owner_label = manager.scene_label(owner, key)
            owner_offered = key in owner.offered_keys or any(
                captured.key == key for captured in owner.captured_scenes
            )
            if entry.disabled_by is None and owner_offered:
                return key, owner_label
            return entity_id, owner_label or display_name(hass, entity_id)
    return entity_id, display_name(hass, entity_id)


def _required_scene_keys(
    hass: HomeAssistant,
    entities: er.EntityRegistry,
    manager: ZhaScenesManager,
    spec: _BlueprintSpec,
    variables: Mapping[str, Any],
) -> tuple[list[str], dict[str, str]]:
    """Return deduplicated required scene keys and fallback labels for `spec`."""
    keys: list[str] = list(spec.fixed_scenes)
    labels: dict[str, str] = {}
    if spec.scene_var is not None:
        raw_scene = variables.get(spec.scene_var, spec.default_scene)
        if isinstance(raw_scene, str) and (stripped := raw_scene.strip()):
            if stripped == _CUSTOM_SCENE_SENTINEL and spec.custom_scene_var is not None:
                key, label = _resolve_custom_scene(
                    hass, entities, manager, variables.get(spec.custom_scene_var)
                )
                keys.append(key)
                if label:
                    labels[key] = label
            elif not (spec.default_scene == "keep" and stripped == "keep"):
                keys.append(stripped)
    return list(dict.fromkeys(keys)), labels


def _lookup_display_name(
    hass: HomeAssistant,
    entity_id: str,
    *,
    include_device: bool = False,
) -> str | None:
    """Resolve a display name from state friendly_name, entity registry, or device registry."""
    if (state := hass.states.get(entity_id)) is not None:
        friendly = state.attributes.get("friendly_name")
        if isinstance(friendly, str) and friendly:
            return friendly
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return None
    if entry.name or entry.original_name:
        return entry.name or entry.original_name
    if (
        include_device
        and entry.device_id
        and (device := dr.async_get(hass).async_get(entry.device_id)) is not None
    ):
        return device.name_by_user or device.name or None
    return None


@callback
def display_name(hass: HomeAssistant, entity_id: str, *, include_device: bool = False) -> str:
    """Return a human-readable display name for `entity_id`, falling back to the entity id."""
    return _lookup_display_name(hass, entity_id, include_device=include_device) or entity_id


@callback
def _resolve_zone_name(
    hass: HomeAssistant,
    manager: ZhaScenesManager,
    zone: ZoneConfig,
    select_entity_id: str,
) -> str:
    """Resolve a human-readable display name for a zone."""
    light_entity_id = manager.zone_light_entity_id(zone)
    if light_entity_id is not None and (
        name := _lookup_display_name(hass, light_entity_id, include_device=True)
    ):
        return name
    if name := _lookup_display_name(hass, select_entity_id, include_device=False):
        return name
    return light_entity_id or select_entity_id


def _scene_display_name(manager: ZhaScenesManager, zone: ZoneConfig, scene_key: str) -> str:
    """Return the translated or custom display name for a scene key, with a title fallback."""
    if (label := manager.scene_label(zone, scene_key)) is not None:
        return label
    fallback = scene_key.replace("_", " ").strip()
    return fallback.capitalize() if fallback else scene_key


def _matching_blueprint_spec(
    blueprint: str | None, raw_config: object
) -> tuple[_BlueprintSpec, Mapping[str, Any]] | None:
    """Return `(spec, variables)` if an automation belongs to a tracked ZHA Scenes blueprint."""
    if not isinstance(blueprint, str) or not isinstance(raw_config, Mapping):
        return None
    spec = _BLUEPRINT_SPECS.get(PurePosixPath(blueprint).name)
    if spec is None:
        return None
    if not blueprint.startswith(f"{DOMAIN}/") and not _config_references_zha_scenes(raw_config):
        return None
    variables = raw_config.get("variables")
    if not isinstance(variables, Mapping):
        return None
    return spec, variables


def _resolve_automation_entity_id(entity: object, entities: er.EntityRegistry) -> str | None:
    """Resolve current entity ID for an automation, returning None if removed or disabled."""
    unique_id = getattr(entity, "unique_id", None)
    if isinstance(unique_id, str) and unique_id:
        current_id = entities.async_get_entity_id(AUTOMATION_DOMAIN, AUTOMATION_DOMAIN, unique_id)
        if current_id is None:
            return None
        entry = entities.async_get(current_id)
        if entry is not None and entry.disabled_by is not None:
            return None
        return current_id
    entity_id = getattr(entity, "entity_id", None)
    if not isinstance(entity_id, str) or not entity_id:
        return None
    entry = entities.async_get(entity_id)
    if entry is not None and entry.disabled_by is not None:
        return None
    return entity_id


def _offered_scene_keys(
    entities: er.EntityRegistry, manager: ZhaScenesManager, zone: ZoneConfig
) -> set[str]:
    """Return offered scene keys for `zone`, excluding registry-disabled scene entities."""
    offered: set[str] = set()
    for scene in manager.zone_ordered_scenes(zone):
        scene_entity_id = entities.async_get_entity_id(
            "scene", DOMAIN, f"{zone.unique_id}_{scene.key}"
        )
        if (
            scene_entity_id is not None
            and (entry := entities.async_get(scene_entity_id)) is not None
            and entry.disabled_by is not None
        ):
            continue
        offered.add(scene.key)
    return offered


@callback
def _zone_missing_scene_warnings(
    hass: HomeAssistant,
    manager: ZhaScenesManager,
    zone: ZoneConfig,
    select_id: str,
    required_keys: Sequence[str],
    *,
    labels: Mapping[str, str],
    entities: er.EntityRegistry,
    zone_scene_keys: dict[str, set[str]],
    zone_names: dict[str, str],
) -> list[dict[str, Any]]:
    """Return missing-scene warning dicts for one configured zone."""
    offered = zone_scene_keys.get(zone.zone_id)
    if offered is None:
        offered = _offered_scene_keys(entities, manager, zone)
        zone_scene_keys[zone.zone_id] = offered
    zone_name = zone_names.get(zone.zone_id)
    if zone_name is None:
        zone_name = _resolve_zone_name(hass, manager, zone, select_id)
        zone_names[zone.zone_id] = zone_name
    return [
        {
            "zone_id": zone.zone_id,
            "zone_name": zone_name,
            "scene_key": req_key,
            "scene_name": (
                manager.scene_label(zone, req_key)
                or labels.get(req_key)
                or _scene_display_name(manager, zone, req_key)
            ),
        }
        for req_key in required_keys
        if req_key not in offered
    ]


def _select_to_zone_map(
    entities: er.EntityRegistry, manager: ZhaScenesManager
) -> dict[str, ZoneConfig]:
    """Map each zone's current select entity ID to its `ZoneConfig`."""
    mapping: dict[str, ZoneConfig] = {}
    for zone in manager.zones.values():
        if (
            select_id := entities.async_get_entity_id("select", DOMAIN, zone.unique_id)
        ) is not None:
            mapping[select_id] = zone
    return mapping


@callback
def collect_routine_warnings(
    hass: HomeAssistant, manager: ZhaScenesManager
) -> dict[str, list[dict[str, Any]]]:
    """Inspect loaded ZHA Scenes routine automations and return missing-scene warnings."""
    component = hass.data.get(AUTOMATION_DATA_COMPONENT)
    if component is None:
        return {}

    entities = er.async_get(hass)
    select_to_zone = _select_to_zone_map(entities, manager)
    if not select_to_zone:
        return {}

    zone_scene_keys: dict[str, set[str]] = {}
    zone_names: dict[str, str] = {}
    warnings_by_entity: dict[str, list[dict[str, Any]]] = {}

    for entity in component.entities:
        if (entity_id := _resolve_automation_entity_id(entity, entities)) is None or (
            matched := _matching_blueprint_spec(entity.referenced_blueprint, entity.raw_config)
        ) is None:
            continue
        spec, variables = matched
        required_keys, labels = _required_scene_keys(hass, entities, manager, spec, variables)
        if not required_keys:
            continue
        warnings = [
            warning
            for select_id in _extract_zone_selects(variables, spec.zone_vars)
            if (zone := select_to_zone.get(select_id)) is not None
            for warning in _zone_missing_scene_warnings(
                hass,
                manager,
                zone,
                select_id,
                required_keys,
                labels=labels,
                entities=entities,
                zone_scene_keys=zone_scene_keys,
                zone_names=zone_names,
            )
        ]
        if warnings:
            warnings_by_entity[entity_id] = warnings

    return warnings_by_entity


def _format_warning_details(warnings: Sequence[Mapping[str, Any]]) -> str:
    """Group missing scene names by room name in first-seen order."""
    by_zone: dict[str, list[str]] = {}
    for warning in warnings:
        zone_name = str(warning["zone_name"])
        scene_name = str(warning["scene_name"])
        scenes = by_zone.setdefault(zone_name, [])
        if scene_name not in scenes:
            scenes.append(scene_name)
    return "; ".join(f"{zone_name} ({', '.join(scenes)})" for zone_name, scenes in by_zone.items())


@callback
def sync_routine_repair_issues(
    hass: HomeAssistant, warnings_by_entity: Mapping[str, Sequence[Mapping[str, Any]]]
) -> None:
    """Create, update, and prune Home Assistant Repair issues for routine warnings."""
    desired_issue_ids: set[str] = set()
    for entity_id, warnings in warnings_by_entity.items():
        if not warnings:
            continue
        issue_id = f"{ROUTINE_WARNING_ISSUE_PREFIX}{entity_id}"
        desired_issue_ids.add(issue_id)
        automation_name = display_name(hass, entity_id)
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="routine_missing_scenes",
            translation_placeholders={
                "automation": automation_name,
                "details": _format_warning_details(warnings),
            },
        )

    issue_reg = ir.async_get(hass)
    stale_issue_ids = [
        issue_id
        for domain, issue_id in list(issue_reg.issues)
        if domain == DOMAIN
        and issue_id.startswith(ROUTINE_WARNING_ISSUE_PREFIX)
        and issue_id not in desired_issue_ids
    ]
    for issue_id in stale_issue_ids:
        ir.async_delete_issue(hass, DOMAIN, issue_id)


@callback
def clear_routine_repair_issues(hass: HomeAssistant) -> None:
    """Delete all routine missing-scene Repair issues created by this integration."""
    issue_reg = ir.async_get(hass)
    issue_ids = [
        issue_id
        for domain, issue_id in list(issue_reg.issues)
        if domain == DOMAIN and issue_id.startswith(ROUTINE_WARNING_ISSUE_PREFIX)
    ]
    for issue_id in issue_ids:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
