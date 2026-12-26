"""Distance and boundary calculations for temperature map.

Points of the map are stored in flat, row by row lists: (x, y) is at index y * width + x.
"""

from __future__ import annotations

import math

from .geometry import line_intersects_walls
from .types import Wall

INFINITY = float("inf")
SQRT2 = math.sqrt(2)

# Steps to the neighbors of a point, in the order they are explored. The opposite of step i is
# step 7 - i.
STEPS = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))


def find_blocked_steps(
    walls: list[Wall], width: int, height: int, offset: float = 0.0
) -> bytearray:
    """
    Find which steps between neighboring points are blocked by walls or leave the map.

    Doing it once, and only around the walls, saves checking every wall on each step taken.

    Args:
        walls: List of walls that block pathfinding
        width: Width of the map
        height: Height of the map
        offset: Where in a pixel its point is: 0 for the corner, 0.5 for the center

    Returns:
        Bit mask for each point, where bit i is set if STEPS[i] is blocked
    """
    blocked = bytearray(width * height)

    for index, (dx, dy) in enumerate(STEPS):
        bit = 1 << index
        if dy:
            row = 0 if dy < 0 else (height - 1) * width
            for point in range(row, row + width):
                blocked[point] |= bit
        if dx:
            for point in range(0 if dx < 0 else width - 1, width * height, width):
                blocked[point] |= bit

    for wall in walls:
        (y1, x1), (y2, x2) = sorted(
            [(wall.y1 - offset, wall.x1 - offset), (wall.y2 - offset, wall.x2 - offset)]
        )

        for y in range(max(0, math.floor(y1) - 1), min(height - 1, math.floor(y2)) + 1):
            # Only look at points close to the part of the wall between this row and the next one
            if y1 == y2:
                ends = (x1, x2)
            else:
                ends = [
                    x1 + (x2 - x1) * max(0, min(1, (edge - y1) / (y2 - y1))) for edge in (y, y + 1)
                ]
            first_x = max(0, math.floor(min(ends)) - 1)
            last_x = min(width - 1, math.ceil(max(ends)) + 1)

            for x in range(first_x, last_x + 1):
                # Walls block both ways, so checking half of the steps is enough
                for index in range(4, 8):
                    dx, dy = STEPS[index]
                    if not (0 <= x + dx < width and y + dy < height):
                        continue
                    if line_intersects_walls(
                        x + offset, y + offset, x + dx + offset, y + dy + offset, [wall]
                    ):
                        blocked[y * width + x] |= 1 << index
                        blocked[(y + dy) * width + x + dx] |= 1 << (7 - index)

    return blocked


def flood_fill_distances(
    sensor_x: float, sensor_y: float, blocked: bytearray, width: int, height: int
) -> list[float]:
    """
    Flood fill distance computation using BFS.

    Args:
        sensor_x: Sensor x coordinate
        sensor_y: Sensor y coordinate
        blocked: Blocked steps from find_blocked_steps()
        width: Width of the map
        height: Height of the map

    Returns:
        Distance from the sensor to each point, infinite for the unreachable ones
    """
    distances = [INFINITY] * (width * height)

    start_x = max(0, min(round(sensor_x), width - 1))
    start_y = max(0, min(round(sensor_y), height - 1))
    start = start_y * width + start_x
    distances[start] = 0.0

    steps = [
        (1 << i, dy * width + dx, SQRT2 if dx and dy else 1) for i, (dx, dy) in enumerate(STEPS)
    ]
    north_west, north, north_east, west, east, south_west, south, south_east = (
        step for _bit, step, _cost in steps
    )

    # The queue grows while iterating over it
    queue = [start]
    add = queue.append
    for point in queue:
        distance = distances[point]
        mask = blocked[point]

        if mask:
            for bit, step, cost in steps:
                if not mask & bit and distances[point + step] == INFINITY:
                    distances[point + step] = distance + cost
                    add(point + step)
            continue

        # Most points are away from walls. This is the same as above, but much faster.
        straight = distance + 1
        diagonal = distance + SQRT2
        if distances[neighbor := point + north_west] == INFINITY:
            distances[neighbor] = diagonal
            add(neighbor)
        if distances[neighbor := point + north] == INFINITY:
            distances[neighbor] = straight
            add(neighbor)
        if distances[neighbor := point + north_east] == INFINITY:
            distances[neighbor] = diagonal
            add(neighbor)
        if distances[neighbor := point + west] == INFINITY:
            distances[neighbor] = straight
            add(neighbor)
        if distances[neighbor := point + east] == INFINITY:
            distances[neighbor] = straight
            add(neighbor)
        if distances[neighbor := point + south_west] == INFINITY:
            distances[neighbor] = diagonal
            add(neighbor)
        if distances[neighbor := point + south] == INFINITY:
            distances[neighbor] = straight
            add(neighbor)
        if distances[neighbor := point + south_east] == INFINITY:
            distances[neighbor] = diagonal
            add(neighbor)

    return distances


def flood_fill_interior(
    sensor_x: float, sensor_y: float, blocked: bytearray, width: int, height: int
) -> bytearray:
    """
    Find the area enclosed by walls that a sensor is in.

    Args:
        sensor_x: Sensor x coordinate
        sensor_y: Sensor y coordinate
        blocked: Blocked steps from find_blocked_steps(), between centers of pixels
        width: Width of the map
        height: Height of the map

    Returns:
        255 for each point inside the area, 0 for the others
    """
    interior = bytearray(width * height)
    x, y = int(sensor_x), int(sensor_y)
    if not (0 <= x < width and 0 <= y < height):
        return interior

    steps = [(1 << i, dy * width + dx) for i, (dx, dy) in enumerate(STEPS) if not (dx and dy)]

    interior[y * width + x] = 255
    queue = [y * width + x]
    for point in queue:
        mask = blocked[point]
        for bit, step in steps:
            if not mask & bit and not interior[point + step]:
                interior[point + step] = 255
                queue.append(point + step)

    return interior
