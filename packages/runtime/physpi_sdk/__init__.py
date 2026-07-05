"""physpi_sdk — the wrapper library imported by agent-generated simulation scripts.

Public surface (kept deliberately tiny; see docs/02-sim-runtime.md §1):

    import physpi_sdk as pp

    def build(scene):
        ball = scene.add_entity(gs.morphs.Sphere(radius=0.1, pos=(0, 0, 1.0)))
        pp.track("ball", ball, tags=["target"])
        pp.camera("main", pos=(2, 2, 1.5), lookat=(0, 0, 0.5))

    pp.run(build, duration_s=5.0)
"""

__version__ = "0.1.0"

from .harness import run, track, camera, on_step, mark  # noqa: F401
