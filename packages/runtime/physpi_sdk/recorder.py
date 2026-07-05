"""State trace recorder — samples tracked entities to states/events parquet.

Column contract: docs/04-interfaces.md §3. One row per sample step per
tracked entity. Particle entities record centroid + AABB + particle_count.
"""

from __future__ import annotations

import os
from typing import Any, Optional

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from . import genesis_compat as compat

_F32 = pa.float32()

STATES_SCHEMA = pa.schema([
    ("step", pa.int64()),
    ("t", pa.float64()),
    ("entity", pa.dictionary(pa.int32(), pa.string())),
    ("pos_x", _F32), ("pos_y", _F32), ("pos_z", _F32),
    ("quat_w", _F32), ("quat_x", _F32), ("quat_y", _F32), ("quat_z", _F32),
    ("linvel_x", _F32), ("linvel_y", _F32), ("linvel_z", _F32),
    ("angvel_x", _F32), ("angvel_y", _F32), ("angvel_z", _F32),
    ("aabb_min_x", _F32), ("aabb_min_y", _F32), ("aabb_min_z", _F32),
    ("aabb_max_x", _F32), ("aabb_max_y", _F32), ("aabb_max_z", _F32),
    ("particle_count", pa.int32()),
])

EVENTS_SCHEMA = pa.schema([
    ("t", pa.float64()),
    ("kind", pa.string()),          # contact_start | contact_end | sentinel | mark
    ("entity_a", pa.string()),
    ("entity_b", pa.string()),
    ("value", pa.float64()),
    ("label", pa.string()),
])


def _f(v: Optional[np.ndarray], i: int) -> Optional[float]:
    if v is None:
        return None
    try:
        x = float(v[i])
        return x if np.isfinite(x) else float("nan")
    except Exception:
        return None


class Recorder:
    def __init__(self) -> None:
        self._rows: dict[str, list] = {name: [] for name in STATES_SCHEMA.names}
        self._events: dict[str, list] = {name: [] for name in EVENTS_SCHEMA.names}
        self._active_contacts: set[tuple[str, str]] = set()

    # -- states ------------------------------------------------------------
    def sample(self, step: int, t: float, tracked: dict[str, Any]) -> dict[str, dict]:
        """Record one sample step. Returns {entity: state} for sentinel checks."""
        states: dict[str, dict] = {}
        for name, rec in tracked.items():
            st = compat.get_state(rec["entity"])
            states[name] = st
            r = self._rows
            r["step"].append(step)
            r["t"].append(t)
            r["entity"].append(name)
            for col, vec, idx in (
                ("pos_x", st["pos"], 0), ("pos_y", st["pos"], 1), ("pos_z", st["pos"], 2),
                ("quat_w", st["quat"], 0), ("quat_x", st["quat"], 1),
                ("quat_y", st["quat"], 2), ("quat_z", st["quat"], 3),
                ("linvel_x", st["linvel"], 0), ("linvel_y", st["linvel"], 1), ("linvel_z", st["linvel"], 2),
                ("angvel_x", st["angvel"], 0), ("angvel_y", st["angvel"], 1), ("angvel_z", st["angvel"], 2),
                ("aabb_min_x", st["aabb_min"], 0), ("aabb_min_y", st["aabb_min"], 1), ("aabb_min_z", st["aabb_min"], 2),
                ("aabb_max_x", st["aabb_max"], 0), ("aabb_max_y", st["aabb_max"], 1), ("aabb_max_z", st["aabb_max"], 2),
            ):
                r[col].append(_f(vec, idx))
            r["particle_count"].append(st["particle_count"])
        return states

    # -- events ------------------------------------------------------------
    def sample_contacts(self, t: float, tracked: dict[str, Any]) -> None:
        """Diff AABB-overlap-based proximity into contact_start/contact_end.

        v0 pragmatism: pinned Genesis contact introspection is not yet
        verified across solvers, so contact events are derived from tracked
        entities' AABB overlap (cheap, deterministic, checker-friendly).
        Revisit in compat layer once bench needs impulse values.
        """
        names = list(tracked.keys())
        aabbs = {}
        for n in names:
            st = tracked[n].get("_last_state")
            if st and st["aabb_min"] is not None and st["aabb_max"] is not None:
                aabbs[n] = (st["aabb_min"], st["aabb_max"])
        current: set[tuple[str, str]] = set()
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = names[i], names[j]
                if a in aabbs and b in aabbs and _aabb_overlap(aabbs[a], aabbs[b]):
                    current.add((a, b))
        for pair in current - self._active_contacts:
            self.event(t, "contact_start", pair[0], pair[1])
        for pair in self._active_contacts - current:
            self.event(t, "contact_end", pair[0], pair[1])
        self._active_contacts = current

    def event(self, t: float, kind: str, entity_a: Optional[str] = None,
              entity_b: Optional[str] = None, value: Optional[float] = None,
              label: Optional[str] = None) -> None:
        e = self._events
        e["t"].append(float(t))
        e["kind"].append(kind)
        e["entity_a"].append(entity_a)
        e["entity_b"].append(entity_b)
        e["value"].append(value)
        e["label"].append(label)

    # -- output ------------------------------------------------------------
    def flush(self, trace_dir: str) -> tuple[str, str]:
        os.makedirs(trace_dir, exist_ok=True)
        states_path = os.path.join(trace_dir, "states.parquet")
        events_path = os.path.join(trace_dir, "events.parquet")
        pq.write_table(
            pa.table({k: pa.array(v, type=STATES_SCHEMA.field(k).type)
                      for k, v in self._rows.items()}, schema=STATES_SCHEMA),
            states_path,
        )
        pq.write_table(
            pa.table({k: pa.array(v, type=EVENTS_SCHEMA.field(k).type)
                      for k, v in self._events.items()}, schema=EVENTS_SCHEMA),
            events_path,
        )
        return states_path, events_path


def _aabb_overlap(a: tuple, b: tuple, margin: float = 0.005) -> bool:
    amin, amax = np.asarray(a[0]), np.asarray(a[1])
    bmin, bmax = np.asarray(b[0]), np.asarray(b[1])
    return bool(np.all(amin <= bmax + margin) and np.all(bmin <= amax + margin))
