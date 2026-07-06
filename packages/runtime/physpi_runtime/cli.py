"""physpi-runtime CLI — file-in/JSON-out, the v0 transport (ADR-003).

Every subcommand prints exactly one JSON object to stdout. Exit code 0 means
"the result is usable" (including aborted/crashed sim results); non-zero
means the platform itself failed.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import os

from . import paths


def _emit(obj: dict, code: int = 0) -> int:
    print(json.dumps(obj, ensure_ascii=False))
    return code


def _read_code(src: str) -> str:
    if src == "-":
        return sys.stdin.read()
    with open(src, encoding="utf-8") as f:
        return f.read()


def cmd_exec(args) -> int:
    from .executor import exec_job

    with open(args.job, encoding="utf-8") as f:
        job = json.load(f)
    try:
        return _emit(exec_job(job))
    except Exception as e:  # infrastructure failure
        return _emit({"ok": False, "kind": "infra_error",
                      "errors": [{"code": "INFRA", "message": str(e),
                                  "hint": "platform-level failure; retry or check the environment"}]},
                     code=2)


def cmd_validate(args) -> int:
    from .executor import exec_job
    from .static_check import static_check

    code = _read_code(args.code)
    ast_errors = static_check(code)
    if ast_errors:
        return _emit({"ok": False, "stage": "static", "errors": ast_errors})
    if args.static_only:
        return _emit({"ok": True, "stage": "static", "errors": []})
    job = {
        "schema_version": "0.1",
        "kind": "code",
        "code": code,
        "duration_s": 1.0,     # ignored in dryrun (10 steps)
        "seed": 42,
        "render": {"width": 64, "height": 64, "fps": 30, "quality": "draft"},
    }
    try:
        result = exec_job(job, dryrun=True)
        result.setdefault("stage", "dryrun")
        return _emit(result)
    except Exception as e:
        return _emit({"ok": False, "kind": "infra_error",
                      "errors": [{"code": "INFRA", "message": str(e),
                                  "hint": "platform-level failure during dry run"}]},
                     code=2)


def cmd_query(args) -> int:
    from .traceq import QueryError, run_query

    run_dir = paths.run_dir(args.run_id)
    query = json.loads(args.query)
    try:
        out = run_query(run_dir, query)
        return _emit({"ok": True, **out})
    except QueryError as e:
        return _emit({"ok": False, "error": {"code": e.code, "message": str(e),
                                             "hint": e.hint}})


def cmd_probe(args) -> int:
    from .probe import ProbeError, probe

    run_dir = paths.run_dir(args.run_id)
    at = [float(x) for x in args.at.split(",")] if args.at else None
    try:
        frames = probe(run_dir, at_seconds=at, strategy=args.strategy, count=args.count)
        return _emit({"ok": True, "frames": frames})
    except ProbeError as e:
        return _emit({"ok": False, "error": {"code": e.code, "message": str(e),
                                             "hint": e.hint}})


def cmd_runs(args) -> int:
    root = paths.runs_root()
    out = []
    if os.path.isdir(root):
        for rid in sorted(os.listdir(root), reverse=True):
            mp = os.path.join(root, rid, "manifest.json")
            if not os.path.isfile(mp):
                continue
            try:
                with open(mp, encoding="utf-8") as f:
                    m = json.load(f)
            except json.JSONDecodeError:
                continue
            out.append({"run_id": rid, "status": m.get("status"),
                        "label": _job_label(os.path.join(root, rid), m.get("job")),
                        "wall_time_s": (m.get("timing") or {}).get("wall_time_s")})
            if len(out) >= args.limit:
                break
    return _emit({"ok": True, "runs": out})


def _job_label(run_dir: str, job_rel: str | None):
    # manifest.job points at this run's snapshot (job/job-<n>.json); the
    # "job.json" fallback keeps pre-job/-layout run dirs listable
    try:
        with open(os.path.join(run_dir, job_rel or "job.json"), encoding="utf-8") as f:
            return json.load(f).get("label")
    except OSError:
        return None


def cmd_gc(args) -> int:
    root = paths.runs_root()
    cutoff = time.time() - args.keep_days * 86400
    removed = []
    if os.path.isdir(root):
        for rid in os.listdir(root):
            d = os.path.join(root, rid)
            if rid.startswith("_") or not os.path.isdir(d):
                continue
            if os.path.getmtime(d) < cutoff:
                shutil.rmtree(d, ignore_errors=True)
                removed.append(rid)
    # validate scratch dirs are always fair game
    scratch = os.path.join(root, "_validate")
    if os.path.isdir(scratch):
        shutil.rmtree(scratch, ignore_errors=True)
    return _emit({"ok": True, "removed": removed})


def main() -> int:
    p = argparse.ArgumentParser(prog="physpi-runtime",
                                description="PhysPi simulation job executor")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("exec", help="execute a job.json to full artifacts")
    sp.add_argument("job")
    sp.set_defaults(fn=cmd_exec)

    sp = sub.add_parser("validate", help="static check + 10-step dry run")
    sp.add_argument("code", help="path to python file, or - for stdin")
    sp.add_argument("--static-only", action="store_true")
    sp.set_defaults(fn=cmd_validate)

    sp = sub.add_parser("query", help="TraceQuery DSL over a run's traces")
    sp.add_argument("run_id")
    sp.add_argument("--query", required=True, help="TraceQuery JSON")
    sp.set_defaults(fn=cmd_query)

    sp = sub.add_parser("probe", help="extract video frames as PNGs")
    sp.add_argument("run_id")
    sp.add_argument("--at", help="comma-separated seconds")
    sp.add_argument("--strategy", choices=["uniform", "keyevents"], default="uniform")
    sp.add_argument("--count", type=int, default=3)
    sp.set_defaults(fn=cmd_probe)

    sp = sub.add_parser("runs", help="list recent runs")
    sp.add_argument("--limit", type=int, default=20)
    sp.set_defaults(fn=cmd_runs)

    sp = sub.add_parser("gc", help="clean old runs")
    sp.add_argument("--keep-days", type=float, default=14)
    sp.set_defaults(fn=cmd_gc)

    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
