"""Contract tests against the real installed ZHA and Home Assistant internals."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch

from homeassistant.components.automation.const import DATA_COMPONENT as AUTOMATION_DATA_COMPONENT
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.zha.helpers import ZHAGatewayProxy, get_zha_gateway_proxy
from homeassistant.core import HomeAssistant
import pytest
from zha.application.platforms.light import BaseLight, Light, LightGroup
from zha.application.platforms.light.const import ColorMode
from zha.application.platforms.switch import Switch
from zigpy.types import EUI64

from custom_components.scenic_zha import zha_compat
from custom_components.scenic_zha.protocol import CLUSTER_LEVEL, CLUSTER_ON_OFF
from custom_components.scenic_zha.zigbee import ZhaSceneTransport

from .common import INTEGRATION, lamp


@pytest.fixture(autouse=True)
def _reset_compat() -> object:
    """Reset zha_compat state before and after every contract test."""
    zha_compat.reset_compat_state()
    yield
    zha_compat.reset_compat_state()


def test_real_zha_light_and_ha_contracts() -> None:
    """Installed ZHA Light hierarchy and HA globals satisfy Scenic-ZHA's internal contracts."""
    compat = zha_compat.probe_zha_class_compat()
    assert compat
    assert all(compat.values()), f"Missing ZHA Light contract items: {compat}"

    assert issubclass(Light, BaseLight)
    assert issubclass(LightGroup, BaseLight)
    assert Switch is not None
    assert callable(get_zha_gateway_proxy)
    assert hasattr(ZHAGatewayProxy, "ha_entity_refs")
    assert hasattr(ZHAGatewayProxy, "get_entity_reference")
    proxy_init_attrs = zha_compat._assigned_self_attrs(ZHAGatewayProxy)
    assert "gateway" in proxy_init_attrs
    assert isinstance(LOVELACE_DATA, str)
    assert isinstance(AUTOMATION_DATA_COMPONENT, str)


async def test_transition_guard_degrades_gracefully_when_private_attrs_missing(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Missing private transition attributes degrade cleanly without raising AttributeError."""
    on_off_mock, level_mock = MagicMock(), MagicMock()
    endpoint = MagicMock(in_clusters={CLUSTER_ON_OFF: on_off_mock, CLUSTER_LEVEL: level_mock})
    device = MagicMock()
    device.device.endpoints = {lamp(1).endpoint_id: endpoint}

    broken_light = Light.__new__(Light)
    broken_light.__dict__.update(
        _state=True,
        _transitioning_individual=False,
        _transitioning_group=False,
        _supported_color_modes={ColorMode.XY, ColorMode.COLOR_TEMP},
        _color_mode=ColorMode.XY,
        _xy_color=(0.3, 0.3),
        _color_temp=None,
        _min_mireds=153,
        _max_mireds=500,
        maybe_emit_state_changed_event=MagicMock(),
    )

    proxy = MagicMock()
    proxy.gateway.devices = {EUI64.convert(lamp(1).ieee): device}
    proxy.get_entity_reference.return_value.entity_data.entity = broken_light

    transport = ZhaSceneTransport(hass)
    with (
        caplog.at_level(logging.WARNING),
        patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy),
    ):
        with transport.guard_transition([lamp(1)], transition=0.4):
            pass
        transport.settle_transition(lamp(1), transition=0.4)
        transport.assume_state(lamp(1), 120, transition=0.4)
        transport.assume_state(lamp(1), 140, transition=0.4)

    level_mock.update_attribute.assert_any_call(0x0000, 120)
    level_mock.update_attribute.assert_any_call(0x0000, 140)
    assert on_off_mock.update_attribute.call_count == 2
    warnings = [r for r in caplog.records if "track transitions" in r.message]
    assert len(warnings) == 1
    status = zha_compat.probe_zha_compat(hass, zha_ready=True)
    assert status["transition_guard_degraded"] is True
    assert status["color_cache_degraded"] is False


async def test_color_cache_degrades_gracefully_when_private_attrs_missing(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Missing private colour attributes warn once and still update ZCL on/off and level."""
    on_off_mock, level_mock = MagicMock(), MagicMock()
    endpoint = MagicMock(in_clusters={CLUSTER_ON_OFF: on_off_mock, CLUSTER_LEVEL: level_mock})
    device = MagicMock()
    device.device.endpoints = {lamp(1).endpoint_id: endpoint}

    broken_light = Light.__new__(Light)
    broken_light.__dict__.update(
        _state=True,
        _transitioning_individual=False,
        _transitioning_group=False,
        _transition_listener=None,
        _transition_brightness_buffer=None,
        _tracked_handles=[],
        _supported_color_modes={ColorMode.XY, ColorMode.COLOR_TEMP},
        _min_mireds=153,
        _max_mireds=500,
        debug=MagicMock(),
        maybe_emit_state_changed_event=MagicMock(),
    )

    proxy = MagicMock()
    proxy.gateway.devices = {EUI64.convert(lamp(1).ieee): device}
    proxy.get_entity_reference.return_value.entity_data.entity = broken_light

    transport = ZhaSceneTransport(hass)
    try:
        with (
            caplog.at_level(logging.WARNING),
            patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy),
        ):
            transport.assume_state(lamp(1), 150, xy=(0.5, 0.4), transition=0.4)
            transport.assume_state(lamp(1), 160, mireds=350, transition=0.4)
    finally:
        broken_light._async_unsub_transition_listener()

    level_mock.update_attribute.assert_any_call(0x0000, 150)
    level_mock.update_attribute.assert_any_call(0x0000, 160)
    assert on_off_mock.update_attribute.call_count == 2
    warnings = [r for r in caplog.records if "keep their colour" in r.message]
    assert len(warnings) == 1
    status = zha_compat.probe_zha_compat(hass, zha_ready=True)
    assert status["color_cache_degraded"] is True
    assert status["transition_guard_degraded"] is False


def test_detect_native_hue_effects(hass: HomeAssistant) -> None:
    """detect_native_hue_effects spots Hue-native effects advertised on lamp entities."""
    assert zha_compat.detect_native_hue_effects(hass, ["light.lamp_01"]) is False
    hass.states.async_set("light.lamp_01", "on", {"effect_list": ["colorloop", "none"]})
    assert zha_compat.detect_native_hue_effects(hass, ["light.lamp_01"]) is False
    hass.states.async_set("light.lamp_01", "on", {"effect_list": ["Candle", "Fireplace"]})
    assert zha_compat.detect_native_hue_effects(hass, ["light.lamp_01"]) is True
