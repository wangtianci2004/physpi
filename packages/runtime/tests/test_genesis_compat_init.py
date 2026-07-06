import genesis as gs

from physpi_sdk import genesis_compat as compat

# Distinct sentinel objects, mirroring reality: gs.gpu is a "pick any gpu"
# request value, concretely resolved to gs.cuda/gs.amdgpu/etc — never equal
# to gs.cpu even by value. str()-ing these must NOT be relied on (real
# gs.backend is an IntEnum whose str() is just the int, e.g. "0" — see
# genesis_compat.init's docstring), so equality is the only safe check.
_GPU_REQUEST = object()
_CUDA_RESOLVED = object()
_CPU = object()


def _fake_gs_init(resolved_backend):
    """Stand-in for gs.init(**kwargs) mimicking Genesis's real behavior: it
    never raises when the requested gpu backend is unavailable, it just
    resolves `gs.backend` to whatever `resolved_backend` says."""
    def _init(*, seed=None, logging_level=None, backend=None):
        gs.backend = resolved_backend
    return _init


def _patch_tokens(monkeypatch):
    monkeypatch.setattr(gs, "gpu", _GPU_REQUEST, raising=False)
    monkeypatch.setattr(gs, "cpu", _CPU, raising=False)


def test_gpu_request_that_resolves_to_cpu_is_reported_as_fallback(monkeypatch):
    monkeypatch.setattr(gs, "_initialized", False, raising=False)
    monkeypatch.setattr(gs, "init", _fake_gs_init(_CPU))
    _patch_tokens(monkeypatch)

    result = compat.init(seed=1, prefer_gpu=True)

    assert result == "cpu-fallback"


def test_gpu_request_that_resolves_to_gpu_is_reported_as_gpu(monkeypatch):
    monkeypatch.setattr(gs, "_initialized", False, raising=False)
    monkeypatch.setattr(gs, "init", _fake_gs_init(_CUDA_RESOLVED))
    _patch_tokens(monkeypatch)

    result = compat.init(seed=1, prefer_gpu=True)

    assert result == "gpu"


def test_cpu_request_is_reported_as_cpu_regardless_of_resolved_backend(monkeypatch):
    monkeypatch.setattr(gs, "_initialized", False, raising=False)
    monkeypatch.setattr(gs, "init", _fake_gs_init(_CPU))
    _patch_tokens(monkeypatch)

    result = compat.init(seed=1, prefer_gpu=False)

    assert result == "cpu"


def test_already_initialized_short_circuits(monkeypatch):
    monkeypatch.setattr(gs, "_initialized", True, raising=False)

    result = compat.init(seed=1, prefer_gpu=True)

    assert result == "already-initialized"
