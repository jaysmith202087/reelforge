// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/**
 * Checks a scene against `reelforge/schemas/scene-v0.schema.json` and fills in its defaults.
 *
 * The schema is the same file the Python side uses, so ranges and defaults live in one place.
 * This covers only the JSON Schema keywords that file uses; any other keyword throws, so a
 * schema change cannot be ignored by accident. Every `oneOf` in it is tagged by `type`.
 */
import schemaJson from "../../reelforge/schemas/scene-v0.schema.json";

export interface Issue {
  severity: "error" | "warning";
  /** Where in the scene, e.g. `camera.path[1].t`. */
  path: string;
  message: string;
}

type Json = unknown;
type Obj = Record<string, Json>;
type Schema = Record<string, any>;

export const sceneSchema = schemaJson as unknown as Schema;

const isObject = (v: Json): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const has = (o: object, key: string) => Object.prototype.hasOwnProperty.call(o, key);

function resolve(schema: Schema): Schema {
  while (schema.$ref) schema = sceneSchema.$defs[schema.$ref.replace("#/$defs/", "")];
  return schema;
}

function hasType(value: Json, type: string): boolean {
  switch (type) {
    case "object":
      return isObject(value);
    case "array":
      return Array.isArray(value);
    case "integer":
      return Number.isInteger(value);
    case "null":
      return value === null;
    default:
      return typeof value === type;
  }
}

/** Length in characters rather than UTF-16 units, as JSON Schema counts. */
const length = (s: string) => [...s].length;

type Check = (limit: any, value: any, schema: Schema) => string | false;

/** Each returns the problem, or false. Like JSON Schema, a check skips values of other types. */
const CHECKS: Record<string, Check> = {
  const: (c, v) => v !== c && `must be ${JSON.stringify(c)}`,
  enum: (list, v) => !list.includes(v) && `must be one of: ${list.join(", ")}`,
  minimum: (m, v) => typeof v === "number" && v < m && `must be at least ${m}`,
  maximum: (m, v) => typeof v === "number" && v > m && `must be at most ${m}`,
  exclusiveMinimum: (m, v) => typeof v === "number" && v <= m && `must be more than ${m}`,
  multipleOf: (m, v) => typeof v === "number" && v % m !== 0 && `must be a multiple of ${m}`,
  minLength: (m, v) => typeof v === "string" && length(v) < m && `is too short`,
  maxLength: (m, v) => typeof v === "string" && length(v) > m && `is longer than ${m} characters`,
  pattern: (p, v) => typeof v === "string" && !new RegExp(p, "u").test(v) && `is not allowed here`,
  minItems: (m, v) => Array.isArray(v) && v.length < m && `needs at least ${m} entries`,
  maxItems: (m, v) => Array.isArray(v) && v.length > m && `has more than ${m} entries`,
};

const HANDLED = new Set(
  ["$schema", "$id", "$defs", "title", "description", "default"].concat(
    ["type", "required", "properties", "additionalProperties", "items", "oneOf"],
  ),
);

function variant(schema: Schema, value: Obj): Schema | undefined {
  return schema.oneOf.map(resolve).find((v: Schema) => v.properties.type.const === value.type);
}

function check(schema: Schema, value: Json, path: string, issues: Issue[]): void {
  schema = resolve(schema);
  const error = (message: string, at = path) => issues.push({ severity: "error", path: at, message });
  const types: string[] = schema.type ? [schema.type].flat() : [];
  if (types.length && !types.some((t) => hasType(value, t))) {
    error(`must be of type ${types.join(" or ")}`);
    return;
  }
  if (typeof value === "number" && !Number.isFinite(value)) {
    error("number must be finite");
    return;
  }
  for (const [key, limit] of Object.entries(schema)) {
    const problem = CHECKS[key]?.(limit, value, schema);
    if (problem) error(problem);
    else if (!CHECKS[key] && !HANDLED.has(key)) throw new Error(`schema keyword ${key} is not supported`);
  }
  if (schema.oneOf) {
    const chosen = isObject(value) ? variant(schema, value) : undefined;
    if (chosen) check(chosen, value, path, issues);
    else {
      const names = schema.oneOf.map((v: Schema) => resolve(v).properties.type.const);
      error(`type is missing or not known; use one of: ${names.join(", ")}`);
    }
  }
  if (Array.isArray(value) && schema.items) {
    value.forEach((item, n) => check(schema.items, item, `${path}[${n}]`, issues));
  }
  if (isObject(value) && schema.properties) {
    for (const key of schema.required ?? []) {
      if (!has(value, key)) error(`${key} is missing`);
    }
    for (const key of Object.keys(value)) {
      const at = path ? `${path}.${key}` : key;
      if (has(schema.properties, key)) check(schema.properties[key], value[key], at, issues);
      else if (schema.additionalProperties === false) error(`unknown key ${key}`);
    }
  }
}

/** Every place where `scene` breaks the schema. */
export function schemaIssues(scene: Json): Issue[] {
  const fail = (path: string, message: string): Issue[] => [{ severity: "error", path, message }];
  if (!isObject(scene)) return fail("", "a scene file must be a JSON object");
  // Check the envelope first: a wrong version would otherwise drown in unrelated errors.
  if (scene.format !== "reelforge-scene") return fail("format", 'must be "reelforge-scene"');
  if (scene.version !== 0) return fail("version", "is not supported; this build reads 0");
  const issues: Issue[] = [];
  check(sceneSchema, scene, "", issues);
  return issues;
}

function fill(schema: Schema, value: Json): void {
  schema = resolve(schema);
  if (schema.oneOf && isObject(value)) schema = variant(schema, value) ?? schema;
  if (isObject(value)) {
    for (const [key, sub] of Object.entries<Schema>(schema.properties ?? {})) {
      if (!has(value, key) && "default" in sub) value[key] = structuredClone(sub.default);
      if (has(value, key)) fill(sub, value[key]);
    }
  } else if (Array.isArray(value) && schema.items) {
    for (const item of value) fill(schema.items, item);
  }
}

/** A copy of a valid scene with every default written out, like `scene_file.normalise`. */
export function normalise<T>(scene: T): T {
  const out = structuredClone(scene);
  fill(sceneSchema, out);
  return out;
}
