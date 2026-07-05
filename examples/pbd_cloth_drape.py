"""PBD smoke test: a square cloth drapes over a fixed sphere."""

import genesis as gs
import physpi_sdk as pp


def build(scene):
    ground = scene.add_entity(gs.morphs.Plane())

    sphere = scene.add_entity(
        gs.morphs.Sphere(radius=0.15, pos=(0.0, 0.0, 0.35), fixed=True),
    )

    cloth = scene.add_entity(
        material=gs.materials.PBD.Cloth(),
        morph=gs.morphs.Mesh(
            file="meshes/cloth.obj",
            scale=0.8,
            pos=(0.0, 0.0, 0.6),
        ),
        surface=gs.surfaces.Default(color=(0.3, 0.6, 0.9, 1.0)),
    )

    pp.track("ground", ground)
    pp.track("sphere", sphere)
    pp.track("cloth", cloth, tags=["target"])
    pp.camera("main", pos=(1.4, -1.4, 0.9), lookat=(0.0, 0.0, 0.35))


pp.run(build, duration_s=2.5)
