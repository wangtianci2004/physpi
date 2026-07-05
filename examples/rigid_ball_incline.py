"""M0 acceptance demo: a rubber ball drops onto an inclined board, rolls off.

Doubles as the rigid-body smoke test (docs/05 WP-0.5).
"""

import math

import genesis as gs
import physpi_sdk as pp


def build(scene):
    ground = scene.add_entity(gs.morphs.Plane())

    # a 1.6 x 0.8 m board tilted 20 degrees around y, fixed in place
    incline = scene.add_entity(
        gs.morphs.Box(
            size=(1.6, 0.8, 0.05),
            pos=(0.0, 0.0, 0.35),
            euler=(0.0, -20.0, 0.0),
            fixed=True,
        ),
    )

    ball = scene.add_entity(
        gs.morphs.Sphere(radius=0.08, pos=(-0.55, 0.0, 1.0)),
    )

    pp.track("ground", ground)
    pp.track("incline", incline)
    pp.track("ball", ball, tags=["target"])
    pp.camera("main", pos=(2.2, -2.2, 1.4), lookat=(0.0, 0.0, 0.4))


pp.run(build, duration_s=4.0)
