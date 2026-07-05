"""Camera helpers — auto_frame keeps un-directed scenes from rendering junk."""

from __future__ import annotations

import math

import numpy as np


def auto_frame(points: np.ndarray, fov_deg: float = 40.0,
               azimuth_deg: float = 135.0, elevation_deg: float = 30.0):
    """Given world points of interest (entity positions / bbox corners),
    return (pos, lookat) that frames them with ~20% margin.

    Deterministic and dependency-free: 3/4 view from the +x+y quadrant by
    default, looking slightly down.
    """
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(pts) == 0:
        return (3.0, 3.0, 2.0), (0.0, 0.0, 0.5)
    center = (pts.min(axis=0) + pts.max(axis=0)) / 2.0
    radius = float(np.linalg.norm(pts - center, axis=1).max())
    radius = max(radius, 0.5)

    dist = radius * 1.2 / math.tan(math.radians(fov_deg) / 2.0)
    dist = max(dist, radius + 0.5)

    az = math.radians(azimuth_deg)
    el = math.radians(elevation_deg)
    offset = np.array([
        dist * math.cos(el) * math.cos(az),
        dist * math.cos(el) * math.sin(az),
        dist * math.sin(el),
    ])
    pos = center + offset
    # keep camera above ground plane
    pos[2] = max(pos[2], 0.3)
    return tuple(round(float(v), 4) for v in pos), tuple(round(float(v), 4) for v in center)
