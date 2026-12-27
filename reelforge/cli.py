# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Command-line entry point: ``reelforge``."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from reelforge import __version__
from reelforge.paths import project_paths
from reelforge.tools import check_tools


def _cmd_doctor(args: argparse.Namespace) -> int:
    statuses = check_tools()
    if args.json:
        print(json.dumps([{**s.__dict__, "found": s.found} for s in statuses], indent=2))
    else:
        for s in statuses:
            mark = "ok " if s.found else ("MISSING" if s.required else "missing (optional for now)")
            print(f"{s.name:8} {mark:10} {s.path or ''} {s.version or ''}".rstrip())
            if not s.found:
                print(f"         hint: {s.hint}")
    return 0 if all(s.ok for s in statuses) else 1


def _cmd_paths(args: argparse.Namespace) -> int:
    paths = project_paths().as_dict()
    if args.json:
        print(json.dumps(paths, indent=2))
    else:
        for k, v in paths.items():
            print(f"{k:8} {v}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reelforge", description=__doc__)
    p.add_argument("--version", action="version", version=f"reelforge {__version__}")
    sub = p.add_subparsers(dest="command")
    d = sub.add_parser("doctor", help="check that Blender and ffmpeg can be found")
    d.add_argument("--json", action="store_true")
    d.set_defaults(func=_cmd_doctor)
    pa = sub.add_parser("paths", help="show project, recipe, cache and render locations")
    pa.add_argument("--json", action="store_true")
    pa.set_defaults(func=_cmd_paths)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help(sys.stdout)
        return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
