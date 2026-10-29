"""Shared helpers: errors, rounding, result building, dimension reading."""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ROUNDING_TEXT = ("Lengths, areas, volumes and weights rounded to 3 decimals; money to 2 decimals; "
                 "ROUND_HALF_UP. Intermediate values are not rounded.")

MAX_VALUE = Decimal("1e12")

DISCLAIMER = ("ARIA is an engineering assistant. All results must be checked and approved "
              "by a licensed engineer.")


class ARIAError(ValueError):
    """Bad input. The message is shown to the user as 'error: <message>'."""

    def __str__(self) -> str:  # keep plain message
        return self.args[0] if self.args else "invalid input"


def _dec(x) -> Decimal:
    if isinstance(x, Decimal):
        return x
    if isinstance(x, float):
        return Decimal(repr(x))
    return Decimal(str(x))


def r3(x) -> float:
    """Round to 3 decimals, half up."""
    v = float(_dec(x).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))
    return 0.0 if v == 0 else v


def money(x) -> Decimal:
    """Round money to 2 decimals, half up, as Decimal."""
    return _dec(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def to_decimal(x, name: str) -> Decimal:
    if isinstance(x, bool) or x is None:
        raise ARIAError(f"{name} must be a number")
    try:
        d = _dec(x)
    except (InvalidOperation, ValueError, TypeError):
        raise ARIAError(f"{name} must be a number")
    if not d.is_finite():
        raise ARIAError(f"{name} must be a finite number")
    if abs(d) > MAX_VALUE:
        raise ARIAError(f"{name} is too large (limit {MAX_VALUE:,})")
    return d


def to_bool(x, name: str, default: bool) -> bool:
    """Strict boolean: true/false, yes/no, 1/0. Anything else is rejected."""
    if x is None:
        return default
    if isinstance(x, bool):
        return x
    if isinstance(x, (int, float)) and x in (0, 1):
        return bool(x)
    s = str(x).strip().lower()
    if s in ("true", "yes", "y", "1", "on"):
        return True
    if s in ("false", "no", "n", "0", "off"):
        return False
    raise ARIAError(f"{name} must be true or false, got '{x}'")


def norm_system(x) -> str:
    s = str(x).strip().lower()
    if s not in ("metric", "imperial"):
        raise ARIAError("units must be 'metric' or 'imperial'")
    return s


def fmt(v, d: int | None = None) -> str:
    """Format a number for display. d = fixed decimals; None = as given."""
    if isinstance(v, Decimal):
        return f"{v:,.{d if d is not None else 2}f}"
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    if d is not None:
        return f"{v:,.{d}f}"
    if float(v).is_integer():
        return f"{int(v):,}"
    return format(Decimal(repr(float(v))).normalize(), "f")


def number(inp: dict, key: str, default=None, *, minimum=None, integer=False, required=False):
    """Read a plain (unitless) number such as qty or a percentage."""
    if key not in inp or inp[key] is None:
        if required:
            raise ARIAError(f"missing {key}")
        return default
    v = inp[key]
    if isinstance(v, bool):
        raise ARIAError(f"{key} must be a number")
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ARIAError(f"{key} must be a number")
    if not math.isfinite(v):
        raise ARIAError(f"{key} must be a finite number")
    if abs(v) > MAX_VALUE:
        raise ARIAError(f"{key} is too large")
    if integer:
        if not v.is_integer():
            raise ARIAError(f"{key} must be a whole number")
        v = int(v)
    if minimum is not None and v < minimum:
        raise ARIAError(f"{key} must be at least {fmt(minimum)}")
    return v


class Result:
    def __init__(self, tool: str, title: str):
        self.tool = tool
        self.title = title
        self.formula = ""
        self.inputs: list[dict] = []
        self.outputs: list[dict] = []
        self.values: dict = {}
        self.steps: list[str] = []
        self.conversions: list[str] = []
        self.notes: list[str] = []
        self.estimate_lines: list[dict] = []
        self.units = "metric"

    def add_input(self, name, value, unit=""):
        self.inputs.append({"name": name, "value": value, "unit": unit})

    def add_output(self, name, value, unit="", key: str | None = None):
        self.outputs.append({"name": name, "value": value, "unit": unit})
        if key:
            self.values[key] = value

    def step(self, text: str):
        self.steps.append(text)

    def conversion(self, text: str):
        if text not in self.conversions:
            self.conversions.append(text)

    def note(self, text: str):
        self.notes.append(text)

    def build(self) -> dict:
        return {
            "tool": self.tool,
            "title": self.title,
            "units": self.units,
            "formula": self.formula,
            "inputs": self.inputs,
            "outputs": self.outputs,
            "values": self.values,
            "steps": self.steps,
            "conversions": self.conversions,
            "notes": self.notes,
            "rounding": ROUNDING_TEXT,
            "disclaimer": DISCLAIMER,
            "estimate_lines": self.estimate_lines,
        }


# ---------------------------------------------------------------- dimensions

def _parse_value_unit(raw, name):
    """Return (value, unit) from '150 mm', {'value':150,'unit':'mm'} or raise."""
    from .units import norm_unit
    if isinstance(raw, dict):
        if "value" not in raw:
            raise ARIAError(f"missing value for {name}")
        if not raw.get("unit"):
            raise ARIAError(f"missing unit for {name}")
        return raw["value"], norm_unit(raw["unit"])
    if isinstance(raw, str):
        s = raw.strip()
        i = 0
        while i < len(s) and (s[i].isdigit() or s[i] in "+-.,eE"):
            i += 1
        num, unit = s[:i].replace(",", ""), s[i:].strip()
        if not num:
            raise ARIAError(f"{name} must be a number with a unit, e.g. '150 mm'")
        if not unit:
            raise ARIAError(f"missing unit for {name}")
        return num, norm_unit(unit)
    raise ARIAError(f"missing unit for {name}")


def find_dim(inp: dict, name: str, kind: str = "length", aliases=()):
    """Find a dimension in input. Returns (value, unit, key) or None.

    Accepts '<name>_<unit>': number  or  '<name>': '150 mm' / {'value','unit'}.
    A bare number with no unit is rejected.
    """
    from .units import UNITS
    for nm in (name, *aliases):
        found = []
        for u, (k, _) in UNITS.items():
            if k != kind:
                continue
            key = f"{nm}_{u}"
            if key in inp and inp[key] is not None:
                found.append((inp[key], u, key))
        if nm in inp and inp[nm] is not None:
            v, u = _parse_value_unit(inp[nm], nm)
            if UNITS[u][0] != kind:
                raise ARIAError(f"{nm} needs a {kind} unit, got '{u}'")
            found.append((v, u, nm))
        if len(found) > 1:
            raise ARIAError(f"{nm} given more than once ({', '.join(f[2] for f in found)}); give it once")
        if found:
            return found[0]
    return None


def choose_system(inp: dict, found_units: list[str]) -> str:
    from .units import IMPERIAL_LENGTH, UNITS
    sys_ = inp.get("units")
    if sys_ is not None:
        return norm_system(sys_)
    imperial = [u for u in found_units if u in IMPERIAL_LENGTH or u in ("ft2", "ft3", "yd3", "yd2", "in2", "lb", "lb/ft")]
    if found_units and len(imperial) == len(found_units):
        return "imperial"
    return "metric"


def read_dim(res: Result, inp: dict, name: str, system: str, *, label: str | None = None,
             required=True, allow_zero=False, aliases=(), kind="length", default=None):
    """Read a dimension and convert it to the system base unit (m / ft, m2 / ft2 ...)."""
    from .units import convert_value, label as ulabel
    base = {"length": {"metric": "m", "imperial": "ft"},
            "area": {"metric": "m2", "imperial": "ft2"}}[kind][system]
    label = label or name
    found = find_dim(inp, name, kind, aliases)
    if found is None:
        if required:
            raise ARIAError(f"missing {label} (with unit)")
        return default
    raw, unit, key = found
    v = float(to_decimal(raw, label))
    if allow_zero:
        if v < 0:
            raise ARIAError(f"dimension must not be negative: {label} = {fmt(v)} {ulabel(unit)}")
    elif v <= 0:
        raise ARIAError(f"dimension must be greater than zero: {label} = {fmt(v)} {ulabel(unit)}")
    conv = convert_value(v, unit, base)
    res.add_input(label, v, ulabel(unit))
    if unit != base:
        res.conversion(f"{label}: {fmt(v)} {ulabel(unit)} = {fmt(conv, 4) if abs(conv) < 1 else fmt(r3(conv))} {ulabel(base)}")
    return conv


def gather_units(inp: dict, names_kinds: list[tuple[str, str]]) -> list[str]:
    out = []
    for name, kind in names_kinds:
        try:
            f = find_dim(inp, name, kind)
        except ARIAError:
            f = None
        if f:
            out.append(f[1])
    return out
