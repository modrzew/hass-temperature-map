"""Temperature and color processing for temperature map."""

from __future__ import annotations

import math


def temperature_to_color(
    temp: float, comfort_min: float, comfort_max: float
) -> tuple[int, int, int]:
    """
    Convert temperature value to RGB color tuple based on comfort zone.

    Args:
        temp: Temperature value
        comfort_min: Minimum comfort temperature (below this appears blue/cold)
        comfort_max: Maximum comfort temperature (above this appears red/hot)

    Returns:
        RGB color tuple like (255, 0, 0)
    """
    # Define transition zones for smooth boundaries
    transition_range = 2  # Degrees for smooth transition

    # Far below comfort_min: Pure blue gradients
    if temp <= comfort_min - transition_range:
        # Create gradient from dark blue to medium blue
        cold_range = 8  # Range for cold gradient
        min_temp = comfort_min - transition_range - cold_range
        cold_normalized = max(0, min(1, (temp - min_temp) / cold_range))

        # Dark blue (0, 0, 128) to medium blue (0, 0, 255)
        blue = round(128 + (255 - 128) * cold_normalized)
        return (0, 0, blue)

    # Transition zone: Blue to green (smooth boundary around comfort_min)
    if temp <= comfort_min:
        transition_normalized = (temp - (comfort_min - transition_range)) / transition_range

        # Transition from blue (0, 0, 255) to blue-green (0, 255, 128)
        red = 0
        green = round(255 * transition_normalized)
        blue = round(255 - (255 - 128) * transition_normalized)

        return (red, green, blue)

    # Far above comfort_max: Red gradients
    if temp >= comfort_max + transition_range:
        # Create gradient from medium red to dark red
        warm_range = 8  # Range for warm gradient
        warm_normalized = max(0, min(1, (temp - (comfort_max + transition_range)) / warm_range))

        # Medium red (255, 0, 0) to dark red (180, 0, 0)
        red = round(255 - (255 - 180) * warm_normalized)
        return (red, 0, 0)

    # Transition zone: Yellow to red (smooth boundary around comfort_max)
    if temp >= comfort_max:
        transition_normalized = (temp - comfort_max) / transition_range

        # Transition from yellow (255, 255, 0) to orange-red (255, 128, 0)
        red = 255
        green = round(255 - (255 - 128) * transition_normalized)
        blue = 0

        return (red, green, blue)

    # Comfort zone: Blue-green -> Green -> Yellow gradient
    comfort_range = comfort_max - comfort_min
    normalized_temp = (temp - comfort_min) / comfort_range

    # Start from blue-green (0, 255, 128) -> Green (0, 255, 0) -> Yellow (255, 255, 0)
    if normalized_temp <= 0.3:
        # First part: blue-green to pure green
        part_normalized = normalized_temp / 0.3
        red = 0
        green = 255
        blue = round(128 * (1 - part_normalized))
        return (red, green, blue)
    else:
        # Second part: green to yellow
        part_normalized = (normalized_temp - 0.3) / 0.7
        red = round(255 * part_normalized)
        green = 255
        blue = 0
        return (red, green, blue)


def sensor_influence(path_distance: float) -> float:
    """
    Calculate how much a sensor affects the temperature of a point.

    Args:
        path_distance: Distance from the sensor to the point, going around walls

    Returns:
        Weight of the sensor's temperature at that point, 0 if it can't be reached
    """
    # If flood fill couldn't reach this point, the sensor has no influence
    if path_distance == float("inf"):
        return 0.0

    # Sensor dominance radius - within this distance, use exact sensor temperature
    if path_distance <= 8:
        return 100.0  # High but not overwhelming influence

    # Gentle exponential decay for natural heat flow around obstacles
    influence = math.exp(-path_distance * 0.008)

    # Bonus influence for sensors that are close, decreasing with distance
    return influence * (1 + math.exp(-path_distance / 30))
