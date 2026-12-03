"""Reply schemas: builders, the schemas steps register, and the checker.

A step registers the JSON schema of its reply under a name (`register`); `ask` looks the schema up
by the step's name (or an explicit `schema=` name) and holds every reply to it.
"""

from __future__ import annotations

import json
import re


def obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


def arr(item: dict) -> dict:
    return {"type": "array", "items": item}


def enum(*values: str) -> dict:
    return {"type": "string", "enum": list(values)}


S = {"type": "string"}
B = {"type": "boolean"}
I = {"type": "integer"}

SCHEMAS: dict[str, dict] = {}


def register(name: str, schema: dict) -> dict:
    """Add a reply schema; a name may be registered once with one schema."""
    if name in SCHEMAS and SCHEMAS[name] != schema:
        raise ValueError(f"a different schema is already registered as {name!r}")
    SCHEMAS[name] = schema
    return schema


def fit_schema(value, schema: dict, at: str = "reply") -> tuple:
    """A reply as the step reads it, and where it breaks its schema, in the part of JSON Schema that
    SCHEMAS uses: objects with every key required, arrays, enums, strings, integers and booleans. A key
    the schema does not define is dropped: no step reads it, and a channel that enforces the schema
    would only have had the model write the whole answer again without it. A missing key, a wrong
    type or a value outside a closed set is an error. A reply that reached the step unchecked by its
    channel is held to the same schema as one the channel checked."""
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            return value, [f"{at} must be an object"]
        props = schema.get("properties", {})
        errors = [f"{at} lacks the key {k}" for k in schema.get("required", []) if k not in value]
        out = {}
        for k, v in value.items():
            if k in props:
                out[k], errs = fit_schema(v, props[k], f"{at}.{k}")
                errors += errs
            elif schema.get("additionalProperties") is not False:
                out[k] = v
        return out, errors
    if kind == "array":
        if not isinstance(value, list):
            return value, [f"{at} must be an array"]
        fitted = [fit_schema(v, schema.get("items", {}), f"{at}[{i}]") for i, v in enumerate(value)]
        return [v for v, _ in fitted], [e for _, errs in fitted for e in errs]
    fits = {"string": isinstance(value, str), "boolean": isinstance(value, bool),
            "integer": isinstance(value, int) and not isinstance(value, bool)}.get(kind, True)
    if not fits:
        return value, [f"{at} must be {'an' if kind == 'integer' else 'a'} {kind}"]
    if "enum" in schema and value not in schema["enum"]:
        return value, [f"{at} must be one of: {', '.join(map(repr, schema['enum']))}"]
    return value, []


def parse_json_object(text: str) -> dict:
    body = text.strip()
    body = re.sub(r"^```[a-z]*\s*", "", body)
    body = re.sub(r"\s*```$", "", body)
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("reply contains no JSON object")
    return json.loads(body[start : end + 1])
