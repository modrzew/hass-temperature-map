"""DataUpdateCoordinator for Temperature Map."""

from __future__ import annotations

import logging
import math
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_AMBIENT_TEMP,
    CONF_COMFORT_MAX_TEMP,
    CONF_COMFORT_MIN_TEMP,
    CONF_ROTATION,
    CONF_SENSORS,
    CONF_SHOW_SENSOR_NAMES,
    CONF_SHOW_SENSOR_TEMPERATURES,
    CONF_UPDATE_INTERVAL,
    CONF_WALLS,
    DEFAULT_AMBIENT_TEMP,
    DEFAULT_COMFORT_MAX,
    DEFAULT_COMFORT_MIN,
    DEFAULT_ROTATION,
    DEFAULT_SHOW_SENSOR_NAMES,
    DEFAULT_SHOW_SENSOR_TEMPERATURES,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)

if TYPE_CHECKING:
    from .heatmap.layers import LayersCache

_LOGGER = logging.getLogger(__name__)


def _get_temperature(state: State | None) -> float | None:
    """Return the temperature of a sensor, or None if it doesn't have a valid one."""
    if state is None:
        return None
    try:
        temp = float(state.state)
    except ValueError:
        return None
    return temp if math.isfinite(temp) else None


class TemperatureMapCoordinator(DataUpdateCoordinator[bytes]):
    """Coordinator to manage temperature map updates."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the coordinator."""
        # Get update interval from options
        update_interval_minutes = config_entry.options.get(
            CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
        )

        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_{config_entry.data['name']}",
            update_interval=timedelta(minutes=update_interval_minutes),
        )

        # What the current image was rendered from
        self._last_inputs: tuple[list[dict[str, Any]], dict[str, Any]] | None = None

        # Slow calculations that are reused until walls or sensors are moved
        self._layers_cache: LayersCache | None = None

        # Sensors without a temperature, which are not on the current image
        self._missing_sensors: set[str] = set()
        self._unsub_missing_sensors: CALLBACK_TYPE | None = None

        # Cache for geometry to detect changes
        self._last_walls: list[dict] | None = None
        self._last_sensors: list[dict] | None = None

        # Store adjusted sensor coordinates (after padding/rotation)
        self._adjusted_sensors: list[dict[str, Any]] | None = None

    @property
    def _config(self) -> dict[str, Any]:
        """Get the current configuration from config entry options."""
        return self.config_entry.options

    async def async_config_entry_updated(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Handle options update."""
        _LOGGER.debug("Configuration updated for %s", self.name)

        # Check if update interval changed
        new_interval_minutes = entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
        new_interval = timedelta(minutes=new_interval_minutes)

        if self.update_interval != new_interval:
            _LOGGER.info(
                "Update interval changed from %s to %s minutes for %s",
                self.update_interval.total_seconds() / 60,
                new_interval_minutes,
                self.name,
            )
            self.update_interval = new_interval

        # Check if geometry changed (walls or sensors)
        new_walls = entry.options.get(CONF_WALLS, [])
        new_sensors = entry.options.get(CONF_SENSORS, [])

        geometry_changed = self._last_walls != new_walls or self._last_sensors != new_sensors

        if geometry_changed:
            _LOGGER.info(
                "Geometry configuration changed for %s, will recompute distance grid", self.name
            )
            self._layers_cache = None

        # Immediately refresh to apply new settings
        await self.async_request_refresh()

    async def _async_update_data(self) -> bytes:
        """Fetch sensor data and render heatmap."""
        try:
            # Get current configuration
            config = self._config

            # Gather sensor temperatures from Home Assistant states
            sensor_data = []
            sensor_configs = config.get(CONF_SENSORS, [])
            total_sensors = len(sensor_configs)
            _LOGGER.debug("Checking %d configured sensors", total_sensors)

            missing_sensors = set()
            for sensor_config in sensor_configs:
                entity_id = sensor_config["entity"]
                state = self.hass.states.get(entity_id)
                temp = _get_temperature(state)
                if temp is None:
                    missing_sensors.add(entity_id)
                    continue
                sensor_data.append(
                    {
                        "entity": entity_id,
                        "x": sensor_config["x"],
                        "y": sensor_config["y"],
                        "temp": temp,
                        "label": sensor_config.get(
                            "label", state.attributes.get("friendly_name", entity_id)
                        ),
                    }
                )
            self._watch_missing_sensors(missing_sensors)

            inputs = (sensor_data, dict(config))
            if self.data is not None and inputs == self._last_inputs:
                _LOGGER.debug("Nothing changed since the last render, keeping the current image")
                return self.data

            if not sensor_data:
                _LOGGER.warning(
                    "No valid sensor data available for temperature map (%d configured, 0 available). "
                    "Will render floor plan only. "
                    "Check that your temperature sensors exist and have valid numeric values.",
                    total_sensors,
                )
            else:
                _LOGGER.debug(
                    "Rendering heatmap with %d/%d sensors available",
                    len(sensor_data),
                    total_sensors,
                )

            # Run image generation in executor (blocking I/O)
            image_bytes, adjusted_sensors = await self.hass.async_add_executor_job(
                self._render_heatmap, sensor_data
            )

            _LOGGER.debug(
                "Successfully rendered heatmap (%d bytes) with %d adjusted sensor positions",
                len(image_bytes),
                len(adjusted_sensors),
            )

            # Update geometry cache
            self._last_walls = config.get(CONF_WALLS, [])
            self._last_sensors = config.get(CONF_SENSORS, [])

            self._last_inputs = inputs
            self._adjusted_sensors = adjusted_sensors

            return image_bytes

        except Exception as err:
            _LOGGER.exception("Error rendering heatmap")
            raise UpdateFailed(f"Error rendering heatmap: {err}") from err

    @callback
    def _watch_missing_sensors(self, missing_sensors: set[str]) -> None:
        """Refresh as soon as any of the missing sensors gets a temperature.

        After Home Assistant starts, sensors often become available later than this integration.
        """
        if missing_sensors == self._missing_sensors:
            return

        for entity_id in sorted(missing_sensors - self._missing_sensors):
            state = self.hass.states.get(entity_id)
            if state is None:
                _LOGGER.warning("Sensor %s not found in Home Assistant", entity_id)
            elif state.state in ("unknown", "unavailable"):
                _LOGGER.debug(
                    "Sensor %s is unavailable (state: %s), skipping", entity_id, state.state
                )
            else:
                _LOGGER.warning("Invalid temperature value for %s: %s", entity_id, state.state)

        self._missing_sensors = missing_sensors
        if self._unsub_missing_sensors:
            self._unsub_missing_sensors()
            self._unsub_missing_sensors = None
        if missing_sensors and not self._shutdown_requested:
            self._unsub_missing_sensors = async_track_state_change_event(
                self.hass, missing_sensors, self._handle_missing_sensor_change
            )

    @callback
    def _handle_missing_sensor_change(self, event: Event[EventStateChangedData]) -> None:
        """Handle a state change of a sensor that is not on the current image."""
        if _get_temperature(event.data["new_state"]) is not None:
            # Requests are debounced, so many sensors starting at once cause few renders
            self.config_entry.async_create_task(self.hass, self.async_request_refresh())

    async def async_shutdown(self) -> None:
        """Stop refreshing when the config entry is unloaded."""
        await super().async_shutdown()
        self._watch_missing_sensors(set())

    def _render_heatmap(self, sensor_data: list[dict]) -> tuple[bytes, list[dict[str, Any]]]:
        """Render the heatmap image (runs in executor thread)."""
        # Import here to avoid blocking the event loop on startup
        from .heatmap.layers import LayersCache
        from .heatmap.renderer import render_heatmap_image

        config = self._config
        if self._layers_cache is None:
            self._layers_cache = LayersCache()

        return render_heatmap_image(
            walls=config.get(CONF_WALLS, []),
            sensors=sensor_data,
            comfort_min=config.get(CONF_COMFORT_MIN_TEMP, DEFAULT_COMFORT_MIN),
            comfort_max=config.get(CONF_COMFORT_MAX_TEMP, DEFAULT_COMFORT_MAX),
            ambient_temp=config.get(CONF_AMBIENT_TEMP, DEFAULT_AMBIENT_TEMP),
            show_names=config.get(CONF_SHOW_SENSOR_NAMES, DEFAULT_SHOW_SENSOR_NAMES),
            show_temps=config.get(CONF_SHOW_SENSOR_TEMPERATURES, DEFAULT_SHOW_SENSOR_TEMPERATURES),
            rotation=config.get(CONF_ROTATION, DEFAULT_ROTATION),
            cache=self._layers_cache,
        )
