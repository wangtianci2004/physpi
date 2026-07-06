"""pp.run() — the managed entry point every agent script must call.

Owns: deterministic init (seed), scene construction, cameras/recording,
the step loop, trace sampling, sentinels, and atomic manifest write.
Inside build(scene) the script is free to use native Genesis APIs.

Contract with the executor (physpi_runtime):
  env PHYSPI_JOB      path to this run's job snapshot, runs/<run_id>/job/job-<n>.json
                      (render/seed/duration/sim overrides)
  env PHYSPI_RUN_DIR  run directory to fill (video/, trace/, manifest.json)
  env PHYSPI_DRYRUN   "1" -> 10 steps, 64x64, no video, print scene summary
The manifest is written atomically last: its existence == artifacts complete.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import sys
import time
import traceback
import uuid
from typing import Any, Callable, Optional

import numpy as np

from . import __version__ as SDK_VERSION
from . import cameras as cam_helpers
from .diagnostics import Diagnostics, SentinelAbort
from .recorder import Recorder

DRYRUN_STEPS = 10
DEFAULT_DT = 0.01
DEFAULT_SUBSTEPS = 10
DEFAULT_GRAVITY = (0.0, 0.0, -9.81)
SCENE_RADIUS_M = 50.0

# --- script-facing registries (reset per run) ------------------------------
_tracked: dict[str, dict] = {}
_camera_specs: list[dict] = []
_step_callbacks: list[Callable[[float, Any], None]] = []
_recorder: Optional[Recorder] = None
_sim_t: float = 0.0


def track(name: str, entity: Any, tags: Optional[list[str]] = None, **_ignored) -> Any:
    """Register an entity under a semantic name so it lands in the trace and
    can be referenced by trace queries / checkers / auto-framing."""
    if not name or not isinstance(name, str):
        raise ValueError("pp.track: name must be a non-empty string")
    if name in _tracked:
        raise ValueError(f"pp.track: duplicate entity name '{name}'")
    _tracked[name] = {"entity": entity, "tags": list(tags or []), "_last_state": None}
    return entity


def camera(name: str = "main", pos: Optional[tuple] = None,
           lookat: Optional[tuple] = None, fov: float = 40.0) -> None:
    """Declare a camera. Omit pos/lookat to auto-frame tracked entities."""
    if any(c["name"] == name for c in _camera_specs):
        raise ValueError(f"pp.camera: duplicate camera name '{name}'")
    _camera_specs.append({"name": name, "pos": pos, "lookat": lookat, "fov": float(fov)})


def on_step(fn: Callable[[float, Any], None]) -> None:
    """Register a per-physics-step callback fn(t, scene) — force control, IK, etc."""
    _step_callbacks.append(fn)


def mark(label: str, t: Optional[float] = None) -> None:
    """Drop a custom event into events.parquet at current (or given) sim time."""
    if _recorder is not None:
        _recorder.event(t if t is not None else _sim_t, "mark", label=label)


def _reset() -> None:
    global _tracked, _camera_specs, _step_callbacks, _recorder, _sim_t
    _tracked = {}
    _camera_specs = []
    _step_callbacks = []
    _recorder = None
    _sim_t = 0.0


# ---------------------------------------------------------------------------


def _load_job() -> dict:
    job_path = os.environ.get("PHYSPI_JOB")
    if job_path and os.path.isfile(job_path):
        with open(job_path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _job_rel() -> str:
    """run-dir-relative path of this run's job snapshot, for the manifest.

    The executor always snapshots the job as job/job-<n>.json inside the run
    dir (executor.next_job_path); manifest.schema.json enforces that shape.
    Only the basename is trusted here — PHYSPI_JOB may be an absolute host or
    container path.
    """
    job_path = os.environ.get("PHYSPI_JOB", "")
    base = os.path.basename(job_path)
    return f"job/{base}" if base else "job/job-1.json"


def _atomic_write_json(path: str, obj: dict) -> None:
    tmp = path + f".tmp-{uuid.uuid4().hex[:6]}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _sha256_of(path: str) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def run(build: Callable[[Any], None], duration_s: float = 5.0) -> None:
    """Execute the simulation. Never raises for physics-level failures —
    sentinel aborts finalize with status='aborted'. Programming errors in
    build() propagate (the executor writes the crashed fallback manifest)."""
    _reset()
    t_start = time.time()

    job = _load_job()
    dryrun = os.environ.get("PHYSPI_DRYRUN") == "1"
    run_dir = os.environ.get("PHYSPI_RUN_DIR") or os.path.join("runs", "_dev")
    os.makedirs(run_dir, exist_ok=True)

    duration = float(job.get("duration_s") or duration_s)
    seed = int(job.get("seed", 42))
    render_cfg = dict(job.get("render") or {})
    sim_over = dict(job.get("sim_overrides") or {})

    width = int(render_cfg.get("width", 1280))
    height = int(render_cfg.get("height", 720))
    fps = int(render_cfg.get("fps", 30))
    if render_cfg.get("quality") == "draft":
        width, height, fps = min(width, 640), min(height, 360), min(fps, 15)
    if dryrun:
        width, height = 64, 64

    dt = float(sim_over.get("dt", DEFAULT_DT))
    substeps = int(sim_over.get("substeps", DEFAULT_SUBSTEPS))
    gravity = tuple(sim_over.get("gravity", DEFAULT_GRAVITY))

    # deterministic init (ADR-007)
    random.seed(seed)
    np.random.seed(seed)
    from . import genesis_compat as compat  # import late: heavy

    backend = compat.init(seed=seed, prefer_gpu=not dryrun)

    scene = compat.create_scene(dt=dt, substeps=substeps, gravity=gravity)
    build(scene)

    if not _tracked:
        raise RuntimeError(
            "no tracked entities: call pp.track(name, entity) for every entity "
            "that should appear in the trace")

    # cameras must exist before scene.build(); auto poses fixed up after build
    if not _camera_specs:
        camera("main")  # auto-framed
    cams: list[dict] = []
    for spec in _camera_specs:
        pos = spec["pos"] or (3.0, 3.0, 2.0)
        lookat = spec["lookat"] or (0.0, 0.0, 0.5)
        cam = compat.add_camera(scene, (width, height), pos, lookat, spec["fov"])
        cams.append({**spec, "cam": cam, "auto": spec["pos"] is None,
                     "pos_final": tuple(pos), "lookat_final": tuple(lookat)})

    scene.build()

    # auto-frame from initial states of tracked entities
    init_states = {n: compat.get_state(rec["entity"]) for n, rec in _tracked.items()}
    frame_pts = []
    for st in init_states.values():
        for key in ("pos", "aabb_min", "aabb_max"):
            if st.get(key) is not None:
                frame_pts.append(np.asarray(st[key]))
    for c in cams:
        if c["auto"] and frame_pts:
            pos, lookat = cam_helpers.auto_frame(np.stack(frame_pts), fov_deg=c["fov"])
            compat.set_camera_pose(c["cam"], pos, lookat)
            c["pos_final"], c["lookat_final"] = pos, lookat

    global _recorder, _sim_t
    _recorder = Recorder()
    diag = Diagnostics(scene_radius=SCENE_RADIUS_M)

    n_steps = DRYRUN_STEPS if dryrun else max(1, int(round(duration / dt)))
    render_every = max(1, int(round(1.0 / (fps * dt))))
    effective_fps = round(1.0 / (dt * render_every))

    if not dryrun:
        for c in cams:
            compat.start_recording(c["cam"])

    abort: Optional[SentinelAbort] = None
    frames = 0
    step = 0
    try:
        for step in range(1, n_steps + 1):
            scene.step()
            _sim_t = step * dt
            for fn in _step_callbacks:
                fn(_sim_t, scene)
            if step % render_every == 0 or step == n_steps or dryrun:
                states = _recorder.sample(step, _sim_t, _tracked)
                for n, st in states.items():
                    _tracked[n]["_last_state"] = st
                _recorder.sample_contacts(_sim_t, _tracked)
                diag.probe(_sim_t, states)
                if not dryrun:
                    for c in cams:
                        compat.render(c["cam"])
                    frames += 1
    except SentinelAbort as e:
        abort = e
        _recorder.event(e.t, "sentinel", entity_a=e.entity, label=e.sentinel)

    # ---- finalize artifacts (always, even on abort) ----------------------
    scene_info = {
        "entities": [
            {
                "name": n,
                "type": compat.entity_kind(rec["entity"]),
                "solver": compat.solver_name(rec["entity"]),
                "tags": rec["tags"],
                "morph": compat.morph_name(rec["entity"]),
                "initial_pos": [round(float(v), 4) for v in init_states[n]["pos"]]
                if init_states[n].get("pos") is not None else None,
            }
            for n, rec in _tracked.items()
        ],
        "cameras": [
            {"name": c["name"], "pos": list(c["pos_final"]), "lookat": list(c["lookat_final"]),
             "fov_deg": c["fov"], "auto_framed": c["auto"]}
            for c in cams
        ],
        "dt": dt, "substeps": substeps, "gravity": list(gravity),
    }

    if dryrun:
        # validate fast path: summary to stdout, no artifacts
        print("PHYSPI_SCENE_SUMMARY: " + json.dumps(scene_info))
        return

    video_rel: Optional[str] = None
    warnings: list[str] = list(diag.warnings)
    if backend == "cpu-fallback":
        warnings.append(
            "GPU was requested but unavailable — ran on CPU. Common causes: torch CUDA "
            "build newer than the driver (torch.cuda.is_available() False; check "
            "`nvidia-smi` against the pinned build in packages/runtime/pyproject.toml), "
            "or libcuda.so not on the sandbox's LD_LIBRARY_PATH (torch may still report "
            "CUDA available — see docs/implementation-notes.md 环境坑位 4).")
    video_dir = os.path.join(run_dir, "video")
    os.makedirs(video_dir, exist_ok=True)
    if frames > 0:
        video_rel = "video/main.mp4"
        try:
            for c in cams:
                path = os.path.join(video_dir, "main.mp4" if c is cams[0]
                                    else f"{c['name']}.mp4")
                compat.stop_recording(c["cam"], path, effective_fps)
        except Exception as e:  # rendering backend trouble should not kill the trace
            warnings.append(f"video finalize failed: {e}")
            video_rel = None

    trace_dir = os.path.join(run_dir, "trace")
    _recorder.flush(trace_dir)
    diag.write(trace_dir, abort, max_penetration=_recorder.max_penetration())

    code_path = os.path.join(run_dir, "sim_script.py")
    manifest = {
        "schema_version": "0.1",
        "run_id": os.path.basename(os.path.normpath(run_dir)),
        "status": "aborted" if abort else "completed",
        "abort_reason": None if abort is None else {
            "sentinel": abort.sentinel, "t": round(abort.t, 4),
            "entity": abort.entity, "detail": abort.detail},
        "exit_code": 0,
        "job": _job_rel(),
        "code_snapshot": "sim_script.py" if os.path.isfile(code_path) else None,
        "code_sha256": _sha256_of(code_path),
        "artifacts": {
            "video_main": video_rel,
            "videos_extra": [f"video/{c['name']}.mp4" for c in cams[1:]] if video_rel else [],
            "states": "trace/states.parquet",
            "events": "trace/events.parquet",
            "physics_log": "trace/physics_log.json",
            "stdout": "logs/stdout.log",
            "stderr": "logs/stderr.log",
        },
        "scene": scene_info,
        "timing": {
            "wall_time_s": round(time.time() - t_start, 2),
            "sim_steps": step,
            "render_frames": frames,
        },
        "env": {
            "genesis_version": compat.genesis_version(),
            "physpi_sdk_version": SDK_VERSION,
            "gpu": compat.gpu_name(),
            "backend": backend,
            "python": sys.version.split()[0],
        },
        "warnings": warnings,
    }
    _atomic_write_json(os.path.join(run_dir, "manifest.json"), manifest)


def _excepthook(exc_type, exc, tb):  # keep stderr readable for the agent
    traceback.print_exception(exc_type, exc, tb)
    sys.exit(3)


sys.excepthook = _excepthook
