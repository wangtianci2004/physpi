"""Genesis version adaptation layer (docs/02-sim-runtime.md §7).

Every touch point with the Genesis API lives here. The rest of physpi_sdk
(and all agent skills) must go through these functions, so an engine upgrade
means editing this one file and re-running the smoke set.

All functions return plain python / numpy values — no torch tensors leak out.
"""

from __future__ import annotations

import inspect
from typing import Any, Optional

import numpy as np

import genesis as gs

# Genesis versions this compat layer has been smoke-tested against.
SUPPORTED_RANGE = ("1.0.0", "2.0.0")  # [min, max)


def _version_tuple(v: str) -> tuple:
    parts = []
    for p in v.split(".")[:3]:
        num = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(num or 0))
    return tuple(parts)


def genesis_version() -> str:
    return getattr(gs, "__version__", "unknown")


def assert_supported_version() -> None:
    v = genesis_version()
    if v == "unknown":
        return
    lo, hi = SUPPORTED_RANGE
    if not (_version_tuple(lo) <= _version_tuple(v) < _version_tuple(hi)):
        raise RuntimeError(
            f"genesis {v} is outside the supported range [{lo}, {hi}); "
            "update physpi_sdk/genesis_compat.py and re-run the smoke set"
        )


def init(seed: int, prefer_gpu: bool = True, quiet: bool = True) -> str:
    """gs.init with pinned-version-safe kwargs. Returns backend name used."""
    assert_supported_version()
    if getattr(gs, "_initialized", False):
        return "already-initialized"
    kwargs: dict[str, Any] = {}
    sig = inspect.signature(gs.init)
    if "seed" in sig.parameters:
        kwargs["seed"] = seed
    if "logging_level" in sig.parameters and quiet:
        kwargs["logging_level"] = "warning"
    backend = None
    if "backend" in sig.parameters:
        backend = gs.gpu if prefer_gpu else gs.cpu
        kwargs["backend"] = backend
    try:
        gs.init(**kwargs)
        return "gpu" if prefer_gpu else "cpu"
    except Exception:
        if prefer_gpu and "backend" in sig.parameters:
            kwargs["backend"] = gs.cpu
            gs.init(**kwargs)
            return "cpu-fallback"
        raise


def create_scene(dt: float, substeps: int, gravity: tuple, show_fps: bool = False):
    sim_options = gs.options.SimOptions(dt=dt, substeps=substeps, gravity=tuple(gravity))
    kwargs: dict[str, Any] = {"sim_options": sim_options, "show_viewer": False}
    sig = inspect.signature(gs.Scene.__init__)
    if "show_FPS" in sig.parameters:
        kwargs["show_FPS"] = show_fps
    return gs.Scene(**kwargs)


def add_camera(scene, res: tuple, pos: tuple, lookat: tuple, fov: float):
    return scene.add_camera(res=tuple(res), pos=tuple(pos), lookat=tuple(lookat), fov=float(fov), GUI=False)


def set_camera_pose(cam, pos: tuple, lookat: tuple) -> None:
    cam.set_pose(pos=tuple(pos), lookat=tuple(lookat))


def start_recording(cam) -> None:
    cam.start_recording()


def render(cam) -> None:
    cam.render()


def stop_recording(cam, save_path: str, fps: int) -> None:
    cam.stop_recording(save_to_filename=save_path, fps=fps)


# ---------------------------------------------------------------------------
# Entity state extraction
# ---------------------------------------------------------------------------

_PARTICLE_MARKERS = ("SPH", "MPM", "PBD", "FEM", "Particle")


def _to_np(x) -> Optional[np.ndarray]:
    if x is None:
        return None
    try:
        if hasattr(x, "detach"):
            x = x.detach()
        if hasattr(x, "cpu"):
            x = x.cpu()
        if hasattr(x, "numpy"):
            x = x.numpy()
        return np.asarray(x, dtype=np.float64)
    except Exception:
        return None


def entity_kind(entity) -> str:
    """'rigid' | 'particle' | 'other' — drives which trace columns get filled."""
    cls = type(entity).__name__
    if "Rigid" in cls:
        return "rigid"
    if any(m in cls for m in _PARTICLE_MARKERS):
        return "particle"
    return "other"


def solver_name(entity) -> str:
    cls = type(entity).__name__
    for marker in ("Rigid", "SPH", "MPM", "PBD", "FEM", "SF", "Avatar", "Tool"):
        if marker.lower() in cls.lower():
            return marker.lower()
    return cls


def morph_name(entity) -> str:
    m = getattr(entity, "morph", None)
    return type(m).__name__.lower() if m is not None else "unknown"


def _first_row(a: Optional[np.ndarray]) -> Optional[np.ndarray]:
    """Genesis may return (3,) or batched (1, 3); normalize to flat vector."""
    if a is None:
        return None
    a = np.asarray(a)
    if a.ndim > 1:
        a = a.reshape(-1, a.shape[-1])[0]
    return a


def _call(entity, names: tuple, *args):
    for n in names:
        fn = getattr(entity, n, None)
        if callable(fn):
            try:
                return fn(*args)
            except Exception:
                continue
    return None


def get_particles(entity) -> Optional[np.ndarray]:
    p = _call(entity, ("get_particles_pos", "get_particles"))
    p = _to_np(p)
    if p is None:
        return None
    return p.reshape(-1, p.shape[-1])[:, :3]


def get_state(entity) -> dict:
    """Uniform state dict: pos, quat, linvel, angvel, aabb_min, aabb_max,
    particle_count. Missing pieces are None (recorder writes nulls)."""
    kind = entity_kind(entity)
    out: dict[str, Any] = {
        "pos": None, "quat": None, "linvel": None, "angvel": None,
        "aabb_min": None, "aabb_max": None, "particle_count": None,
    }
    if kind == "particle":
        pts = get_particles(entity)
        if pts is not None and len(pts):
            out["pos"] = pts.mean(axis=0)
            out["aabb_min"] = pts.min(axis=0)
            out["aabb_max"] = pts.max(axis=0)
            out["particle_count"] = int(len(pts))
        return out

    out["pos"] = _first_row(_to_np(_call(entity, ("get_pos",))))
    out["quat"] = _first_row(_to_np(_call(entity, ("get_quat",))))
    out["linvel"] = _first_row(_to_np(_call(entity, ("get_vel", "get_lin_vel", "get_linvel"))))
    out["angvel"] = _first_row(_to_np(_call(entity, ("get_ang", "get_ang_vel", "get_angvel"))))
    aabb = _to_np(_call(entity, ("get_AABB", "get_aabb")))
    if aabb is not None:
        aabb = aabb.reshape(-1, 3)
        if aabb.shape[0] >= 2:
            out["aabb_min"], out["aabb_max"] = aabb[0], aabb[1]
    return out


def get_contact_pairs(entity) -> list:
    """Best-effort contact extraction for one rigid entity.

    Returns a list of dicts {other_link_geom_hint, impulse} — used by the
    recorder to diff contact_start/contact_end events. Returns [] when the
    pinned Genesis build does not expose contacts (documented limitation;
    events.parquet then only carries sentinel/mark events).
    """
    info = _call(entity, ("get_contacts",))
    if info is None:
        return []
    pairs = []
    try:
        # genesis returns a dict of arrays; geom_a/geom_b or link_a/link_b
        a = _to_np(info.get("geom_a", info.get("link_a")))
        b = _to_np(info.get("geom_b", info.get("link_b")))
        imp = _to_np(info.get("force_a", info.get("impulse")))
        if a is None or b is None:
            return []
        a = a.reshape(-1)
        b = b.reshape(-1)
        for i in range(len(a)):
            mag = None
            if imp is not None:
                row = np.asarray(imp).reshape(len(a), -1)[i]
                mag = float(np.linalg.norm(row))
            pairs.append({"a": int(a[i]), "b": int(b[i]), "impulse": mag})
    except Exception:
        return []
    return pairs


def entity_base_link_idx(entity) -> Optional[int]:
    """Map entity -> its geom/link index range start, for contact attribution."""
    for attr in ("link_start", "geom_start", "base_link_idx"):
        v = getattr(entity, attr, None)
        if isinstance(v, (int, np.integer)):
            return int(v)
    return None


def gpu_name() -> Optional[str]:
    try:
        import torch

        if torch.cuda.is_available():
            return torch.cuda.get_device_name(0)
    except Exception:
        pass
    return None
