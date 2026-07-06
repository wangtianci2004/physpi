"""Execution sandboxes — same interface, two implementations (docs/02 §3).

DockerSandbox: no network, run dir rw, GPU passthrough, hard limits.
LocalSandbox : dev fallback (subprocess + wall-clock timeout). The static
               AST whitelist still applies; this mode is NOT for untrusted
               benchmark runs (set PHYSPI_SANDBOX=docker for those).
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class SandboxResult:
    exit_code: int
    timed_out: bool
    stdout: str
    stderr: str


@dataclass
class Limits:
    wall_time_s: float = 600.0
    mem_gb: float = 16.0


class LocalSandbox:
    """Runs the sim script with the current venv's python.

    Note: no RLIMIT_AS by default — CUDA context allocation breaks under
    address-space limits; wall-clock timeout is the effective guard here.
    """

    def __init__(self, python: Optional[str] = None):
        self.python = python or sys.executable

    def run(self, script_path: str, run_dir: str, env: dict, limits: Limits) -> SandboxResult:
        full_env = {**os.environ, **env}
        ld_paths = []
        # project-vendored host libs (e.g. libOpenGL.so.0 for pymeshlab on
        # systems where we can't apt install) — see .local-libs/
        from . import paths

        root = paths.repo_root()
        if root:
            vendored = os.path.join(root, ".local-libs")
            if os.path.isdir(vendored):
                ld_paths.append(vendored)
        # WSL2's libcuda.so lives here but isn't on the default dlopen search
        # path for unversioned names — without this, Genesis/Quadrants silently
        # falls back to CPU (`libcuda.so lib not found`) even though torch's
        # own bundled CUDA libs load fine. No-op on native Linux (dir absent).
        wsl_cuda_lib = "/usr/lib/wsl/lib"
        if os.path.isdir(wsl_cuda_lib):
            ld_paths.append(wsl_cuda_lib)
        if ld_paths:
            prev = full_env.get("LD_LIBRARY_PATH", "")
            full_env["LD_LIBRARY_PATH"] = ":".join(ld_paths + ([prev] if prev else []))
        try:
            proc = subprocess.run(
                [self.python, script_path],
                cwd=run_dir,
                env=full_env,
                capture_output=True,
                text=True,
                timeout=limits.wall_time_s,
            )
            return SandboxResult(proc.returncode, False, proc.stdout, proc.stderr)
        except subprocess.TimeoutExpired as e:
            return SandboxResult(
                124, True,
                (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""),
                (e.stderr or b"").decode() if isinstance(e.stderr, bytes) else (e.stderr or ""))


@dataclass
class DockerSandbox:
    """Container-walled execution (benchmark / CI path).

    The image must contain genesis + physpi_sdk (docker/runtime.Dockerfile).
    """

    image: str = "physpi-runtime:0.1"
    gpus: str = "all"
    extra_mounts: list = field(default_factory=list)  # [(host, cont, "ro"|"rw")]

    def run(self, script_path: str, run_dir: str, env: dict, limits: Limits) -> SandboxResult:
        script_name = os.path.basename(script_path)
        cmd = [
            "docker", "run", "--rm",
            "--network", "none",
            "--gpus", self.gpus,
            "--memory", f"{int(limits.mem_gb)}g",
            "--cpus", "8",
            "-v", f"{os.path.abspath(run_dir)}:/work:rw",
            "-w", "/work",
        ]
        for host, cont, mode in self.extra_mounts:
            cmd += ["-v", f"{os.path.abspath(host)}:{cont}:{mode}"]
        for k, v in env.items():
            # job/run paths are container-relative; the job snapshot lives at
            # <run_dir>/job/job-<n>.json on the host -> /work/job/job-<n>.json
            if k == "PHYSPI_JOB":
                v = "/work/" + os.path.relpath(v, run_dir).replace(os.sep, "/")
            if k == "PHYSPI_RUN_DIR":
                v = "/work"
            cmd += ["-e", f"{k}={v}"]
        cmd += [self.image, "python", f"/work/{script_name}"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=limits.wall_time_s + 60)
            return SandboxResult(proc.returncode, False, proc.stdout, proc.stderr)
        except subprocess.TimeoutExpired as e:
            subprocess.run(["docker", "kill", shlex.quote(self.image)], capture_output=True)
            return SandboxResult(
                124, True,
                (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""),
                (e.stderr or b"").decode() if isinstance(e.stderr, bytes) else (e.stderr or ""))


def make_sandbox() -> "LocalSandbox | DockerSandbox":
    kind = os.environ.get("PHYSPI_SANDBOX", "local").lower()
    if kind == "docker":
        return DockerSandbox(image=os.environ.get("PHYSPI_SANDBOX_IMAGE", "physpi-runtime:0.1"))
    return LocalSandbox()
