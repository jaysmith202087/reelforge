# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
import importlib.util

from reelforge.paths import REPO_ROOT

spec = importlib.util.spec_from_file_location(
    "check_headers", REPO_ROOT / "scripts" / "check_headers.py"
)
check_headers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_headers)


def test_all_sources_have_mit_header():
    assert check_headers.main(["--root", str(REPO_ROOT)]) == 0


def test_fix_adds_header(tmp_path):
    src = tmp_path / "reelforge"
    src.mkdir()
    (src / "a.py").write_text("x = 1\n")
    (src / "b.py").write_text("#!/usr/bin/env python3\nprint(1)\n")
    assert check_headers.main(["--root", str(tmp_path)]) == 1
    assert check_headers.main(["--root", str(tmp_path), "--fix"]) == 0
    assert check_headers.main(["--root", str(tmp_path)]) == 0
    assert (src / "b.py").read_text().startswith("#!/usr/bin/env python3\n# SPDX")
