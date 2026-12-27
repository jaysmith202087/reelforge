# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Well-known project locations.

The asset cache lives in ``assets/cache/`` (gitignored). It can be moved with the
``REELFORGE_CACHE`` environment variable, and renders go to ``renders/`` unless
``REELFORGE_RENDERS`` is set.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent


@dataclass(frozen=True)
class ProjectPaths:
    root: Path
    recipes: Path
    assets: Path
    cache: Path
    renders: Path
    editor: Path
    docs: Path

    def as_dict(self) -> dict[str, str]:
        return {k: str(v) for k, v in self.__dict__.items()}


def project_paths(root: Path | None = None, env: dict[str, str] | None = None) -> ProjectPaths:
    """Resolve project paths, honouring ``REELFORGE_CACHE`` and ``REELFORGE_RENDERS``."""
    env = os.environ if env is None else env
    root = (root or REPO_ROOT).resolve()
    cache_env = env.get("REELFORGE_CACHE")
    renders_env = env.get("REELFORGE_RENDERS")
    cache = Path(cache_env) if cache_env else root / "assets" / "cache"
    renders = Path(renders_env) if renders_env else root / "renders"
    return ProjectPaths(
        root=root,
        recipes=root / "recipes",
        assets=root / "assets",
        cache=cache.resolve(),
        renders=renders.resolve(),
        editor=root / "editor",
        docs=root / "docs",
    )


def ensure_cache(paths: ProjectPaths) -> Path:
    """Create the asset cache directory if needed and return it."""
    paths.cache.mkdir(parents=True, exist_ok=True)
    return paths.cache
