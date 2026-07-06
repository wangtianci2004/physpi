import numpy as np

from physpi_sdk.recorder import Recorder


class _FakeRigidEntity:
    """Duck-types the slice of RigidEntity.get_contacts() recorder needs."""

    def __init__(self, geom_start, geom_end, contacts=None):
        self.geom_start = geom_start
        self.geom_end = geom_end
        self._contacts = contacts or {}

    def get_contacts(self):
        return self._contacts


class _FakeParticleEntity:
    """No get_contacts / geom_start — mirrors SPH/PBD entities."""


def _tracked(entity, aabb_min=None, aabb_max=None):
    return {"entity": entity, "tags": [],
            "_last_state": {"aabb_min": aabb_min, "aabb_max": aabb_max}}


def test_rigid_contact_reports_solver_impulse_and_penetration():
    ball = _FakeRigidEntity(2, 3, {
        "geom_a": np.array([2]), "geom_b": np.array([1]),
        "force_a": np.array([[0.0, 0.0, 10.0]]),
        "penetration": np.array([0.0008]),
    })
    incline = _FakeRigidEntity(1, 2, {
        "geom_a": np.array([2]), "geom_b": np.array([1]),
        "force_a": np.array([[0.0, 0.0, 10.0]]),
        "penetration": np.array([0.0008]),
    })
    tracked = {"ball": _tracked(ball), "incline": _tracked(incline)}

    rec = Recorder()
    rec.sample_contacts(0.5, tracked)

    events = rec._events
    assert events["kind"] == ["contact_start"]
    assert sorted([events["entity_a"][0], events["entity_b"][0]]) == ["ball", "incline"]
    assert events["value"][0] == 10.0
    assert rec.max_penetration() == 0.0008

    rec.sample_contacts(0.51, {"ball": _tracked(_FakeRigidEntity(2, 3, {})),
                                "incline": _tracked(_FakeRigidEntity(1, 2, {}))})
    assert events["kind"][-1] == "contact_end"


def test_max_penetration_tracks_deepening_of_persistent_contact():
    def pair_at(depth):
        contacts = {
            "geom_a": np.array([2]), "geom_b": np.array([1]),
            "force_a": np.array([[0.0, 0.0, 10.0]]),
            "penetration": np.array([depth]),
        }
        return {"ball": _tracked(_FakeRigidEntity(2, 3, contacts)),
                "incline": _tracked(_FakeRigidEntity(1, 2, contacts))}

    rec = Recorder()
    rec.sample_contacts(0.5, pair_at(0.0002))
    # same pair stays in contact but penetrates deeper on a later sample —
    # no new contact_start event, yet the max must still move
    rec.sample_contacts(0.6, pair_at(0.0009))
    rec.sample_contacts(0.7, pair_at(0.0004))

    assert rec._events["kind"] == ["contact_start"]
    assert rec.max_penetration() == 0.0009


def test_particle_pair_falls_back_to_aabb_overlap():
    a = _tracked(_FakeParticleEntity(), aabb_min=(0, 0, 0), aabb_max=(1, 1, 1))
    b = _tracked(_FakeParticleEntity(), aabb_min=(0.5, 0.5, 0.5), aabb_max=(1.5, 1.5, 1.5))
    tracked = {"blob_a": a, "blob_b": b}

    rec = Recorder()
    rec.sample_contacts(0.1, tracked)

    assert rec._events["kind"] == ["contact_start"]
    assert rec._events["value"][0] is None
    assert rec.max_penetration() is None


def test_mixed_rigid_and_particle_pair_uses_aabb_not_solver_truth():
    rigid = _FakeRigidEntity(0, 1, {})  # no solver contact reported
    particle = _tracked(_FakeParticleEntity(), aabb_min=(0, 0, 0), aabb_max=(1, 1, 1))
    rigid_tracked = _tracked(rigid, aabb_min=(0.2, 0.2, 0.2), aabb_max=(0.8, 0.8, 0.8))
    tracked = {"box": rigid_tracked, "blob": particle}

    rec = Recorder()
    rec.sample_contacts(0.1, tracked)

    assert rec._events["kind"] == ["contact_start"]
    assert sorted([rec._events["entity_a"][0], rec._events["entity_b"][0]]) == ["blob", "box"]
    assert rec.max_penetration() is None
