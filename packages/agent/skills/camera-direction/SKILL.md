---
name: camera-direction
description: Load when choosing camera position/lookat/fov for a simulation, when video_probe frames show bad framing (subject out of frame, too small, occluded), or when the shot needs to follow motion.
---

# Camera direction

## Auto-frame first

Omitting `pp.camera()` (or calling it without pos/lookat) auto-frames all tracked entities' initial bounding box with ~20% margin, 3/4 view, 30° elevation. It is the right default when: single cluster of objects, motion stays near the start area. It fails when: motion travels far (ball rolls away), or the interesting axis is edge-on.

## Manual placement (formula, not vibes)

1. Compute the **action volume**: min/max of every important position over the whole clip — initial poses PLUS where things will end up (estimate landing points).
2. lookat = center of that volume (bias z slightly down, ~0.8× center height, so ground contact stays in frame).
3. distance = 1.2 × (volume radius) / tan(fov/2). Default fov 40°.
4. Direction: pick azimuth so the main motion axis crosses the image diagonally (≈30–60° off the motion axis, never 0° or 90°); elevation 20–35°. Straight-down or ground-level shots only when asked.
5. Keep camera z ≥ 0.3 m and above the lookat point.

## Checks after each run (video_probe)

- Subject fills 25–60% of frame height at the key moment. Smaller → move closer or raise fov; larger/clipped → back off.
- Nothing important exits frame: probe at t≈0, mid-action, and end. If exit happens, widen the volume estimate in step 1 and reposition.
- Horizon roughly level; ground plane visible under falling objects (depth cue).

## Duration & pacing

- Clip length = action time + 0.5 s lead-in + 0.5–1 s settle. Don't render 5 s of stillness after 1 s of action.
- Fast events (impacts, splashes) read better at 30 fps with the event ~1/3 into the clip.

## Multiple cameras

First `pp.camera()` is the main/deliverable view. Extra cameras render to `video/<name>.mp4` — use at most one extra (cost scales with cameras); typical pairing: wide establishing + close on the target entity.
