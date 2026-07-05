"""SPH smoke test: a block of water released above a shallow tank splashes down.

Particle-class entity: the trace records centroid + AABB + particle_count
(full particle dumps would blow the artifact budget, docs/02 §1).
"""

import genesis as gs
import physpi_sdk as pp


def build(scene):
    ground = scene.add_entity(gs.morphs.Plane())

    water = scene.add_entity(
        material=gs.materials.SPH.Liquid(),
        morph=gs.morphs.Box(pos=(0.0, 0.0, 0.65), size=(0.3, 0.3, 0.3)),
    )

    pp.track("ground", ground)
    pp.track("water", water, tags=["target"])
    pp.camera("main", pos=(1.6, -1.6, 1.0), lookat=(0.0, 0.0, 0.3))


pp.run(build, duration_s=2.0)
