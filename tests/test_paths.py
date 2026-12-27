# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
from pathlib import Path

from reelforge.paths import REPO_ROOT, ensure_cache, project_paths


def test_defaults(tmp_path):
    p = project_paths(tmp_path, env={})
    assert p.cache == (tmp_path / "assets" / "cache").resolve()
    assert p.renders == (tmp_path / "renders").resolve()


def test_env_overrides(tmp_path):
    p = project_paths(tmp_path, env={"REELFORGE_CACHE": str(tmp_path / "c"),
                                     "REELFORGE_RENDERS": str(tmp_path / "r")})
    assert p.cache == (tmp_path / "c").resolve()
    assert p.renders == (tmp_path / "r").resolve()


def test_ensure_cache(tmp_path):
    p = project_paths(tmp_path, env={})
    assert ensure_cache(p).is_dir()


def test_cache_is_gitignored():
    ignore = (REPO_ROOT / ".gitignore").read_text().splitlines()
    assert "assets/cache/" in ignore
    assert "node_modules/" in ignore


def test_repo_layout_exists():
    for d in ["reelforge", "editor", "recipes", "assets", "docs"]:
        assert (REPO_ROOT / d).is_dir(), d
    for f in ["LICENSE", "CONTRIBUTING.md", "CLAUDE.md", "pyproject.toml", "editor/package.json"]:
        assert (REPO_ROOT / f).is_file(), f
    assert Path(REPO_ROOT / "LICENSE").read_text().startswith("MIT License")
