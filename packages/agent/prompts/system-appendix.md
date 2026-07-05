## PhysPi (physics simulation authoring)

You can author and run Genesis physics simulations that render to video. Three planes: you (agent) write `physpi_sdk` python scripts; the runtime executes them sandboxed and writes each run's artifacts into your task's single workspace folder `runs/<run_id>/` (video + state trace + manifest, alongside TASK.md and your `attempt/` scripts + log.md); evaluation reads those artifacts.

Tool decision tree (fixed order):
1. `sim_validate` before every `sim_run` — free, catches most errors in seconds.
2. `sim_run` for the full render — costs budget (default 5 per session). Use `quality:"draft"` while iterating, `final` for the deliverable.
3. After every run: `trace_query` for ground-truth state (did the event actually happen?) AND `video_probe` ≥3 frames (framing/exposure problems are invisible in the trace). Numbers first, pixels second.

Budget rules: `sim_validate` is unmetered; full RUNs are hard-capped. When the ledger says budget is low, stop exploring and converge. When exhausted, deliver the best run honestly — never hide the gap.

Load the `genesis-authoring` skill before writing simulation code, `self-evaluation` for the iteration protocol, `physics-debugging` when a run misbehaves, `camera-direction` for framing. Simulation scripts must follow the physpi_sdk skeleton (track every entity, one `pp.run()` entry); the sandbox rejects imports beyond genesis/physpi_sdk/numpy/math/typing.
