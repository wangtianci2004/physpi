"""Physics diagnostics + sentinels (docs/02-sim-runtime.md §1).

Collects per-sample aggregates into physics_log.json and raises
SentinelAbort for NaN/escaped entities so the harness can terminate
gracefully with artifacts intact.
"""

from __future__ import annotations

import json
import os
from typing import Optional

import numpy as np

MAX_LOG_POINTS = 300  # downsample series so physics_log stays small


class SentinelAbort(Exception):
    def __init__(self, sentinel: str, t: float, entity: str, detail: str = ""):
        super().__init__(f"[{sentinel}] entity={entity} t={t:.3f}s {detail}")
        self.sentinel = sentinel
        self.t = t
        self.entity = entity
        self.detail = detail


class Diagnostics:
    def __init__(self, scene_radius: float = 50.0) -> None:
        self.scene_radius = scene_radius
        self._t: list[float] = []
        self._kinetic_proxy: list[float] = []      # sum |v|^2 over entities (mass-free proxy)
        self._max_speed: dict[str, float] = {}
        self._displacement: dict[str, float] = {}
        self._last_pos: dict[str, np.ndarray] = {}
        self._max_speed_overall = 0.0
        self.warnings: list[str] = []

    def probe(self, t: float, states: dict[str, dict]) -> None:
        ke = 0.0
        for name, st in states.items():
            pos = st.get("pos")
            if pos is not None:
                pos = np.asarray(pos, dtype=np.float64)
                if not np.all(np.isfinite(pos)):
                    raise SentinelAbort("nan_state", t, name, "non-finite position")
                if np.linalg.norm(pos) > self.scene_radius:
                    raise SentinelAbort(
                        "out_of_bounds", t, name,
                        f"|pos|={np.linalg.norm(pos):.1f}m > scene radius {self.scene_radius}m")
                prev = self._last_pos.get(name)
                if prev is not None:
                    self._displacement[name] = self._displacement.get(name, 0.0) + float(
                        np.linalg.norm(pos - prev))
                self._last_pos[name] = pos
            vel = st.get("linvel")
            if vel is not None:
                vel = np.asarray(vel, dtype=np.float64)
                if not np.all(np.isfinite(vel)):
                    raise SentinelAbort("nan_state", t, name, "non-finite velocity")
                speed = float(np.linalg.norm(vel))
                ke += speed * speed
                self._max_speed[name] = max(self._max_speed.get(name, 0.0), speed)
                self._max_speed_overall = max(self._max_speed_overall, speed)
        self._t.append(t)
        self._kinetic_proxy.append(ke)

    # ------------------------------------------------------------------
    def summary(self, abort: Optional[SentinelAbort] = None,
                max_penetration: Optional[float] = None) -> dict:
        def downsample(xs: list[float]) -> list[float]:
            if len(xs) <= MAX_LOG_POINTS:
                return [round(float(x), 6) for x in xs]
            idx = np.linspace(0, len(xs) - 1, MAX_LOG_POINTS).astype(int)
            return [round(float(xs[i]), 6) for i in idx]

        ke = self._kinetic_proxy
        ke_trend = None
        if len(ke) > 10:
            tail = float(np.mean(ke[-max(3, len(ke) // 10):]))
            head = float(np.mean(ke[: max(3, len(ke) // 10)]))
            ke_trend = "increasing" if tail > head * 1.5 + 1e-9 else (
                "decreasing" if tail < head * 0.5 else "stable")
            if ke_trend == "increasing":
                self.warnings.append(
                    "kinetic energy proxy is increasing over time — possible instability "
                    "(dt too large / bad contact params)")

        return {
            "t": downsample(self._t),
            "kinetic_energy_proxy": downsample(ke),
            "kinetic_energy_trend": ke_trend,
            "max_speed": {k: round(v, 4) for k, v in self._max_speed.items()},
            "max_speed_overall": round(self._max_speed_overall, 4),
            "total_displacement": {k: round(v, 4) for k, v in self._displacement.items()},
            # solver-truth (Recorder.max_penetration, verified S2 spike,
            # docs/m2-build-plan.md §3.2); null means no rigid-rigid contact
            # was recorded to measure it from, not "unsupported".
            "max_penetration_depth": None if max_penetration is None else round(max_penetration, 6),
            "sentinel": None if abort is None else {
                "sentinel": abort.sentinel, "t": abort.t,
                "entity": abort.entity, "detail": abort.detail,
            },
            "warnings": self.warnings,
        }

    def write(self, trace_dir: str, abort: Optional[SentinelAbort] = None,
              max_penetration: Optional[float] = None) -> str:
        os.makedirs(trace_dir, exist_ok=True)
        path = os.path.join(trace_dir, "physics_log.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.summary(abort, max_penetration), f, indent=1)
        return path
