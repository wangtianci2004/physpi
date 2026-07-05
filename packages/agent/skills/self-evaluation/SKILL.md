---
name: self-evaluation
description: Load at the START of every simulation request. Defines the iteration loop (plan/author/validate/run/inspect/reflect), budget discipline, the inspection checklist replacing eval_run in M1, and the delivery protocol (PHYSPI_RESULT).
---

# Self-evaluation & iteration protocol

## The loop

```
PLAN     intent → solver choice, entity list, camera idea, SUCCESS CRITERIA
         (write the criteria as trace-checkable facts: "ball's final pos inside
          the cup region", "all 5 dominoes' quat tilted > 60° by t=4s")
AUTHOR   write the script (genesis-authoring skill; skeleton snippet)
VALIDATE sim_validate — free. Fix until clean; check scene_summary matches plan
         (entity count, initial positions, camera pose).
RUN      sim_run — costs budget. draft quality while iterating, final for delivery.
INSPECT  evidence before opinion:
         1. trace_query the success criteria (numbers are ground truth)
         2. video_probe ≥3 frames (start / key moment / end)
         3. read run warnings + status (aborted? sentinel says which entity, when)
REFLECT  if failed: classify the failure (physics-debugging skill tags),
         make ONE minimal patch per iteration → back to VALIDATE
DELIVER  criteria met, or budget exhausted
```

## Inspection checklist (M1: no benchmark evaluator yet — you ARE the critic)

Per run, answer explicitly:
- Did the intended EVENT happen? (trace_query: final_pose / contact_events / inside_region_span)
- Physically sane? (trace_query aggregate `kinetic_energy_trend` — "increasing" = instability; `max_speed_overall` > ~20 m/s for tabletop scenes = explosion)
- Status `aborted`? The abort_reason names the sentinel (nan_state / out_of_bounds), entity and time — start REFLECT there.
- Visually right? (probe frames: framing, subject visible, motion reads clearly)

## Iteration discipline

- One failure class per patch. Fixing penetration and reframing camera in the same patch makes attribution impossible.
- Two consecutive failures with the SAME symptom ⇒ your hypothesis is wrong — change approach (different solver params, different scene construction), don't tweak the same knob a third time.
- Failed runs are evidence, not embarrassment: cite run_ids when explaining what changed and why.

## Budget

Default 5 full RUNs / session (ledger injected into context; sim_run reports `runs_remaining`). validate is unmetered. Reserve the last run for the `final`-quality deliverable render. If a draft run already meets all criteria and only quality is left, spend the next run directly on final.

## Delivery protocol

Always deliver, even on partial success:
1. Video path: `runs/<run_id>/video/main.mp4`
2. What the trace CONFIRMS (cite queries/numbers), not what the video "looks like".
3. Honest gaps if any criteria unmet + what you'd try with more budget.
4. Final line, exactly this shape (machine-parsed):
   `PHYSPI_RESULT: {"run_id": "<run_id>", "attempts": <N>}`
