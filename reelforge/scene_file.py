# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Read, validate and normalise ReelForge scene files (format v0).

A scene file is a JSON sidecar plus an optional glTF file. ``schemas/scene-v0.schema.json``
is the single source of truth for its shape and its defaults; this module adds the rules a
JSON Schema cannot express (references, keyframe order, files on disk). The format is
described in ``docs/scene-format.md``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import struct
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from reelforge.paths import PACKAGE_DIR, project_paths

FORMAT = "reelforge-scene"
VERSION = 0
SCHEMA_PATH = PACKAGE_DIR / "schemas" / "scene-v0.schema.json"
CACHE_PREFIX = "cache:"
_EPS = 1e-6


@dataclass(frozen=True)
class Issue:
    """One validation finding. ``path`` points into the scene, e.g. ``camera.path[1].t``."""

    severity: str  # "error" or "warning"
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.severity}: {self.path or '(scene)'}: {self.message}"

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


class SceneFileError(ValueError):
    """The scene file cannot be read or is invalid. ``issues`` holds every finding."""

    def __init__(self, message: str, issues: list[Issue] | None = None):
        super().__init__(message)
        self.issues = issues or []


# --- reading -----------------------------------------------------------------------------


def _reject_constant(name: str) -> float:
    raise ValueError(f"{name} is not allowed in JSON")


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _parse_json(data: bytes) -> Any:
    return json.loads(
        data.decode("utf-8-sig"),
        parse_constant=_reject_constant,
        object_pairs_hook=_unique_keys,
    )


def read_json(path: Path) -> Any:
    """Parse strict JSON: no NaN/Infinity and no duplicate keys."""
    try:
        return _parse_json(Path(path).read_bytes())
    except OSError as exc:
        raise SceneFileError(f"cannot read {path}: {exc.strerror or exc}") from exc
    except (ValueError, RecursionError) as exc:
        raise SceneFileError(f"{path} is not valid JSON: {exc}") from exc


@lru_cache(maxsize=1)
def _schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def load_schema() -> dict[str, Any]:
    """Return a copy of the scene v0 JSON Schema."""
    return copy.deepcopy(_schema())


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(_schema())


# --- schema checks -----------------------------------------------------------------------


def _format_path(parts) -> str:
    out = ""
    for p in parts:
        if isinstance(p, int):
            out += f"[{p}]"
        else:
            out += f".{p}" if out else str(p)
    return out


def _leaf_errors(error: ValidationError) -> list[ValidationError]:
    """Turn a failed ``oneOf`` into the errors of the variant its ``type`` field selects.

    Every ``oneOf`` in the schema is a union tagged by ``type``, so the raw "not valid under
    any of the given schemas" message can always be made specific.
    """
    if error.validator != "oneOf" or not isinstance(error.instance, dict):
        return [error]
    names = [_resolve(v)["properties"]["type"]["const"] for v in error.validator_value]
    kind = error.instance.get("type")
    if kind not in names:
        what = "is missing" if "type" not in error.instance else f"{kind!r} is not known"
        error.message = f"type {what}; use one of: {', '.join(names)}"
        return [error]
    index = names.index(kind)
    out: list[ValidationError] = []
    for child in error.context:
        if child.relative_schema_path[0] == index:
            out.extend(_leaf_errors(child))
    return out


def _non_finite(value: Any, path: tuple = ()) -> list[Issue]:
    """Infinity can still arrive through ``1e999`` or a scene built in Python."""
    if isinstance(value, float) and not math.isfinite(value):
        return [Issue("error", _format_path(path), "number must be finite")]
    if isinstance(value, dict):
        return [i for k, v in value.items() for i in _non_finite(v, (*path, k))]
    if isinstance(value, list):
        return [i for n, v in enumerate(value) for i in _non_finite(v, (*path, n))]
    return []


def _schema_issues(scene: Any) -> list[Issue]:
    if not isinstance(scene, dict):
        return [Issue("error", "", "a scene file must be a JSON object")]
    # Check the envelope first: a wrong version would otherwise drown in unrelated errors.
    if scene.get("format") != FORMAT:
        return [Issue("error", "format", f'must be "{FORMAT}"')]
    version = scene.get("version")
    if isinstance(version, bool) or version != VERSION:
        return [
            Issue("error", "version", f"{version!r} is not supported; this build reads {VERSION}")
        ]
    bad_numbers = _non_finite(scene)
    if bad_numbers:
        return bad_numbers
    issues = [
        Issue("error", _format_path(leaf.absolute_path), leaf.message)
        for error in _validator().iter_errors(scene)
        for leaf in _leaf_errors(error)
    ]
    return sorted(issues, key=lambda i: (i.path, i.message))


# --- defaults ----------------------------------------------------------------------------


def _resolve(schema: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        schema = _schema()["$defs"][schema["$ref"].removeprefix("#/$defs/")]
    return schema


def _fill(schema: dict[str, Any], value: Any) -> None:
    schema = _resolve(schema)
    if "oneOf" in schema:
        for variant in map(_resolve, schema["oneOf"]):
            if variant["properties"]["type"]["const"] == value["type"]:
                _fill(variant, value)
                return
    if isinstance(value, dict):
        for key, sub in schema.get("properties", {}).items():
            if key not in value and "default" in sub:
                value[key] = copy.deepcopy(sub["default"])
            if key in value:
                _fill(sub, value[key])
    elif isinstance(value, list) and "items" in schema:
        for item in value:
            _fill(schema["items"], item)


def normalise(scene: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a valid scene with every schema default written out.

    Renderers consume this form, so defaults live in one place. The input must already have
    passed :func:`validate`.
    """
    out = copy.deepcopy(scene)
    _fill(_schema(), out)
    return out


def frame_count(scene: dict[str, Any]) -> int:
    """Number of frames in a normalised scene: duration x fps, halves rounded up, minimum 1."""
    clip = scene["clip"]
    return max(1, math.floor(clip["duration_s"] * clip["fps"] + 0.5))


# --- semantic checks ---------------------------------------------------------------------


class _Checker:
    """Rules across fields. Runs on a normalised scene that already passed the schema."""

    def __init__(self, scene: dict[str, Any]):
        self.scene = scene
        self.issues: list[Issue] = []

    def error(self, path: str, message: str) -> None:
        self.issues.append(Issue("error", path, message))

    def warn(self, path: str, message: str) -> None:
        self.issues.append(Issue("warning", path, message))

    def run(self) -> list[Issue]:
        for group in ("assets", "lights", "objects"):
            self._unique_ids(group)
        self._asset_refs()
        self._camera()
        self._lights()
        self._motion()
        return self.issues

    def _unique_ids(self, group: str) -> None:
        seen: set[str] = set()
        for n, item in enumerate(self.scene[group]):
            if item["id"] in seen:
                self.error(f"{group}[{n}].id", f"duplicate id {item['id']!r}")
            seen.add(item["id"])

    def _asset_refs(self) -> None:
        kinds = {a["id"]: a["type"] for a in self.scene["assets"]}
        used: set[str] = set()

        def ref(path: str, asset_id: str, kind: str) -> None:
            used.add(asset_id)
            if asset_id not in kinds:
                self.error(path, f"no asset with id {asset_id!r}")
            elif kinds[asset_id] != kind:
                self.error(path, f"asset {asset_id!r} is a {kinds[asset_id]}, expected {kind}")

        world = self.scene["world"]
        if world["type"] == "hdri":
            ref("world.asset", world["asset"], "hdri")
        for n, obj in enumerate(self.scene["objects"]):
            if obj["type"] == "model":
                ref(f"objects[{n}].asset", obj["asset"], "model")
            for key, value in obj.get("material", {}).items():
                if key.endswith("_texture"):
                    ref(f"objects[{n}].material.{key}", value, "texture")
        for n, asset in enumerate(self.scene["assets"]):
            if asset["id"] not in used:
                self.warn(f"assets[{n}]", f"asset {asset['id']!r} is never used")

    def _times(self, path: str, keyframes: list[dict[str, Any]]) -> None:
        duration = self.scene["clip"]["duration_s"]
        previous = -math.inf
        for n, key in enumerate(keyframes):
            if key["t"] <= previous:
                self.error(f"{path}[{n}].t", "keyframe times must increase")
            if key["t"] > duration + _EPS:
                self.warn(f"{path}[{n}].t", f"keyframe is after the end of the clip ({duration} s)")
            previous = key["t"]

    def _aim(self, path: str, item: dict[str, Any]) -> None:
        if math.dist(item["position"], item["look_at"]) < _EPS:
            self.error(f"{path}.look_at", "must be a different point from position")

    def _camera(self) -> None:
        cam = self.scene["camera"]
        if cam["clip_near_m"] >= cam["clip_far_m"]:
            self.error("camera.clip_near_m", "must be smaller than clip_far_m")
        self._times("camera.path", cam["path"])
        modes: set[str] = set()
        for n, key in enumerate(cam["path"]):
            path = f"camera.path[{n}]"
            has = [k for k in ("look_at", "rotation_deg") if k in key]
            if len(has) != 1:
                self.error(path, "needs exactly one of look_at or rotation_deg")
                continue
            modes.add(has[0])
            if has[0] == "look_at":
                self._aim(path, key)
            else:
                if "roll_deg" in key:
                    self.error(f"{path}.roll_deg", "only works with look_at; use rotation_deg")
                focus_known = "focus_distance_m" in key or "focus_distance_m" in cam
                if cam["f_stop"] is not None and not focus_known:
                    self.error(path, "f_stop with rotation_deg needs a focus_distance_m")
        if len(modes) > 1:
            self.error("camera.path", "use look_at or rotation_deg for all keyframes, not both")

    def _lights(self) -> None:
        lights = self.scene["lights"]
        for n, light in enumerate(lights):
            path = f"lights[{n}]"
            if "color" in light and "temperature_k" in light:
                self.error(path, "use color or temperature_k, not both")
            if "look_at" in light:
                self._aim(path, light)
        lit = any(li.get("power_w", li.get("irradiance_w_m2", 0)) > 0 for li in lights)
        if not lit and self.scene["world"]["strength"] == 0:
            self.warn("lights", "nothing lights the scene; the render will be black")

    def _motion(self) -> None:
        objects = {o["id"] for o in self.scene["objects"]}
        seen: set[tuple[str, str]] = set()
        for n, track in enumerate(self.scene["motion"]):
            path = f"motion[{n}]"
            has = [k for k in ("object", "node") if k in track]
            if len(has) != 1:
                self.error(path, "needs exactly one of object or node")
            else:
                target = (has[0], track[has[0]])
                if target in seen:
                    self.error(path, f"{target[0]} {target[1]!r} already has a motion track")
                seen.add(target)
                if has[0] == "object" and target[1] not in objects:
                    self.error(f"{path}.object", f"no object with id {target[1]!r}")
                if has[0] == "node" and "gltf" not in self.scene:
                    self.error(f"{path}.node", "the scene has no gltf file")
            self._times(f"{path}.keyframes", track["keyframes"])
            for k, key in enumerate(track["keyframes"]):
                if not {"position", "rotation_deg", "scale"} & key.keys():
                    self.error(f"{path}.keyframes[{k}]", "needs position, rotation_deg or scale")


# --- files on disk -----------------------------------------------------------------------


def resolve_uri(uri: str, base: Path, cache: Path | None = None) -> Path:
    """Resolve a scene URI, refusing anything that leaves the scene folder or asset cache.

    Scene files get shared, so a path in one must not reach other files on the machine.
    """
    if uri.startswith(CACHE_PREFIX):
        root = cache if cache is not None else project_paths().cache
        rel = uri.removeprefix(CACHE_PREFIX)
    else:
        root, rel = base, uri
    if not rel or ":" in rel or "\\" in rel or "\0" in rel or rel.startswith("/"):
        raise ValueError("must be a relative path with forward slashes (or cache:<path>)")
    if ".." in rel.split("/"):
        raise ValueError("must not contain '..'")
    root = Path(root).resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise ValueError("points outside its folder")
    return path


def _glb_json(data: bytes) -> bytes:
    if len(data) < 20:
        raise ValueError("file is too short to be a .glb")
    magic, version, length = struct.unpack_from("<4sII", data)
    chunk_length, chunk_type = struct.unpack_from("<I4s", data, 12)
    if magic != b"glTF" or version != 2:
        raise ValueError("not a glTF 2.0 binary file")
    if length != len(data) or chunk_type != b"JSON" or 20 + chunk_length > length:
        raise ValueError("the .glb is truncated or damaged")
    return data[20 : 20 + chunk_length]


def read_gltf(path: Path) -> dict[str, Any]:
    """Return the JSON part of a .gltf or .glb file, checking it is glTF 2.x.

    Raises ``ValueError`` if it is not, or ``OSError`` if it cannot be read.
    """
    data = Path(path).read_bytes()
    try:
        doc = _parse_json(_glb_json(data) if data[:4] == b"glTF" else data)
    except RecursionError as exc:
        raise ValueError("JSON is nested too deeply") from exc
    asset = doc.get("asset") if isinstance(doc, dict) else None
    version = asset.get("version") if isinstance(asset, dict) else None
    if not isinstance(version, str) or not version.startswith("2."):
        raise ValueError("not a glTF 2.0 file")
    return doc


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _hash_matches(path: Path, item: dict[str, Any]) -> bool:
    if "sha256" not in item:
        return True
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest() == item["sha256"]


def _gltf_link_problems(doc: dict[str, Any], folder: Path) -> list[str]:
    """Problems with the buffer and image files a glTF points to."""
    problems = []
    for group in ("buffers", "images"):
        for item in _dicts(doc.get(group)):
            uri = item.get("uri")
            if not isinstance(uri, str) or uri.startswith("data:"):
                continue
            try:
                found = resolve_uri(unquote(uri), folder).is_file()
                problem = None if found else "file not found"
            except (OSError, ValueError) as exc:
                problem = str(exc)
            if problem:
                problems.append(f"{group} entry {uri!r}: {problem}")
    return problems


def _gltf_issues(scene: dict[str, Any], base: Path, cache: Path | None) -> list[Issue]:
    def error(path: str, message: str) -> Issue:
        return Issue("error", path, message)

    ref = scene["gltf"]
    try:
        path = resolve_uri(ref["uri"], base, cache)
        if not path.is_file():
            return [error("gltf.uri", f"file not found: {ref['uri']}")]
        doc = read_gltf(path)
        issues = [] if _hash_matches(path, ref) else [error("gltf.sha256", "does not match")]
    except (OSError, ValueError) as exc:
        return [error("gltf.uri", f"{ref['uri']}: {exc}")]

    issues += [error("gltf.uri", p) for p in _gltf_link_problems(doc, path.parent)]
    names = [node.get("name") for node in _dicts(doc.get("nodes"))]
    for n, track in enumerate(scene["motion"]):
        if "node" in track and (count := names.count(track["node"])) != 1:
            what = "no node" if count == 0 else f"{count} nodes"
            issues.append(error(f"motion[{n}].node", f"{what} named {track['node']!r} in the glTF"))
    return issues


def _file_issues(scene: dict[str, Any], base: Path, cache: Path | None) -> list[Issue]:
    issues = _gltf_issues(scene, base, cache) if "gltf" in scene else []
    for n, asset in enumerate(scene["assets"]):
        where = f"assets[{n}]"
        try:
            path = resolve_uri(asset["uri"], base, cache)
            if not path.is_file():
                note = f"file not found, the fallback will be used: {asset['uri']}"
                issues.append(Issue("warning", f"{where}.uri", note))
            elif not _hash_matches(path, asset):
                issues.append(Issue("error", f"{where}.sha256", "does not match the file"))
            elif asset["type"] == "model":
                problems = _gltf_link_problems(read_gltf(path), path.parent)
                issues += [Issue("error", f"{where}.uri", p) for p in problems]
        except (OSError, ValueError) as exc:
            issues.append(Issue("error", f"{where}.uri", str(exc)))
    return issues


# --- public API --------------------------------------------------------------------------


def validate(scene: Any, base: Path | None = None, cache: Path | None = None) -> list[Issue]:
    """Return every problem found in a parsed scene.

    With ``base`` (the folder the scene file lives in) files are checked too. Later stages
    only run once the schema passes, because they rely on the shape being right.
    """
    try:
        issues = _schema_issues(scene)
        if issues:
            return issues
        full = normalise(scene)
    except RecursionError:
        return [Issue("error", "", "nested too deeply")]
    issues = _Checker(full).run()
    if base is not None:
        issues += _file_issues(full, Path(base), cache)
    return issues


def validate_file(path: Path, check_files: bool = True, cache: Path | None = None) -> list[Issue]:
    """Validate a scene file on disk. Raises :class:`SceneFileError` if it is not JSON."""
    path = Path(path)
    return validate(read_json(path), path.parent if check_files else None, cache)


def load_scene_issues(
    path: Path, check_files: bool = True, cache: Path | None = None
) -> tuple[dict[str, Any], list[Issue]]:
    """Like :func:`load_scene`, but also returns the warnings."""
    path = Path(path)
    scene = read_json(path)
    issues = validate(scene, path.parent if check_files else None, cache)
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        lines = "\n".join(f"  {i}" for i in errors)
        raise SceneFileError(f"{path} is not a valid scene file:\n{lines}", issues)
    return normalise(scene), issues


def load_scene(path: Path, check_files: bool = True, cache: Path | None = None) -> dict[str, Any]:
    """Read a scene file and return it normalised, or raise :class:`SceneFileError`."""
    return load_scene_issues(path, check_files, cache)[0]
