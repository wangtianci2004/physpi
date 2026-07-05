import json
import os

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from physpi_runtime.traceq import QueryError, run_query


@pytest.fixture()
def run_dir(tmp_path):
    """Synthetic trace: ball falls from z=1 to z=0.1 over 10 samples; cup static."""
    trace = tmp_path / "trace"
    trace.mkdir()
    steps = list(range(1, 11))
    rows = {
        "step": [], "t": [], "entity": [], "pos_x": [], "pos_y": [], "pos_z": [],
        "quat_w": [], "quat_x": [], "quat_y": [], "quat_z": [],
        "linvel_x": [], "linvel_y": [], "linvel_z": [],
        "angvel_x": [], "angvel_y": [], "angvel_z": [],
        "aabb_min_x": [], "aabb_min_y": [], "aabb_min_z": [],
        "aabb_max_x": [], "aabb_max_y": [], "aabb_max_z": [],
        "particle_count": [],
    }
    for s in steps:
        for name, z in (("ball", 1.0 - 0.09 * s), ("cup", 0.05)):
            rows["step"].append(s)
            rows["t"].append(s * 0.1)
            rows["entity"].append(name)
            rows["pos_x"].append(0.0)
            rows["pos_y"].append(0.0)
            rows["pos_z"].append(z)
            for c in ("quat_w", "quat_x", "quat_y", "quat_z",
                      "linvel_x", "linvel_y", "linvel_z",
                      "angvel_x", "angvel_y", "angvel_z"):
                rows[c].append(0.0)
            for c in ("aabb_min_x", "aabb_min_y", "aabb_min_z"):
                rows[c].append(-0.1)
            for c in ("aabb_max_x", "aabb_max_y", "aabb_max_z"):
                rows[c].append(0.1)
            rows["particle_count"].append(None)
    pq.write_table(pa.table(rows), trace / "states.parquet")
    pq.write_table(pa.table({
        "t": [0.3], "kind": ["contact_start"], "entity_a": ["ball"],
        "entity_b": ["cup"], "value": [None], "label": [None],
    }), trace / "events.parquet")
    with open(trace / "physics_log.json", "w") as f:
        json.dump({"max_speed_overall": 2.5}, f)
    return str(tmp_path)


def test_final_pose(run_dir):
    out = run_query(run_dir, {"kind": "final_pose", "entity": "ball"})
    assert out["result"]["ball"]["pos"][2] == pytest.approx(0.1, abs=1e-4)


def test_pose_at(run_dir):
    out = run_query(run_dir, {"kind": "pose_at", "entity": "ball", "t": 0.5})
    assert out["result"]["ball"]["t"] == pytest.approx(0.5)


def test_min_distance(run_dir):
    out = run_query(run_dir, {"kind": "min_distance", "entity": "ball", "entity_b": "cup"})
    assert out["result"]["value"] == pytest.approx(0.05, abs=1e-3)


def test_glob_entity(run_dir):
    out = run_query(run_dir, {"kind": "final_pose", "entity": "b*"})
    assert "ball" in out["result"]


def test_contact_events(run_dir):
    out = run_query(run_dir, {"kind": "contact_events", "entity": "ball"})
    assert out["row_count"] == 1


def test_aggregate(run_dir):
    out = run_query(run_dir, {"kind": "aggregate", "metric": "max_speed_overall"})
    assert out["result"]["max_speed_overall"] == 2.5


def test_inside_region_span(run_dir):
    out = run_query(run_dir, {
        "kind": "inside_region_span", "entity": "ball",
        "region": {"type": "aabb", "min": [-1, -1, 0], "max": [1, 1, 0.5]}})
    spans = out["result"]["ball"]["spans"]
    assert spans and spans[0][0] >= 0.6


def test_sql_readonly(run_dir):
    out = run_query(run_dir, {"kind": "sql",
                              "sql": "SELECT count(*) FROM states"})
    assert out["result"]["rows"][0][0] == 20
    with pytest.raises(QueryError):
        run_query(run_dir, {"kind": "sql", "sql": "DROP TABLE states"})


def test_unknown_entity_lists_available(run_dir):
    with pytest.raises(QueryError) as ei:
        run_query(run_dir, {"kind": "final_pose", "entity": "nope"})
    assert "ball" in ei.value.hint
