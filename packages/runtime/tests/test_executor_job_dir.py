import json
import os

from physpi_runtime.executor import _clear_prior_artifacts, next_job_path


def test_job_snapshots_accumulate_one_numbered_file_per_attempt(tmp_path):
    run_dir = str(tmp_path)

    first = next_job_path(run_dir)
    assert first == os.path.join(run_dir, "job", "job-1.json")
    with open(first, "w", encoding="utf-8") as f:
        json.dump({}, f)

    second = next_job_path(run_dir)
    assert second == os.path.join(run_dir, "job", "job-2.json")
    with open(second, "w", encoding="utf-8") as f:
        json.dump({}, f)

    # allocation follows the highest existing index and ignores foreign files
    os.remove(first)
    with open(os.path.join(run_dir, "job", "notes.txt"), "w", encoding="utf-8") as f:
        f.write("junk")
    assert next_job_path(run_dir) == os.path.join(run_dir, "job", "job-3.json")


def test_clear_prior_artifacts_preserves_job_history_and_agent_workspace(tmp_path):
    run_dir = str(tmp_path)
    # engine-owned, wiped on re-run
    for d in ("video", "trace", "logs"):
        os.makedirs(os.path.join(run_dir, d))
    with open(os.path.join(run_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({}, f)
    # accumulated history, must survive re-runs
    os.makedirs(os.path.join(run_dir, "job"))
    with open(os.path.join(run_dir, "job", "job-1.json"), "w", encoding="utf-8") as f:
        json.dump({}, f)
    os.makedirs(os.path.join(run_dir, "attempt"))
    with open(os.path.join(run_dir, "TASK.md"), "w", encoding="utf-8") as f:
        f.write("# task")

    _clear_prior_artifacts(run_dir)

    assert not os.path.exists(os.path.join(run_dir, "video"))
    assert not os.path.exists(os.path.join(run_dir, "trace"))
    assert not os.path.exists(os.path.join(run_dir, "logs"))
    assert not os.path.exists(os.path.join(run_dir, "manifest.json"))
    assert os.path.isfile(os.path.join(run_dir, "job", "job-1.json"))
    assert os.path.isdir(os.path.join(run_dir, "attempt"))
    assert os.path.isfile(os.path.join(run_dir, "TASK.md"))
