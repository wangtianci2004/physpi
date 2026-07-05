"""physpi_sdk script skeleton — every simulation script follows this shape."""

import genesis as gs
import physpi_sdk as pp


def build(scene):
    """Free use of native Genesis APIs in here. Constraints:
    - pp.track() every entity you want traced/evaluated/framed
    - no gs.init(), no scene.build(), no rendering calls — harness owns those
    """
    ground = scene.add_entity(gs.morphs.Plane())

    ball = scene.add_entity(
        gs.morphs.Sphere(radius=0.1, pos=(0.0, 0.0, 1.0)),
        # material=gs.materials.Rigid(friction=0.4, rho=500),  # optional
    )

    pp.track("ground", ground)
    pp.track("ball", ball, tags=["target"])  # tags: checker/camera hints

    # Camera is optional — omit pp.camera() entirely to auto-frame all
    # tracked entities. Give explicit pos/lookat only when you know the shot.
    pp.camera("main", pos=(2.0, -2.0, 1.5), lookat=(0.0, 0.0, 0.4))

    # Optional per-step control (forces, IK, event marks):
    # def control(t, scene):
    #     if 0.5 < t < 0.52:
    #         pp.mark("release")
    # pp.on_step(control)


pp.run(build, duration_s=5.0)
