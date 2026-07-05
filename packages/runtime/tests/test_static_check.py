from physpi_runtime.static_check import static_check

GOOD = '''
import genesis as gs
import physpi_sdk as pp

def build(scene):
    ball = scene.add_entity(gs.morphs.Sphere(radius=0.1, pos=(0, 0, 1)))
    pp.track("ball", ball)

pp.run(build, duration_s=2.0)
'''


def codes(errs):
    return {e["code"] for e in errs}


def test_good_script_passes():
    assert static_check(GOOD) == []


def test_forbidden_import():
    assert "IMPORT_FORBIDDEN" in codes(static_check("import os\n" + GOOD))


def test_forbidden_from_import():
    assert "IMPORT_FORBIDDEN" in codes(static_check("from subprocess import run\n" + GOOD))


def test_forbidden_calls():
    assert "CALL_FORBIDDEN" in codes(static_check(GOOD + "\neval('1')\n"))
    assert "CALL_FORBIDDEN" in codes(static_check(GOOD + "\nopen('/etc/passwd')\n"))


def test_missing_run():
    src = GOOD.replace("pp.run(build, duration_s=2.0)", "")
    assert "MISSING_RUN" in codes(static_check(src))


def test_missing_track():
    src = GOOD.replace('pp.track("ball", ball)', "pass")
    assert "MISSING_TRACK" in codes(static_check(src))


def test_track_name_must_be_literal():
    src = GOOD.replace('pp.track("ball", ball)', "pp.track(name_var, ball)")
    assert "TRACK_NAME_NOT_LITERAL" in codes(static_check(src))


def test_syntax_error():
    assert "SYNTAX_ERROR" in codes(static_check("def build(:"))


def test_errors_carry_hints():
    for e in static_check("import socket\n"):
        assert e["hint"]
