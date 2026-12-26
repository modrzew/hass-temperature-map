"""Reusable layers of the heatmap.

Finding paths around walls is slow, but it only depends on where walls and sensors are. The
results are kept as images, so that Pillow can quickly blend them when temperatures change.
"""

from __future__ import annotations

import math
from array import array
from functools import lru_cache

from PIL import Image, ImageChops, ImageMath

from .distance import find_blocked_steps, flood_fill_distances, flood_fill_interior
from .temperature import sensor_influence, temperature_to_color
from .types import TemperatureSensor, Wall

# Below this total influence of sensors, blend with the ambient temperature
INFLUENCE_THRESHOLD = 0.02

# Circular blending radius around sensors, which prevents square artifacts
BLEND_RADIUS = 12

# Colors don't change any further than this many degrees outside of the comfort zone
COLOR_MARGIN = 10

# Pillow can only map integers to colors through a table of this size
COLOR_STEPS = 65536


class _InfluenceTable(dict[float, float]):
    """Influence by distance. Distances repeat a lot, so this avoids most of the math."""

    def __missing__(self, distance: float) -> float:
        self[distance] = influence = sensor_influence(distance)
        return influence


@lru_cache(maxsize=4)
def _color_tables(
    comfort_min: float, comfort_max: float
) -> tuple[float, float, tuple[list[int], ...]]:
    """Return the lowest temperature, steps per degree and tables for red, green and blue."""
    lowest = min(comfort_min, comfort_max) - COLOR_MARGIN
    highest = max(comfort_min, comfort_max) + COLOR_MARGIN
    steps_per_degree = (COLOR_STEPS - 1) / (highest - lowest)
    colors = [
        temperature_to_color(lowest + step / steps_per_degree, comfort_min, comfort_max)
        for step in range(COLOR_STEPS)
    ]
    return lowest, steps_per_degree, tuple(list(channel) for channel in zip(*colors, strict=True))


@lru_cache(maxsize=1)
def _circle() -> tuple[Image.Image, Image.Image]:
    """Return the strength of circular blending around a sensor, and the mask of its circle."""
    size = 2 * BLEND_RADIUS + 1
    strength = Image.new("F", (size, size))
    mask = Image.new("L", (size, size))
    for y in range(size):
        for x in range(size):
            distance = math.hypot(x - BLEND_RADIUS, y - BLEND_RADIUS)
            if distance <= BLEND_RADIUS:
                factor = (BLEND_RADIUS - distance) / BLEND_RADIUS
                strength.putpixel((x, y), factor * factor * (3 - 2 * factor))  # Smoothstep
                mask.putpixel((x, y), 255)
    return strength, mask


class HeatmapLayers:
    """Layers of a map with the given walls and size."""

    def __init__(self, walls: list[Wall], width: int, height: int) -> None:
        """Initialize the layers. They are computed when needed."""
        self.walls = walls
        self.size = (width, height)
        self._blocked: tuple[bytearray, bytearray] | None = None
        self._influences: dict[tuple[int, int], Image.Image] = {}
        self._interiors: dict[tuple[int, int], Image.Image] = {}
        self._blend: tuple[tuple, tuple[Image.Image, Image.Image, Image.Image]] | None = None

    def render(
        self,
        sensors: list[TemperatureSensor],
        ambient_temp: float,
        comfort_min: float,
        comfort_max: float,
    ) -> Image.Image:
        """Render temperatures as colors, leaving everything outside of the walls transparent."""
        positions = tuple((sensor.x, sensor.y) for sensor in sensors)
        for position in positions:
            if position not in self._influences:
                self._add_sensor(position)
        if self._blend is None or self._blend[0] != positions:
            self._blend = (positions, self._compute_blend(positions))
        normalize, ambient, interior = self._blend[1]

        # Calculate with steps in the color tables instead of degrees
        lowest, steps_per_degree, tables = _color_tables(comfort_min, comfort_max)
        ambient_step = (ambient_temp - lowest) * steps_per_degree
        sensor_steps = [(sensor.temp - lowest) * steps_per_degree for sensor in sensors]

        # Average of sensors weighted by their influence
        total = Image.new("F", self.size)
        for position, step in zip(positions, sensor_steps, strict=True):
            total = ImageMath.lambda_eval(
                lambda args, step=step: args["total"] + args["layer"] * step,
                total=total,
                layer=self._influences[position],
            )
        base = ImageMath.lambda_eval(
            lambda args: args["total"] * args["normalize"] + args["ambient"] * ambient_step,
            total=total,
            normalize=normalize,
            ambient=ambient,
        )

        # Blend circles around sensors. Where they overlap, the first sensor wins.
        blended = base.copy()
        strength, mask = _circle()
        for (x, y), step in reversed(list(zip(positions, sensor_steps, strict=True))):
            left, top = x - BLEND_RADIUS, y - BLEND_RADIUS
            around = base.crop((left, top, left + mask.width, top + mask.height))
            around = ImageMath.lambda_eval(
                lambda args, step=step: args["around"] + (step - args["around"]) * args["strength"],
                around=around,
                strength=strength,
            )
            blended.paste(around, (left, top), mask)

        steps = blended.point(lambda step: step + 0.5).convert("I")
        opaque = Image.new("L", self.size, 255)
        heatmap = Image.merge("RGBA", [*(steps.point(table, "L") for table in tables), opaque])

        img = Image.new("RGBA", self.size, (255, 255, 255, 0))
        img.paste(heatmap, mask=interior)
        return img

    def _add_sensor(self, position: tuple[int, int]) -> None:
        """Compute layers for a sensor."""
        if self._blocked is None:
            self._blocked = (
                find_blocked_steps(self.walls, *self.size),
                find_blocked_steps(self.walls, *self.size, offset=0.5),
            )
        blocked, blocked_centers = self._blocked

        # Lower precision makes more distances equal, so there are fewer influences to calculate
        distances = array("f", flood_fill_distances(*position, blocked, *self.size))
        influence = array("f", map(_InfluenceTable().__getitem__, distances))
        self._influences[position] = Image.frombytes("F", self.size, influence.tobytes())

        # Sensors are often in the same area, for example when doors aren't marked as walls
        for interior in self._interiors.values():
            if interior.getpixel(position):
                break
        else:
            area = flood_fill_interior(*position, blocked_centers, *self.size)
            interior = Image.frombytes("L", self.size, bytes(area))
        self._interiors[position] = interior

    def _compute_blend(
        self, positions: tuple[tuple[int, int], ...]
    ) -> tuple[Image.Image, Image.Image, Image.Image]:
        """
        Compute layers shared by a set of sensors.

        Returns:
            What to multiply the sum of influences by to get their average, how much of the ambient
            temperature to add to it, and the mask of all areas with sensors
        """
        total = Image.new("F", self.size)
        interior = Image.new("L", self.size)
        for position in positions:
            total = ImageMath.lambda_eval(
                lambda args: args["total"] + args["layer"],
                total=total,
                layer=self._influences[position],
            )
            interior = ImageChops.lighter(interior, self._interiors[position])

        strength = ImageMath.lambda_eval(
            lambda args: args["min"](args["total"] / INFLUENCE_THRESHOLD, 1.0) ** 0.5, total=total
        )
        normalize = ImageMath.lambda_eval(
            lambda args: args["strength"] / args["max"](args["total"], 1e-30),
            strength=strength,
            total=total,
        )
        ambient = ImageMath.lambda_eval(lambda args: 1.0 - args["strength"], strength=strength)
        return normalize, ambient, interior


class LayersCache:
    """Keeps layers of a map between renders, for as long as its walls and size are the same."""

    def __init__(self) -> None:
        """Initialize an empty cache."""
        self._layers: HeatmapLayers | None = None

    def get(self, walls: list[Wall], width: int, height: int) -> HeatmapLayers:
        """Return layers for a map."""
        layers = self._layers
        if layers is None or layers.walls != walls or layers.size != (width, height):
            self._layers = layers = HeatmapLayers(walls, width, height)
        return layers
