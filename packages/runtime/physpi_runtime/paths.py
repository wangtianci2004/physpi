"""Path resolution shared by executor/CLI: repo root, schemas dir, runs root."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional


@lru_cache(maxsize=1)
def repo_root() -> Optional[str]:
    """Walk up from cwd, then from this file, looking for packages/schemas."""
    def probe(start: str) -> Optional[str]:
        d = os.path.abspath(start)
        for _ in range(8):
            if os.path.isdir(os.path.join(d, "packages", "schemas")):
                return d
            parent = os.path.dirname(d)
            if parent == d:
                return None
            d = parent
        return None

    return probe(os.getcwd()) or probe(os.path.dirname(__file__))


def schemas_dir() -> Optional[str]:
    env = os.environ.get("PHYSPI_SCHEMAS_DIR")
    if env and os.path.isdir(env):
        return env
    root = repo_root()
    return os.path.join(root, "packages", "schemas") if root else None


def runs_root() -> str:
    env = os.environ.get("PHYSPI_RUNS_ROOT")
    if env:
        return env
    root = repo_root() or os.getcwd()
    return os.path.join(root, "runs")


def run_dir(run_id: str) -> str:
    # keep run_id a single path segment: a task owns exactly one runs/<run_id>/
    seg = os.path.basename(os.path.normpath(run_id.strip())) or run_id
    return os.path.join(runs_root(), seg)
