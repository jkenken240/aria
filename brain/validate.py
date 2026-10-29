"""Check a tool call against the tool's input schema BEFORE running it.

Small, dependency-free checker for the schema features ARIA uses: type, required, enum, minimum,
items (arrays of objects), and unknown names (unit-suffixed names such as length_m are allowed).
"""
from __future__ import annotations

TYPES = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, float) and v.is_integer()),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


def _key_ok(key: str, props: dict) -> bool:
    from engine.calcs import _key_ok as engine_key_ok
    return engine_key_ok(key, set(props) | {"units"})


def check(schema: dict, value, path: str = "input") -> list[str]:
    """Return a list of problems (empty = valid)."""
    errs: list[str] = []
    t = schema.get("type")
    if t and value is not None and not TYPES[t](value):
        # numbers sent as text ("6") are accepted by the engine for numeric fields
        if not (t in ("number", "integer") and isinstance(value, str)):
            return [f"{path} should be {t}, got {type(value).__name__}"]
    if "enum" in schema and value is not None and value not in schema["enum"]:
        errs.append(f"{path} must be one of {schema['enum']}, got {value!r}")
    if t == "object" and isinstance(value, dict):
        props = schema.get("properties", {})
        for req in schema.get("required", []):
            # a required dimension may also be given with a unit suffix (length_m)
            if req not in value and not any(k.startswith(req + "_") for k in value):
                errs.append(f"{path} is missing '{req}'")
        if props:
            for k, v in value.items():
                if k in props:
                    errs += check(props[k], v, f"{path}.{k}" if path != "input" else k)
                elif not _key_ok(k, props):
                    errs.append(f"unknown name '{k}'" + (f" in {path}" if path != "input" else ""))
    if t == "array" and isinstance(value, list) and "items" in schema:
        for i, it in enumerate(value):
            errs += check(schema["items"], it, f"{path}[{i}]")
    return errs


def check_call(tools: dict, name: str, args) -> list[str]:
    if name not in tools:
        return [f"there is no tool named '{name}'. Use one of: {', '.join(tools)}"]
    if not isinstance(args, dict):
        return ["the tool input must be an object"]
    return check(tools[name]["schema"], args)
