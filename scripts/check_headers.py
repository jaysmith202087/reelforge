#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Check (or add with --fix) the MIT SPDX header on ReelForge source files."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPDX = "SPDX-License-Identifier: MIT"
COPYRIGHT = "Copyright (c) 2026 Jared Smith and ReelForge contributors"
COMMENT = {".py": "#", ".ts": "//", ".js": "//", ".mjs": "//"}
SCAN_DIRS = ["reelforge", "scripts", "tests", "editor/src", "editor/server", "editor/tests"]
SKIP_PARTS = {"node_modules", "dist", "__pycache__", ".venv"}


def source_files(root: Path = ROOT) -> list[Path]:
    files: list[Path] = []
    for d in SCAN_DIRS:
        base = root / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix in COMMENT and not SKIP_PARTS & set(p.parts):
                files.append(p)
    for extra in ("editor/vite.config.ts",):
        if (root / extra).is_file():
            files.append(root / extra)
    return files


def has_header(path: Path) -> bool:
    head = path.read_text(encoding="utf-8").splitlines()[:5]
    return any(SPDX in line for line in head)


def add_header(path: Path) -> None:
    c = COMMENT[path.suffix]
    text = path.read_text(encoding="utf-8")
    header = f"{c} {SPDX}\n{c} {COPYRIGHT}\n"
    if text.startswith("#!"):
        first, _, rest = text.partition("\n")
        path.write_text(f"{first}\n{header}{rest}", encoding="utf-8")
    else:
        path.write_text(header + text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fix", action="store_true", help="add missing headers")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args(argv)
    missing = [p for p in source_files(args.root) if not has_header(p)]
    if args.fix:
        for p in missing:
            add_header(p)
        return 0
    for p in missing:
        print(f"missing MIT header: {p.relative_to(args.root)}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
