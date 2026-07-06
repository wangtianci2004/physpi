"""Job lifecycle (docs/02 §2): prepare run dir -> sandbox -> collect -> manifest.

Key distinction the whole stack relies on:
  crashed/aborted status  = the agent's code has a problem  -> agent self-fixes
  non-zero executor exit  = the platform has a problem       -> retry/alert
"""

from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import shutil
import time
import uuid
from typing import Any, Optional

import jsonschema

from . import paths
from .generated_types import Job, RunManifest
from .sandbox import Limits, make_sandbox
from .static_check import static_check

DRYRUN_WALL_TIME_S = 180.0


def _load_schema(name: str) -> Optional[dict]:
    d = paths.schemas_dir()
    if not d:
        return None
    p = os.path.join(d, name)
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def validate_against_schema(obj: dict, schema_name: str) -> list[str]:
    schema = _load_schema(schema_name)
    if schema is None:
        return [f"schema {schema_name} not found (set PHYSPI_SCHEMAS_DIR)"]
    validator = jsonschema.Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}"
            for e in validator.iter_errors(obj)]


def new_run_id() -> str:
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}-{secrets.token_hex(4)}"


# engine-owned outputs wiped before a re-run into the same folder; TASK.md,
# attempt-*.py, the job/ snapshot history and anything else the agent wrote
# there are preserved.
_ENGINE_ARTIFACTS = ("video", "trace", "logs", "manifest.json")


def _clear_prior_artifacts(run_dir: str) -> None:
    if not os.path.isdir(run_dir):
        return
    for name in _ENGINE_ARTIFACTS:
        p = os.path.join(run_dir, name)
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.isfile(p):
            os.remove(p)


_JOB_SNAPSHOT_RE = re.compile(r"^job-(\d+)\.json$")


def next_job_path(run_dir: str) -> str:
    """Allocate runs/<run_id>/job/job-<n>.json for this execution.

    Hard rule: every executed job is snapshotted under the run dir's job/
    folder — one numbered file per attempt, never overwritten — mirroring the
    agent's attempt/ convention so the full input history of a task survives
    re-runs (the render/trace are overwritten in place, the jobs are not).
    """
    job_dir = os.path.join(run_dir, "job")
    os.makedirs(job_dir, exist_ok=True)
    taken = [int(m.group(1)) for f in os.listdir(job_dir)
             if (m := _JOB_SNAPSHOT_RE.match(f))]
    return os.path.join(job_dir, f"job-{max(taken, default=0) + 1}.json")


def normalize_job(job: Job) -> Job:
    job.setdefault("schema_version", "0.1")
    job.setdefault("job_id", str(uuid.uuid4()))
    job.setdefault("kind", "code")
    if "seed" not in job:
        job["seed"] = secrets.randbelow(2**31)  # generated seed is snapshotted (ADR-007)
    return job


def exec_job(job: dict, dryrun: bool = False,
             keep_run_dir: Optional[bool] = None) -> dict[str, Any]:
    """Execute a job to completion. Returns the single-line result payload.

    Raises RuntimeError only for infrastructure problems; anything the agent
    should fix comes back as a normal result with status/errors fields.
    """
    job = normalize_job(dict(job))
    schema_errors = validate_against_schema(job, "job.schema.json")
    if schema_errors:
        return {"ok": False, "kind": "job_invalid",
                "errors": [{"code": "JOB_SCHEMA", "message": m,
                            "hint": "fix the job fields to match packages/schemas/job.schema.json"}
                           for m in schema_errors]}
    if job["kind"] != "code":
        return {"ok": False, "kind": "job_invalid",
                "errors": [{"code": "KIND_UNSUPPORTED",
                            "message": "only kind='code' is implemented (simspec lands M4)",
                            "hint": "submit python code via the 'code' field"}]}

    code = job["code"]
    ast_errors = static_check(code)
    if ast_errors:
        return {"ok": False, "kind": "static_check_failed", "stage": "static",
                "errors": ast_errors}

    # The agent may pin the run_id so a task reuses ONE folder (runs/<run_id>/)
    # that also holds its TASK.md and attempt scripts. Re-running overwrites the
    # prior render/trace in place; scripts and TASK.md are left untouched.
    run_id = job.get("run_id") or new_run_id()
    if dryrun:
        run_dir = os.path.join(paths.runs_root(), "_validate", run_id)
    else:
        run_dir = paths.run_dir(run_id)
        _clear_prior_artifacts(run_dir)
    os.makedirs(os.path.join(run_dir, "logs"), exist_ok=True)

    # snapshot inputs (file-is-API: the run dir alone must reproduce the run);
    # jobs accumulate under job/ — one numbered file per attempt
    job_path = next_job_path(run_dir)
    job_rel = "job/" + os.path.basename(job_path)  # manifest paths are POSIX-style
    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(job, f, indent=1)
    script_path = os.path.join(run_dir, "sim_script.py")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(code)

    limits = Limits(
        wall_time_s=DRYRUN_WALL_TIME_S if dryrun
        else float((job.get("limits") or {}).get("wall_time_s", 600)),
        mem_gb=float((job.get("limits") or {}).get("mem_gb", 16)),
    )
    sandbox = make_sandbox()
    t0 = time.time()
    res = sandbox.run(
        script_path, run_dir,
        env={
            "PHYSPI_JOB": job_path,
            "PHYSPI_RUN_DIR": run_dir,
            "PHYSPI_DRYRUN": "1" if dryrun else "0",
        },
        limits=limits,
    )
    wall = round(time.time() - t0, 2)

    with open(os.path.join(run_dir, "logs", "stdout.log"), "w", encoding="utf-8") as f:
        f.write(res.stdout)
    with open(os.path.join(run_dir, "logs", "stderr.log"), "w", encoding="utf-8") as f:
        f.write(res.stderr)

    if dryrun:
        return _finish_dryrun(res, run_dir)

    manifest_path = os.path.join(run_dir, "manifest.json")
    if not os.path.isfile(manifest_path):
        # the script died before the harness could finalize -> fallback manifest
        manifest = _fallback_manifest(run_id, res.exit_code, res.stderr, res.timed_out, job_rel)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=1)
    with open(manifest_path, encoding="utf-8") as f:
        manifest: RunManifest = json.load(f)

    schema_errors = validate_against_schema(manifest, "manifest.schema.json")
    result = {
        "ok": True,
        "run_id": run_id,
        "manifest_path": manifest_path,
        "status": manifest["status"],
        "summary": {
            "status": manifest["status"],
            "wall_time_s": wall,
            "sim_steps": (manifest.get("timing") or {}).get("sim_steps"),
            "video_path": _artifact_abspath(run_dir, manifest, "video_main"),
            "warnings": (manifest.get("warnings") or [])
            + ([f"manifest schema violations: {schema_errors}"] if schema_errors else []),
        },
    }
    if manifest["status"] == "aborted":
        result["summary"]["abort_reason"] = manifest.get("abort_reason")
    if manifest["status"] == "crashed":
        result["summary"]["stderr_tail"] = _tail(res.stderr)
    return result


def _artifact_abspath(run_dir: str, manifest: dict, key: str) -> Optional[str]:
    rel = (manifest.get("artifacts") or {}).get(key)
    return os.path.join(run_dir, rel) if rel else None


def _tail(text: str, lines: int = 30) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


def _fallback_manifest(run_id: str, exit_code: int, stderr: str, timed_out: bool,
                       job_rel: str) -> RunManifest:
    return {
        "schema_version": "0.1",
        "run_id": run_id,
        "status": "crashed",
        "abort_reason": None,
        "exit_code": exit_code,
        "job": job_rel,
        "code_snapshot": "sim_script.py",
        "code_sha256": None,
        "artifacts": {"video_main": None, "videos_extra": [], "states": None,
                      "events": None, "physics_log": None,
                      "stdout": "logs/stdout.log", "stderr": "logs/stderr.log"},
        "warnings": (["wall-clock timeout"] if timed_out else []),
        "crash_info": {"exit_code": exit_code, "stderr_tail": _tail(stderr)},
    }


def _finish_dryrun(res, run_dir: str) -> dict:
    summary = None
    for line in res.stdout.splitlines():
        if line.startswith("PHYSPI_SCENE_SUMMARY: "):
            try:
                summary = json.loads(line[len("PHYSPI_SCENE_SUMMARY: "):])
            except json.JSONDecodeError:
                pass
    if res.exit_code == 0 and summary is not None:
        return {"ok": True, "stage": "dryrun", "errors": [], "scene_summary": summary}
    return {
        "ok": False, "kind": "dryrun_failed", "stage": "dryrun",
        "errors": [{
            "code": "DRYRUN_TIMEOUT" if res.timed_out else "DRYRUN_CRASH",
            "message": ("dry run exceeded time limit" if res.timed_out
                        else f"dry run exited with code {res.exit_code}"),
            "hint": ("simplify the scene or check for infinite loops in build()"
                     if res.timed_out else
                     "read the traceback below; typical causes are bad Genesis API "
                     "usage or invalid morph parameters"),
        }],
        "stderr_tail": _tail(res.stderr),
    }
