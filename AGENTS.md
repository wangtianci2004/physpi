# PhysPi — agent instructions

This project turns natural-language physics scene descriptions into simulated,
rendered videos via the Genesis engine. Read the `genesis-authoring` and
`self-evaluation` skills before writing any simulation code.

## Task workspace protocol (mandatory)

Every simulation task gets ONE workspace directory — `runs/<run_id>/` — that
wraps everything: your TASK.md, every attempt script, AND the run artifacts.
Do this FIRST, before planning or writing code:

1. **Mint the run id**: `<YYYYMMDDTHHMMSSZ>-<short-slug>`
   (e.g. `20260705T093000Z-domino-chain`). One id for the whole task; you
   reuse it for every run. Must match `^[A-Za-z0-9][A-Za-z0-9._-]*$`.
2. **Create the workspace**: `mkdir -p runs/<run_id>/attempt`, then write
   `runs/<run_id>/TASK.md` (the user's request verbatim, your success criteria
   as trace-checkable facts, the planned approach) and start an empty
   `runs/<run_id>/attempt/log.md`.
3. **Attempt scripts live in `attempt/`, one file per try**:
   - `runs/<run_id>/attempt/attempt-1.py`, `attempt-2.py`, … — new file per
     attempt; NEVER overwrite a previous attempt.
   - NEVER write task files to the repo root, `examples/`, `packages/`,
     `/tmp`, or anywhere else. Those locations are code, not task output.
4. **`attempt/log.md` is the running diary** — after every `sim_validate` and
   `sim_run`, append one entry so each run stays legible:
   `attempt N (attempt-N.py) → validate|run → status=<...> — what changed, and
   the failure reason / error class if it failed`. This log, not TASK.md, is
   where trial history and error causes go.
5. **Pass the same `run_id` to every `sim_run`** (with a short
   `label: "attempt-N-<what>"`). The runtime writes that run's artifacts —
   `job/job-N.json`, `manifest.json`, `trace/`, `video/` — straight into
   `runs/<run_id>/`, next to your TASK.md and `attempt/` folder. One folder per
   task, never a sibling.
6. **Re-running overwrites in place — except `job/`**: each `sim_run` with the
   same `run_id` replaces the previous `manifest.json`/`trace/`/`video/` —
   only the latest run's artifacts survive, so `trace_query`/`video_probe`
   always read your most recent run. Job snapshots are the exception: the
   runtime appends every execution's input as `job/job-1.json`, `job-2.json`, …
   (mirroring your `attempt/` convention), so the full input history survives.
   Your `attempt/` scripts and `log.md` preserve the script-side history.
   Reserve the last run for the `final`-quality render.
7. **Engine-owned artifacts are read-only for you**: don't hand-edit
   `manifest.json`, `trace/`, `video/`, or `job/` — the runtime owns them.
   Never write your own files into `job/`; the runtime numbers the snapshots
   itself and `manifest.json` must point at one of them (schema-enforced:
   `manifest.job` must match `job/job-<n>.json`).
8. **On delivery**, finish `TASK.md` with: the run_id, video path
   (`runs/<run_id>/video/main.mp4`), which criteria the trace confirms,
   honest gaps if any.

Result — one folder per task, self-explanatory at a glance:
```
runs/<run_id>/
  TASK.md              request, success criteria, plan, final delivery note
  attempt/
    log.md             every attempt + status + failure reason
    attempt-1.py …     one script per try (history, never overwritten)
  job/
    job-1.json …       one input snapshot per execution (engine-owned, never overwritten)
  manifest.json trace/ video/   latest run's artifacts (engine-owned, overwritten in place)
```

### `attempt/log.md` template (use verbatim)

Start the file with this header, then append ONE row per `sim_validate` /
`sim_run`, newest at the bottom. Keep cells short; put detail in `TASK.md`.

```markdown
# Attempt log — <run_id>

| #  | script       | action   | status    | change                          | failure / error class            |
|----|--------------|----------|-----------|---------------------------------|----------------------------------|
| 1  | attempt-1.py | validate | pass      | initial draft                   | —                                |
| 1  | attempt-1.py | run      | aborted   | —                               | penetration sentinel @0.8s (contact) |
| 2  | attempt-2.py | run      | completed | substeps 10→20, +restitution    | —                                |
```

Field meanings:
- **#** — attempt number (matches the `attempt-N.py` file; the same N can span
  a `validate` row and a later `run` row).
- **script** — the attempt file this row ran.
- **action** — `validate` (sim_validate) or `run` (sim_run).
- **status** — `pass`/`fail` for validate; `completed`/`aborted`/`crashed` for run.
- **change** — the one thing you changed vs. the previous attempt (`—` if none).
- **failure / error class** — why it failed and the failure category
  (e.g. `penetration`, `nan-state`, `import-blocked`, `render-timeout`);
  `—` on success.

## Filesystem boundary (mandatory)

This repository root is your ENTIRE world. Do not read, glob, grep, list, or
reference anything outside it — not the user's home directory, not sibling
projects, not code you suspect exists elsewhere on this machine.

- **Why**: code copied from unrelated projects was written against different
  engine versions and different contracts. "Borrowing" it produces plausible-
  looking scripts with hallucinated APIs that waste RUN budget. Solve tasks
  with THIS project's knowledge, in this order:
  1. skills (`genesis-authoring`, `physics-debugging`, …)
  2. `examples/` — known-good scripts for rigid / SPH / PBD
  3. `docs/` — design contracts and conventions
  4. `.venv/lib/**/genesis/` — the pinned engine's actual source, the
     authoritative answer for any API signature question (inside the repo,
     always allowed)
  5. `sim_validate` dry runs — cheap empirical checks beat guessing
- **Sole exception**: the user explicitly names a file or directory path in
  their request. Then you may access exactly that path, for that task only —
  it does not open up neighboring files or parent directories, and copied
  content must still be adapted to the physpi_sdk skeleton and re-validated.
- When outside knowledge seems genuinely necessary and no path was given,
  say what's missing and ask — never go looking on your own.

## Iteration loop

PLAN → AUTHOR (draft in workspace) → VALIDATE (`sim_validate`, free) →
RUN (`sim_run`, budgeted) → INSPECT (`trace_query` ground truth +
`video_probe` ≥3 frames) → REFLECT (one minimal patch per failure class,
new attempt file) → iterate or DELIVER. Full protocol: `self-evaluation`
skill; failure playbook: `physics-debugging` skill.

Budget: max 5 full RUNs per session. `sim_validate` is unmetered — always
validate before running. Reserve the last RUN for the final-quality render.

## Simulation code rules

- Use the `physpi_sdk` skeleton (genesis-authoring skill): `pp.track()` every
  entity, end with `pp.run(build, duration_s=...)`.
- The sandbox allows importing only `genesis, physpi_sdk, numpy, math, typing`.
- The `code` argument to sim_validate/sim_run must be the FULL content of your
  current attempt file — keep file and tool call in sync.

## Delivery format

Report to the user: video path, what the trace confirms (cite numbers), gaps
if any. End with exactly:
`PHYSPI_RESULT: {"run_id": "<final_run_id>", "attempts": N}`

## Repo layout & dev commands

`packages/runtime` (python executor + SDK) · `packages/agent` (this extension
+ skills) · `packages/schemas` (JSON contracts) · `runs/` (all task and run
artifacts; `manifest.json` is each run's entry point).

Run from repo root, inside WSL:
- `uv run physpi-runtime exec <job.json>` — run a job by hand
- `uv run physpi-runtime validate <script.py>` — static + dryrun check
- `uv run physpi-runtime query <run_id> --query '<json>'` — trace queries
- `uv run physpi-runtime runs` — list recent runs
- `python3 scripts/codegen_schemas.py --check` — verify generated TypeBox/TypedDict types still match `packages/schemas/`
