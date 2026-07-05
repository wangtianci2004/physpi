---
name: genesis-authoring
description: Load before writing ANY Genesis simulation code (sim_validate/sim_run scripts). Covers the physpi_sdk skeleton, solver selection, units/naming, material and stability parameter ranges, and the common-misuse list.
---

# Genesis simulation authoring

## Script skeleton (non-negotiable)

Every script follows `snippets/skeleton.py`. Rules the sandbox enforces:
- imports: only `genesis, physpi_sdk, numpy, math, typing`
- `pp.track("name", entity)` for every entity — untracked entities are invisible to traces, checkers and auto-framing
- one `pp.run(build, duration_s=...)` at the end; the harness owns init/seed/camera/recording — never call `gs.init()` or `scene.build()` yourself
- entity names: short snake_case string literals; series get numbered globs-friendly names (`domino_0`, `domino_1`, …)

## Solver selection (decision tree)

- Rigid objects (balls, boxes, dominoes, stacks, articulated bodies) → **rigid** (default; `scene.add_entity(gs.morphs.X(...))`)
- Liquids (pouring, splashing) → **SPH**: `scene.add_entity(material=gs.materials.SPH.Liquid(), morph=gs.morphs.Box(...))`
- Cloth/rope → **PBD**: `material=gs.materials.PBD.Cloth()` with a mesh morph
- Soft/elastic solids (jelly, snow, sand) → **MPM**: `material=gs.materials.MPM.Elastic()` / `.Snow()` / `.Sand()`
- Deformable with precise material law → **FEM** (expensive; prefer MPM unless asked)
- Mixing solvers in one scene works (rigid + SPH etc.); expect longer runs — shorten duration or use draft renders while iterating.

## Units, coordinates, conventions

- SI everywhere: meters, seconds, kg. Z is up; ground plane is z=0. Gravity default (0,0,-9.81).
- Typical human-scale scene fits in a 2–3 m box near the origin. Objects smaller than ~2 cm radius are unstable at default dt — scale the scene up rather than shrinking dt first.
- Initial poses must NOT interpenetrate (biggest single source of explosions). Drop from small heights (≤1.5 m) unless the prompt demands more.
- `pos` for a `Box` is its **center**: a box of size (a,b,h) resting on the ground needs pos z = h/2.

## Parameter ranges (choose within, don't copy blindly)

- dt: 1e-2 default. Fast impacts / small objects: 5e-3. Very stiff contact chains: 2e-3. Below 1e-3 you are hiding a modeling problem.
- substeps: 10 default; raise to 20–32 for penetration/jitter before shrinking dt.
- friction: ice 0.02–0.1 · wood-on-wood 0.3–0.5 · rubber 0.7–1.0. Rolling objects that should stop need friction ≥0.3.
- restitution ("bounciness"): dead 0.0–0.1 · wood 0.3–0.5 · rubber ball 0.7–0.85. >0.95 gains energy visually.
- density: water 1000, wood ~600, steel ~7800 (kg/m³).
- Set material params via `gs.materials.Rigid(friction=..., rho=...)` passed as `material=` to add_entity; morphs describe shape/pose only.

## Stability heuristics

- Penetration observed → raise substeps first, then reduce dt, then check for initial overlap.
- Jitter at rest → friction too low, restitution too high, or dt too large for the mass ratio.
- Anything NaN/exploding → almost always initial interpenetration or zero/absurd mass; the harness sentinel will abort the run and tell you which entity.
- Domino-style chains: spacing ≈ 0.6–0.8 × tile height; tip the first one with an initial angular velocity or a small angled pose, not a huge impulse.

## Common misuse list (v0 — updated as failures accumulate)

- ❌ `scene.add_entity(gs.morphs.Sphere(...), material=...)` argument order — pass `material=` and `morph=` as keywords when both are given.
- ❌ Forgetting `fixed=True` on ramps/walls/containers — they get pushed away by the very object they should deflect.
- ❌ Building a "cup" from a cylinder morph — primitive morphs are solid; a container needs a mesh or box walls (5 thin fixed boxes).
- ❌ Calling `entity.get_pos()` inside `build()` — state exists only after the harness builds the scene; use `pp.on_step(fn)` for runtime logic.
- ❌ Re-seeding or calling `random` for layout — layouts must be deterministic from the job seed; compute positions arithmetically.
- ❌ Timing events by frame count — use simulated seconds (`t` in callbacks and traces).

## When unsure about an API

If a `kb_search` tool is available, search it before guessing signatures (API drift is real). Without it: stick strictly to the constructs shown here and in `examples/` at the repo root; prefer primitive morphs (`Plane, Box, Sphere, Cylinder`) over exotic APIs, and let `sim_validate`'s dry run catch mistakes cheaply.
