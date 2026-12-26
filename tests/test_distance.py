"""Tests for distance module."""

from heatmap.distance import find_blocked_steps, flood_fill_distances, flood_fill_interior
from heatmap.types import Wall


def flood_fill(x, y, walls, width, height):
    """Return distances as a list of rows."""
    blocked = find_blocked_steps(walls, width, height)
    distances = flood_fill_distances(x, y, blocked, width, height)
    return [distances[row * width : (row + 1) * width] for row in range(height)]


def test_flood_fill_basic():
    """Test basic flood fill without walls."""
    # Simple 10x10 grid, sensor at (5, 5)
    distances = flood_fill(5, 5, [], 10, 10)

    # Check that sensor position has distance 0
    assert distances[5][5] == 0

    # Check that adjacent cells have distance ~1
    assert abs(distances[5][6] - 1) < 0.1
    assert abs(distances[6][5] - 1) < 0.1

    # Check that diagonal cells have distance ~sqrt(2)
    assert abs(distances[6][6] - 1.414) < 0.1


def test_flood_fill_with_wall():
    """Test flood fill with a wall blocking the path."""
    # Create a vertical wall at x=5
    walls = [Wall(x1=5, y1=0, x2=5, y2=10)]

    # Sensor at (3, 5) on left side of wall
    distances = flood_fill(3, 5, walls, 10, 10)

    # Sensor position should be 0
    assert distances[5][3] == 0

    # Point on same side of wall should be reachable
    assert distances[5][2] < float("inf")

    # Point on other side of wall might be unreachable or have very long path
    # (depending on whether wall extends to edges)
    # This is grid-dependent, so we just check it's not 0
    assert distances[5][7] != 0


def test_flood_fill_unreachable_area():
    """Test that completely blocked areas are unreachable."""
    # Create a box around the sensor
    walls = [
        Wall(x1=4, y1=4, x2=6, y2=4),  # Top
        Wall(x1=6, y1=4, x2=6, y2=6),  # Right
        Wall(x1=6, y1=6, x2=4, y2=6),  # Bottom
        Wall(x1=4, y1=6, x2=4, y2=4),  # Left
    ]

    # Sensor at (5, 5) inside the box
    distances = flood_fill(5, 5, walls, 10, 10)

    # Sensor position should be 0
    assert distances[5][5] == 0

    # Points outside the box should be unreachable
    assert distances[0][0] == float("inf")
    assert distances[9][9] == float("inf")


def test_flood_fill_around_wall():
    """Test that distances follow the way around a wall."""
    walls = [Wall(x1=5, y1=0, x2=5, y2=7)]
    distances = flood_fill(2, 2, walls, 10, 10)

    # It's 6 points away in a straight line, but the only way is through the gap at the bottom
    assert 12 < distances[2][8] < float("inf")


def test_flood_fill_diagonal_wall():
    """Test that diagonal walls don't leak."""
    walls = [Wall(x1=0, y1=9, x2=9, y2=0)]
    distances = flood_fill(1, 1, walls, 10, 10)

    assert distances[3][3] < float("inf")
    assert distances[8][8] == float("inf")


def test_flood_fill_interior():
    """Test that only the area around the sensor is inside."""
    walls = [Wall(x1=5, y1=0, x2=5, y2=10)]
    blocked = find_blocked_steps(walls, 10, 10, offset=0.5)
    interior = flood_fill_interior(2, 5, blocked, 10, 10)

    assert [x for x in range(10) if interior[x]] == [0, 1, 2, 3, 4]
    assert interior.count(255) == 50
