import json
import os

import imageio.v3 as iio
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from physpi_runtime.probe import ProbeError, probe

FPS = 15
N_FRAMES = 30  # 2.0s of video


def _make_run(tmp_path, size=32, event_times=None):
    run_dir = str(tmp_path)
    video_dir = os.path.join(run_dir, "video")
    os.makedirs(video_dir, exist_ok=True)
    frames = [np.full((size, size, 3), min(255, i * 8), dtype=np.uint8) for i in range(N_FRAMES)]
    video_path = os.path.join(video_dir, "main.mp4")
    iio.imwrite(video_path, frames, fps=FPS, plugin="pyav", codec="libx264")

    with open(os.path.join(run_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"artifacts": {"video_main": "video/main.mp4"}}, f)

    if event_times is not None:
        trace_dir = os.path.join(run_dir, "trace")
        os.makedirs(trace_dir, exist_ok=True)
        pq.write_table(pa.table({"t": pa.array(event_times, type=pa.float64())}),
                       os.path.join(trace_dir, "events.parquet"))
    return run_dir


def test_uniform_strategy_spans_the_clip(tmp_path):
    run_dir = _make_run(tmp_path)
    frames = probe(run_dir, strategy="uniform", count=3)
    assert len(frames) == 3
    ts = [f["t"] for f in frames]
    assert ts == sorted(ts)
    assert ts[0] < ts[1] < ts[2]
    duration = N_FRAMES / FPS
    assert 0.0 < ts[0] < duration
    assert ts[-1] < duration
    for f in frames:
        assert os.path.isfile(f["path"])


def test_at_seconds_is_clamped_to_clip_duration(tmp_path):
    run_dir = _make_run(tmp_path)
    duration = N_FRAMES / FPS
    frames = probe(run_dir, at_seconds=[-1.0, 1.0, 999.0])
    ts = [f["t"] for f in frames]
    assert ts == sorted(ts)
    assert ts[0] == 0.0
    assert ts[-1] < duration


def test_keyevents_uses_event_clustering_not_uniform_spread(tmp_path):
    # events all clustered late in the clip -> keyevents should favor that end,
    # unlike uniform which would spread across the whole duration
    run_dir = _make_run(tmp_path, event_times=[1.7, 1.75, 1.8, 1.85, 1.9])
    frames = probe(run_dir, strategy="keyevents", count=3)
    ts = [f["t"] for f in frames]
    assert all(t > 1.0 for t in ts), f"expected keyevent-clustered times, got {ts}"


def test_keyevents_falls_back_to_uniform_without_events_file(tmp_path):
    run_dir = _make_run(tmp_path, event_times=None)
    uniform = [f["t"] for f in probe(run_dir, strategy="uniform", count=3)]
    keyevents = [f["t"] for f in probe(run_dir, strategy="keyevents", count=3)]
    assert keyevents == uniform


def test_no_manifest_raises_probe_error(tmp_path):
    with pytest.raises(ProbeError) as exc:
        probe(str(tmp_path))
    assert exc.value.code == "NO_MANIFEST"


def test_missing_video_artifact_raises_probe_error(tmp_path):
    run_dir = str(tmp_path)
    with open(os.path.join(run_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"artifacts": {"video_main": None}}, f)
    with pytest.raises(ProbeError) as exc:
        probe(run_dir)
    assert exc.value.code == "NO_VIDEO"


def test_oversized_frames_are_shrunk_to_max_side(tmp_path):
    run_dir = _make_run(tmp_path, size=800)
    frames = probe(run_dir, strategy="uniform", count=1, max_side=200)
    img = iio.imread(frames[0]["path"])
    assert max(img.shape[:2]) <= 200
