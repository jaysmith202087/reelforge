# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Command-line entry point: ``reelforge``."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from reelforge import __version__
from reelforge.blender import SMOKE_SCENE, BlenderError, FrameResult, FrameSettings, render_frame
from reelforge.paths import project_paths
from reelforge.scene_file import Issue, SceneFileError, validate_file
from reelforge.scene_render import render_clip, render_still
from reelforge.tools import check_tools
from reelforge.video import VideoError


def _cmd_doctor(args: argparse.Namespace) -> int:
    statuses = check_tools()
    if args.json:
        print(json.dumps([{**s.__dict__, "found": s.found} for s in statuses], indent=2))
    else:
        for s in statuses:
            mark = "MISSING" if not s.found else "PROBLEM" if s.problem else "ok"
            via = " (pip bpy, tests only)" if s.kind == "bpy" else ""
            print(f"{s.name:8} {mark:10} {s.path or ''} {s.version or ''}".rstrip() + via)
            if s.problem:
                print(f"         {s.problem}")
            if not s.ok:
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


def _cmd_validate(args: argparse.Namespace) -> int:
    report = []
    for path in args.scenes:
        try:
            issues = validate_file(path, check_files=not args.no_files)
        except SceneFileError as exc:
            issues = [Issue("error", "", str(exc))]
        failing = [i for i in issues if args.strict or i.severity == "error"]
        report.append((path, not failing, issues))
    if args.json:
        rows = [
            {"file": str(path), "valid": ok, "issues": [i.as_dict() for i in issues]}
            for path, ok, issues in report
        ]
        print(json.dumps(rows, indent=2))
    else:
        for path, ok, issues in report:
            print(f"{path}: {'ok' if ok else 'INVALID'}")
            for issue in issues:
                print(f"  {issue}")
    return 0 if all(ok for _, ok, _ in report) else 1


def _size(text: str) -> tuple[int, int]:
    try:
        w, h = (int(n) for n in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected WIDTHxHEIGHT, got {text!r}") from None
    return w, h


def _log_to_stderr(line: str) -> None:
    print(line, file=sys.stderr)


def _print_frame(result: FrameResult, samples: int) -> None:
    print(
        f"{result.path}: {result.width}x{result.height}, {samples} samples, "
        f"Blender {result.blender_version}, rendered in {result.render_seconds:.1f} s"
    )


def _default_out(scene: Path, suffix: str) -> Path:
    name = scene.name.removesuffix(".json").removesuffix(".scene")
    return project_paths().renders / f"{name}{suffix}"


def _cmd_still(args: argparse.Namespace) -> int:
    out = args.out or _default_out(args.scene, ".png")
    try:
        result = render_still(
            args.scene, out, frame=args.frame, scale=args.scale, samples=args.samples,
            timeout=args.timeout,
            on_log=_log_to_stderr if args.verbose else None,
        )  # fmt: skip
    except (BlenderError, ValueError) as exc:
        print(f"still render failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        warnings = [i.as_dict() for i in result.warnings]
        print(json.dumps({**result.frame.as_dict(), "warnings": warnings}, indent=2))
    else:
        for issue in result.warnings:
            print(issue, file=sys.stderr)
        _print_frame(result.frame, args.samples)
    return 0


def _frames(text: str) -> range:
    first, _, last = text.partition("-")
    try:
        frames = range(int(first), int(last or first) + 1)
    except ValueError:
        frames = range(0)
    if not frames:
        raise argparse.ArgumentTypeError(f"expected FIRST-LAST such as 0-23, got {text!r}")
    return frames


def _cmd_render(args: argparse.Namespace) -> int:
    out = args.out or _default_out(args.scene, ".mp4")

    def on_frame(number: int, seconds: float) -> None:
        print(f"frame {number}: {seconds:.1f} s", file=sys.stderr, flush=True)

    try:
        result = render_clip(
            args.scene, out, frames=args.frames, scale=args.scale, samples=args.samples,
            frames_dir=args.keep_frames, timeout=args.timeout, on_frame=on_frame,
            on_log=_log_to_stderr if args.verbose else None,
        )  # fmt: skip
    except (BlenderError, VideoError, OSError, ValueError) as exc:
        print(f"render failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        for issue in result.warnings:
            print(issue, file=sys.stderr)
        seq = result.sequence
        print(
            f"{result.path}: {seq.width}x{seq.height}, {len(seq.frames)} frames at "
            f"{result.fps:g} fps, {args.samples} samples, Blender {seq.blender_version}, "
            f"rendered in {seq.render_seconds:.1f} s"
        )
    return 0


def _cmd_smoke(args: argparse.Namespace) -> int:
    out = args.out or project_paths().renders / "smoke.png"
    try:
        settings = FrameSettings(*args.size, samples=args.samples)
        result = render_frame(
            SMOKE_SCENE, out, settings, timeout=args.timeout,
            on_log=_log_to_stderr if args.verbose else None,
        )  # fmt: skip
    except (BlenderError, ValueError) as exc:
        print(f"smoke render failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        _print_frame(result, settings.samples)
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
    v = sub.add_parser("validate", help="check scene files (*.scene.json)")
    v.add_argument("scenes", nargs="+", type=Path, metavar="scene.json")
    v.add_argument("--no-files", action="store_true", help="skip glTF and asset file checks")
    v.add_argument("--strict", action="store_true", help="treat warnings as errors")
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=_cmd_validate)
    st = sub.add_parser("still", help="render one frame of a scene file with Blender")
    st.add_argument("scene", type=Path, metavar="scene.json")
    st.add_argument("--out", type=Path, help="PNG to write (default: in the renders folder)")
    st.add_argument("--frame", type=int, default=0, help="frame number, counted from 0")
    st.add_argument("--scale", type=float, default=1.0, help="size relative to the clip, e.g. 0.5")
    st.add_argument("--samples", type=int, default=32)
    st.add_argument("--timeout", type=float, default=600, help="seconds before giving up")
    st.add_argument("--verbose", action="store_true", help="show Blender's own output")
    st.add_argument("--json", action="store_true")
    st.set_defaults(func=_cmd_still)
    r = sub.add_parser("render", help="render a scene file to an MP4 with Blender and ffmpeg")
    r.add_argument("scene", type=Path, metavar="scene.json")
    r.add_argument("--out", type=Path, help="MP4 to write (default: in the renders folder)")
    r.add_argument("--frames", type=_frames, metavar="FIRST-LAST", help="only part of the clip")
    r.add_argument("--scale", type=float, default=1.0, help="size relative to the clip, e.g. 0.5")
    r.add_argument("--samples", type=int, default=32)
    r.add_argument("--keep-frames", type=Path, metavar="DIR", help="keep the PNG frames here")
    r.add_argument("--timeout", type=float, help="seconds before giving up (default: no limit)")
    r.add_argument("--verbose", action="store_true", help="show Blender's own output")
    r.add_argument("--json", action="store_true")
    r.set_defaults(func=_cmd_render)
    s = sub.add_parser("smoke", help="render one small test frame to check Blender works")
    s.add_argument("--out", type=Path, help="PNG to write (default: smoke.png in renders folder)")
    s.add_argument("--size", type=_size, default=(480, 270), metavar="WxH")
    s.add_argument("--samples", type=int, default=16)
    s.add_argument("--timeout", type=float, default=300, help="seconds before giving up")
    s.add_argument("--verbose", action="store_true", help="show Blender's own output")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=_cmd_smoke)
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
