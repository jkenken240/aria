"""Basic DXF reading (Stage 1): lines, polylines, arcs, points by layer;
lengths per layer, closed areas, point lists. Plus the sample DXF generator."""
from __future__ import annotations

import math
from pathlib import Path

from .calcs.common import ARIAError, Result, fmt, r3

INSUNITS = {0: ("unitless", 1.0), 1: ("in", 0.0254), 2: ("ft", 0.3048), 3: ("mi", 1609.344), 4: ("mm", 0.001),
            5: ("cm", 0.01), 6: ("m", 1.0), 7: ("km", 1000.0), 10: ("yd", 0.9144), 14: ("dm", 0.1),
            15: ("dam", 10.0), 16: ("hm", 100.0), 21: ("US survey ft", 1200 / 3937)}


def _bulge_seg(p1, p2, b):
    """Return (length, signed extra area) for a polyline segment with bulge b."""
    c = math.dist(p1, p2)
    if abs(b) < 1e-12 or c == 0:
        return c, 0.0
    theta = 4 * math.atan(b)
    r = c / (2 * math.sin(abs(theta) / 2))
    return abs(r * theta), r * r / 2 * (theta - math.sin(theta))


def _poly_measure(pts, bulges, closed):
    n = len(pts)
    segs = n if closed else n - 1
    length = 0.0
    shoelace = 0.0
    extra = 0.0
    for i in range(segs):
        p1, p2 = pts[i], pts[(i + 1) % n]
        L, a = _bulge_seg(p1, p2, bulges[i] if i < len(bulges) else 0.0)
        length += L
        extra += a
        shoelace += p1[0] * p2[1] - p2[0] * p1[1]
    area = abs(shoelace / 2 + extra) if closed else None
    return length, area


def read_dxf(path) -> dict:
    import ezdxf
    path = Path(path)
    if not path.exists():
        raise ARIAError(f"file not found: {path}")
    try:
        doc = ezdxf.readfile(str(path))
    except (IOError, ezdxf.DXFStructureError) as e:
        raise ARIAError(f"cannot read DXF: {e}")
    code = doc.header.get("$INSUNITS", 0)
    if code not in INSUNITS:
        raise ARIAError(f"unsupported drawing units ($INSUNITS = {code}); save the DXF in m, mm, ft or in")
    uname, factor = INSUNITS[code]
    res = Result("read_dxf", f"DXF summary — {path.name}")
    res.add_input("file", path.name)
    res.add_input("drawing units", uname)
    if uname == "unitless":
        res.note("Drawing has no units set ($INSUNITS = 0); values are taken as metres.")
    elif factor != 1.0:
        res.conversion(f"drawing units {uname} → m (× {factor})")
    layers: dict[str, dict] = {}
    for e in doc.modelspace():
        t = e.dxftype()
        lay = e.dxf.layer
        d = layers.setdefault(lay, {"layer": lay, "entities": {}, "length_m": 0.0, "closed": [], "points": []})
        d["entities"][t] = d["entities"].get(t, 0) + 1
        if t == "LINE":
            d["length_m"] += math.dist((e.dxf.start[0], e.dxf.start[1]), (e.dxf.end[0], e.dxf.end[1])) * factor
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points("xyb")]
            bul = [p[2] for p in e.get_points("xyb")]
            L, A = _poly_measure(pts, bul, e.closed)
            d["length_m"] += L * factor
            if A is not None:
                d["closed"].append({"area_m2": A * factor * factor, "perimeter_m": L * factor})
        elif t == "POLYLINE" and not e.is_3d_polyline and not e.is_polygon_mesh and not e.is_poly_face_mesh:
            pts = [(v.dxf.location[0], v.dxf.location[1]) for v in e.vertices]
            bul = [v.dxf.bulge for v in e.vertices]
            L, A = _poly_measure(pts, bul, e.is_closed)
            d["length_m"] += L * factor
            if A is not None:
                d["closed"].append({"area_m2": A * factor * factor, "perimeter_m": L * factor})
        elif t == "ARC":
            span = (e.dxf.end_angle - e.dxf.start_angle) % 360
            d["length_m"] += math.radians(span) * e.dxf.radius * factor
        elif t == "CIRCLE":
            d["length_m"] += 2 * math.pi * e.dxf.radius * factor
            d["closed"].append({"area_m2": math.pi * (e.dxf.radius * factor) ** 2, "perimeter_m": 2 * math.pi * e.dxf.radius * factor})
        elif t == "POINT":
            x, y = e.dxf.location[0] * factor, e.dxf.location[1] * factor
            d["points"].append({"x": r3(x), "y": r3(y)})
    if not layers:
        raise ARIAError("the DXF has no entities in model space")
    res.formula = ("Line length = √(Δx² + Δy²);  arc length = r × θ (θ from bulge: θ = 4·atan(b));  "
                   "closed area = shoelace formula + arc segment areas")
    out_layers = []
    total_closed = 0
    for lay in sorted(layers):
        d = layers[lay]
        ents = ", ".join(f"{n} {k}" for k, n in sorted(d["entities"].items()))
        info = {"layer": lay, "entities": d["entities"], "total_length_m": r3(d["length_m"]),
                "closed_count": len(d["closed"]),
                "closed_areas_m2": [r3(c["area_m2"]) for c in d["closed"]],
                "closed_total_area_m2": r3(sum(c["area_m2"] for c in d["closed"])),
                "points": d["points"]}
        out_layers.append(info)
        total_closed += len(d["closed"])
        res.step(f"{lay}: {ents}; total length {fmt(r3(d['length_m']), 3)} m"
                 + (f"; {len(d['closed'])} closed shapes, areas {', '.join(fmt(a, 3) for a in info['closed_areas_m2'])} m²" if d["closed"] else "")
                 + (f"; {len(d['points'])} points" if d["points"] else ""))
        if d["length_m"] > 0:
            res.add_output(f"{lay} total length", r3(d["length_m"]), "m")
        if d["closed"]:
            res.add_output(f"{lay} closed shapes", len(d["closed"]), "pcs")
            res.add_output(f"{lay} total area", info["closed_total_area_m2"], "m²")
        if d["points"]:
            res.add_output(f"{lay} points", len(d["points"]), "pcs")
    res.values["layers"] = out_layers
    res.values["closed_shapes"] = total_closed
    res.note("Stage 1 DXF reading is basic: LINE, LWPOLYLINE, POLYLINE (2D), ARC, CIRCLE and POINT entities in model space. "
             "Blocks, splines and 3D entities are not measured.")
    return res.build()


def make_sample_dxf(path) -> Path:
    """Create sample_data/greenfield_sample.dxf as described in SAMPLE_PROJECT.md."""
    import ezdxf
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6  # metres
    msp = doc.modelspace()
    colors = {"CL-ROAD": 1, "EDGE-PAVT": 3, "CURB": 4, "DRAIN": 5, "LOTS": 6, "POINTS": 2}
    for n, c in colors.items():
        doc.layers.add(n, color=c)
    R = 30.0
    b90 = math.tan(math.radians(90) / 4)  # bulge of a 90° counter-clockwise arc

    def road_line(offset, layer):
        # straight 100 m along +x, then a 90° left curve centred at (100, 30)
        r = R - offset
        msp.add_lwpolyline([(0, offset, 0), (100, offset, b90), (100 + r, R, 0)], format="xyb", dxfattribs={"layer": layer})

    road_line(0.0, "CL-ROAD")
    for off in (3.0, -3.0):
        road_line(off, "EDGE-PAVT")
    for off in (3.15, -3.15):
        road_line(off, "CURB")
    msp.add_line((0, -5), (50, -5), dxfattribs={"layer": "DRAIN"})
    for i in range(6):
        x0 = i * 10.0
        msp.add_lwpolyline([(x0, -10), (x0 + 10, -10), (x0 + 10, -25), (x0, -25)], close=True, dxfattribs={"layer": "LOTS"})
    total = 100 + R * math.pi / 2
    s = 0.0
    while s <= total + 1e-9:
        if s <= 100:
            x, y = s, 0.0
        else:
            a = (s - 100) / R
            x, y = 100 + R * math.sin(a), R - R * math.cos(a)
        msp.add_point((x, y), dxfattribs={"layer": "POINTS"})
        s += 20
    path = Path(path)
    doc.saveas(str(path))
    return path
