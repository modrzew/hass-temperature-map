"""Test the Temperature Map options flow."""

from __future__ import annotations

import pytest

# Try to import homeassistant, skip all tests if not available
try:
    from homeassistant.core import HomeAssistant
    from homeassistant.data_entry_flow import FlowResultType, InvalidData
    from homeassistant.helpers import config_validation as cv
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.temperature_map.const import DOMAIN

    HA_AVAILABLE = True
except ImportError:
    HA_AVAILABLE = False

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not HA_AVAILABLE, reason="Home Assistant not installed"),
]

OPTIONS = {
    "update_interval": 15,
    "comfort_min_temp": 20.0,
    "comfort_max_temp": 26.0,
    "ambient_temp": 22.0,
    "show_sensor_names": True,
    "show_sensor_temperatures": True,
    "rotation": 90,
    "walls": [{"x1": 50, "y1": 50, "x2": 350, "y2": 50}],
    "sensors": [{"entity": "sensor.test_temp", "x": 100, "y": 100, "label": "Test"}],
}


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    """Let Home Assistant find this integration."""


@pytest.fixture
def config_entry(hass: HomeAssistant):
    """Create a config entry for testing."""
    entry = MockConfigEntry(domain=DOMAIN, data={"name": "Test Map"}, options=OPTIONS)
    entry.add_to_hass(hass)
    return entry


async def open_step(hass: HomeAssistant, entry, step: str):
    """Start the options flow and choose a step from the menu."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == step
    return result


async def test_change_settings(hass: HomeAssistant, config_entry):
    """Test that changing settings keeps walls and sensors."""
    result = await open_step(hass, config_entry, "settings")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"update_interval": 30, "rotation": 180}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert config_entry.options == {**OPTIONS, "update_interval": 30, "rotation": 180}


async def test_change_walls(hass: HomeAssistant, config_entry):
    """Test that changing walls keeps everything else."""
    result = await open_step(hass, config_entry, "walls")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"walls": '[{"x1": 100, "y1": 100, "x2": 400, "y2": 100}]'}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert config_entry.options == {
        **OPTIONS,
        "walls": [{"x1": 100, "y1": 100, "x2": 400, "y2": 100}],
    }


async def test_sensor_editor_field(hass: HomeAssistant, config_entry):
    """Test that the sensors step gives the editor all it needs."""
    result = await open_step(hass, config_entry, "sensors")
    (key, field), *_ = result["data_schema"].schema.items()

    assert key.default() == OPTIONS["sensors"]
    assert cv.custom_serializer(field) == {
        "selector": {"temperature_map_sensors": {"walls": OPTIONS["walls"], "rotation": 90}}
    }


async def test_change_sensors(hass: HomeAssistant, config_entry):
    """Test that changing sensors keeps everything else."""
    sensors = [
        {"entity": "sensor.test_temp", "x": 120, "y": 90, "label": "Moved"},
        {"entity": "sensor.new_temp", "x": 200, "y": 200},
    ]
    result = await open_step(hass, config_entry, "sensors")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"sensors": sensors}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert config_entry.options == {**OPTIONS, "sensors": sensors}


async def test_reject_invalid_sensors(hass: HomeAssistant, config_entry):
    """Test that invalid sensors don't get saved."""
    result = await open_step(hass, config_entry, "sensors")

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {"sensors": [{"entity": "sensor.test_temp", "x": -1, "y": 0}]}
        )

    result = await hass.config_entries.options.async_configure(result["flow_id"], {"sensors": []})
    assert result["errors"] == {"sensors": "no_sensors"}
    assert config_entry.options == OPTIONS
