"""Constants for Scenic-ZHA."""

from typing import Final

from homeassistant.core import Context
from homeassistant.util.signal_type import SignalTypeFormat

DOMAIN: Final = "scenic_zha"

CONF_ZONES: Final = "zones"
CONF_DEFAULT_SCENES: Final = "default_scenes"
# per lamp IEEE, the warmest white in Kelvin the lamp really shows
CONF_CORRECTIONS: Final = "corrections"
CONF_RECOLOUR_LIGHT_CARDS: Final = "recolour_light_cards"
CONF_REDIRECT_OVERVIEW_LIGHTS: Final = "redirect_overview_lights"
CONF_AUTOMATIONS_LABEL: Final = "automations_label"
CONF_SCENE_IMAGES_PATH: Final = "scene_images_path"

ATTR_BRIGHTNESS_SCALE: Final = "brightness_scale"
ATTR_COLOR_PRESET: Final = "color_preset"
ATTR_DYNAMIC: Final = "dynamic"
ATTR_LIGHTS: Final = "lights"
ATTR_SCENE: Final = "scene"
ATTR_SCENE_KEY: Final = "scene_key"
ATTR_SPEED: Final = "speed"

SERVICE_ACTIVATE: Final = "activate"
SERVICE_ACTIVATE_SCENE: Final = "activate_scene"
SERVICE_REWRITE_SCENES: Final = "rewrite_scenes"

EVENT_ROUTINE: Final = "scenic_zha_routine"

SIGNAL_LIBRARY_UPDATED: Final = f"{DOMAIN}_library_updated"
SIGNAL_DASHBOARD_UPDATED: Final = f"{DOMAIN}_dashboard_updated"
# a zone's palette was paused or resumed
SIGNAL_PLAYBACK_UPDATED: Final = f"{DOMAIN}_playback_updated"
SIGNAL_HEALTH_UPDATED: Final = f"{DOMAIN}_health_updated"
# per zone (zone id), with the key of the started scene and the context that started it
SIGNAL_ZONE_ACTIVATED: Final = SignalTypeFormat[str, Context | None](
    f"{DOMAIN}_zone_activated_{{}}"
)
# per zone (zone id), with the context of what made the zone stop showing its scene
SIGNAL_ZONE_CLEARED: Final = SignalTypeFormat[Context | None](f"{DOMAIN}_zone_cleared_{{}}")
# per zone (zone id), with the active smart scene's current slot key, or None when none is active
SIGNAL_SMART_SCENE_SLOT: Final = SignalTypeFormat[str | None](f"{DOMAIN}_smart_scene_slot_{{}}")
# per zone (zone id), when its lamp membership or per-lamp active scenes change
SIGNAL_ZONE_LAMPS_UPDATED: Final = SignalTypeFormat[()](f"{DOMAIN}_zone_lamps_updated_{{}}")

ISSUE_ZHA_TRANSITION: Final = "zha_compat_transition"
ISSUE_ZHA_COLOR: Final = "zha_compat_color"
ISSUE_ZHA_CLASS: Final = "zha_compat_class"
ISSUE_LOVELACE_COMPAT: Final = "lovelace_compat_degraded"
ISSUE_AUTOMATIONS_COMPAT: Final = "automations_compat_degraded"
ALL_COMPAT_ISSUES: Final[tuple[str, ...]] = (
    ISSUE_ZHA_TRANSITION,
    ISSUE_ZHA_COLOR,
    ISSUE_ZHA_CLASS,
    ISSUE_LOVELACE_COMPAT,
    ISSUE_AUTOMATIONS_COMPAT,
)

STORAGE_VERSION: Final = 1
STORAGE_MINOR_VERSION: Final = 2

DEFAULT_SPEED: Final = 0.6269841  # Hue 12-step default (step 8) for gallery scenes
MIN_PALETTE_COLORS: Final = 1  # 1 colour recalls statically; 2..9 colours animate dynamically
MAX_CUSTOM_PALETTES: Final = 50
MAX_CUSTOM_SMART_SCENES: Final = 50
MAX_CUSTOM_EFFECTS: Final = 50
