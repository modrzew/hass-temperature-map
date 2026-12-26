"""Tests for rendering the heatmap."""

from io import BytesIO

import pytest
from heatmap import layers
from heatmap.layers import LayersCache
from heatmap.renderer import render_heatmap_image
from PIL import Image

# Two rooms connected by a door, and a closed room without sensors on the right
WALLS = [
    {"x1": 0, "y1": 0, "x2": 160, "y2": 0},
    {"x1": 160, "y1": 0, "x2": 160, "y2": 80},
    {"x1": 160, "y1": 80, "x2": 0, "y2": 80},
    {"x1": 0, "y1": 80, "x2": 0, "y2": 0},
    {"x1": 60, "y1": 0, "x2": 60, "y2": 50},
    {"x1": 120, "y1": 0, "x2": 120, "y2": 80},
]
PADDING = 40


def make_sensors(*temps):
    """Return sensors in the first and the second room."""
    return [
        {"entity": f"sensor.t{x}", "x": x, "y": 20, "temp": temp}
        for x, temp in zip((30, 90), temps, strict=False)
    ]


def render(sensors, **kwargs):
    """Render an image without labels."""
    png, _ = render_heatmap_image(WALLS, sensors, show_names=False, show_temps=False, **kwargs)
    return Image.open(BytesIO(png))


@pytest.fixture
def flood_fills(monkeypatch):
    """Record which sensors distances are computed for."""
    calls = []

    def flood_fill_distances(x, y, *args):
        calls.append((x - PADDING, y - PADDING))
        return original(x, y, *args)

    original = layers.flood_fill_distances
    monkeypatch.setattr(layers, "flood_fill_distances", flood_fill_distances)
    return calls


# Taken from images rendered pixel by pixel, the way the TypeScript version does it
@pytest.mark.parametrize(
    ("x", "y", "expected"),
    [
        (38, 20, (0, 255, 121, 255)),  # Next to a sensor
        (20, 70, (20, 255, 0, 255)),  # First room
        (57, 10, (0, 255, 38, 255)),  # Next to the wall between rooms
        (63, 10, (130, 255, 0, 255)),  # Other side of that wall
        (60, 65, (58, 255, 0, 255)),  # In the door
        (110, 70, (110, 255, 0, 255)),  # Second room
        (140, 40, (255, 255, 255, 0)),  # Closed room without sensors
        (-10, -10, (255, 255, 255, 0)),  # Outside
    ],
)
def test_render_colors(x, y, expected):
    """Test colors of pixels in different places."""
    pixel = render(make_sensors(18.5, 27)).getpixel((x + PADDING, y + PADDING))

    assert all(abs(a - b) <= 1 for a, b in zip(pixel, expected, strict=True)), pixel


def test_cache_does_not_change_image(flood_fills):
    """Test that slow calculations are reused, with the same result as without the cache."""
    cache = LayersCache()
    render(make_sensors(18.5, 27), cache=cache)
    assert flood_fills == [(30, 20), (90, 20)]

    # Other temperatures, a sensor that's unavailable, and that sensor being back
    for temps in [(24, 21), (24,), (19, 22)]:
        flood_fills.clear()
        cached = render(make_sensors(*temps), cache=cache)
        assert flood_fills == []
        assert cached.tobytes() == render(make_sensors(*temps)).tobytes()


def test_cache_detects_moved_walls():
    """Test that layers are not reused for other walls."""
    cache = LayersCache()
    render(make_sensors(18.5, 27), cache=cache)

    walls = [*WALLS[:4], {"x1": 60, "y1": 0, "x2": 60, "y2": 80}]
    cached = render_heatmap_image(walls, make_sensors(18.5, 27), cache=cache)
    assert cached == render_heatmap_image(walls, make_sensors(18.5, 27))
