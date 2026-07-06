import pytest

from physpi_sdk import harness
from physpi_sdk.recorder import Recorder


@pytest.fixture(autouse=True)
def _reset_harness_globals():
    harness._reset()
    yield
    harness._reset()


def test_mark_uses_current_sim_time_by_default():
    harness._recorder = Recorder()
    harness._sim_t = 1.23
    harness.mark("release")

    events = harness._recorder._events
    assert events["kind"] == ["mark"]
    assert events["label"] == ["release"]
    assert events["t"] == [1.23]


def test_mark_accepts_explicit_t_override():
    harness._recorder = Recorder()
    harness._sim_t = 9.99
    harness.mark("checkpoint", t=0.5)

    events = harness._recorder._events
    assert events["t"] == [0.5]
    assert events["label"] == ["checkpoint"]


def test_mark_is_noop_without_active_recorder():
    harness._recorder = None
    harness.mark("ignored")  # must not raise
