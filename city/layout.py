"""Pure layout math for the city map. No database access, so it is easy to test.

Clustering: every district is a disc on the city plane (anchor_x, anchor_z, radius).
Files inside a district are placed on a sunflower (golden-angle) spiral around
the anchor. The spiral keeps neighbouring buildings evenly spaced without
collisions, and a file's index inside its district decides where it sits.

Height: a building grows with the log of its size, plus a bonus per link, so
large, well-connected files read as tall towers.
"""
import math

GOLDEN_ANGLE = math.pi * (3.0 - math.sqrt(5.0))  # ~2.39996 rad (137.5 degrees)

DEFAULT_SPACING = 18.0  # world units between neighbouring buildings
MIN_HEIGHT = 1.0
MAX_HEIGHT = 120.0


def position_in_district(
    anchor_x: float,
    anchor_z: float,
    radius: float,
    index: int,
    spacing: float = DEFAULT_SPACING,
) -> tuple[float, float]:
    """Return (x, z) for the building at `index` inside a district.

    index 0 sits on the anchor. Later indexes spiral outward. The radius is
    capped so buildings stay inside the district disc.
    """
    if index < 0:
        raise ValueError("index must be >= 0")
    r = min(spacing * math.sqrt(index), radius)
    theta = index * GOLDEN_ANGLE
    return anchor_x + r * math.cos(theta), anchor_z + r * math.sin(theta)


def building_height(size_bytes: int, link_degree: int) -> float:
    """Height of a memory building from its size and how connected it is."""
    size_term = math.log10(size_bytes + 1) * 8.0
    link_term = link_degree * 2.5
    return max(MIN_HEIGHT, min(MAX_HEIGHT, MIN_HEIGHT + size_term + link_term))
