# -*- coding: utf-8 -*-
"""CAD to Elements — pure-Python 2D geometry and the mode table.

Nothing here imports clr or the Revit API, so every rule that decides WHAT gets
created (pairing parallel lines, chaining loose lines into closed outlines,
reading a column footprint, naming grids) runs and is unit-tested outside Revit
(`dev/test_cad_to_elements_geometry.py`). The Revit side
(`Snippets/_cad_revit.py`) only converts CAD geometry into these plain tuples
and turns the answers back into elements.

Units: every coordinate and length is in Revit internal feet unless a name
ends in `_mm`. What the user types and reads is in the PROJECT's length unit
(`Snippets/_units.py`); the dialog converts at the edge, so nothing here
depends on the project unit except the type names of column sizes
(`footprint_type_name`, mm or inches).

Shapes
------
segment  (x0, y0, x1, y1, layer)                    straight CAD line piece
edge     ("L", (x0, y0), (x1, y1), None)            line edge of an outline
         ("A", (x0, y0), (x1, y1), (mx, my))        arc edge, mid point on the arc
loop     [edge, ...] head-to-tail, closed
polygon  [(x, y), ...] (not repeated at the end)
"""
from __future__ import division

import math

from t3pro.Snippets import _units

MM_PER_FT = 304.8
FT_PER_MM = 1.0 / 304.8

TOL = 0.01              # ft (~3 mm): two points closer than this are the same
MERGE_TOL = 0.15        # ft (~46 mm): collinear gap / offset that still merges
PARALLEL_TOL = 0.998    # |cos| above this = parallel (~3.6 deg)
MAX_WALL_THICKNESS = 2.0  # ft (~610 mm)


def mm(value_mm):
    """Millimetres -> feet."""
    return value_mm * FT_PER_MM


def to_mm(value_ft):
    """Feet -> millimetres."""
    return value_ft * MM_PER_FT


# ═══════════════════════════════════════════════════════════════════════════
# MODE TABLE — one row per rail tile. The dialog and the XAML follow it:
# rail tile `btn_mode_<key>`, options grid `opt_<key>`.
# ═══════════════════════════════════════════════════════════════════════════

# count_kind -> header of the per-layer count column in the layer list
COUNT_HEADERS = {
    "lines": "LINES",
    "loops": "OUTLINES",
    "shapes": "SHAPES",
    "curves": "CURVES",
}

MODES = [
    dict(key="wall", title="Walls",
         desc="Trace paired parallel lines into walls; thickness comes from the line spacing.",
         verb="Create Walls", count_kind="lines", ai_label="Walls / Partitions"),
    dict(key="door", title="Doors",
         desc="Place single and double doors on existing walls from CAD door swings.",
         verb="Place Doors", count_kind="curves", ai_label="Doors / Door swings"),
    dict(key="window", title="Windows",
         desc="Place windows on existing walls from CAD window lines (skips doors & sliding panels).",
         verb="Place Windows", count_kind="curves", ai_label="Windows"),
    dict(key="floor", title="Floors",
         desc="Turn closed outlines into floors; outlines inside outlines become openings.",
         verb="Create Floors", count_kind="loops", ai_label="Floors / Slabs"),
    dict(key="ceiling", title="Ceilings",
         desc="Turn closed outlines into ceilings at a height above the level.",
         verb="Create Ceilings", count_kind="loops", ai_label="Ceilings"),
    dict(key="room", title="Rooms",
         desc="Draw room separation lines from linework and place a room in every closed outline.",
         verb="Create Rooms", count_kind="loops", ai_label="Rooms / Room boundaries / Spaces"),
    dict(key="column", title="Columns",
         desc="Place columns on closed rectangles and circles, sized and rotated to match.",
         verb="Create Columns", count_kind="shapes", ai_label="Columns"),
    dict(key="beam", title="Beams",
         desc="Trace paired parallel lines into structural beams sized from the spacing.",
         verb="Create Beams", count_kind="lines", ai_label="Structural Beams / Framing"),
    dict(key="grid", title="Grids",
         desc="Turn axis lines into grids, numbered left to right and lettered bottom to top.",
         verb="Create Grids", count_kind="lines", ai_label="Grid / Axis lines"),
    dict(key="lines", title="Lines",
         desc="Copy linework into native model lines or detail lines on a chosen line style.",
         verb="Create Lines", count_kind="curves", ai_label="Linework to keep as Revit lines"),
    dict(key="mep", title="MEP Runs",
         desc="Turn single or double lines into ducts, pipes, cable trays or conduits.",
         verb="Create Ducts", count_kind="lines", ai_label="MEP runs"),
]

MODE_KEYS = [m["key"] for m in MODES]


def mode(key):
    """The MODES row for `key` (KeyError on an unknown key)."""
    for m in MODES:
        if m["key"] == key:
            return m
    raise KeyError(key)


# width_label has no unit: the dialog adds the project unit ("WIDTH (MM)",
# "WIDTH (FT-IN)"). width / height_mm / offset are defaults kept in mm and shown
# in the project unit.
MEP_CATEGORIES = [
    dict(key="duct", label="Duct", noun="ducts", verb="Create Ducts",
         type_label="duct type", system=True, double=True, height=True,
         width_label="WIDTH / DIAMETER", width=300.0, height_mm=250.0,
         offset=2800.0, ai_label="HVAC duct lines"),
    dict(key="pipe", label="Pipe", noun="pipes", verb="Create Pipes",
         type_label="pipe type", system=True, double=False, height=False,
         width_label="DIAMETER", width=100.0, height_mm=None,
         offset=2600.0, ai_label="Plumbing / mechanical pipe lines"),
    dict(key="tray", label="Cable Tray", noun="cable trays", verb="Create Cable Trays",
         type_label="cable tray type", system=False, double=True, height=True,
         width_label="WIDTH", width=300.0, height_mm=100.0,
         offset=2700.0, ai_label="Cable tray lines"),
    dict(key="conduit", label="Conduit", noun="conduits", verb="Create Conduits",
         type_label="conduit type", system=False, double=False, height=False,
         width_label="DIAMETER", width=25.0, height_mm=None,
         offset=2700.0, ai_label="Electrical conduit lines"),
]


def mep_category(key):
    for c in MEP_CATEGORIES:
        if c["key"] == key:
            return c
    raise KeyError(key)


# ═══════════════════════════════════════════════════════════════════════════
# SMALL HELPERS
# ═══════════════════════════════════════════════════════════════════════════

def parse_number(text, default, minimum=None, maximum=None):
    """Read a number typed by the user; `default` when empty/invalid/out of range.

    Returns (value, ok). `ok` is False when the text was not usable, so the
    caller can say which field it replaced instead of silently guessing.
    """
    try:
        raw = (text or "").strip().replace(",", ".")
        if not raw:
            return default, False
        value = float(raw)
    except (TypeError, ValueError):
        return default, False
    if math.isnan(value) or math.isinf(value):
        return default, False
    if minimum is not None and value < minimum:
        return default, False
    if maximum is not None and value > maximum:
        return default, False
    return value, True


def _half_up(x):
    """round() that agrees on both engines: CPython 3 rounds a .5 tie to even,
    IronPython 2.7 away from zero (125 mm at a 50 mm step: 100 vs 150)."""
    return math.floor(x + 0.5)


def round_to(value, step):
    """Round to the nearest multiple of `step` (step <= 0 -> plain round)."""
    if not step or step <= 0:
        return int(_half_up(value))
    return int(_half_up(value / float(step)) * step)


def seg_length(s):
    return math.hypot(s[2] - s[0], s[3] - s[1])


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def beam_height_for_width(width_mm):
    """Standard beam depth (mm) for a detected beam width (mm)."""
    if width_mm <= 200:
        return 500
    if width_mm <= 300:
        return 600
    if width_mm <= 400:
        return 800
    if width_mm <= 500:
        return 1000
    return int(width_mm * 2)


# ═══════════════════════════════════════════════════════════════════════════
# COLLINEAR MERGE
# ═══════════════════════════════════════════════════════════════════════════

def merge_collinear(segs, gap_tol=MERGE_TOL, parallel_tol=None,
                    long_gap_tol=None, perp_tol=None, angle_deg=1.0):
    """Join collinear pieces that touch, overlap or leave a longitudinal gap <= long_gap_tol
    while keeping perpendicular offset <= perp_tol (~5 mm default) and angle <= angle_deg (1°).

    Longest segments are processed first to lock orientation; segments are bucketed by
    (layer, angle) for speed and never merged across different layers.
    """
    l_tol = gap_tol if long_gap_tol is None else long_gap_tol
    p_tol = mm(5) if perp_tol is None else perp_tol
    ptol = parallel_tol if parallel_tol is not None else math.cos(math.radians(angle_deg))
    bucket_step = max(float(angle_deg), 0.5)
    n_buckets = max(1, int(math.ceil(180.0 / bucket_step)))

    result = [tuple(s) for s in segs if seg_length(s) >= TOL]
    merged = True
    while merged:
        merged = False
        result.sort(key=lambda s: -seg_length(s))
        n = len(result)
        used = [False] * n
        meta = []
        buckets = {}
        for idx, (x0, y0, x1, y1, layer) in enumerate(result):
            length = math.hypot(x1 - x0, y1 - y0)
            dx, dy = (x1 - x0) / length, (y1 - y0) / length
            ang = math.degrees(math.atan2(dy, dx)) % 180.0
            b = int(ang / bucket_step) % n_buckets
            meta.append((dx, dy, length, b))
            buckets.setdefault((layer, b), []).append(idx)

        out = []
        for i in range(n):
            if used[i]:
                continue
            used[i] = True
            x0, y0, x1, y1, layer = result[i]
            dx, dy, length, bi = meta[i]
            cand_indices = []
            for db in (-1, 0, 1):
                nb = (bi + db) % n_buckets
                cand_indices.extend(buckets.get((layer, nb), ()))
            for j in cand_indices:
                if j <= i or used[j]:
                    continue
                ox0, oy0, ox1, oy1, olayer = result[j]
                if olayer != layer:
                    continue
                odx, ody, olen, _ = meta[j]
                if abs(dx * odx + dy * ody) < ptol:
                    continue
                # Both ends must sit within perp_tol of this line (blocks plaster/step merges)
                off_a = abs((ox0 - x0) * dy - (oy0 - y0) * dx)
                off_b = abs((ox1 - x0) * dy - (oy1 - y0) * dx)
                if off_a > p_tol or off_b > p_tol:
                    continue
                ta = (ox0 - x0) * dx + (oy0 - y0) * dy
                tb = (ox1 - x0) * dx + (oy1 - y0) * dy
                lo, hi = min(ta, tb), max(ta, tb)
                if lo > length + l_tol or hi < -l_tol:
                    continue            # collinear but too far apart longitudinally
                t_start, t_end = min(0.0, lo), max(length, hi)
                x0, y0 = x0 + dx * t_start, y0 + dy * t_start
                x1, y1 = x0 + dx * (t_end - t_start), y0 + dy * (t_end - t_start)
                length = t_end - t_start
                used[j] = True
                merged = True
            out.append((x0, y0, x1, y1, layer))
        result = out
    return result


# ═══════════════════════════════════════════════════════════════════════════
# PARALLEL PAIRS -> CENTERLINES (walls, beams, double-line ducts/trays)
# ═══════════════════════════════════════════════════════════════════════════

STANDARD_WALL_THICKNESSES_MM = (100, 110, 150, 200, 220, 250, 300)


def snap_thickness_mm(raw_mm, mode="standard", step_mm=10):
    """Normalize a raw CAD wall thickness (mm).

    - "standard": snap to [100, 110, 150, 200, 220, 250, 300] if within +/-15 mm,
      otherwise round to step_mm (default 10 mm).
    - "step": round to nearest multiple of step_mm.
    - "exact": round to 1 mm.
    """
    m = (mode or "standard").lower()
    if m == "exact":
        return int(round_to(raw_mm, 1))
    if m == "step":
        return int(round_to(raw_mm, max(1, int(step_mm or 10))))
    best = min(STANDARD_WALL_THICKNESSES_MM, key=lambda v: abs(raw_mm - v))
    if abs(raw_mm - best) <= 15.0:
        return int(best)
    return int(round_to(raw_mm, max(1, int(step_mm or 10))))


def find_parallel_pairs(segs, max_sep=MAX_WALL_THICKNESS, min_sep=TOL,
                        min_overlap=0.2, same_side_tol=None,
                        same_layer=False, angle_deg=1.0, max_passes=3):
    """Pair parallel lines and return their centerlines.

    Improvements over T3Lab Lite:
    - Signed side check: skips crossing pairs and only groups candidates on the SAME side.
    - Longest segments first, centerline spans INTERSECTION of extents.
    - Uncovered leftovers longer than max(min_sep, TOL) are re-paired in up to max_passes
      so stepped walls (e.g. 200 mm -> 100 mm) split cleanly.
    - Optional same_layer=True prevents pairing lines across different CAD layers.

    Returns (centerlines, unpaired) where a centerline is
    (x0, y0, x1, y1, separation_ft, layer).
    """
    if same_side_tol is None:
        same_side_tol = mm(20)
    ptol = math.cos(math.radians(angle_deg))
    min_eff = max(min_sep, TOL)
    leftover_min = max(min_sep, TOL)

    centerlines = []
    pool = [tuple(s) for s in segs if seg_length(s) >= TOL]

    for _pass in range(max(1, int(max_passes))):
        pool.sort(key=lambda s: -seg_length(s))
        n = len(pool)
        if n < 2:
            break
        paired = [False] * n
        dirs = []
        for s in pool:
            length = seg_length(s)
            if length > TOL:
                dirs.append(((s[2] - s[0]) / length, (s[3] - s[1]) / length, length))
            else:
                dirs.append((0.0, 0.0, 0.0))

        leftovers = []
        made_pair = False

        # Precompute best valid separation per segment so closest wall pairs
        # (e.g. 100 mm wall faces) win over farther plaster+opposite-face pairs (120 mm).
        order = []
        for i in range(n):
            if dirs[i][2] == 0:
                continue
            dxi, dyi, leni = dirs[i]
            sx, sy = pool[i][0], pool[i][1]
            layer_i = pool[i][4]
            best_i = None
            for j in range(n):
                if j == i or dirs[j][2] == 0:
                    continue
                if same_layer and pool[j][4] != layer_i:
                    continue
                dxj, dyj, lenj = dirs[j]
                if abs(dxi * dxj + dyi * dyj) < ptol:
                    continue
                ax, ay, bx, by = pool[j][0], pool[j][1], pool[j][2], pool[j][3]
                sa = (ax - sx) * (-dyi) + (ay - sy) * dxi
                sb = (bx - sx) * (-dyi) + (by - sy) * dxi
                if sa * sb < 0.0:
                    continue
                sep = (abs(sa) + abs(sb)) / 2.0
                if sep > max_sep or sep < min_eff:
                    continue
                ta = (ax - sx) * dxi + (ay - sy) * dyi
                tb = (bx - sx) * dxi + (by - sy) * dyi
                j_lo, j_hi = (ta, tb) if ta <= tb else (tb, ta)
                overlap = min(leni, j_hi) - max(0.0, j_lo)
                if overlap < min(leni, lenj) * min_overlap or overlap < TOL:
                    continue
                if best_i is None or sep < best_i:
                    best_i = sep
            if best_i is not None:
                order.append((round(best_i, 4), -leni, i))
        order.sort()

        for _bsep, _nlen, i in order:
            if paired[i] or dirs[i][2] == 0:
                continue
            dxi, dyi, leni = dirs[i]
            sx, sy = pool[i][0], pool[i][1]
            layer_i = pool[i][4]
            candidates = []
            for j in range(n):
                if j == i or paired[j] or dirs[j][2] == 0:
                    continue
                if same_layer and pool[j][4] != layer_i:
                    continue
                dxj, dyj, lenj = dirs[j]
                if abs(dxi * dxj + dyi * dyj) < ptol:
                    continue
                ax, ay, bx, by = pool[j][0], pool[j][1], pool[j][2], pool[j][3]
                # Signed perpendicular distance along normal (-dyi, dxi)
                sa = (ax - sx) * (-dyi) + (ay - sy) * dxi
                sb = (bx - sx) * (-dyi) + (by - sy) * dxi
                if sa * sb < 0.0:
                    continue            # crossing pair
                side = 1.0 if (sa + sb) >= 0.0 else -1.0
                sep = (abs(sa) + abs(sb)) / 2.0
                if sep > max_sep or sep < min_eff:
                    continue
                ta = (ax - sx) * dxi + (ay - sy) * dyi
                tb = (bx - sx) * dxi + (by - sy) * dyi
                j_lo, j_hi = (ta, tb) if ta <= tb else (tb, ta)
                ov_lo, ov_hi = max(0.0, j_lo), min(leni, j_hi)
                overlap = ov_hi - ov_lo
                if overlap < min(leni, lenj) * min_overlap or overlap < TOL:
                    continue
                candidates.append((sep, side, j, j_lo, j_hi, ov_lo, ov_hi))
            if not candidates:
                continue
            candidates.sort(key=lambda c: c[0])
            best_sep, best_side = candidates[0][0], candidates[0][1]
            same_side = [
                c for c in candidates
                if c[1] == best_side and abs(c[0] - best_sep) < same_side_tol
            ]

            # Centerline over INTERSECTION of segment i with its same-side partner(s)
            t0 = max(0.0, min(c[5] for c in same_side))
            t1 = min(leni, max(c[6] for c in same_side))
            if t1 - t0 < TOL:
                continue
            ox, oy = -dyi * best_sep / 2.0 * best_side, dxi * best_sep / 2.0 * best_side
            centerlines.append((sx + dxi * t0 + ox, sy + dyi * t0 + oy,
                                sx + dxi * t1 + ox, sy + dyi * t1 + oy,
                                best_sep, layer_i))
            paired[i] = True
            made_pair = True

            # Push uncovered leftovers of segment i
            if t0 > leftover_min:
                leftovers.append((sx, sy, sx + dxi * t0, sy + dyi * t0, layer_i))
            if (leni - t1) > leftover_min:
                leftovers.append((sx + dxi * t1, sy + dyi * t1,
                                  sx + dxi * leni, sy + dyi * leni, layer_i))

            # Mark partners paired and push any uncovered leftovers of each partner
            for c in same_side:
                j = c[2]
                paired[j] = True
                j_lo, j_hi, ov_lo, ov_hi = c[3], c[4], c[5], c[6]
                ax, ay, bx, by, layer_j = pool[j]
                proj_a = (ax - sx) * dxi + (ay - sy) * dyi
                proj_b = (bx - sx) * dxi + (by - sy) * dyi
                span = proj_b - proj_a
                if abs(span) > TOL:
                    if (ov_lo - j_lo) > leftover_min:
                        u0 = (j_lo - proj_a) / span
                        u1 = (ov_lo - proj_a) / span
                        leftovers.append((ax + (bx - ax) * u0, ay + (by - ay) * u0,
                                          ax + (bx - ax) * u1, ay + (by - ay) * u1, layer_j))
                    if (j_hi - ov_hi) > leftover_min:
                        u0 = (ov_hi - proj_a) / span
                        u1 = (j_hi - proj_a) / span
                        leftovers.append((ax + (bx - ax) * u0, ay + (by - ay) * u0,
                                          ax + (bx - ax) * u1, ay + (by - ay) * u1, layer_j))

        remaining = [pool[k] for k in range(n) if not paired[k]] + leftovers
        pool = remaining
        if not made_pair or not leftovers:
            break

    return centerlines, pool


def group_by_size(items, size_of, step_mm=1):
    """{rounded size in mm: [items]} — one Revit type per size."""
    groups = {}
    for it in items:
        key = round_to(to_mm(size_of(it)), step_mm)
        groups.setdefault(key, []).append(it)
    return groups


# ═══════════════════════════════════════════════════════════════════════════
# OUTLINES — chain loose edges into closed loops
# ═══════════════════════════════════════════════════════════════════════════

class _NodeIndex(object):
    """Snap points closer than `tol` to one shared node (grid hashing)."""

    def __init__(self, tol):
        self.tol = tol
        self.cells = {}
        self.points = []

    def _cell(self, p):
        return (int(math.floor(p[0] / self.tol)), int(math.floor(p[1] / self.tol)))

    def node(self, p):
        cx, cy = self._cell(p)
        for ix in (cx - 1, cx, cx + 1):
            for iy in (cy - 1, cy, cy + 1):
                for nid in self.cells.get((ix, iy), ()):
                    if _dist(self.points[nid], p) <= self.tol:
                        return nid
        nid = len(self.points)
        self.points.append((p[0], p[1]))
        self.cells.setdefault((cx, cy), []).append(nid)
        return nid


def _edge_dir_from(edge, forward):
    """Unit tangent direction of travel when leaving the edge's start (or end)."""
    kind, a, b, mid = edge
    start = a if forward else b
    if kind == "A" and mid is not None:
        cc = _circumcenter(a, mid, b)
        if cc is not None:
            cx, cy = cc
            rx, ry = start[0] - cx, start[1] - cy
            # Cross product (mid - a) x (b - a) > 0 => CCW from a -> mid -> b
            cross = (mid[0] - a[0]) * (b[1] - a[1]) - (mid[1] - a[1]) * (b[0] - a[0])
            ccw = cross > 0.0
            # Leaving `a` forward goes along arc direction; leaving `b` backward goes opposite
            use_ccw = ccw if forward else (not ccw)
            tx, ty = (-ry, rx) if use_ccw else (ry, -rx)
            length = math.hypot(tx, ty)
            if length > 1e-12:
                return tx / length, ty / length
    toward = (mid if kind == "A" else b) if forward else (mid if kind == "A" else a)
    dx, dy = toward[0] - start[0], toward[1] - start[1]
    length = math.hypot(dx, dy) or 1.0
    return dx / length, dy / length


def chain_loops(edges, tol=TOL):
    """Chain loose line/arc edges into closed loops (the faces of the drawing).

    Dangling chains are pruned first (an edge with a free end can never close).
    Every edge is then walked once in each direction, always taking the
    sharpest LEFT turn at a junction: that traces each enclosed face
    counter-clockwise, so two rooms sharing a wall line come out as two loops
    instead of one outline around both. The unbounded outside face comes out
    clockwise (negative area) and is dropped.
    Each loop's points are the shared node points, so consecutive edges meet
    exactly (Revit's CurveLoop insists on it).
    """
    index = _NodeIndex(tol)
    items = []
    seen_pairs = set()
    for e in edges:
        kind, a, b, mid = e
        if _dist(a, b) < tol:
            continue
        na, nb = index.node(a), index.node(b)
        if na == nb:
            continue
        if kind == "L":
            key = ("L", min(na, nb), max(na, nb))
            if key in seen_pairs:
                continue            # the same line drawn twice
            seen_pairs.add(key)
        elif kind == "A" and mid is not None:
            nm = (int(round(mid[0] / tol)), int(round(mid[1] / tol)))
            key = ("A", min(na, nb), max(na, nb), nm)
            if key in seen_pairs:
                continue            # the same arc drawn twice
            seen_pairs.add(key)
        items.append((kind, na, nb, mid))

    adj = {}
    for k, it in enumerate(items):
        adj.setdefault(it[1], set()).add(k)
        adj.setdefault(it[2], set()).add(k)

    alive = set(range(len(items)))
    stack = [nid for nid, ks in adj.items() if len(ks) == 1]
    while stack:
        nid = stack.pop()
        live = [k for k in adj.get(nid, ()) if k in alive]
        if len(live) != 1:
            continue
        k = live[0]
        alive.discard(k)
        other = items[k][2] if items[k][1] == nid else items[k][1]
        if len([q for q in adj[other] if q in alive]) == 1:
            stack.append(other)

    pts = index.points

    def as_edge(k, forward):
        kind, na, nb, mid = items[k]
        a, b = (pts[na], pts[nb]) if forward else (pts[nb], pts[na])
        return (kind, a, b, mid)

    def head(half):
        k, forward = half
        return items[k][2] if forward else items[k][1]

    def next_half(half):
        """Outgoing half-edge at the head of `half` with the sharpest left turn."""
        k, forward = half
        ix, iy = _edge_dir_from(as_edge(k, forward), False)
        in_dx, in_dy = -ix, -iy                 # direction of travel on arrival
        node = head(half)
        best, best_turn = None, None
        for q in adj.get(node, ()):
            if q not in alive:
                continue
            q_forward = items[q][1] == node
            if q == k and q_forward != forward:
                continue                        # never straight back on itself
            ox, oy = _edge_dir_from(as_edge(q, q_forward), True)
            turn = math.atan2(in_dx * oy - in_dy * ox, in_dx * ox + in_dy * oy)
            if turn >= math.pi - 1e-9:
                turn = -math.pi                 # a U-turn is the last resort
            if best_turn is None or turn > best_turn:
                best, best_turn = (q, q_forward), turn
        return best

    loops = []
    visited = set()
    for k in sorted(alive):
        for forward in (True, False):
            start = (k, forward)
            if start in visited:
                continue
            face = []
            half = start
            for _ in range(2 * len(items) + 2):
                if half is None or half in visited:
                    break
                visited.add(half)
                face.append(half)
                half = next_half(half)
            if half != start or not face:
                continue
            kinds = [items[q][0] for q, _f in face]
            if len(face) < 3 and "A" not in kinds:
                continue
            loop = [as_edge(q, f) for q, f in face]
            if polygon_area(loop_polygon(loop)) > tol * tol:
                loops.append(loop)
    return loops


def loop_from_polygon(points):
    """Closed polygon -> loop of line edges (repeated end point dropped)."""
    pts = [tuple(p[:2]) for p in points]
    if len(pts) > 1 and _dist(pts[0], pts[-1]) < TOL:
        pts = pts[:-1]
    clean = []
    for p in pts:
        if not clean or _dist(clean[-1], p) >= TOL:
            clean.append(p)
    if len(clean) > 2 and _dist(clean[0], clean[-1]) < TOL:
        clean.pop()
    if len(clean) < 3:
        return None
    return [("L", clean[i], clean[(i + 1) % len(clean)], None) for i in range(len(clean))]


def loop_from_circle(cx, cy, r):
    """Full circle -> two half-arc edges (a CurveLoop cannot hold a closed arc)."""
    a, b = (cx + r, cy), (cx - r, cy)
    return [("A", a, b, (cx, cy + r)), ("A", b, a, (cx, cy - r))]


def reverse_loop(loop):
    """Same loop walked the other way (arc mid points stay on the arc)."""
    return [(kind, b, a, mid) for kind, a, b, mid in reversed(loop)]


def orient_loop(loop, ccw=True):
    """Outer profiles counter-clockwise, openings clockwise."""
    area = polygon_area(loop_polygon(loop))
    if (area > 0) != bool(ccw):
        return reverse_loop(loop)
    return loop


def centerline_rect(x0, y0, x1, y1, half_width):
    """Rectangle polygon around a centerline (wall/beam footprint)."""
    length = math.hypot(x1 - x0, y1 - y0)
    if length < TOL or half_width <= 0:
        return None
    nx, ny = -(y1 - y0) / length * half_width, (x1 - x0) / length * half_width
    return [(x0 - nx, y0 - ny), (x1 - nx, y1 - ny), (x1 + nx, y1 + ny), (x0 + nx, y0 + ny)]


def loop_polygon(loop, arc_steps=8):
    """Polygon approximation of a loop (arcs sampled) for area/containment."""
    poly = []
    for kind, a, b, mid in loop:
        poly.append(a)
        if kind == "A" and mid is not None:
            poly.extend(_arc_samples(a, b, mid, arc_steps))
    return poly


def _arc_samples(a, b, mid, steps):
    """Points strictly between a and b along the circle through a, mid, b."""
    c = _circumcenter(a, mid, b)
    if c is None:
        return [mid]
    r = _dist(c, a)
    ang_a = math.atan2(a[1] - c[1], a[0] - c[0])
    ang_m = math.atan2(mid[1] - c[1], mid[0] - c[0])
    ang_b = math.atan2(b[1] - c[1], b[0] - c[0])
    sweep = (ang_b - ang_a) % (2 * math.pi)
    if (ang_m - ang_a) % (2 * math.pi) > sweep:
        sweep -= 2 * math.pi          # the arc runs clockwise
    return [(c[0] + r * math.cos(ang_a + sweep * k / steps),
             c[1] + r * math.sin(ang_a + sweep * k / steps)) for k in range(1, steps)]


def _circumcenter(a, b, c):
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-12:
        return None
    a2, b2, c2 = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, c[0] ** 2 + c[1] ** 2
    ux = (a2 * (b[1] - c[1]) + b2 * (c[1] - a[1]) + c2 * (a[1] - b[1])) / d
    uy = (a2 * (c[0] - b[0]) + b2 * (a[0] - c[0]) + c2 * (b[0] - a[0])) / d
    return (ux, uy)


# ═══════════════════════════════════════════════════════════════════════════
# POLYGONS
# ═══════════════════════════════════════════════════════════════════════════

def polygon_area(poly):
    """Signed area (counter-clockwise > 0)."""
    s = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def polygon_centroid(poly):
    a = polygon_area(poly)
    if abs(a) < 1e-12:
        n = float(len(poly)) or 1.0
        return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)
    cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    return (cx / (6 * a), cy / (6 * a))


def point_in_polygon(pt, poly):
    """Even-odd ray cast. Points exactly on the boundary may go either way."""
    x, y = pt
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            x_cross = xi + (y - yi) * (xj - xi) / (yj - yi)
            if x < x_cross:
                inside = not inside
        j = i
    return inside


def _bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def interior_point(poly, holes=()):
    """A point strictly inside `poly` and outside every hole, or None.

    The centroid when it qualifies (convex rooms); otherwise the middle of the
    widest inside span on a few horizontal scan lines (L/U-shaped rooms).
    """
    if len(poly) < 3:
        return None

    def ok(p):
        return point_in_polygon(p, poly) and not any(point_in_polygon(p, h) for h in holes)

    c = polygon_centroid(poly)
    if ok(c):
        return c
    x_min, y_min, x_max, y_max = _bbox(poly)
    rings = [poly] + list(holes)
    best, best_w = None, 0.0
    for frac in (0.5, 0.25, 0.75, 0.375, 0.625, 0.125, 0.875):
        y = y_min + (y_max - y_min) * frac
        xs = []
        for ring in rings:
            n = len(ring)
            for i in range(n):
                (xa, ya), (xb, yb) = ring[i], ring[(i + 1) % n]
                if (ya > y) != (yb > y):
                    xs.append(xa + (y - ya) * (xb - xa) / (yb - ya))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            w = xs[k + 1] - xs[k]
            p = ((xs[k] + xs[k + 1]) / 2.0, y)
            if w > best_w and ok(p):
                best, best_w = p, w
    return best


def _parents(polys):
    """(areas, order, parent) — parent[i] = smallest polygon containing i, or None."""
    n = len(polys)
    areas = [abs(polygon_area(p)) for p in polys]
    boxes = [_bbox(p) if p else (0, 0, 0, 0) for p in polys]
    order = sorted(range(n), key=lambda i: -areas[i])
    parent = {}
    for pos, i in enumerate(order):
        probe = interior_point(polys[i]) if areas[i] > 1e-9 else None
        parent[i] = None
        if probe is None:
            continue
        for j in reversed(order[:pos]):        # smallest larger polygon first
            if areas[j] <= areas[i]:
                continue
            bx = boxes[j]
            if not (bx[0] <= probe[0] <= bx[2] and bx[1] <= probe[1] <= bx[3]):
                continue
            if point_in_polygon(probe, polys[j]):
                parent[i] = j
                break
    return areas, order, parent


def nest_loops(polys):
    """Group polygons into (outer_index, [hole_indices]).

    Even nesting depth = an outline, odd depth = an opening in the outline that
    directly contains it. An island inside an opening is an outline again.
    """
    areas, order, parent = _parents(polys)

    def depth(i):
        d = 0
        while parent.get(i) is not None:
            i = parent[i]
            d += 1
        return d

    groups = {}
    for i in order:
        if areas[i] <= 1e-9:
            continue
        if depth(i) % 2 == 0:
            groups.setdefault(i, [])
    for i in order:
        if areas[i] <= 1e-9:
            continue
        if depth(i) % 2 == 1 and parent[i] in groups:
            groups[parent[i]].append(i)
    return [(i, groups[i]) for i in order if i in groups]


def room_points(polys, min_area=None, min_width=None):
    """One room point per enclosed outline: (points, too_small_count).

    Unlike floors, an outline inside another outline is a room of its own (an
    office inside a hall); the inner outline is only cut out of its parent so
    the parent's point never lands in the child. Outlines smaller than
    `min_area` or narrower than `min_width` (2*area/perimeter — the strip
    between the two face lines of a wall) are skipped.
    """
    if min_area is None:
        min_area = 1.0 / (0.3048 ** 2)          # 1 m2
    if min_width is None:
        min_width = mm(500)
    areas, order, parent = _parents(polys)
    children = {}
    for i in order:
        if parent.get(i) is not None:
            children.setdefault(parent[i], []).append(i)
    points, small = [], 0
    for i in order:
        poly = polys[i]
        perim = sum(_dist(poly[k], poly[(k + 1) % len(poly)]) for k in range(len(poly))) or 1.0
        if areas[i] < min_area or 2.0 * areas[i] / perim < min_width:
            small += 1
            continue
        pt = interior_point(poly, [polys[c] for c in children.get(i, [])])
        if pt is not None:
            points.append(pt)
    return points, small


def dedupe_polygons(polys, tol=TOL * 5):
    """Indices of polygons left after dropping copies (same area and centroid)."""
    kept = []
    sigs = []
    for i, p in enumerate(polys):
        a = abs(polygon_area(p))
        c = polygon_centroid(p)
        dup = False
        for (ka, kc) in sigs:
            if abs(ka - a) <= max(1e-6, 0.01 * max(ka, a)) and _dist(kc, c) <= tol:
                dup = True
                break
        if not dup:
            kept.append(i)
            sigs.append((a, c))
    return kept


# ═══════════════════════════════════════════════════════════════════════════
# COLUMN FOOTPRINTS
# ═══════════════════════════════════════════════════════════════════════════

def _simplify(poly, tol=TOL):
    """Drop repeated and collinear vertices."""
    pts = []
    for p in poly:
        if not pts or _dist(pts[-1], p) >= tol:
            pts.append(p)
    if len(pts) > 1 and _dist(pts[0], pts[-1]) < tol:
        pts.pop()
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(len(pts)):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if abs(cross) <= tol * max(_dist(a, b), _dist(b, c), tol):
                pts.pop(i)
                changed = True
                break
    return pts


def rectangle_footprint(poly, angle_tol=0.02, side_tol=0.02):
    """Read a rectangle: dict(shape, cx, cy, width, depth, angle) or None.

    `angle` (radians) is the rotation of the `width` side, normalised to
    (-45deg, 45deg] so an axis-aligned column needs no rotation and its width
    is its X extent.
    """
    pts = _simplify(poly)
    if len(pts) != 4:
        return None
    sides = []
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        length = _dist(a, b)
        if length < TOL:
            return None
        sides.append(((b[0] - a[0]) / length, (b[1] - a[1]) / length, length))
    for i in range(4):
        d0, d1 = sides[i], sides[(i + 1) % 4]
        if abs(d0[0] * d1[0] + d0[1] * d1[1]) > angle_tol:
            return None
    if abs(sides[0][2] - sides[2][2]) > side_tol * max(sides[0][2], sides[2][2]) or \
            abs(sides[1][2] - sides[3][2]) > side_tol * max(sides[1][2], sides[3][2]):
        return None
    width, depth = sides[0][2], sides[1][2]
    angle = math.atan2(sides[0][1], sides[0][0])
    # fold into (-90, 90] then into (-45, 45] swapping width/depth
    while angle <= -math.pi / 2:
        angle += math.pi
    while angle > math.pi / 2:
        angle -= math.pi
    if angle > math.pi / 4 + 1e-9:
        angle -= math.pi / 2
        width, depth = depth, width
    elif angle <= -math.pi / 4 + 1e-9:
        angle += math.pi / 2
        width, depth = depth, width
    cx = sum(p[0] for p in pts) / 4.0
    cy = sum(p[1] for p in pts) / 4.0
    return dict(shape="rect", cx=cx, cy=cy, width=width, depth=depth, angle=angle)


def circle_footprint(cx, cy, r):
    return dict(shape="round", cx=cx, cy=cy, width=2 * r, depth=2 * r, angle=0.0)


FOOTPRINT_MIN_MM = 100.0     # smallest column read from a closed shape
FOOTPRINT_MAX_MM = 3000.0    # largest


def filter_footprints(footprints, min_mm=FOOTPRINT_MIN_MM, max_mm=FOOTPRINT_MAX_MM,
                      center_tol=None, keep_mode="largest"):
    """Drop shapes outside the size window and keep one shape per centre.

    keep_mode="largest" (default) keeps the outer footprint;
    keep_mode="smallest" keeps the inner structural core (drops plaster wrap).
    """
    if center_tol is None:
        center_tol = mm(25)
    sized = [f for f in footprints
             if min_mm <= to_mm(min(f["width"], f["depth"]))
             and to_mm(max(f["width"], f["depth"])) <= max_mm]
    if (keep_mode or "largest").lower() == "smallest":
        sized.sort(key=lambda f: f["width"] * f["depth"])
    else:
        sized.sort(key=lambda f: -(f["width"] * f["depth"]))
    kept = []
    for f in sized:
        if any(_dist((f["cx"], f["cy"]), (k["cx"], k["cy"])) <= center_tol for k in kept):
            continue
        kept.append(f)
    return kept


def snap(value_ft, step_ft):
    """`value_ft` rounded to the nearest multiple of `step_ft` (both in feet;
    a step <= 0 leaves it as is). Unlike `round_to` it never truncates to a
    whole mm, so a 1/2" step keeps a 16" column at exactly 16"."""
    if not step_ft or step_ft <= 0:
        return value_ft
    return _half_up(value_ft / step_ft) * step_ft


def footprint_size(fp, step_ft):
    """(width_ft, depth_ft) of a footprint rounded to the size step (feet)."""
    return snap(fp["width"], step_ft), snap(fp["depth"], step_ft)


def footprint_type_name(fp, step_ft, size_unit=None):
    """Type name for a footprint size, written in `size_unit` (a
    `_units.LengthUnit`; mm when None): '400x600mm' / 'D500mm' in mm,
    '16"x24"' / 'D18"' in inches. `step_ft` is the size rounding in feet."""
    unit = size_unit or _units.MILLIMETERS
    tag = unit.tag if unit.style == "decimal" else ""
    w, d = footprint_size(fp, step_ft)
    if fp["shape"] == "round":
        return "D{}{}".format(unit.text(w), tag)
    return "{}x{}{}".format(unit.text(w), unit.text(d), tag)


# ═══════════════════════════════════════════════════════════════════════════
# GRIDS
# ═══════════════════════════════════════════════════════════════════════════

def collapse_axis_lines(segs, min_len=0.0, angle_tol=math.radians(0.5), offset_tol=TOL * 3):
    """One line per CAD axis: collinear pieces (dashed axes) become one line
    spanning their union. Returns [(x0, y0, x1, y1)]."""
    groups = []          # [theta, dx, dy, offset, t_min, t_max]
    for s in segs:
        length = seg_length(s)
        if length < TOL:
            continue
        theta = math.atan2(s[3] - s[1], s[2] - s[0]) % math.pi
        if theta >= math.pi - angle_tol:
            theta = 0.0
        hit = None
        for g in groups:
            diff = abs(theta - g[0])
            diff = min(diff, math.pi - diff)
            if diff > angle_tol:
                continue
            dx, dy = g[1], g[2]
            off0 = s[1] * dx - s[0] * dy
            off1 = s[3] * dx - s[2] * dy
            if abs(off0 - g[3]) <= offset_tol and abs(off1 - g[3]) <= offset_tol:
                hit = g
                break
        if hit is None:
            dx, dy = math.cos(theta), math.sin(theta)
            hit = [theta, dx, dy, s[1] * dx - s[0] * dy, float("inf"), float("-inf")]
            groups.append(hit)
        dx, dy = hit[1], hit[2]
        for (x, y) in ((s[0], s[1]), (s[2], s[3])):
            t = x * dx + y * dy
            hit[4] = min(hit[4], t)
            hit[5] = max(hit[5], t)
    out = []
    for theta, dx, dy, off, t0, t1 in groups:
        if t1 - t0 < max(min_len, TOL):
            continue
        # point on the line: t*d + off*n where n = (-dy, dx)
        nx, ny = -dy, dx
        out.append((t0 * dx + off * nx, t0 * dy + off * ny,
                    t1 * dx + off * nx, t1 * dy + off * ny))
    return out


_LETTERS = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in "IO"]


def grid_letter(index):
    """0 -> A ... 23 -> Z, 24 -> AA (I and O skipped: they read as 1 and 0)."""
    name = ""
    index += 1
    while index > 0:
        index, rem = divmod(index - 1, len(_LETTERS))
        name = _LETTERS[rem] + name
    return name


def letter_index(text):
    """Inverse of grid_letter; 0 for anything that is not a grid letter."""
    text = (text or "").strip().upper()
    if not text or any(c not in _LETTERS for c in text):
        return 0
    n = 0
    for c in text:
        n = n * len(_LETTERS) + _LETTERS.index(c) + 1
    return n - 1


def name_grids(lines, start_number=1, start_letter="A"):
    """Names for axis lines: steep lines get numbers left->right, flat lines
    get letters bottom->top. Returns a list aligned with `lines`."""
    steep, flat = [], []
    for i, (x0, y0, x1, y1) in enumerate(lines):
        theta = math.atan2(y1 - y0, x1 - x0) % math.pi
        mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if math.pi / 4 < theta < 3 * math.pi / 4:
            steep.append((mx, my, i))
        else:
            flat.append((my, mx, i))
    names = [None] * len(lines)
    for k, (_mx, _my, i) in enumerate(sorted(steep)):
        names[i] = str(int(start_number) + k)
    first = letter_index(start_letter)
    for k, (_my, _mx, i) in enumerate(sorted(flat)):
        names[i] = grid_letter(first + k)
    return names


def extend_line(x0, y0, x1, y1, ext):
    length = math.hypot(x1 - x0, y1 - y0)
    if length < TOL or not ext:
        return (x0, y0, x1, y1)
    dx, dy = (x1 - x0) / length, (y1 - y0) / length
    return (x0 - dx * ext, y0 - dy * ext, x1 + dx * ext, y1 + dy * ext)


def same_axis(a, b, angle_tol=math.radians(0.5), offset_tol=TOL * 3):
    """True when two lines lie on the same infinite axis (grid already there)."""
    ta = math.atan2(a[3] - a[1], a[2] - a[0]) % math.pi
    tb = math.atan2(b[3] - b[1], b[2] - b[0]) % math.pi
    diff = abs(ta - tb)
    if min(diff, math.pi - diff) > angle_tol:
        return False
    dx, dy = math.cos(ta), math.sin(ta)
    off_a = a[1] * dx - a[0] * dy
    return (abs(b[1] * dx - b[0] * dy - off_a) <= offset_tol and
            abs(b[3] * dx - b[2] * dy - off_a) <= offset_tol)


# ═══════════════════════════════════════════════════════════════════════════
# JOIN WALL (gaps & in-gap CAD layers, pure Python)
# ═══════════════════════════════════════════════════════════════════════════

def _edges_hit_gap(p1, p2, wall_width, edges):
    """True if at least one CAD edge (door arc, window/frame/column line) sits in gap p1..p2."""
    if not edges:
        return False
    dx_raw, dy_raw = p2[0] - p1[0], p2[1] - p1[1]
    L = math.hypot(dx_raw, dy_raw)
    if L < TOL:
        return False
    dx, dy = dx_raw / L, dy_raw / L
    nx, ny = -dy, dx
    hw = float(wall_width or 0.0) / 2.0
    arc_perp_max = hw + mm(250)
    arc_r_min = mm(300)
    arc_r_max = max(L * 1.35, mm(1600))
    line_perp_max = hw + mm(150)
    line_len_max = L + mm(800)
    end_margin = mm(20)
    min_line_ov = min(L * 0.4, mm(300))

    for edge in edges:
        kind, a, b, mid = edge
        if kind == "A":
            r = None
            if mid is not None:
                cc = _circumcenter(a, mid, b)
                if cc is not None:
                    r = _dist(cc, a)
            if r is None:
                r = _dist(a, b)
            if r < arc_r_min or r > arc_r_max:
                continue
            pts = (a, b, mid) if mid is not None else (a, b)
            for pt in pts:
                vx, vy = pt[0] - p1[0], pt[1] - p1[1]
                t = vx * dx + vy * dy
                d = abs(vx * nx + vy * ny)
                if -mm(200) <= t <= L + mm(200) and d <= arc_perp_max:
                    return True
        else:
            elen = _dist(a, b)
            if elen > line_len_max:
                continue
            va_x, va_y = a[0] - p1[0], a[1] - p1[1]
            vb_x, vb_y = b[0] - p1[0], b[1] - p1[1]
            ta, da = va_x * dx + va_y * dy, abs(va_x * nx + va_y * ny)
            tb, db = vb_x * dx + vb_y * dy, abs(vb_x * nx + vb_y * ny)
            tm, dm = 0.5 * (ta + tb), abs((0.5 * (va_x + vb_x)) * nx + (0.5 * (va_y + vb_y)) * ny)
            for t, d in ((ta, da), (tb, db), (tm, dm)):
                if end_margin <= t <= L - end_margin and d <= line_perp_max:
                    return True
            if da <= line_perp_max and db <= line_perp_max:
                lo, hi = (ta, tb) if ta <= tb else (tb, ta)
                ov = min(L, hi) - max(0.0, lo)
                if ov >= min_line_ov:
                    return True
    return False


def _point_to_seg_dist(px, py, x0, y0, x1, y1):
    vx, vy = x1 - x0, y1 - y0
    l2 = vx * vx + vy * vy
    if l2 <= 1e-12:
        return math.hypot(px - x0, py - y0)
    t = max(0.0, min(1.0, ((px - x0) * vx + (py - y0) * vy) / l2))
    return math.hypot(px - (x0 + t * vx), py - (y0 + t * vy))


def find_wall_gap_candidates(walls_data, min_gap=None, max_gap=None, perp_tol=None,
                             extend_corners=True):
    """Find inline (collinear) and corner/T-junction wall gap candidates.

    walls_data: list of dicts {id, x0, y0, x1, y1, width, type_id, level_id,
                               base_offset, top_level_id, height, has_inserts}.
    """
    min_g = mm(450) if min_gap is None else min_gap
    max_g = mm(2500) if max_gap is None else max_gap
    p_tol = mm(20) if perp_tol is None else perp_tol
    cos_tol = math.cos(math.radians(1.5))

    walls = []
    for w in walls_data:
        length = math.hypot(w["x1"] - w["x0"], w["y1"] - w["y0"])
        if length < TOL:
            continue
        dx, dy = (w["x1"] - w["x0"]) / length, (w["y1"] - w["y0"]) / length
        walls.append((w, dx, dy, length))

    # 1. Inline collinear gaps
    inline_gaps = []
    n = len(walls)
    # Build collinear compatible groups
    parent = list(range(n))

    def _find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a, b):
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        wi, dxi, dyi, _ = walls[i]
        nxi, nyi = -dyi, dxi
        for j in range(i + 1, n):
            wj, dxj, dyj, _ = walls[j]
            if wi["level_id"] != wj["level_id"]:
                continue
            if wi["type_id"] != wj["type_id"] or wi.get("top_level_id") != wj.get("top_level_id"):
                continue
            if abs((wi.get("base_offset") or 0.0) - (wj.get("base_offset") or 0.0)) > mm(5):
                continue
            if abs((wi.get("height") or 0.0) - (wj.get("height") or 0.0)) > mm(10):
                continue
            if abs(dxi * dxj + dyi * dyj) < cos_tol:
                continue
            off0 = abs((wj["x0"] - wi["x0"]) * nxi + (wj["y0"] - wi["y0"]) * nyi)
            off1 = abs((wj["x1"] - wi["x0"]) * nxi + (wj["y1"] - wi["y0"]) * nyi)
            if off0 <= p_tol and off1 <= p_tol:
                _union(i, j)

    groups = {}
    for i in range(n):
        groups.setdefault(_find(i), []).append(i)

    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        # Lock axis along longest wall in group
        rep = max(idxs, key=lambda idx: walls[idx][3])
        wref, dx, dy, _ = walls[rep]
        ox, oy = wref["x0"], wref["y0"]
        ordered = []
        for idx in idxs:
            w = walls[idx][0]
            t0 = (w["x0"] - ox) * dx + (w["y0"] - oy) * dy
            t1 = (w["x1"] - ox) * dx + (w["y1"] - oy) * dy
            if t0 <= t1:
                ordered.append((t0, t1, 0, 1, w))
            else:
                ordered.append((t1, t0, 1, 0, w))
        ordered.sort(key=lambda item: (item[0], item[1]))
        for k in range(len(ordered) - 1):
            a_lo, a_hi, a_s, a_e, wa = ordered[k]
            b_lo, b_hi, b_s, b_e, wb = ordered[k + 1]
            gap = b_lo - a_hi
            if min_g <= gap <= max_g:
                p1 = (wa["x1"], wa["y1"]) if a_e == 1 else (wa["x0"], wa["y0"])
                p2 = (wb["x0"], wb["y0"]) if b_s == 0 else (wb["x1"], wb["y1"])
                inline_gaps.append({
                    "a_id": wa["id"],
                    "b_id": wb["id"],
                    "a_end": a_e,
                    "b_end": b_s,
                    "p1": p1,
                    "p2": p2,
                    "gap": gap,
                    "width": max(wa.get("width") or 0.0, wb.get("width") or 0.0),
                    "axis_dx": dx,
                    "axis_dy": dy,
                })

    # 2. Corner / T-junction gaps
    corner_gaps = []
    if extend_corners:
        for i in range(n):
            wa, dxi, dyi, leni = walls[i]
            wa_w = wa.get("width") or 0.0
            for end_idx, (px, py, rdx, rdy) in (
                (0, (wa["x0"], wa["y0"], -dxi, -dyi)),
                (1, (wa["x1"], wa["y1"], dxi, dyi)),
            ):
                # Check if endpoint is already touching another same-level wall
                is_free = True
                for j in range(n):
                    if j == i:
                        continue
                    wb = walls[j][0]
                    if wb["level_id"] != wa["level_id"]:
                        continue
                    touch_tol = max(wa_w, wb.get("width") or 0.0) / 2.0 + mm(30)
                    if _point_to_seg_dist(px, py, wb["x0"], wb["y0"], wb["x1"], wb["y1"]) <= touch_tol:
                        is_free = False
                        break
                if not is_free:
                    continue

                best_hit = None
                for j in range(n):
                    if j == i:
                        continue
                    wb, dxj, dyj, lenj = walls[j]
                    if wb["level_id"] != wa["level_id"]:
                        continue
                    if abs(rdx * dxj + rdy * dyj) >= 0.5:
                        continue
                    # Ray P + s*R = Q + u*D -> 2x2 solve
                    det = rdx * (-dyj) - rdy * (-dxj)
                    if abs(det) < 1e-9:
                        continue
                    rx, ry = wb["x0"] - px, wb["y0"] - py
                    s = (rx * (-dyj) - ry * (-dxj)) / det
                    u = (rdx * ry - rdy * rx) / det
                    if s < min_g or s > max_g:
                        continue
                    margin = max(wa_w, wb.get("width") or 0.0) / 2.0 + mm(100)
                    if u < -margin or u > lenj + margin:
                        continue
                    if best_hit is None or s < best_hit["gap"]:
                        best_hit = {
                            "wall_id": wa["id"],
                            "end_idx": end_idx,
                            "target_id": wb["id"],
                            "p1": (px, py),
                            "p2": (px + rdx * s, py + rdy * s),
                            "gap": s,
                            "width": wa_w,
                        }
                if best_hit is not None:
                    corner_gaps.append(best_hit)

    return {"inline_gaps": inline_gaps, "corner_gaps": corner_gaps}


def analyze_layers_in_gaps(walls_data, layers_edges_map, min_gap=None, max_gap=None,
                           perp_tol=None, extend_corners=True):
    """Count how many inline and corner wall gaps each CAD layer hits."""
    cands = find_wall_gap_candidates(
        walls_data, min_gap=min_gap, max_gap=max_gap,
        perp_tol=perp_tol, extend_corners=extend_corners,
    )
    inline_cands = cands["inline_gaps"]
    corner_cands = cands["corner_gaps"]
    layer_hits = {}
    for layer_name, edges in (layers_edges_map or {}).items():
        ih = sum(1 for g in inline_cands if _edges_hit_gap(g["p1"], g["p2"], g["width"], edges))
        ch = sum(1 for g in corner_cands if _edges_hit_gap(g["p1"], g["p2"], g["width"], edges))
        layer_hits[layer_name] = {"inline": ih, "corner": ch, "total": ih + ch}
    return {
        "layer_hits": layer_hits,
        "total_inline_candidates": len(inline_cands),
        "total_corner_candidates": len(corner_cands),
    }


def plan_wall_joins(walls_data, mode="gap_layers", gap_edges=None, min_gap=None,
                    max_gap=None, perp_tol=None, extend_corners=True):
    """Build a merge + extension plan for collinear and corner/T wall gaps."""
    do_corners = bool(extend_corners) and (mode == "gap_layers")
    cands = find_wall_gap_candidates(
        walls_data, min_gap=min_gap, max_gap=max_gap,
        perp_tol=perp_tol, extend_corners=do_corners,
    )
    stats = {
        "collinear_gaps": 0,
        "walls_removed": 0,
        "corner_extended": 0,
        "skipped_no_evidence": 0,
        "skipped_has_inserts": 0,
    }
    by_id = {w["id"]: w for w in walls_data}
    if not by_id:
        return {"merges": [], "extensions": [], "stats": stats}

    # Union-Find over wall IDs for chained collinear merges
    uf = {wid: wid for wid in by_id}
    comp_has_insert = {wid: bool(w.get("has_inserts")) for wid, w in by_id.items()}

    def _uf_find(x):
        while uf[x] != x:
            uf[x] = uf[uf[x]]
            x = uf[x]
        return x

    valid_inline = []
    for g in cands["inline_gaps"]:
        if mode == "gap_layers" and not _edges_hit_gap(g["p1"], g["p2"], g["width"], gap_edges):
            stats["skipped_no_evidence"] += 1
            continue
        ra, rb = _uf_find(g["a_id"]), _uf_find(g["b_id"])
        if ra == rb:
            continue
        if comp_has_insert[ra] and comp_has_insert[rb]:
            stats["skipped_has_inserts"] += 1
            continue
        uf[rb] = ra
        comp_has_insert[ra] = comp_has_insert[ra] or comp_has_insert[rb]
        valid_inline.append(g)
        stats["collinear_gaps"] += 1

    comps = {}
    for wid in by_id:
        comps.setdefault(_uf_find(wid), []).append(wid)

    # Track final geometry of every surviving wall so corner extensions map cleanly
    surviving = {}   # wid -> {"x0", "y0", "x1", "y1"}
    absorbed_ends = set()  # (wid, end_idx) swallowed inside a merge
    for g in valid_inline:
        absorbed_ends.add((g["a_id"], g["a_end"]))
        absorbed_ends.add((g["b_id"], g["b_end"]))

    merges = []
    merged_to_master = {}
    for root, wids in comps.items():
        if len(wids) == 1:
            wid = wids[0]
            w = by_id[wid]
            surviving[wid] = {"x0": w["x0"], "y0": w["y0"], "x1": w["x1"], "y1": w["y1"]}
            continue
        # Pick master: wall with inserts if any, else longest wall
        inserts_wids = [wid for wid in wids if by_id[wid].get("has_inserts")]
        if inserts_wids:
            master_id = inserts_wids[0]
        else:
            master_id = max(
                wids,
                key=lambda wid: math.hypot(
                    by_id[wid]["x1"] - by_id[wid]["x0"],
                    by_id[wid]["y1"] - by_id[wid]["y0"],
                ),
            )
        mw = by_id[master_id]
        mlen = math.hypot(mw["x1"] - mw["x0"], mw["y1"] - mw["y0"]) or 1.0
        dx, dy = (mw["x1"] - mw["x0"]) / mlen, (mw["y1"] - mw["y0"]) / mlen
        ox, oy = mw["x0"], mw["y0"]
        pts_proj = []
        for wid in wids:
            w = by_id[wid]
            t0 = (w["x0"] - ox) * dx + (w["y0"] - oy) * dy
            t1 = (w["x1"] - ox) * dx + (w["y1"] - oy) * dy
            pts_proj.append((t0, (w["x0"], w["y0"])))
            pts_proj.append((t1, (w["x1"], w["y1"])))
        pts_proj.sort(key=lambda item: item[0])
        p_start = pts_proj[0][1]
        p_end = pts_proj[-1][1]
        delete_ids = [wid for wid in wids if wid != master_id]
        merges.append({
            "master_id": master_id,
            "delete_ids": delete_ids,
            "x0": p_start[0], "y0": p_start[1],
            "x1": p_end[0], "y1": p_end[1],
        })
        stats["walls_removed"] += len(delete_ids)
        surviving[master_id] = {
            "x0": p_start[0], "y0": p_start[1],
            "x1": p_end[0], "y1": p_end[1],
        }
        for wid in wids:
            merged_to_master[wid] = master_id

    extensions = []
    if do_corners:
        for cg in cands["corner_gaps"]:
            if (cg["wall_id"], cg["end_idx"]) in absorbed_ends:
                continue
            if not _edges_hit_gap(cg["p1"], cg["p2"], cg["width"], gap_edges):
                stats["skipped_no_evidence"] += 1
                continue
            target_wid = merged_to_master.get(cg["wall_id"], cg["wall_id"])
            if target_wid not in surviving:
                continue
            cur = surviving[target_wid]
            # Pick whichever endpoint of surviving wall matches cg["p1"]
            d0 = _dist((cur["x0"], cur["y0"]), cg["p1"])
            d1 = _dist((cur["x1"], cur["y1"]), cg["p1"])
            end_idx = 0 if d0 <= d1 else 1
            if end_idx == 0:
                cur["x0"], cur["y0"] = cg["p2"][0], cg["p2"][1]
            else:
                cur["x1"], cur["y1"] = cg["p2"][0], cg["p2"][1]
            extensions.append({
                "wall_id": target_wid,
                "end_idx": end_idx,
                "x0": cur["x0"], "y0": cur["y0"],
                "x1": cur["x1"], "y1": cur["y1"],
                "p_hit": cg["p2"],
                "target_id": merged_to_master.get(cg["target_id"], cg["target_id"]),
            })
            stats["corner_extended"] += 1

    return {"merges": merges, "extensions": extensions, "stats": stats}


# ═══════════════════════════════════════════════════════════════════════════
# DOORS (single & double swing arcs + optional sliding doors, pure Python)
# ═══════════════════════════════════════════════════════════════════════════

def snap_door_width_mm(raw_mm, mode="step50"):
    """Normalize a raw CAD door width (mm) via step50, step10, or exact."""
    m = (mode or "step50").lower()
    if m == "exact":
        return int(round_to(raw_mm, 1))
    if m == "step10":
        return int(round_to(raw_mm, 10))
    return int(round_to(raw_mm, 50))


def _arc_sweep_deg(c, a, b, mid):
    """True sweep angle in degrees along arc a -> mid -> b around center c."""
    ang_a = math.atan2(a[1] - c[1], a[0] - c[0])
    ang_b = math.atan2(b[1] - c[1], b[0] - c[0])
    ang_m = math.atan2(mid[1] - c[1], mid[0] - c[0])
    two_pi = 2.0 * math.pi
    ccw_ab = (ang_b - ang_a) % two_pi
    ccw_am = (ang_m - ang_a) % two_pi
    sweep = ccw_ab if ccw_am <= ccw_ab else (two_pi - ccw_ab)
    return math.degrees(sweep)


def detect_doors_from_cad(walls_data, door_arcs, door_segments=None,
                          min_leaf_mm=450.0, max_leaf_mm=1450.0,
                          max_wall_dist=None, snap_mode="step50",
                          detect_sliding=False,
                          min_sliding_mm=1100.0, max_sliding_mm=3600.0):
    """Detect single, double, and optional sliding doors on existing straight walls.

    Guarantees 90-degree rotation invariance and independence from wall draw direction
    P0 -> P1 for both `facing` (normal toward open leaf) and `hand` (along wall from
    hinge to latch). Distinguishes staggered sliding doors from full-span windows.

    Returns (candidates, stats).
    """
    mwd = mm(200) if max_wall_dist is None else max_wall_dist
    rejected_arcs = []
    skipped_windows_list = []
    stats = {
        "arcs_scanned": 0,
        "single": 0,
        "double": 0,
        "sliding": 0,
        "ignored_arcs": 0,
        "skipped_windows": 0,
        "rejected_arcs": rejected_arcs,
        "skipped_windows_list": skipped_windows_list,
    }

    walls = []
    for w in (walls_data or ()):
        L_w = math.hypot(w["x1"] - w["x0"], w["y1"] - w["y0"])
        if L_w < TOL:
            continue
        dx, dy = (w["x1"] - w["x0"]) / L_w, (w["y1"] - w["y0"]) / L_w
        walls.append((w, dx, dy, -dy, dx, L_w))

    def _reject(pt, r_mm, sweep_deg, reason):
        stats["ignored_arcs"] += 1
        rejected_arcs.append({
            "x_mm": round(to_mm(pt[0]), 1) if pt else 0.0,
            "y_mm": round(to_mm(pt[1]), 1) if pt else 0.0,
            "radius_mm": round(r_mm, 1) if r_mm is not None else 0.0,
            "sweep_deg": round(sweep_deg, 1) if sweep_deg is not None else 0.0,
            "reason": reason,
        })

    if not walls:
        for arc in (door_arcs or ()):
            stats["arcs_scanned"] += 1
            _reject(arc[1] if len(arc) > 1 else None, None, None, "no_walls")
        return [], stats

    # Step A: Analyze door swing arcs
    raw_leaves = []
    for arc in (door_arcs or ()):
        stats["arcs_scanned"] += 1
        kind, a, b, mid = arc
        if kind != "A" or mid is None:
            _reject(a, None, None, "not_arc")
            continue
        c = _circumcenter(a, mid, b)
        if c is None:
            _reject(a, None, None, "collinear_arc")
            continue
        r = _dist(c, a)
        r_mm = to_mm(r)
        if r_mm < min_leaf_mm or r_mm > max_leaf_mm:
            _reject(c, r_mm, None, "radius_out_of_range")
            continue
        sweep_deg = _arc_sweep_deg(c, a, b, mid)
        if sweep_deg < 55.0 or sweep_deg > 120.0:
            _reject(c, r_mm, sweep_deg, "sweep_out_of_range")
            continue

        best = None
        for w_idx, (w, dx, dy, nx, ny, L_w) in enumerate(walls):
            hw = float(w.get("width") or 0.0) / 2.0
            wall_tol = hw + mwd
            # Hinge center c near wall
            vcx, vcy = c[0] - w["x0"], c[1] - w["y0"]
            t_c = vcx * dx + vcy * dy
            d_c = abs(vcx * nx + vcy * ny)
            if d_c > wall_tol or t_c < -mm(150) or t_c > L_w + mm(150):
                continue

            vax, vay = a[0] - w["x0"], a[1] - w["y0"]
            vbx, vby = b[0] - w["x0"], b[1] - w["y0"]
            da = abs(vax * nx + vay * ny)
            db = abs(vbx * nx + vby * ny)

            # One endpoint must be closed on wall (p_latch), the other open (p_open)
            if da <= wall_tol and db > r * 0.5:
                p_latch, p_open = a, b
                t_latch = vax * dx + vay * dy
                s_open = (b[0] - w["x0"]) * nx + (b[1] - w["y0"]) * ny
            elif db <= wall_tol and da > r * 0.5:
                p_latch, p_open = b, a
                t_latch = vbx * dx + vby * dy
                s_open = (a[0] - w["x0"]) * nx + (a[1] - w["y0"]) * ny
            else:
                continue

            t_mid = 0.5 * (t_c + t_latch)
            if t_mid < mm(50) or t_mid > L_w - mm(50):
                continue

            score = d_c + min(da, db)
            if best is None or score < best[0]:
                facing_side = 1.0 if s_open >= 0.0 else -1.0
                sign_along = 1.0 if t_latch >= t_c else -1.0
                best = (score, w_idx, w, dx, dy, nx, ny, L_w,
                        t_c, t_latch, t_mid, p_latch, p_open, facing_side, sign_along)

        if best is None:
            _reject(c, r_mm, sweep_deg, "no_matching_host_wall")
            continue

        (_score, w_idx, w, dx, dy, nx, ny, L_w,
         t_c, t_latch, t_mid, p_latch, p_open, facing_side, sign_along) = best
        raw_leaves.append({
            "w_idx": w_idx,
            "wall_id": w["id"],
            "c": c,
            "r": r,
            "p_latch": p_latch,
            "p_open": p_open,
            "t_c": t_c,
            "t_latch": t_latch,
            "t_mid": t_mid,
            "facing_side": facing_side,
            "facing": (nx * facing_side, ny * facing_side),
            "hand": (sign_along * dx, sign_along * dy),
            "sign_along": sign_along,
            "w": w,
            "dx": dx,
            "dy": dy,
        })

    # Dedupe double-line swing arcs (same wall & facing_side, hinge <= 80mm, |r1-r2| <= 80mm)
    raw_leaves.sort(key=lambda lf: -lf["r"])
    leaves = []
    for lf in raw_leaves:
        dup = False
        for k in leaves:
            if (k["wall_id"] == lf["wall_id"]
                    and k["facing_side"] == lf["facing_side"]
                    and _dist(k["c"], lf["c"]) <= mm(80)
                    and abs(k["r"] - lf["r"]) <= mm(80)):
                dup = True
                break
        if not dup:
            leaves.append(lf)

    # Step B: Pair double doors (symmetric & asymmetric)
    candidates = []
    used = [False] * len(leaves)
    for i in range(len(leaves)):
        if used[i]:
            continue
        li = leaves[i]
        best_j = None
        best_dist = None
        for j in range(i + 1, len(leaves)):
            if used[j]:
                continue
            lj = leaves[j]
            if lj["wall_id"] != li["wall_id"] or lj["facing_side"] != li["facing_side"]:
                continue
            d_latch = _dist(li["p_latch"], lj["p_latch"])
            if d_latch > mm(150):
                continue
            dot_hand = li["hand"][0] * lj["hand"][0] + li["hand"][1] * lj["hand"][1]
            if dot_hand >= -0.5:
                continue
            # Hinges must be on opposite sides facing toward each other
            if (lj["t_c"] - li["t_c"]) * li["sign_along"] <= 0.0:
                continue
            if best_dist is None or d_latch < best_dist:
                best_dist = d_latch
                best_j = j

        if best_j is not None:
            lj = leaves[best_j]
            used[i] = True
            used[best_j] = True
            w = li["w"]
            dx, dy = li["dx"], li["dy"]
            t_center = 0.5 * (li["t_c"] + lj["t_c"])
            cx, cy = w["x0"] + dx * t_center, w["y0"] + dy * t_center
            raw_w = li["r"] + lj["r"]
            wider = li if li["r"] >= lj["r"] else lj
            candidates.append({
                "kind": "double",
                "wall_id": li["wall_id"],
                "wall_width_mm": round(to_mm(float(w.get("width") or 0.0)), 1),
                "wall_dir": (dx, dy),
                "cx": cx,
                "cy": cy,
                "hinge_xy": wider["c"],
                "latch_xy": wider["p_latch"],
                "open_xy": wider["p_open"],
                "raw_width_ft": raw_w,
                "width_mm": snap_door_width_mm(to_mm(raw_w), snap_mode),
                "facing": li["facing"],
                "hand": wider["hand"],
                "t_center": t_center,
            })
            stats["double"] += 1
        else:
            used[i] = True
            w = li["w"]
            dx, dy = li["dx"], li["dy"]
            t_center = li["t_mid"]
            cx, cy = w["x0"] + dx * t_center, w["y0"] + dy * t_center
            raw_w = li["r"]
            candidates.append({
                "kind": "single",
                "wall_id": li["wall_id"],
                "wall_width_mm": round(to_mm(float(w.get("width") or 0.0)), 1),
                "wall_dir": (dx, dy),
                "cx": cx,
                "cy": cy,
                "hinge_xy": li["c"],
                "latch_xy": li["p_latch"],
                "open_xy": li["p_open"],
                "raw_width_ft": raw_w,
                "width_mm": snap_door_width_mm(to_mm(raw_w), snap_mode),
                "facing": li["facing"],
                "hand": li["hand"],
                "t_center": t_center,
            })
            stats["single"] += 1

    # Step C: Optional sliding doors — distinguish staggered panels / arrows from windows
    if detect_sliding and door_segments:
        occupied = {}
        for c in candidates:
            half = c["raw_width_ft"] / 2.0 + mm(100)
            occupied.setdefault(c["wall_id"], []).append((c["t_center"] - half, c["t_center"] + half))

        cos_par = 0.95
        cos_arrow_max = math.cos(math.radians(10.0))
        cos_arrow_min = math.cos(math.radians(45.0))
        per_wall_data = {}

        for s in door_segments:
            slen = seg_length(s)
            if slen < TOL or slen > mm(max_sliding_mm + 200.0):
                continue
            sdx, sdy = (s[2] - s[0]) / slen, (s[3] - s[1]) / slen
            for w, dx, dy, nx, ny, L_w in walls:
                hw = float(w.get("width") or 0.0) / 2.0
                tol_panel = hw + mm(150)
                tol_arrow = hw + mm(350)
                va_x, va_y = s[0] - w["x0"], s[1] - w["y0"]
                vb_x, vb_y = s[2] - w["x0"], s[3] - w["y0"]
                pa = va_x * nx + va_y * ny
                pb = vb_x * nx + vb_y * ny
                max_p = max(abs(pa), abs(pb))
                if max_p > tol_arrow:
                    continue
                ta, tb = va_x * dx + va_y * dy, vb_x * dx + vb_y * dy
                lo, hi = (ta, tb) if ta <= tb else (tb, ta)
                if hi < 0.0 or lo > L_w:
                    continue
                lo_c, hi_c = max(0.0, lo), min(L_w, hi)
                if any(not (hi_c <= o_lo or lo_c >= o_hi) for o_lo, o_hi in occupied.get(w["id"], ())):
                    continue
                dot_w = abs(sdx * dx + sdy * dy)
                rec = per_wall_data.setdefault(w["id"], [w, dx, dy, nx, ny, L_w, [], []])
                if max_p <= tol_panel:
                    rec[6].append((lo_c, hi_c, 0.5 * (pa + pb), slen, dot_w >= cos_par))
                if mm(30) <= slen <= mm(250) and cos_arrow_min <= dot_w <= cos_arrow_max:
                    rec[7].append((lo_c, hi_c))
                break

        for wid, (w, dx, dy, nx, ny, L_w, seg_recs, arrow_recs) in per_wall_data.items():
            if not seg_recs:
                continue
            seg_recs.sort(key=lambda r: (r[0], r[1]))
            clusters = []
            for r in seg_recs:
                lo, hi = r[0], r[1]
                if not clusters or lo > clusters[-1][1] + mm(150):
                    clusters.append([lo, hi, [r]])
                else:
                    clusters[-1][1] = max(clusters[-1][1], hi)
                    clusters[-1][2].append(r)

            for lo, hi, members in clusters:
                span = hi - lo
                t_center = 0.5 * (lo + hi)
                if span < mm(min_sliding_mm) or span > mm(max_sliding_mm):
                    continue
                if t_center < mm(50) or t_center > L_w - mm(50):
                    continue

                par_members = [m for m in members if m[4]]
                if _is_sliding_cluster(par_members, arrow_recs, lo, hi, span):
                    cx, cy = w["x0"] + dx * t_center, w["y0"] + dy * t_center
                    candidates.append({
                        "kind": "sliding",
                        "wall_id": wid,
                        "wall_width_mm": round(to_mm(float(w.get("width") or 0.0)), 1),
                        "wall_dir": (dx, dy),
                        "cx": cx,
                        "cy": cy,
                        "hinge_xy": (w["x0"] + dx * lo, w["y0"] + dy * lo),
                        "latch_xy": (w["x0"] + dx * hi, w["y0"] + dy * hi),
                        "open_xy": (cx + nx * mm(200), cy + ny * mm(200)),
                        "raw_width_ft": span,
                        "width_mm": snap_door_width_mm(to_mm(span), snap_mode),
                        "facing": (nx, ny),
                        "hand": (dx, dy),
                        "t_center": t_center,
                    })
                    stats["sliding"] += 1
                else:
                    # Full-span parallel lines (>= 85% of span) -> likely a window
                    full_span = [m for m in par_members if (m[1] - m[0]) >= 0.85 * span]
                    if full_span:
                        cx, cy = w["x0"] + dx * t_center, w["y0"] + dy * t_center
                        stats["skipped_windows"] += 1
                        skipped_windows_list.append({
                            "wall_id": wid,
                            "x_mm": round(to_mm(cx), 1),
                            "y_mm": round(to_mm(cy), 1),
                            "span_mm": round(to_mm(span), 1),
                            "reason": "possible_window_full_span_lines",
                        })

    return candidates, stats


def _is_sliding_cluster(par_members, arrow_recs, lo, hi, span):
    """True when a wall-aligned segment cluster exhibits staggered sliding panels or sliding arrows."""
    panel_cands = [m for m in par_members if 0.35 * span <= (m[1] - m[0]) <= 0.70 * span]
    for pi in range(len(panel_cands)):
        for pj in range(pi + 1, len(panel_cands)):
            if abs(panel_cands[pi][2] - panel_cands[pj][2]) >= mm(15):
                if max(panel_cands[pi][0], panel_cands[pj][0]) <= min(panel_cands[pi][1], panel_cands[pj][1]) + mm(150):
                    return True
    near_arrows = [ar for ar in arrow_recs if not (ar[1] < lo - mm(200) or ar[0] > hi + mm(200))]
    return len(near_arrows) >= 2


def detect_windows_from_cad(walls_data, window_segments, door_arcs=None,
                            min_width_mm=400.0, max_width_mm=4000.0,
                            max_wall_dist=None, snap_mode="step50"):
    """Detect windows on existing straight walls from parallel full-span CAD segments.

    Excludes openings overlapping swing doors (`door_arcs`) or staggered/arrow sliding doors.
    Returns (candidates, stats).
    """
    max_dist = mm(150) if max_wall_dist is None else max_wall_dist
    skipped_log = []
    stats = {
        "segments_scanned": len(window_segments or ()),
        "windows": 0,
        "skipped_doors_or_sliding": 0,
        "debug_skipped_doors_or_sliding": skipped_log,
    }
    if not walls_data or not window_segments:
        return [], stats

    walls = []
    for w in walls_data:
        dx = w["x1"] - w["x0"]
        dy = w["y1"] - w["y0"]
        L_w = math.hypot(dx, dy)
        if L_w < mm(200):
            continue
        ux, uy = dx / L_w, dy / L_w
        walls.append((w, ux, uy, -uy, ux, L_w))
    if not walls:
        return [], stats

    # Exclude swing door regions when door_arcs are present on the same layer(s)
    occupied = {}
    if door_arcs:
        door_cands, _dstats = detect_doors_from_cad(
            walls_data, door_arcs, detect_sliding=False, snap_mode=snap_mode
        )
        for dc in door_cands:
            half = dc["raw_width_ft"] / 2.0 + mm(100)
            occupied.setdefault(dc["wall_id"], []).append((dc["t_center"] - half, dc["t_center"] + half))

    cos_par = 0.95
    cos_arrow_max = math.cos(math.radians(10.0))
    cos_arrow_min = math.cos(math.radians(45.0))
    per_wall_data = {}

    for s in window_segments:
        slen = seg_length(s)
        if slen < TOL or slen > mm(max_width_mm + 200.0):
            continue
        sdx, sdy = (s[2] - s[0]) / slen, (s[3] - s[1]) / slen
        for w, dx, dy, nx, ny, L_w in walls:
            hw = float(w.get("width") or 0.0) / 2.0
            tol_panel = hw + max_dist
            tol_arrow = hw + mm(350)
            va_x, va_y = s[0] - w["x0"], s[1] - w["y0"]
            vb_x, vb_y = s[2] - w["x0"], s[3] - w["y0"]
            pa = va_x * nx + va_y * ny
            pb = vb_x * nx + vb_y * ny
            max_p = max(abs(pa), abs(pb))
            if max_p > tol_arrow:
                continue
            ta, tb = va_x * dx + va_y * dy, vb_x * dx + vb_y * dy
            lo, hi = (ta, tb) if ta <= tb else (tb, ta)
            if hi < 0.0 or lo > L_w:
                continue
            lo_c, hi_c = max(0.0, lo), min(L_w, hi)
            dot_w = abs(sdx * dx + sdy * dy)
            rec = per_wall_data.setdefault(w["id"], [w, dx, dy, nx, ny, L_w, [], []])
            if max_p <= tol_panel:
                rec[6].append((lo_c, hi_c, 0.5 * (pa + pb), slen, dot_w >= cos_par))
            if mm(30) <= slen <= mm(250) and cos_arrow_min <= dot_w <= cos_arrow_max:
                rec[7].append((lo_c, hi_c))
            break

    candidates = []
    for wid, (w, dx, dy, nx, ny, L_w, seg_recs, arrow_recs) in per_wall_data.items():
        if not seg_recs:
            continue
        seg_recs.sort(key=lambda r: (r[0], r[1]))
        clusters = []
        for r in seg_recs:
            lo, hi = r[0], r[1]
            if not clusters or lo > clusters[-1][1] + mm(150):
                clusters.append([lo, hi, [r]])
            else:
                clusters[-1][1] = max(clusters[-1][1], hi)
                clusters[-1][2].append(r)

        for lo, hi, members in clusters:
            span = hi - lo
            t_center = 0.5 * (lo + hi)
            if span < mm(min_width_mm) or span > mm(max_width_mm):
                continue
            if t_center < mm(50) or t_center > L_w - mm(50):
                continue
            cx, cy = w["x0"] + dx * t_center, w["y0"] + dy * t_center

            # Skip if overlapping a swing door arc on this wall
            if any(not (hi <= o_lo or lo >= o_hi) for o_lo, o_hi in occupied.get(wid, ())):
                stats["skipped_doors_or_sliding"] += 1
                skipped_log.append({
                    "wall_id": wid,
                    "x_mm": round(to_mm(cx), 1),
                    "y_mm": round(to_mm(cy), 1),
                    "span_mm": round(to_mm(span), 1),
                    "reason": "overlaps_swing_door",
                })
                continue

            par_members = [m for m in members if m[4]]
            if _is_sliding_cluster(par_members, arrow_recs, lo, hi, span):
                stats["skipped_doors_or_sliding"] += 1
                skipped_log.append({
                    "wall_id": wid,
                    "x_mm": round(to_mm(cx), 1),
                    "y_mm": round(to_mm(cy), 1),
                    "span_mm": round(to_mm(span), 1),
                    "reason": "sliding_door_pattern",
                })
                continue

            full_span = [m for m in par_members if (m[1] - m[0]) >= 0.80 * span]
            if not full_span:
                continue

            candidates.append({
                "kind": "window",
                "wall_id": wid,
                "wall_width_mm": round(to_mm(float(w.get("width") or 0.0)), 1),
                "wall_dir": (dx, dy),
                "cx": cx,
                "cy": cy,
                "raw_width_ft": span,
                "width_mm": snap_door_width_mm(to_mm(span), snap_mode),
                "t_center": t_center,
            })
            stats["windows"] += 1

    return candidates, stats
