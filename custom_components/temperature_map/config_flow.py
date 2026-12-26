"""Config flow for Temperature Map integration."""

from __future__ import annotations

import json
import logging
import math
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    Selector,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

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

_LOGGER = logging.getLogger(__name__)

EXAMPLE_WALLS = '[{"x1": 50, "y1": 50, "x2": 350, "y2": 50}]'


def validate_wall(wall: dict) -> dict:
    """Validate a wall configuration."""
    schema = vol.Schema(
        {
            vol.Required("x1"): cv.positive_int,
            vol.Required("y1"): cv.positive_int,
            vol.Required("x2"): cv.positive_int,
            vol.Required("y2"): cv.positive_int,
        }
    )
    return schema(wall)


def validate_sensor(sensor: dict) -> dict:
    """Validate a sensor configuration."""
    schema = vol.Schema(
        {
            vol.Required("entity"): cv.entity_id,
            vol.Required("x"): cv.positive_int,
            vol.Required("y"): cv.positive_int,
            vol.Optional("label"): cv.string,
        }
    )
    return schema(sensor)


def validate_walls_json(walls_json: str) -> list[dict]:
    """Validate and parse walls JSON."""
    try:
        walls = json.loads(walls_json)
        if not isinstance(walls, list):
            raise vol.Invalid("Walls must be a JSON array")
        return [validate_wall(wall) for wall in walls]
    except json.JSONDecodeError as err:
        raise vol.Invalid(f"Invalid JSON: {err}") from err


class SensorMapSelector(Selector):
    """Form field that edits sensors visually, on top of the walls.

    The frontend renders a selector of type X with the element <ha-selector-X>. The one
    for this type is defined in www/sensor-map-selector.js.
    """

    selector_type = "temperature_map_sensors"
    CONFIG_SCHEMA = vol.Schema(
        {
            vol.Required(CONF_WALLS): [dict],
            vol.Required(CONF_ROTATION): int,
        }
    )

    def __call__(self, data: Any) -> list[dict]:
        """Validate the submitted sensors."""
        if not isinstance(data, list):
            raise vol.Invalid("Sensors must be a list")
        return [validate_sensor(sensor) for sensor in data]


def place_sensors(entity_ids: list[str], walls: list[dict]) -> list[dict]:
    """Spread sensors evenly over the area covered by the walls.

    This only gives new sensors distinct starting positions, to be adjusted in the editor.
    """
    xs = [x for wall in walls for x in (wall["x1"], wall["x2"])] or [0, 400]
    ys = [y for wall in walls for y in (wall["y1"], wall["y2"])] or [0, 300]
    # A lone straight wall has no area, so keep some room to avoid stacking sensors
    width = max(max(xs) - min(xs), 100)
    height = max(max(ys) - min(ys), 100)

    columns = math.ceil(math.sqrt(len(entity_ids)))
    rows = math.ceil(len(entity_ids) / columns)
    return [
        {
            "entity": entity_id,
            "x": round(min(xs) + (index % columns + 0.5) * width / columns),
            "y": round(min(ys) + (index // columns + 0.5) * height / rows),
        }
        for index, entity_id in enumerate(entity_ids)
    ]


def walls_schema(walls_json: str) -> vol.Schema:
    """Return the form schema for editing walls as JSON."""
    return vol.Schema(
        {
            vol.Required(CONF_WALLS, default=walls_json): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT, multiline=True)
            ),
        }
    )


class TemperatureMapConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Temperature Map."""

    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._config: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Handle the initial step - name and basic settings."""
        errors: dict[str, str] = {}

        if user_input is not None:
            # Store the basic config
            self._config = user_input

            # Check if name is unique
            await self.async_set_unique_id(user_input[CONF_NAME].lower().replace(" ", "_"))
            self._abort_if_unique_id_configured()

            return await self.async_step_walls()

        data_schema = vol.Schema(
            {
                vol.Required(CONF_NAME): cv.string,
                vol.Optional(
                    CONF_UPDATE_INTERVAL, default=DEFAULT_UPDATE_INTERVAL
                ): cv.positive_int,
                vol.Optional(CONF_COMFORT_MIN_TEMP, default=DEFAULT_COMFORT_MIN): vol.Coerce(float),
                vol.Optional(CONF_COMFORT_MAX_TEMP, default=DEFAULT_COMFORT_MAX): vol.Coerce(float),
                vol.Optional(CONF_AMBIENT_TEMP, default=DEFAULT_AMBIENT_TEMP): vol.Coerce(float),
                vol.Optional(CONF_SHOW_SENSOR_NAMES, default=DEFAULT_SHOW_SENSOR_NAMES): cv.boolean,
                vol.Optional(
                    CONF_SHOW_SENSOR_TEMPERATURES, default=DEFAULT_SHOW_SENSOR_TEMPERATURES
                ): cv.boolean,
                vol.Optional(CONF_ROTATION, default=DEFAULT_ROTATION): vol.In([0, 90, 180, 270]),
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
            description_placeholders={
                "name": "Temperature Map configuration",
            },
        )

    async def async_step_walls(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Handle the walls step."""
        errors: dict[str, str] = {}
        walls_json = "[]"

        if user_input is not None:
            walls_json = user_input[CONF_WALLS]
            try:
                self._config[CONF_WALLS] = validate_walls_json(walls_json)
                return await self.async_step_sensors()
            except vol.Invalid as err:
                errors["base"] = str(err)

        return self.async_show_form(
            step_id="walls",
            data_schema=walls_schema(walls_json),
            errors=errors,
            description_placeholders={"example": EXAMPLE_WALLS},
        )

    async def async_step_sensors(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Handle the sensors step.

        This picks sensors without positioning them. The visual editor can't be used here, as
        the frontend only loads it once the integration is set up.
        """
        errors: dict[str, str] = {}

        if user_input is not None:
            if entity_ids := user_input[CONF_SENSORS]:
                name = self._config.pop(CONF_NAME)

                # Store name in data, everything else in options
                return self.async_create_entry(
                    title=name,
                    data={CONF_NAME: name},
                    options={
                        **self._config,
                        CONF_SENSORS: place_sensors(entity_ids, self._config[CONF_WALLS]),
                    },
                )
            errors[CONF_SENSORS] = "no_sensors"

        return self.async_show_form(
            step_id="sensors",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SENSORS, default=list): EntitySelector(
                        EntitySelectorConfig(
                            domain="sensor", device_class="temperature", multiple=True
                        )
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_import(self, import_config: dict[str, Any]) -> FlowResult:
        """Import a config entry from YAML configuration."""
        # Extract name for unique_id
        name = import_config[CONF_NAME]

        # Set unique ID based on name
        await self.async_set_unique_id(name.lower().replace(" ", "_"))
        self._abort_if_unique_id_configured()

        # Store name in data, rest in options
        return self.async_create_entry(
            title=name,
            data={CONF_NAME: name},
            options={
                CONF_UPDATE_INTERVAL: import_config.get(
                    CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
                ),
                CONF_COMFORT_MIN_TEMP: import_config.get(
                    CONF_COMFORT_MIN_TEMP, DEFAULT_COMFORT_MIN
                ),
                CONF_COMFORT_MAX_TEMP: import_config.get(
                    CONF_COMFORT_MAX_TEMP, DEFAULT_COMFORT_MAX
                ),
                CONF_AMBIENT_TEMP: import_config.get(CONF_AMBIENT_TEMP, DEFAULT_AMBIENT_TEMP),
                CONF_SHOW_SENSOR_NAMES: import_config.get(
                    CONF_SHOW_SENSOR_NAMES, DEFAULT_SHOW_SENSOR_NAMES
                ),
                CONF_SHOW_SENSOR_TEMPERATURES: import_config.get(
                    CONF_SHOW_SENSOR_TEMPERATURES, DEFAULT_SHOW_SENSOR_TEMPERATURES
                ),
                CONF_ROTATION: import_config.get(CONF_ROTATION, DEFAULT_ROTATION),
                CONF_WALLS: import_config[CONF_WALLS],
                CONF_SENSORS: import_config[CONF_SENSORS],
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> TemperatureMapOptionsFlow:
        """Get the options flow for this handler."""
        return TemperatureMapOptionsFlow()


class TemperatureMapOptionsFlow(config_entries.OptionsFlow):
    """Handle options flow for Temperature Map."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Choose what to edit."""
        return self.async_show_menu(step_id="init", menu_options=["sensors", "walls", "settings"])

    def _save(self, changes: dict[str, Any]) -> FlowResult:
        """Save changed options, keeping all the others."""
        return self.async_create_entry(title="", data={**self.config_entry.options, **changes})

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Edit the basic settings."""
        if user_input is not None:
            return self._save(user_input)

        # Get current options
        current = self.config_entry.options

        data_schema = vol.Schema(
            {
                vol.Optional(
                    CONF_UPDATE_INTERVAL,
                    default=current.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL),
                ): cv.positive_int,
                vol.Optional(
                    CONF_COMFORT_MIN_TEMP,
                    default=current.get(CONF_COMFORT_MIN_TEMP, DEFAULT_COMFORT_MIN),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_COMFORT_MAX_TEMP,
                    default=current.get(CONF_COMFORT_MAX_TEMP, DEFAULT_COMFORT_MAX),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_AMBIENT_TEMP,
                    default=current.get(CONF_AMBIENT_TEMP, DEFAULT_AMBIENT_TEMP),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_SHOW_SENSOR_NAMES,
                    default=current.get(CONF_SHOW_SENSOR_NAMES, DEFAULT_SHOW_SENSOR_NAMES),
                ): cv.boolean,
                vol.Optional(
                    CONF_SHOW_SENSOR_TEMPERATURES,
                    default=current.get(
                        CONF_SHOW_SENSOR_TEMPERATURES, DEFAULT_SHOW_SENSOR_TEMPERATURES
                    ),
                ): cv.boolean,
                vol.Optional(
                    CONF_ROTATION,
                    default=current.get(CONF_ROTATION, DEFAULT_ROTATION),
                ): vol.In([0, 90, 180, 270]),
            }
        )

        return self.async_show_form(
            step_id="settings",
            data_schema=data_schema,
        )

    async def async_step_walls(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Edit the walls."""
        errors: dict[str, str] = {}
        walls_json = json.dumps(self.config_entry.options.get(CONF_WALLS, []), indent=2)

        if user_input is not None:
            walls_json = user_input[CONF_WALLS]
            try:
                return self._save({CONF_WALLS: validate_walls_json(walls_json)})
            except vol.Invalid as err:
                errors["base"] = str(err)

        return self.async_show_form(
            step_id="walls",
            data_schema=walls_schema(walls_json),
            errors=errors,
            description_placeholders={"example": EXAMPLE_WALLS},
        )

    async def async_step_sensors(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Edit the sensors visually."""
        errors: dict[str, str] = {}
        current = self.config_entry.options
        sensors = current.get(CONF_SENSORS, [])

        if user_input is not None:
            sensors = user_input[CONF_SENSORS]
            if sensors:
                return self._save({CONF_SENSORS: sensors})
            errors[CONF_SENSORS] = "no_sensors"

        return self.async_show_form(
            step_id="sensors",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SENSORS, default=sensors): SensorMapSelector(
                        {
                            CONF_WALLS: current.get(CONF_WALLS, []),
                            CONF_ROTATION: current.get(CONF_ROTATION, DEFAULT_ROTATION),
                        }
                    ),
                }
            ),
            errors=errors,
        )
