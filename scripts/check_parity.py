#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Check that the Three.js viewer frames a scene like the Blender render.

Draws the same frames of a scene file with both, the viewer in a headless Chromium, and measures
how far the outlines in one picture are from those in the other. Only framing counts: shading
differs for known reasons (docs/editor.md), so both draw the scene without its lights, sky and
materials (see ``plain``). Exits with 1 if a frame is off.

Needs Blender, ``npm install`` in ``editor/``, and Playwright with Chromium.
"""

from __future__ import annotations

import argparse
import copy
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import quote

import cv2
import numpy as np

from reelforge.blender import SCRIPTS_DIR, BlenderError, FrameSettings, find_blender, render_frame
from reelforge.paths import REPO_ROOT, project_paths
from reelforge.scene_file import frame_count, load_scene
from reelforge.scene_render import build_params
from reelforge.tools import ToolStatus

OUTLINE_SCENE = SCRIPTS_DIR / "outline_scene.py"
EDITOR = REPO_ROOT / "editor"
VITE = EDITOR / "node_modules" / "vite" / "bin" / "vite.js"
TOLERANCE = 0.05  # percent of the longer side: a quarter of a pixel at 480 pixels


class ParityError(RuntimeError):
    """The two pictures could not be made or compared."""


def picture_size(width: int, height: int, longest: int) -> tuple[int, int]:
    """The largest size up to ``longest`` with exactly the clip's shape.

    A rounded size would change the shape a little, and with it the framing.
    """
    unit = math.gcd(width, height)
    w, h = width // unit, height // unit
    n = min(unit, max(1, longest // max(w, h)))
    return w * n, h * n


# The browser shows each surface's own colour, like outline_scene.py does in Blender: this changes
# the last step of Three.js's lit materials before the page compiles them.
FLAT_SHADERS = """
window.shadedMaterials = 0;
const set = WebGL2RenderingContext.prototype.shaderSource;
WebGL2RenderingContext.prototype.shaderSource = function (shader, source) {
  const flat = source.replace(
    "gl_FragColor = vec4( outgoingLight,", "gl_FragColor = vec4( diffuseColor.rgb,");
  if (flat === source && source.includes("outgoingLight")) window.shadedMaterials++;
  return set.call(this, shader, flat);
};
"""
BACKDROP = "#ff50ff"  # unlike most materials; white is the default in glTF
COLORS = ["#802010", "#107030", "#102080", "#706010", "#601060", "#106070"]


def plain(scene: dict[str, Any]) -> dict[str, Any]:
    """The same geometry, motion and camera in even light, so that only outlines are left.

    ``scene`` must come from ``load_scene``. Materials inside glTF files stay as they are.
    """
    scene = copy.deepcopy(scene)
    scene["world"] = {"type": "color", "color": BACKDROP, "strength": 1.0}
    scene["lights"] = []
    scene["camera"]["f_stop"] = None
    for n, item in enumerate(scene["objects"]):
        if item["type"] == "primitive":
            color = COLORS[n % len(COLORS)]
            item["material"] = {"color": color, "roughness": 1.0, "metallic": 0.0}
    return scene


# --- the viewer --------------------------------------------------------------------------


def viewer_problem() -> str | None:
    """Why the viewer cannot be drawn on this machine, or None."""
    if not shutil.which("node"):
        return "Node.js was not found"
    if not VITE.is_file():
        return "the editor is not installed: run npm install in editor/"
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "Playwright is not installed: pip install playwright"
    with sync_playwright() as p:
        if not Path(p.chromium.executable_path).exists():
            return "Chromium is not installed: playwright install chromium"
    return None


class ViewerPage:
    """The built editor in a headless browser, showing the scene files in ``scenes``."""

    def __init__(self, scenes: Path, cache: Path | None = None) -> None:
        self.scenes = Path(scenes)
        self.cache = cache or project_paths().cache
        self._cleanup: list = []

    def __enter__(self) -> ViewerPage:
        try:
            self._start()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        while self._cleanup:
            self._cleanup.pop()()

    def _start(self) -> None:
        from playwright.sync_api import sync_playwright

        folder = tempfile.TemporaryDirectory(prefix="reelforge-viewer-")
        self._cleanup.append(folder.cleanup)
        node = shutil.which("node") or "node"
        built = subprocess.run(
            [node, str(VITE), "build", "--outDir", folder.name, "--logLevel", "error"],
            cwd=EDITOR, capture_output=True, text=True, timeout=300,
        )  # fmt: skip
        if built.returncode:
            raise ParityError(f"the editor does not build:\n{built.stdout}{built.stderr}")

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "REELFORGE_SCENES": str(self.scenes.resolve()),
            "REELFORGE_CACHE": str(Path(self.cache).resolve()),
        }
        server = subprocess.Popen(
            [node, str(VITE), "preview", "--host", "127.0.0.1", "--port", str(port),
             "--strictPort", "--outDir", folder.name],
            cwd=EDITOR, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip

        def stop() -> None:
            server.terminate()
            try:
                server.wait(10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()

        self._cleanup.append(stop)
        self._wait_for(server)

        playwright = sync_playwright().start()
        self._cleanup.append(playwright.stop)
        # SwiftShader draws WebGL on the CPU, so that every machine gives the same picture.
        args = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
        self._browser = playwright.chromium.launch(args=args)
        self._cleanup.append(self._browser.close)

    def _wait_for(self, server: subprocess.Popen) -> None:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 30
        while True:
            try:
                direct.open(f"{self.url}/api/scenes", timeout=5).close()
                return
            except OSError as exc:
                if server.poll() is not None or time.monotonic() > deadline:
                    raise ParityError("the editor's server did not start") from exc
                time.sleep(0.1)

    def shot(
        self, name: str, frame: int, size: tuple[int, int], scene: dict[str, Any] | None = None
    ) -> np.ndarray:
        """One frame of the scene file ``name``, relative to ``scenes``, as a BGR image
        with flat colours instead of shading.

        With ``scene`` the page gets that instead of the file's content.
        """
        from playwright.sync_api import Error

        width, height = size
        page = self._browser.new_page(
            viewport={"width": width, "height": height}, device_scale_factor=1
        )
        page.add_init_script(FLAT_SHADERS)
        address = f"/scenes/{quote(name)}"
        try:
            if scene is not None:
                page.route(f"{self.url}{address}", lambda route: route.fulfill(json=scene))
            page.goto(f"{self.url}/?scene={quote(name)}&frame={frame}")
            page.wait_for_selector(
                "#viewport[data-state=ready], #viewport[data-state=error]",
                state="attached",
                timeout=120_000,
            )
            if page.get_attribute("#viewport", "data-state") == "error":
                raise ParityError(f"the viewer refuses {name}: {page.inner_text('#messages')}")
            # Leave only the picture, which then fills the window exactly.
            page.add_style_tag(content="header, footer, #messages { display: none !important }")
            page.wait_for_function(
                "([w, h]) => { const c = document.querySelector('#viewport canvas');"
                " return c.width === w && c.height === h; }",
                arg=[width, height],
            )
            page.evaluate("() => new Promise(r => requestAnimationFrame(() => setTimeout(r, 50)))")
            if page.evaluate("window.shadedMaterials"):
                raise ParityError("FLAT_SHADERS does not fit this version of Three.js")
            png = page.screenshot()
        except Error as exc:
            raise ParityError(f"the viewer could not show {name}: {exc}") from exc
        finally:
            page.close()
        return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)


# --- the render --------------------------------------------------------------------------


def render_picture(
    scene: dict[str, Any],
    folder: Path,
    frame: int,
    size: tuple[int, int],
    *,
    samples: int = 4,
    cache: Path | None = None,
    blender: ToolStatus | None = None,
) -> np.ndarray:
    """One frame from Blender as a BGR image, with flat colours instead of shading.

    ``scene`` must come from ``load_scene`` and ``folder`` is where its file is.
    """
    # Drawn larger and then shrunk, which smooths edges after the view transform. The viewer does
    # the same, while Cycles smooths before it, and that alone moves edges by 0.3 pixels.
    large = (size[0] * OVERSIZE, size[1] * OVERSIZE)
    settings = FrameSettings(*large, samples=samples, frame=frame, seed=scene["seed"])
    with tempfile.TemporaryDirectory(prefix="reelforge-parity-") as tmp:
        params = build_params(scene, folder, Path(tmp), cache, range(frame, frame + 1))
        out = Path(tmp) / "render.png"
        render_frame(OUTLINE_SCENE, out, settings, params, blender=blender, timeout=600)
        image = cv2.imread(str(out), cv2.IMREAD_COLOR)
    return cv2.resize(image, size, interpolation=cv2.INTER_AREA)


# --- comparing ---------------------------------------------------------------------------

REACH = 8.0  # pixels: how far along its normal an edge is searched for
HALF = 3.0  # pixels: half the length of the piece of picture that is matched
STEP = 0.25
CONTRAST = 4.0  # levels (of 255) per pixel: weaker edges are ignored
MIN_EDGES = 60
TILES = 8
OVERSIZE = 4
MIN_SPREAD = 0.01  # how well edges in all places and directions must pin down the framing


@dataclass(frozen=True)
class Framing:
    """How the second picture differs from the first one, in pixels unless noted."""

    shift: tuple[float, float]  # right and down, at the picture's centre
    zoom: float  # 1.01: the second picture shows everything 1% larger
    turn_deg: float  # clockwise
    framing_error: float  # largest offset from shift, zoom and turn inside the picture
    worst_part: float  # the typical offset in the worst of TILES x TILES parts of the picture
    edges: int  # how many points on edges were found in both pictures
    found: float  # which part of the first picture's points that is
    size: tuple[int, int]

    def percent(self, pixels: float) -> float:
        return 100 * pixels / max(self.size)

    def problem(self, tolerance: float = TOLERANCE) -> str | None:
        """Why this is not the same framing, or None. ``tolerance`` is in percent of the size."""
        if self.percent(self.framing_error) > tolerance:
            return f"the framing is up to {self.framing_error:.2f} pixels off"
        if self.worst_part == math.inf:
            return "something is missing or far off in a part of the picture"
        # A small part has few edges, so noise counts for more there.
        if self.percent(self.worst_part) > 2 * tolerance:
            return f"a part of the picture is {self.worst_part:.2f} pixels off"
        return None

    def __str__(self) -> str:
        return (
            f"shift {self.shift[0]:+.2f} {self.shift[1]:+.2f} px, zoom {self.zoom:.4f}, "
            f"turn {self.turn_deg:+.3f} deg, framing within {self.framing_error:.2f} px "
            f"({self.percent(self.framing_error):.3f}%), worst part {self.worst_part:.2f} px "
            f"({self.edges} edges, {self.found:.0%} found)"
        )


def _edges(image: np.ndarray, contrast: float):
    """Points on sharp edges (x, y), unit vectors across them to the brighter side, and the colour
    channel in which each edge is strongest."""
    gx = cv2.Sobel(image, cv2.CV_32F, 1, 0, scale=1 / 8)
    gy = cv2.Sobel(image, cv2.CV_32F, 0, 1, scale=1 / 8)
    strength = np.hypot(gx, gy)
    border = int(HALF) + 2
    strong = (strength.max(2) > contrast)[border:-border, border:-border]
    y, x = np.nonzero(strong) + np.array(border)
    channel = strength[y, x].argmax(1)
    here = strength[y, x, channel]
    points = np.stack([x, y], 1).astype(np.float32)
    normals = np.stack([gx[y, x, channel], gy[y, x, channel]], 1) / here[:, None]
    # Keep only the ridge: no neighbour across the edge is stronger.
    before = _sample(strength, points - normals, channel)
    after = _sample(strength, points + normals, channel)
    ridge = (here >= before) & (here > after)
    return points[ridge], normals[ridge], channel[ridge]


def _sample(image: np.ndarray, points: np.ndarray, channel: np.ndarray) -> np.ndarray:
    """Picture values at (x, y) points, an array of shape (n, 2) or (n, m, 2), each of the n in
    its own colour channel."""
    at = (points if points.ndim == 3 else points[:, None]).astype(np.float32)
    out = np.empty(at.shape[:2], np.float32)
    for c in range(3):
        rows = np.nonzero(channel == c)[0]
        plane = np.ascontiguousarray(image[..., c])
        for part in np.array_split(rows, len(rows) // 30_000 + 1):  # cv2.remap has a size limit
            if len(part):
                x, y = at[part, :, 0], at[part, :, 1]
                out[part] = cv2.remap(
                    plane, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
                )
    return out.reshape(points.shape[:-1])


def _offsets(a, b, points, normals, channel):
    """How far along its normal each edge of ``a`` lies in ``b``, and how alike the two are."""
    half, reach = round(HALF / STEP), round(REACH / STEP)
    along = STEP * np.arange(-half - reach, half + reach + 1)
    at = points[:, None] + along[None, :, None] * normals[:, None]
    wide = _sample(b, at, channel)
    piece = _sample(a, at[:, reach : reach + 2 * half + 1], channel)
    piece = piece - piece.mean(1, keepdims=True)
    power = np.linalg.norm(piece, axis=1) + 1e-6
    piece /= power[:, None]
    score = np.empty((len(points), 2 * reach + 1), np.float32)
    for n in range(2 * reach + 1):
        other = wide[:, n : n + 2 * half + 1]
        other = other - other.mean(1, keepdims=True)
        # A much weaker edge is probably something else.
        length = np.linalg.norm(other, axis=1) + 1e-6
        score[:, n] = (piece * other).sum(1) / length * np.minimum(1, length / (0.3 * power))
    # Of equally good places the nearest is right.
    distance = STEP * np.abs(np.arange(2 * reach + 1) - reach)
    best = (score - 0.005 * distance).argmax(1)
    row = np.arange(len(points))
    inner = np.clip(best, 1, 2 * reach - 1)
    left, mid, right = (score[row, inner + d] for d in (-1, 0, 1))
    bend = left - 2 * mid + right
    fine = np.where(bend < -1e-9, 0.5 * (left - right) / np.minimum(bend, -1e-9), 0)
    fine = np.where(inner == best, np.clip(fine, -1.5, 1.5), 0)
    return STEP * (best - reach + fine), score[row, best]


def measure(a: np.ndarray, b: np.ndarray, contrast: float = CONTRAST) -> Framing:
    """Measure the framing of picture ``b`` against ``a`` (BGR, same size).

    Raises :class:`ParityError` when the pictures have too few edges to tell.
    """
    if a.shape != b.shape:
        raise ParityError(f"the pictures have different sizes: {a.shape} and {b.shape}")
    h, w = a.shape[:2]
    a, b = (cv2.GaussianBlur(i.astype(np.float32), (0, 0), 1.0) for i in (a, b))
    points, normals, channel = _edges(a, contrast)
    if len(points) < MIN_EDGES:
        raise ParityError("the picture has too few sharp edges to compare its framing")
    offsets, alike = _offsets(a, b, points, normals, channel)
    good = alike > 0.8
    found = float(good.mean())
    if good.sum() < MIN_EDGES:
        raise ParityError(f"the pictures do not match: {found:.0%} of the edges were found again")
    everywhere, all_offsets = points, np.where(good, offsets, np.inf)
    points, normals, offsets = points[good], normals[good], offsets[good]

    # An edge only shows movement across itself: normal . (shift + zoom p + turn (-y, x)) = offset.
    centre, radius = np.array([(w - 1) / 2, (h - 1) / 2]), max(w, h) / 2
    p = (points - centre) / radius
    nx, ny = normals.T
    rows = np.stack([nx, ny, nx * p[:, 0] + ny * p[:, 1], ny * p[:, 0] - nx * p[:, 1]], 1)
    if np.linalg.eigvalsh(rows.T @ rows / max(1, len(rows)))[0] < MIN_SPREAD:
        raise ParityError("the sharp edges are too alike in place or direction to compare framing")
    weight = np.ones(len(rows))
    fit = np.zeros(4)
    for _ in range(30):  # edges that do not fit, such as reflections, count less and less
        fit = np.linalg.lstsq(rows * weight[:, None] ** 0.5, offsets * weight**0.5)[0]
        rest = np.abs(offsets - rows @ fit)
        weight = 1 / (1 + (rest / 0.3) ** 2)
    sx, sy, grow, turn = (float(v) for v in fit)
    x, y = np.array([[-1, -1], [1, -1], [-1, 1], [1, 1]]).T * np.array([[w], [h]]) / (2 * radius)
    corners = np.hypot(sx + grow * x - turn * y, sy + grow * y + turn * x)
    # One wrong object hardly changes the fit, so look at each part of the picture as well.
    tile = (everywhere * TILES / (w, h)).astype(int) @ (1, TILES)
    off = np.abs(all_offsets)
    parts = [float(np.median(off[tile == n])) for n in np.unique(tile) if (tile == n).sum() >= 15]
    return Framing(
        shift=(sx, sy),
        zoom=1 + grow / radius,
        turn_deg=math.degrees(turn / radius),
        framing_error=float(corners.max()),
        worst_part=max(parts, default=0.0),
        edges=len(offsets),
        found=found,
        size=(w, h),
    )


def compare(render: np.ndarray, viewer: np.ndarray) -> Framing:
    """How the viewer's framing differs from the render's; see :func:`measure`."""
    framing = measure(render, viewer)
    back = measure(viewer, render)  # finds what only the viewer shows
    return replace(framing, worst_part=max(framing.worst_part, back.worst_part))


# --- command line ------------------------------------------------------------------------


def side_by_side(render: np.ndarray, viewer: np.ndarray) -> np.ndarray:
    """Render, viewer, and their difference made bright."""
    difference = np.clip(3.0 * cv2.absdiff(render, viewer), 0, 255).astype(np.uint8)
    return cv2.hconcat([render, viewer, difference])


def _frame_list(text: str) -> list[int]:
    try:
        return [int(n) for n in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected numbers such as 0,24, got {text!r}") from None


def check(args: argparse.Namespace) -> bool:
    path: Path = args.scene
    original = load_scene(path)
    total = frame_count(original)
    frames = args.frames or sorted({0, total // 2, total - 1})
    for frame in frames:
        if not 0 <= frame < total:
            raise ParityError(f"frame must be from 0 to {total - 1}, got {frame}")
    if problem := viewer_problem():
        raise ParityError(problem)
    blender = find_blender()
    clip, scene = original["clip"], plain(original)
    size = picture_size(clip["width"], clip["height"], args.size)
    out = args.out or project_paths().renders / "parity"
    out.mkdir(parents=True, exist_ok=True)
    same = True
    with ViewerPage(path.parent) as page:
        for frame in frames:
            viewer = page.shot(path.name, frame, size, scene)
            render = render_picture(scene, path.parent, frame, size, blender=blender)
            picture = out / f"{path.name.removesuffix('.scene.json')}-{frame:04d}.png"
            cv2.imwrite(str(picture), side_by_side(render, viewer))
            try:
                framing = compare(render, viewer)
                problem, details = framing.problem(args.tolerance), f"{framing}"
            except ParityError as exc:
                problem, details = str(exc), "not measured"
            same = same and not problem
            print(f"frame {frame}: {'DIFFERENT, ' + problem if problem else 'same framing'}")
            print(f"  {details}\n  {picture}")
    return same


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("scene", type=Path, metavar="scene.json")
    p.add_argument("--frames", type=_frame_list, help="such as 0,24 (default: 3 over the clip)")
    p.add_argument("--size", type=int, default=480, help="longest side in pixels")
    p.add_argument("--tolerance", type=float, default=TOLERANCE, help="percent of the longest side")
    p.add_argument("--out", type=Path, help="folder for pictures (default: parity in renders)")
    args = p.parse_args(argv)
    try:
        return 0 if check(args) else 1
    except (ParityError, BlenderError, OSError, ValueError) as exc:
        print(f"parity check failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
