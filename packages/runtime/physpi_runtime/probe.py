"""Frame extraction for video_probe — imageio-based, no system ffmpeg needed.

Frames land in <run_dir>/video/frames/ as PNGs; the agent-side tool loads
them into image content blocks.
"""

from __future__ import annotations

import json
import os
from typing import Optional

import imageio.v3 as iio
import numpy as np


class ProbeError(Exception):
    def __init__(self, code: str, message: str, hint: str):
        super().__init__(message)
        self.code = code
        self.hint = hint


def _video_meta(video_path: str) -> tuple[float, float]:
    meta = iio.immeta(video_path, plugin="pyav")
    fps = float(meta.get("fps") or 30.0)
    duration = meta.get("duration")
    if not duration:
        try:
            props = iio.improps(video_path, plugin="pyav")
            duration = props.n_images / fps if props.n_images else 0.0
        except Exception:
            duration = 0.0
    return fps, float(duration)


def probe(run_dir: str, at_seconds: Optional[list[float]] = None,
          strategy: str = "uniform", count: int = 3,
          max_side: int = 768) -> list[dict]:
    manifest_path = os.path.join(run_dir, "manifest.json")
    if not os.path.isfile(manifest_path):
        raise ProbeError("NO_MANIFEST", "run has no manifest.json",
                         "the run crashed; read logs/stderr.log instead of probing frames")
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    video_rel = (manifest.get("artifacts") or {}).get("video_main")
    if not video_rel:
        raise ProbeError("NO_VIDEO", "this run produced no video",
                         "status was likely aborted/crashed before rendering; "
                         "use trace_query on the partial trace instead")
    video_path = os.path.join(run_dir, video_rel)
    if not os.path.isfile(video_path):
        raise ProbeError("NO_VIDEO", f"video file missing: {video_rel}",
                         "artifact was garbage-collected or the write failed")

    fps, duration = _video_meta(video_path)
    if at_seconds:
        times = sorted({max(0.0, min(float(t), max(duration - 1e-3, 0))) for t in at_seconds})
    elif strategy == "keyevents":
        times = _keyevent_times(run_dir, count, duration)
    else:
        n = max(1, int(count))
        times = [duration * (i + 0.5) / n for i in range(n)] if duration else [0.0]

    frames_dir = os.path.join(run_dir, "video", "frames")
    os.makedirs(frames_dir, exist_ok=True)
    out = []
    for t in times:
        idx = int(round(t * fps))
        try:
            img = iio.imread(video_path, index=idx, plugin="pyav")
        except (IndexError, StopIteration):
            img = iio.imread(video_path, index=-1, plugin="pyav")
        img = _shrink(img, max_side)
        path = os.path.join(frames_dir, f"t{t:07.3f}.png")
        iio.imwrite(path, img)
        out.append({"t": round(t, 3), "path": path})
    return out


def _keyevent_times(run_dir: str, count: int, duration: float) -> list[float]:
    """Pick times where events cluster; falls back to uniform."""
    events_path = os.path.join(run_dir, "trace", "events.parquet")
    try:
        import pyarrow.parquet as pq

        t = pq.read_table(events_path, columns=["t"]).column("t").to_pylist()
    except Exception:
        t = []
    if not t:
        n = max(1, count)
        return [duration * (i + 0.5) / n for i in range(n)]
    t = sorted(t)
    # simple spread: quantiles of the event time distribution
    qs = np.linspace(0.05, 0.95, max(1, count))
    return sorted({round(float(np.quantile(t, q)), 3) for q in qs})


def _shrink(img: np.ndarray, max_side: int) -> np.ndarray:
    h, w = img.shape[:2]
    scale = max(h, w) / max_side
    if scale <= 1:
        return img
    try:
        from PIL import Image

        pil = Image.fromarray(img)
        pil = pil.resize((int(w / scale), int(h / scale)))
        return np.asarray(pil)
    except Exception:
        step = int(np.ceil(scale))
        return img[::step, ::step]
