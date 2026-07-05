---
name: physics-debugging
description: Load when a simulation run misbehaves — aborted/crashed status, sentinel events, penetration, jitter, explosion, wrong outcome, bad framing, or suspicious trace numbers. Maps failure tags to root-cause hypotheses, fixes, and how to verify the fix.
---

# Physics debugging — failure tag → fix playbook

Diagnose from EVIDENCE (trace_query / probe frames / stderr), pick the matching
tag, apply ONE fix, re-validate, re-run, verify the named signal disappeared.
The tag taxonomy is shared with the benchmark's feedback labels (M2+).

## CRASH — script exception (status "crashed")

- Read `stderr_tail` in the run summary. Typical: wrong morph kwargs, undefined
  variable, misuse of Genesis API.
- Root causes: guessed API signature; used runtime state inside `build()`.
- Fix: correct the call; anything stateful goes in `pp.on_step`.
- Verify: sim_validate passes and dry-run scene_summary shows expected entities.

## NAN_STATE — sentinel abort, non-finite pos/vel

- Hypotheses (in order): entities interpenetrating at t=0 · zero/绝对 tiny mass
  (density × volume ≈ 0) · dt far too large for stiff contact.
- Fix: separate initial poses (≥5 mm gaps); sane density; then substeps 20+.
- Verify: rerun completes; `aggregate kinetic_energy_trend` ≠ "increasing".

## OUT_OF_BOUNDS — sentinel abort, entity flew >50 m

- Hypotheses: explosion from interpenetration; absurd impulse/velocity applied;
  restitution > 1-ish behavior from bad material combo.
- Fix: same as NAN_STATE; check any manual velocity/impulse magnitudes (a thrown
  ball is 5–15 m/s, not 500).
- Verify: `max_speed_overall` plausible (<20 m/s tabletop scenes).

## PENETRATION — objects sink into each other but run completes

- Evidence: probe frames show overlap; `min_distance` between the pair goes
  well below the sum of radii/half-sizes.
- Fix ladder: substeps 10→20→32 · dt 1e-2→5e-3 · ensure no initial overlap ·
  thin geometry (walls/cups) must be ≥5 mm thick.
- Verify: min_distance stays ≥ −2 mm equivalent; frames show clean contact.

## JITTER — resting objects vibrate/slide

- Hypotheses: restitution too high for "dead" materials · friction ≈ 0 ·
  dt too large relative to smallest object.
- Fix: restitution ≤0.1 for resting stacks; friction ≥0.3; then substeps up.
- Verify: `displacement` of the settled entity over the final second ≈ 0.

## EVENT_NOT_OCCURRED — physics fine, intended outcome absent

- The most common real failure. The scene is stable but the ball missed the cup
  / dominoes stopped mid-chain / cloth slid off.
- Diagnose with trace: `final_pose` of the mover, `contact_events` along the
  chain — find WHERE the causal chain broke.
- Fix: adjust geometry/kinematics toward the goal (aim angle, spacing 0.6–0.8×
  height for dominoes, more initial speed, higher friction to stop rolling).
  Change the SMALLEST upstream cause, not three things at once.
- Verify: the exact trace query from your success criteria now passes.

## OBJECT_OOF — subject leaves the frame / bad composition

- Trace is healthy; probe frames show subject cut off, tiny, or gone.
- Fix: camera-direction skill §manual placement — recompute action volume
  including final positions; widen distance or shift lookat.
- Verify: probe start/middle/end — subject 25–60% of frame height throughout.

## SLOW_SIM — wall time way over budget

- Hypotheses: particle solvers with large volumes · dt tiny globally when only
  one contact needed it · duration much longer than the action.
- Fix: smaller fluid volume (0.2–0.4 m boxes) · trim duration · draft quality
  while iterating.
- Verify: wall_time_s within ~2 min for drafts.

## API_MISUSE — call succeeded but semantics were wrong

- Evidence: scene_summary/trace contradicts intent (entity at wrong pos, morph
  wrong size — e.g. treated Box `size` as half-extents, pos as bottom).
- Fix: re-read genesis-authoring conventions; if a kb_search tool is available,
  verify the exact signature; else stick to skeleton-proven constructs.
- Verify: dry-run scene_summary initial_pos matches your plan numbers.

<!-- lessons appendix (M3): hot-updated entries land in knowledge/lessons/<TAG>.md
     and get included here once lesson_commit exists. -->
