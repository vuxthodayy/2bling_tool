# -*- coding: utf-8 -*-
"""CAD to Elements — Revit API side.

Reads an imported/linked CAD instance into plain per-layer geometry
(`scan_cad`), collects the types each mode offers, and creates elements.
Every `create_*` function runs ONE transaction (one Ctrl+Z step), rolls back
when nothing was created, and returns a `RunResult` with counts. Revit
warnings raised while creating (overlapping walls, room not enclosed …) are
counted and dismissed so a 300-wall run does not end in a 300-row warning
dialog; errors still roll the transaction back.

What to create is decided by the pure rules in `Snippets/_cad_geometry.py`.

Revit 2022 -> 2027: Floor.Create / Ceiling.Create (2022+) are inside the
supported range, so the removed `NewFloor` fallback is gone. ElementId values
go through `Snippets._compat.eid_value`.
"""
import datetime
import json
import math
import os

from System.Collections.Generic import List
import Autodesk.Revit.DB as DB

from t3pro.Snippets import _cad_geometry as geo
from t3pro.Snippets._compat import disposing, eid_value, elem_name, get_log_path, make_eid

TOL = geo.TOL


# ═══════════════════════════════════════════════════════════════════════════
# RESULT + TRANSACTION
# ═══════════════════════════════════════════════════════════════════════════

class RunResult(object):
    """Counts of one run. `notes` are extra lines for the result dialog."""

    def __init__(self, noun):
        self.noun = noun
        self.created = 0
        self.failed = 0
        self.skipped = 0
        self.warnings = 0
        self.notes = []
        self.errors = []
        self.created_ids = []

    def fail(self, exc=None):
        self.failed += 1
        if exc is not None and len(self.errors) < 3:
            msg = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
            if msg not in self.errors:
                self.errors.append(msg)


_WARNINGS = {"count": 0, "messages": {}}


from t3pro.Snippets._compat import clr_namespace   # per-load .NET type name (CLAUDE.md rule 5)
class CADToElementsWarnings(DB.IFailuresPreprocessor):
    """Dismiss Revit WARNINGS raised while creating; errors are left alone."""
    __namespace__ = clr_namespace('T3ProCADToElementsWarnings')

    def PreprocessFailures(self, failuresAccessor):
        try:
            for failure in failuresAccessor.GetFailureMessages():
                if failure.GetSeverity() == DB.FailureSeverity.Warning:
                    try:
                        desc = (failure.GetDescriptionText() or "").strip().splitlines()[0]
                    except Exception:
                        desc = "Warning"
                    if desc:
                        _WARNINGS["messages"][desc] = _WARNINGS["messages"].get(desc, 0) + 1
                    failuresAccessor.DeleteWarning(failure)
                    _WARNINGS["count"] += 1
        except Exception:
            pass
        return DB.FailureProcessingResult.Continue


def run_transaction(doc, name, body, result):
    """Run `body()` inside one transaction; commit only if something was made."""
    _WARNINGS["count"] = 0
    _WARNINGS["messages"] = {}
    with disposing(DB.Transaction(doc, name)) as t:
        t.Start()
        try:
            opts = t.GetFailureHandlingOptions()
            opts.SetFailuresPreprocessor(CADToElementsWarnings())
            t.SetFailureHandlingOptions(opts)
        except Exception:
            pass
        body()
        if result.created <= 0:
            t.RollBack()
            return result
        status = t.Commit()
        if status != DB.TransactionStatus.Committed:
            result.notes.append("Revit refused to commit the change ({}); nothing was kept."
                                .format(status))
            result.failed += result.created
            result.created = 0
    result.warnings = _WARNINGS["count"]
    if _WARNINGS["messages"]:
        top3 = sorted(_WARNINGS["messages"].items(), key=lambda kv: -kv[1])[:3]
        summary = u"; ".join(u"{} (×{})".format(m, c) for m, c in top3)
        result.notes.append(u"Top dismissed warnings: {}".format(summary))
    return result


def _tick(progress, i, total):
    if progress is not None:
        try:
            progress(i, total)
        except Exception:
            pass


def _log_op_error(op, exc):
    """Append contextual Revit API error to dynamic log file."""
    try:
        log_path = get_log_path("revit_ops_errors.log")
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        msg = u"{} | {} | {}\n".format(ts, op, exc)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(msg)
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════════════════
# DOCUMENT LOOKUPS
# ═══════════════════════════════════════════════════════════════════════════

def get_cad_instances(doc):
    """[{element, name, id}] for every imported or linked CAD instance."""
    out = []
    seen = set()
    collector = DB.FilteredElementCollector(doc).OfClass(DB.ImportInstance)
    for inst in collector:
        try:
            iid = eid_value(inst.Id)
            if iid in seen:
                continue
            seen.add(iid)
            name = None
            try:
                ctype = doc.GetElement(inst.GetTypeId())
                name = elem_name(ctype) if ctype is not None else None
            except Exception:
                name = None
            if not name:
                try:
                    name = inst.Category.Name
                except Exception:
                    name = "CAD {}".format(iid)
            linked = False
            try:
                linked = bool(inst.IsLinked)
            except Exception:
                pass
            out.append({"element": inst, "id": iid,
                        "name": u"{} [{}]".format(name, "Linked" if linked else "Imported")})
        except Exception:
            continue
    out.sort(key=lambda c: c["name"].lower())
    return out


def get_levels(doc):
    levels = []
    for lv in DB.FilteredElementCollector(doc).OfClass(DB.Level):
        try:
            levels.append({"element": lv, "id": lv.Id, "name": elem_name(lv),
                           "elevation": lv.Elevation})
        except Exception:
            pass
    levels.sort(key=lambda x: x["elevation"])
    return levels


def _named(elements, label=None):
    out = []
    for e in elements:
        try:
            out.append({"element": e, "id": e.Id, "name": label(e) if label else elem_name(e)})
        except Exception:
            pass
    out.sort(key=lambda x: x["name"].lower())
    return out


def get_basic_wall_types(doc):
    types = [wt for wt in DB.FilteredElementCollector(doc).OfClass(DB.WallType)
             if wt.Kind == DB.WallKind.Basic]
    return _named(types)


def get_floor_types(doc):
    def label(ft):
        try:
            return u"{} : {}".format(ft.FamilyName, elem_name(ft))
        except Exception:
            return elem_name(ft)
    return _named(DB.FilteredElementCollector(doc).OfClass(DB.FloorType), label)


def get_ceiling_types(doc):
    return _named(DB.FilteredElementCollector(doc).OfClass(DB.CeilingType))


def get_grid_types(doc):
    return _named(DB.FilteredElementCollector(doc).OfClass(DB.GridType))


def get_symbols(doc, bic):
    """FamilySymbols of a category, labelled 'Family : Type'."""
    syms = (DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol)
            .OfCategory(bic).ToElements())
    return _named(syms, lambda s: u"{} : {}".format(s.Family.Name, elem_name(s)))


def get_door_types(doc):
    """FamilySymbols of OST_Doors, labelled 'Family : Type'."""
    return get_symbols(doc, DB.BuiltInCategory.OST_Doors)


def get_window_types(doc):
    """FamilySymbols of OST_Windows, labelled 'Family : Type'."""
    return get_symbols(doc, DB.BuiltInCategory.OST_Windows)


def get_line_styles(doc):
    out = []
    try:
        cat = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)
        for sc in cat.SubCategories:
            try:
                gs = sc.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
                if gs is not None:
                    out.append({"element": gs, "id": gs.Id, "name": sc.Name})
            except Exception:
                pass
    except Exception:
        pass
    out.sort(key=lambda x: x["name"].lower())
    return out


def get_plan_views(doc, level_id):
    """Floor plans (not templates) of a level — room separation lines live there."""
    out = []
    target = eid_value(level_id)
    for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan):
        try:
            if v.IsTemplate or v.ViewType != DB.ViewType.FloorPlan:
                continue
            if v.GenLevel is None or eid_value(v.GenLevel.Id) != target:
                continue
            out.append({"element": v, "id": v.Id, "name": v.Name})
        except Exception:
            pass
    out.sort(key=lambda x: x["name"].lower())
    return out


def get_ds_categories():
    """Categories offered for DirectShape 'parts'."""
    B = DB.BuiltInCategory
    return [
        {"name": "Generic Models", "bic": B.OST_GenericModel},
        {"name": "Walls", "bic": B.OST_Walls},
        {"name": "Floors", "bic": B.OST_Floors},
        {"name": "Ceilings", "bic": B.OST_Ceilings},
        {"name": "Structural Framing", "bic": B.OST_StructuralFraming},
        {"name": "Structural Foundations", "bic": B.OST_StructuralFoundation},
        {"name": "Roofs", "bic": B.OST_Roofs},
        {"name": "Mass", "bic": B.OST_Mass},
        {"name": "Site", "bic": B.OST_Site},
    ]


def _types_of_class(doc, cls):
    return _named(DB.FilteredElementCollector(doc).OfClass(cls))


def _systems_of_class(doc, cls):
    return _named([st for st in DB.FilteredElementCollector(doc).OfClass(DB.MEPSystemType)
                   if isinstance(st, cls)])


def get_mep_types(doc, key):
    cls = {"duct": DB.Mechanical.DuctType, "pipe": DB.Plumbing.PipeType,
           "tray": DB.Electrical.CableTrayType, "conduit": DB.Electrical.ConduitType}[key]
    return _types_of_class(doc, cls)


def get_mep_systems(doc, key):
    if key == "duct":
        return _systems_of_class(doc, DB.Mechanical.MechanicalSystemType)
    if key == "pipe":
        return _systems_of_class(doc, DB.Plumbing.PipingSystemType)
    return []


def existing_grid_lines(doc):
    out = []
    names = set()
    for gr in DB.FilteredElementCollector(doc).OfClass(DB.Grid):
        try:
            names.add(gr.Name)
            c = gr.Curve
            if isinstance(c, DB.Line):
                a, b = c.GetEndPoint(0), c.GetEndPoint(1)
                out.append((a.X, a.Y, b.X, b.Y))
        except Exception:
            pass
    return out, names


# ═══════════════════════════════════════════════════════════════════════════
# CAD SCAN
# ═══════════════════════════════════════════════════════════════════════════

class LayerGeom(object):
    """Flattened (XY, feet) geometry of one CAD layer."""

    def __init__(self, name):
        self.name = name
        self.segments = []       # (x0,y0,x1,y1,layer): Lines + every polyline piece
        self.line_edges = []     # loose straight edges (Lines + open polylines)
        self.arc_edges = []      # ("A", a, b, mid)
        self.spline_edges = []   # tessellated ellipses / splines
        self.closed_polys = []   # closed polylines as point lists
        self.circles = []        # (cx, cy, r)
        self.n_curves = 0
        self.skipped_objects = 0
        self._loops = None
        self._footprints = None

    def loops(self):
        """Closed outlines (closed polylines, circles, chained loose curves)."""
        if self._loops is None:
            cand = []
            for poly in self.closed_polys:
                lp = geo.loop_from_polygon(poly)
                if lp:
                    cand.append(lp)
            for (cx, cy, r) in self.circles:
                cand.append(geo.loop_from_circle(cx, cy, r))
            cand.extend(geo.chain_loops(self.line_edges + self.arc_edges + self.spline_edges))
            polys = [geo.loop_polygon(lp) for lp in cand]
            self._loops = [cand[i] for i in geo.dedupe_polygons(polys)]
        return self._loops

    def footprints(self):
        """Raw column candidates: rectangles from straight loops + circles."""
        if self._footprints is None:
            fps = []
            for lp in self.loops():
                if all(e[0] == "L" for e in lp):
                    fp = geo.rectangle_footprint(geo.loop_polygon(lp))
                    if fp:
                        fps.append(fp)
            for (cx, cy, r) in self.circles:
                fps.append(geo.circle_footprint(cx, cy, r))
            self._footprints = fps
        return self._footprints

    def all_edges(self):
        """Every curve as an edge — the Lines mode copies all of them."""
        edges = [("L", (s[0], s[1]), (s[2], s[3]), None) for s in self.segments]
        edges.extend(self.arc_edges)
        edges.extend(self.spline_edges)
        for (cx, cy, r) in self.circles:
            edges.extend(geo.loop_from_circle(cx, cy, r))
        return edges

    def count(self, kind):
        if kind == "lines":
            return len(self.segments)
        if kind == "loops":
            return len(self.loops())
        if kind == "shapes":
            return len(geo.filter_footprints(self.footprints()))
        return self.n_curves


def _pt(p):
    return (p.X, p.Y)


def _add_polyline(lg, coords):
    pts = [_pt(c) for c in coords]
    if len(pts) < 2:
        return
    lg.n_curves += 1
    for a, b in zip(pts[:-1], pts[1:]):
        if geo._dist(a, b) > TOL:
            lg.segments.append((a[0], a[1], b[0], b[1], lg.name))
    closed = len(pts) >= 4 and geo._dist(pts[0], pts[-1]) < TOL
    if closed:
        lg.closed_polys.append(pts[:-1])
    else:
        for a, b in zip(pts[:-1], pts[1:]):
            if geo._dist(a, b) > TOL:
                lg.line_edges.append(("L", a, b, None))


def scan_cad(doc, cad_instance):
    """{layer name: LayerGeom} for every layer of the CAD instance.

    Nested blocks are walked to any depth with GetInstanceGeometry(), which
    already returns geometry in the coordinates of its container — applying
    each instance's Transform again double-transforms rotated/offset imports
    (see the note this replaces in the old extract_lines_from_cad).
    """
    layers = {}
    style_names = {}

    def layer_of(obj):
        try:
            sid = obj.GraphicsStyleId
        except Exception:
            return None
        key = eid_value(sid)
        if key not in style_names:
            name = None
            try:
                gs = doc.GetElement(sid)
                if gs is not None and gs.GraphicsStyleCategory is not None:
                    name = gs.GraphicsStyleCategory.Name
            except Exception:
                name = None
            style_names[key] = name
        return style_names[key]

    def bucket(name):
        lg = layers.get(name)
        if lg is None:
            lg = layers[name] = LayerGeom(name)
        return lg

    skipped_total = [0]

    def walk(geom, depth):
        for obj in geom:
            if isinstance(obj, DB.GeometryInstance):
                if depth < 32:
                    sub = obj.GetInstanceGeometry()
                    if sub is not None:
                        walk(sub, depth + 1)
                else:
                    skipped_total[0] += 1
                continue
            name = layer_of(obj)
            if not name:
                skipped_total[0] += 1
                continue
            lg = bucket(name)
            try:
                _add_object(lg, obj)
            except Exception:
                lg.skipped_objects += 1
                skipped_total[0] += 1
                continue

    geom = cad_instance.get_Geometry(DB.Options())
    if geom is not None:
        walk(geom, 0)
    try:
        for sc in cad_instance.Category.SubCategories:
            bucket(sc.Name)
    except Exception:
        pass
    scan_cad.last_skipped = skipped_total[0]
    return layers


def _add_object(lg, obj):
    if isinstance(obj, DB.PolyLine):
        _add_polyline(lg, list(obj.GetCoordinates()))
    elif isinstance(obj, DB.Line):
        a, b = _pt(obj.GetEndPoint(0)), _pt(obj.GetEndPoint(1))
        lg.n_curves += 1
        if geo._dist(a, b) > TOL:
            lg.segments.append((a[0], a[1], b[0], b[1], lg.name))
            lg.line_edges.append(("L", a, b, None))
    elif isinstance(obj, DB.Arc):
        lg.n_curves += 1
        if not obj.IsBound:
            lg.circles.append((obj.Center.X, obj.Center.Y, obj.Radius))
            return
        a, b = _pt(obj.GetEndPoint(0)), _pt(obj.GetEndPoint(1))
        if geo._dist(a, b) < TOL:
            lg.circles.append((obj.Center.X, obj.Center.Y, obj.Radius))
            return
        lg.arc_edges.append(("A", a, b, _pt(obj.Evaluate(0.5, True))))
    elif isinstance(obj, DB.Curve):
        pts = [_pt(p) for p in obj.Tessellate()]
        if len(pts) < 2:
            return
        lg.n_curves += 1
        if len(pts) >= 4 and geo._dist(pts[0], pts[-1]) < TOL:
            lg.closed_polys.append(pts[:-1])
            return
        for a, b in zip(pts[:-1], pts[1:]):
            if geo._dist(a, b) > TOL:
                lg.spline_edges.append(("L", a, b, None))


# ═══════════════════════════════════════════════════════════════════════════
# GEOMETRY -> REVIT
# ═══════════════════════════════════════════════════════════════════════════

def xyz(p, z):
    return DB.XYZ(p[0], p[1], z)


def curve_from_edge(edge, z):
    kind, a, b, mid = edge
    if kind == "A" and mid is not None:
        return DB.Arc.Create(xyz(a, z), xyz(b, z), xyz(mid, z))
    return DB.Line.CreateBound(xyz(a, z), xyz(b, z))


def curve_loop(loop, z):
    cl = DB.CurveLoop()
    for e in loop:
        cl.Append(curve_from_edge(e, z))
    return cl


def profile(outer, holes, z):
    loops = List[DB.CurveLoop]()
    loops.Add(curve_loop(geo.orient_loop(outer, True), z))
    for h in holes:
        loops.Add(curve_loop(geo.orient_loop(h, False), z))
    return loops


def _set_param(elem, bip, value):
    try:
        p = elem.get_Parameter(bip)
        if p is not None and not p.IsReadOnly:
            p.Set(value)
            return True
    except Exception:
        pass
    return False


def _set_named(elem, names, value_ft):
    """Set the first writable length parameter found under `names`."""
    for n in names:
        try:
            p = elem.LookupParameter(n)
        except Exception:
            p = None
        if p is not None and not p.IsReadOnly and p.StorageType == DB.StorageType.Double:
            try:
                p.Set(value_ft)
                return True
            except Exception:
                continue
    return False


def directshape_extrusion(doc, bic, prof, z_ft, height_ft, name="T3Lab Part"):
    solid = DB.GeometryCreationUtilities.CreateExtrusionGeometry(prof, DB.XYZ.BasisZ, height_ft)
    if solid is None or solid.Volume < 1e-6:
        return None
    if abs(z_ft) > 1e-9:
        solid = DB.SolidUtils.CreateTransformed(
            solid, DB.Transform.CreateTranslation(DB.XYZ(0, 0, z_ft)))
    ds = DB.DirectShape.CreateElement(doc, DB.ElementId(bic))
    shapes = List[DB.GeometryObject]()
    shapes.Add(solid)
    ds.SetShape(shapes)
    try:
        ds.Name = name
    except Exception:
        pass
    return ds


def _ensure_active(doc, symbol):
    if not symbol.IsActive:
        symbol.Activate()
        doc.Regenerate()


def _duplicate_sized(doc, base_symbol, type_name, sizes, cache, family_symbols):
    """Type `type_name` in base_symbol's family with `sizes` {param names: ft}.

    Returns (symbol, size_applied). An existing type with that name is reused
    as-is. A duplicate whose size parameters cannot be found is deleted again
    and the base type is used, so a run never leaves junk types behind.
    """
    if type_name in cache:
        return cache[type_name]
    for s in family_symbols:
        if elem_name(s) == type_name:
            cache[type_name] = (s, True)
            return cache[type_name]
    try:
        dup = base_symbol.Duplicate(type_name)
    except Exception as ex:
        _log_op_error(u"_duplicate_sized.Duplicate({})".format(type_name), ex)
        cache[type_name] = (base_symbol, False)
        return cache[type_name]
    applied = all(_set_named(dup, names, value) for names, value in sizes)
    if not applied:
        try:
            doc.Delete(dup.Id)
        except Exception as ex:
            _log_op_error(u"_duplicate_sized.Delete({})".format(type_name), ex)
        cache[type_name] = (base_symbol, False)
    else:
        family_symbols.append(dup)
        cache[type_name] = (dup, True)
    return cache[type_name]


def _family_symbols(doc, symbol):
    try:
        return [doc.GetElement(i) for i in symbol.Family.GetFamilySymbolIds()]
    except Exception:
        return [symbol]


# ═══════════════════════════════════════════════════════════════════════════
# CREATORS — one transaction each
# ═══════════════════════════════════════════════════════════════════════════

def _wall_type_name(base_type, thickness_mm):
    base = elem_name(base_type)
    if base.lower().startswith("generic"):
        return "Generic - {}mm".format(thickness_mm)
    return "{} - {}mm".format(base, thickness_mm)


def _wall_type_for(doc, base_type, thickness_mm, cache, result):
    if thickness_mm in cache:
        return cache[thickness_mm]
    name = _wall_type_name(base_type, thickness_mm)
    existing_by_name = {}
    for wt in DB.FilteredElementCollector(doc).OfClass(DB.WallType):
        try:
            existing_by_name[elem_name(wt)] = wt
        except Exception:
            pass
    if name in existing_by_name:
        wt = existing_by_name[name]
        try:
            if abs(geo.to_mm(wt.Width) - float(thickness_mm)) <= 1.0:
                cache[thickness_mm] = wt
                return wt
        except Exception:
            pass
        # Name exists with a different width: pick a unique non-colliding name
        suffix = 2
        candidate = u"{} ({}mm)".format(name, thickness_mm)
        while candidate in existing_by_name:
            candidate = u"{} #{}".format(name, suffix)
            suffix += 1
        name = candidate
    wt = base_type.Duplicate(name)
    cs = wt.GetCompoundStructure()
    if cs is not None:
        layers = cs.GetLayers()
        idx = 0
        for i in range(layers.Count):
            if layers[i].Function == DB.MaterialFunctionAssignment.Structure:
                idx = i
                break
        # the core layer takes up whatever the other layers do not
        others = sum(layers[i].Width for i in range(layers.Count) if i != idx)
        target = geo.mm(thickness_mm)
        if others >= target:
            result.notes.append(
                u"Warning: '{}' outer layers ({:.0f} mm) >= target {} mm; core clamped to 1 mm."
                .format(elem_name(base_type), geo.to_mm(others), thickness_mm))
        cs.SetLayerWidth(idx, max(target - others, geo.mm(1)))
        wt.SetCompoundStructure(cs)
    result.notes.append(u"Wall type created: {}".format(name))
    cache[thickness_mm] = wt
    return wt


def create_walls(doc, items, level, base_type, height_ft, base_offset_ft,
                 structural, match_thickness, progress=None,
                 top_level=None, top_offset_ft=0.0):
    """items: [(x0, y0, x1, y1, thickness_ft or None)]."""
    result = RunResult("walls")
    cache = {}

    def body():
        z = level.Elevation
        for i, (x0, y0, x1, y1, thk) in enumerate(items):
            _tick(progress, i, len(items))
            if math.hypot(x1 - x0, y1 - y0) < TOL:
                result.skipped += 1
                continue
            try:
                wt = base_type
                if match_thickness and thk:
                    wt = _wall_type_for(doc, base_type, geo.round_to(geo.to_mm(thk), 1),
                                        cache, result)
                line = DB.Line.CreateBound(DB.XYZ(x0, y0, z), DB.XYZ(x1, y1, z))
                wall = DB.Wall.Create(doc, line, wt.Id, level.Id, height_ft,
                                      base_offset_ft, False, bool(structural))
                if wall is None:
                    result.fail()
                else:
                    if top_level is not None:
                        _set_param(wall, DB.BuiltInParameter.WALL_HEIGHT_TYPE, top_level.Id)
                        _set_param(wall, DB.BuiltInParameter.WALL_TOP_OFFSET, top_offset_ft)
                    result.created += 1
                    result.created_ids.append(wall.Id)
            except Exception as ex:
                result.fail(ex)

    return run_transaction(doc, "T3Lab Pro: CAD to Walls", body, result)


def _param_eid_val(elem, bip):
    try:
        p = elem.get_Parameter(bip)
        if p is not None and p.StorageType == DB.StorageType.ElementId:
            return eid_value(p.AsElementId())
    except Exception:
        pass
    return -1


def _param_double(elem, bip, default=0.0):
    try:
        p = elem.get_Parameter(bip)
        if p is not None and p.StorageType == DB.StorageType.Double:
            return float(p.AsDouble())
    except Exception:
        pass
    return default


def extract_wall_records(doc, walls):
    """Extract pure-Python wall dicts for straight Basic Walls."""
    records = []
    seen = set()
    for w in (walls or ()):
        if w is None:
            continue
        try:
            wid = eid_value(w.Id)
            if wid < 0 or wid in seen:
                continue
            seen.add(wid)
            wt = getattr(w, "WallType", None)
            if wt is None or wt.Kind != DB.WallKind.Basic:
                continue
            loc = getattr(w, "Location", None)
            curve = getattr(loc, "Curve", None) if loc is not None else None
            if not isinstance(curve, DB.Line):
                continue
            p0 = curve.GetEndPoint(0)
            p1 = curve.GetEndPoint(1)
            has_inserts = False
            try:
                has_inserts = w.FindInserts(True, True, True, True).Count > 0
            except Exception:
                has_inserts = False
            records.append({
                "id": wid,
                "x0": float(p0.X),
                "y0": float(p0.Y),
                "x1": float(p1.X),
                "y1": float(p1.Y),
                "width": float(getattr(wt, "Width", 0.0) or 0.0),
                "type_id": eid_value(wt.Id),
                "level_id": eid_value(getattr(w, "LevelId", None)),
                "base_offset": _param_double(w, DB.BuiltInParameter.WALL_BASE_OFFSET, 0.0),
                "top_level_id": _param_eid_val(w, DB.BuiltInParameter.WALL_HEIGHT_TYPE),
                "height": _param_double(w, DB.BuiltInParameter.WALL_USER_HEIGHT_PARAM, 0.0),
                "has_inserts": has_inserts,
            })
        except Exception:
            continue
    return records


def collect_walls_for_join(doc, uidoc, level):
    """Prioritize selected straight Basic Walls; fallback to all straight Basic Walls on `level`."""
    selected = []
    if uidoc is not None:
        try:
            for eid in uidoc.Selection.GetElementIds():
                el = doc.GetElement(eid)
                if isinstance(el, DB.Wall):
                    loc = getattr(el, "Location", None)
                    wt = getattr(el, "WallType", None)
                    if wt is not None and wt.Kind == DB.WallKind.Basic and loc is not None and isinstance(getattr(loc, "Curve", None), DB.Line):
                        selected.append(el)
        except Exception:
            selected = []
    if selected:
        return selected, u"{} selected wall(s)".format(len(selected))

    lvl_id = eid_value(level.Id) if level is not None else -1
    on_level = []
    for w in DB.FilteredElementCollector(doc).OfClass(DB.Wall):
        try:
            if lvl_id >= 0 and eid_value(w.LevelId) != lvl_id:
                continue
            wt = getattr(w, "WallType", None)
            loc = getattr(w, "Location", None)
            if wt is not None and wt.Kind == DB.WallKind.Basic and loc is not None and isinstance(getattr(loc, "Curve", None), DB.Line):
                on_level.append(w)
        except Exception:
            continue
    lvl_name = elem_name(level) if level is not None else "model"
    return on_level, u"{} wall(s) on {}".format(len(on_level), lvl_name)


def execute_wall_joins(doc, join_plan, progress=None):
    """Execute merges and corner extensions inside one Revit Transaction."""
    result = RunResult("wall joins")
    merges = list((join_plan or {}).get("merges") or ())
    extensions = list((join_plan or {}).get("extensions") or ())
    stats = (join_plan or {}).get("stats") or {}
    total = len(merges) + len(extensions)

    def _set_join_end(wall, end_idx, allow):
        try:
            if allow:
                DB.WallUtils.AllowWallJoinAtEnd(wall, end_idx)
            else:
                DB.WallUtils.DisallowWallJoinAtEnd(wall, end_idx)
        except Exception as ex:
            _log_op_error(u"WallUtils.SetJoinEnd(id={}, end={}, allow={})".format(eid_value(wall.Id), end_idx, allow), ex)

    def body():
        step_idx = 0
        for m in merges:
            _tick(progress, step_idx, max(total, 1))
            step_idx += 1
            try:
                master = doc.GetElement(make_eid(m["master_id"]))
                if master is None:
                    result.skipped += 1
                    continue
                z0 = master.Location.Curve.GetEndPoint(0).Z
                _set_join_end(master, 0, False)
                _set_join_end(master, 1, False)
                del_eids = List[DB.ElementId]()
                for did in m.get("delete_ids") or ():
                    dw = doc.GetElement(make_eid(did))
                    if dw is not None:
                        _set_join_end(dw, 0, False)
                        _set_join_end(dw, 1, False)
                        del_eids.Add(dw.Id)
                if del_eids.Count > 0:
                    doc.Delete(del_eids)
                master.Location.Curve = DB.Line.CreateBound(
                    DB.XYZ(m["x0"], m["y0"], z0),
                    DB.XYZ(m["x1"], m["y1"], z0),
                )
                _set_join_end(master, 0, True)
                _set_join_end(master, 1, True)
                result.created += 1
            except Exception as ex:
                result.fail(ex)

        for ext in extensions:
            _tick(progress, step_idx, max(total, 1))
            step_idx += 1
            try:
                wall = doc.GetElement(make_eid(ext["wall_id"]))
                if wall is None:
                    result.skipped += 1
                    continue
                z0 = wall.Location.Curve.GetEndPoint(0).Z
                end_idx = int(ext.get("end_idx", 1))
                _set_join_end(wall, end_idx, False)
                wall.Location.Curve = DB.Line.CreateBound(
                    DB.XYZ(ext["x0"], ext["y0"], z0),
                    DB.XYZ(ext["x1"], ext["y1"], z0),
                )
                _set_join_end(wall, end_idx, True)
                result.created += 1
            except Exception as ex:
                result.fail(ex)

        if result.created > 0:
            try:
                doc.Regenerate()
            except Exception as ex:
                _log_op_error(u"execute_wall_joins.Regenerate", ex)

    run_transaction(doc, "T3Lab Pro: Join Walls", body, result)
    if stats.get("collinear_gaps"):
        result.notes.append(
            u"Collinear gaps joined: {} (removed {} redundant wall segments)"
            .format(stats.get("collinear_gaps", 0), stats.get("walls_removed", 0))
        )
    if stats.get("corner_extended"):
        result.notes.append(u"Corner / T-junctions extended: {}".format(stats.get("corner_extended", 0)))
    if stats.get("skipped_has_inserts"):
        result.notes.append(u"Skipped (both walls have inserts): {}".format(stats.get("skipped_has_inserts", 0)))
    if stats.get("skipped_no_evidence"):
        result.notes.append(u"Skipped (no selected CAD layer in gap): {}".format(stats.get("skipped_no_evidence", 0)))
    return result


# ── Doors ──

DOOR_WIDTH_BIPS = (
    DB.BuiltInParameter.DOOR_WIDTH,
    DB.BuiltInParameter.FAMILY_WIDTH_PARAM,
)
DOOR_WIDTH_NAMES = ("Width", "Rough Width", "W", "b")
DOOR_HEIGHT_BIPS = (
    DB.BuiltInParameter.DOOR_HEIGHT,
    DB.BuiltInParameter.FAMILY_HEIGHT_PARAM,
)
DOOR_HEIGHT_NAMES = ("Height", "Rough Height", "H", "h")


def _read_double_param(elem, bips, names):
    for bip in bips:
        try:
            p = elem.get_Parameter(bip)
            if p is not None and p.StorageType == DB.StorageType.Double:
                return float(p.AsDouble())
        except Exception:
            pass
    for n in names:
        try:
            p = elem.LookupParameter(n)
            if p is not None and p.StorageType == DB.StorageType.Double:
                return float(p.AsDouble())
        except Exception:
            pass
    return None


def _write_double_param(elem, bips, names, value_ft):
    for bip in bips:
        try:
            p = elem.get_Parameter(bip)
            if p is not None and not p.IsReadOnly and p.StorageType == DB.StorageType.Double:
                p.Set(value_ft)
                return True
        except Exception:
            pass
    return _set_named(elem, names, value_ft)


def door_read_width(elem):
    return _read_double_param(elem, DOOR_WIDTH_BIPS, DOOR_WIDTH_NAMES)


def door_type_has_writable_width(symbol):
    for bip in DOOR_WIDTH_BIPS:
        try:
            p = symbol.get_Parameter(bip)
            if p is not None and not p.IsReadOnly and p.StorageType == DB.StorageType.Double:
                return True
        except Exception:
            pass
    for n in DOOR_WIDTH_NAMES:
        try:
            p = symbol.LookupParameter(n)
            if p is not None and not p.IsReadOnly and p.StorageType == DB.StorageType.Double:
                return True
        except Exception:
            pass
    return False


def _door_symbol_for(doc, base_symbol, width_mm, height_mm, match_width, cache):
    """Return (symbol, is_instance_sized) for a door width/height."""
    if base_symbol is None:
        return None, False
    if not match_width:
        return base_symbol, False

    fam_id = eid_value(base_symbol.Family.Id)
    key = (fam_id, int(width_mm), int(round(height_mm)))
    if key in cache:
        return cache[key]

    tname = u"{} - {}x{}mm".format(elem_name(base_symbol), int(width_mm), int(round(height_mm)))
    fam_syms = _family_symbols(doc, base_symbol)
    for s in fam_syms:
        if elem_name(s) == tname:
            w_ft = door_read_width(s)
            if w_ft is not None and abs(geo.to_mm(w_ft) - float(width_mm)) <= 1.0:
                cache[key] = (s, False)
                return cache[key]

    if not door_type_has_writable_width(base_symbol):
        cache[key] = (base_symbol, True)
        return cache[key]

    try:
        dup = base_symbol.Duplicate(tname)
    except Exception as ex:
        _log_op_error(u"_door_symbol_for.Duplicate({})".format(tname), ex)
        cache[key] = (base_symbol, True)
        return cache[key]

    w_ok = _write_double_param(dup, DOOR_WIDTH_BIPS, DOOR_WIDTH_NAMES, geo.mm(width_mm))
    if not w_ok:
        try:
            doc.Delete(dup.Id)
        except Exception as ex:
            _log_op_error(u"_door_symbol_for.Delete({})".format(tname), ex)
        cache[key] = (base_symbol, True)
        return cache[key]

    _write_double_param(dup, DOOR_HEIGHT_BIPS, DOOR_HEIGHT_NAMES, geo.mm(height_mm))
    cache[key] = (dup, False)
    return cache[key]


def _existing_door_points(doc, wall):
    pts = []
    try:
        door_bic = eid_value(DB.BuiltInCategory.OST_Doors)
        for ins_id in wall.FindInserts(True, False, False, False):
            el = doc.GetElement(ins_id)
            if el is None:
                continue
            cat = getattr(el, "Category", None)
            if cat is None or eid_value(cat.Id) != door_bic:
                continue
            loc = getattr(el, "Location", None)
            pt = getattr(loc, "Point", None) if loc is not None else None
            if pt is not None:
                pts.append((float(pt.X), float(pt.Y)))
    except Exception:
        pass
    return pts


_DOOR_VAL_ERRORS = {"errors": []}


class T3ProSilentRollbackOnError(DB.IFailuresPreprocessor):
    """Delete warnings; on Error (e.g. 'Can't make type'), roll back silently with no 30-Error dialog."""
    __namespace__ = clr_namespace('T3ProDoorTypeValidator')

    def PreprocessFailures(self, failuresAccessor):
        has_error = False
        try:
            for failure in failuresAccessor.GetFailureMessages():
                sev = failure.GetSeverity()
                if sev == DB.FailureSeverity.Warning:
                    failuresAccessor.DeleteWarning(failure)
                elif sev == DB.FailureSeverity.Error:
                    has_error = True
                    try:
                        desc = (failure.GetDescriptionText() or "").strip().splitlines()[0]
                    except Exception:
                        desc = "Revit family/type error"
                    if desc and desc not in _DOOR_VAL_ERRORS["errors"]:
                        _DOOR_VAL_ERRORS["errors"].append(desc)
        except Exception:
            pass
        if has_error:
            try:
                opts = failuresAccessor.GetFailureHandlingOptions()
                opts.SetClearAfterRollback(True)
                failuresAccessor.SetFailureHandlingOptions(opts)
            except Exception:
                pass
            return DB.FailureProcessingResult.ProceedWithRollBack
        return DB.FailureProcessingResult.Continue


def _write_door_debug_log(payload):
    try:
        log_path = get_log_path("door_run_debug.json")
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return log_path
    except Exception:
        return None


def _preflight_validate_door_type(doc, base_symbol, width_mm, height_mm, cache):
    """Validate/create a door type in its own short transaction with silent rollback on error.

    Returns (symbol, is_instance_sized, error_msg_or_None).
    """
    fam_id = eid_value(base_symbol.Family.Id)
    key = (fam_id, int(width_mm), int(round(height_mm)))
    if key in cache:
        return cache[key][0], cache[key][1], None

    tname = u"{} - {}x{}mm".format(elem_name(base_symbol), int(width_mm), int(round(height_mm)))
    for s in _family_symbols(doc, base_symbol):
        if elem_name(s) == tname:
            w_ft = door_read_width(s)
            if w_ft is not None and abs(geo.to_mm(w_ft) - float(width_mm)) <= 1.0:
                cache[key] = (s, False)
                return s, False, None

    if not door_type_has_writable_width(base_symbol):
        cache[key] = (base_symbol, True)
        return base_symbol, True, None

    _DOOR_VAL_ERRORS["errors"] = []
    dup_sym = None
    is_inst = False
    err_msg = None
    with disposing(DB.Transaction(doc, "T3Lab Pro: Validate Door Type")) as t:
        t.Start()
        try:
            opts = t.GetFailureHandlingOptions()
            opts.SetFailuresPreprocessor(T3ProSilentRollbackOnError())
            opts.SetClearAfterRollback(True)
            t.SetFailureHandlingOptions(opts)
        except Exception:
            pass
        try:
            dup = base_symbol.Duplicate(tname)
            w_ok = _write_double_param(dup, DOOR_WIDTH_BIPS, DOOR_WIDTH_NAMES, geo.mm(width_mm))
            if not w_ok:
                try:
                    doc.Delete(dup.Id)
                except Exception as ex:
                    _log_op_error(u"_preflight_validate_door_type.Delete({})".format(tname), ex)
                dup_sym = base_symbol
                is_inst = True
            else:
                _write_double_param(dup, DOOR_HEIGHT_BIPS, DOOR_HEIGHT_NAMES, geo.mm(height_mm))
                doc.Regenerate()
                dup_sym = dup
        except Exception as ex:
            err_msg = str(ex).strip().splitlines()[0] if str(ex).strip() else type(ex).__name__
        if err_msg is not None:
            t.RollBack()
        else:
            status = t.Commit()
            if status != DB.TransactionStatus.Committed:
                err_msg = (u"; ".join(_DOOR_VAL_ERRORS["errors"][:2])
                           or u"Revit rejected type '{}' (status: {})".format(tname, status))
                dup_sym = None

    if err_msg is not None or dup_sym is None:
        return None, False, (err_msg or u"Could not create type '{}'".format(tname))
    cache[key] = (dup_sym, is_inst)
    return dup_sym, is_inst, None


def create_doors(doc, items, level, single_sym, double_sym, sliding_sym=None,
                 height_ft=None, sill_ft=0.0, match_width=True, auto_flip=True,
                 invert_hand=False, skip_existing=True, progress=None,
                 debug_context=None):
    """Place doors on host walls in one TransactionGroup (1 Ctrl+Z):
    Phase 1: Pre-flight validate/create types silently (no 30-Error dialog).
    Phase 2: Place valid doors + 3-pass batch Regenerate (Place -> Facing -> Hand).
    Always writes `door_run_debug.json` via `get_log_path`.
    """
    result = RunResult("doors")
    height_ft = geo.mm(2200) if height_ft is None else height_ft
    height_mm = geo.to_mm(height_ft)
    dup_tol = geo.mm(300)
    cache = {}
    failed_types = []
    bad_type_keys = set()
    failed_instances = []
    placed_debug = []

    def _base_for(kind):
        if kind == "sliding":
            return sliding_sym
        if kind == "double":
            return double_sym
        return single_sym

    with disposing(DB.TransactionGroup(doc, "T3Lab Pro: CAD to Doors")) as grp:
        grp.Start()

        # Phase 1: Pre-flight validate every unique (kind, width_mm) when match_width=True
        if match_width:
            seen_types = set()
            for item in items:
                kind = item["kind"]
                w_mm = int(item["width_mm"])
                base_sym = _base_for(kind)
                if base_sym is None:
                    continue
                tkey = (kind, eid_value(base_sym.Family.Id), w_mm)
                if tkey in seen_types:
                    continue
                seen_types.add(tkey)
                sym, _is_inst, err_msg = _preflight_validate_door_type(
                    doc, base_sym, w_mm, height_mm, cache
                )
                if sym is None:
                    bad_type_keys.add(tkey)
                    failed_types.append({
                        "kind": kind,
                        "base_family": elem_name(base_sym),
                        "width_mm": w_mm,
                        "height_mm": round(height_mm, 1),
                        "error": err_msg,
                        "suggestion": "Try a simpler flush door family (e.g. M_Single-Flush) or check min family width.",
                    })

        # Phase 2: Place valid doors & 3-pass Regenerate for Facing & Hand
        def body():
            z = level.Elevation
            wall_cache = {}
            existing_by_wall = {}
            placed = []

            for i, item in enumerate(items):
                _tick(progress, i, len(items))
                kind = item["kind"]
                base_sym = _base_for(kind)
                if base_sym is None:
                    result.skipped += 1
                    continue

                w_mm = int(item["width_mm"])
                tkey = (kind, eid_value(base_sym.Family.Id), w_mm)
                if match_width and tkey in bad_type_keys:
                    result.skipped += 1
                    continue

                wid = item["wall_id"]
                if wid not in wall_cache:
                    wall_cache[wid] = doc.GetElement(make_eid(wid))
                host_wall = wall_cache[wid]
                if host_wall is None:
                    result.fail()
                    continue

                wall_w_mm = item.get("wall_width_mm")
                if wall_w_mm is None:
                    try:
                        wall_w_mm = round(geo.to_mm(host_wall.WallType.Width), 1)
                    except Exception:
                        wall_w_mm = 0.0

                cx, cy = item["cx"], item["cy"]
                if skip_existing:
                    if wid not in existing_by_wall:
                        existing_by_wall[wid] = _existing_door_points(doc, host_wall)
                    if any(math.hypot(cx - ex, cy - ey) < dup_tol for ex, ey in existing_by_wall[wid]):
                        result.skipped += 1
                        continue

                try:
                    if match_width:
                        ckey = (eid_value(base_sym.Family.Id), w_mm, int(round(height_mm)))
                        sym, is_inst_sized = cache.get(ckey, (base_sym, False))
                    else:
                        sym, is_inst_sized = base_sym, False
                    _ensure_active(doc, sym)
                    inst = doc.Create.NewFamilyInstance(
                        DB.XYZ(cx, cy, z), sym, host_wall, level,
                        DB.Structure.StructuralType.NonStructural,
                    )
                    if inst is None:
                        result.fail()
                        failed_instances.append({
                            "x_mm": round(geo.to_mm(cx), 1),
                            "y_mm": round(geo.to_mm(cy), 1),
                            "kind": kind,
                            "width_mm": w_mm,
                            "host_wall_width_mm": wall_w_mm,
                            "error": "NewFamilyInstance returned None",
                        })
                        continue
                    if sill_ft:
                        _set_param(inst, DB.BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM, sill_ft)
                    if is_inst_sized and match_width:
                        _write_double_param(inst, DOOR_WIDTH_BIPS, DOOR_WIDTH_NAMES, geo.mm(w_mm))
                        _write_double_param(inst, DOOR_HEIGHT_BIPS, DOOR_HEIGHT_NAMES, height_ft)
                    if skip_existing:
                        existing_by_wall.setdefault(wid, []).append((cx, cy))
                    result.created += 1
                    result.created_ids.append(inst.Id)
                    placed.append([inst, item, wall_w_mm, False, False])
                except Exception as ex:
                    result.fail(ex)
                    msg = str(ex).strip().splitlines()[0] if str(ex).strip() else type(ex).__name__
                    failed_instances.append({
                        "x_mm": round(geo.to_mm(cx), 1),
                        "y_mm": round(geo.to_mm(cy), 1),
                        "kind": kind,
                        "width_mm": w_mm,
                        "host_wall_width_mm": wall_w_mm,
                        "error": msg,
                    })

            if placed:
                # Pass 1 -> Regenerate before reading FacingOrientation
                try:
                    doc.Regenerate()
                except Exception as ex:
                    _log_op_error(u"create_doors.Regenerate(pass1)", ex)

                if auto_flip:
                    # Pass 2: Flip FacingOrientation
                    for rec in placed:
                        inst, item = rec[0], rec[1]
                        try:
                            fx, fy = item["facing"]
                            fo = inst.FacingOrientation
                            if (fo.X * fx + fo.Y * fy) < 0.0:
                                inst.flipFacing()
                                rec[3] = True
                        except Exception as ex:
                            _log_op_error(u"create_doors.flipFacing(id={})".format(eid_value(inst.Id)), ex)

                    # Regenerate AFTER flipFacing so HandOrientation reflects updated frame
                    try:
                        doc.Regenerate()
                    except Exception as ex:
                        _log_op_error(u"create_doors.Regenerate(pass2)", ex)

                    # Pass 3: Flip HandOrientation
                    for rec in placed:
                        inst, item = rec[0], rec[1]
                        try:
                            hx, hy = item["hand"]
                            ho = inst.HandOrientation
                            dot_h = ho.X * hx + ho.Y * hy
                            if (dot_h < 0.0) != bool(invert_hand):
                                inst.flipHand()
                                rec[4] = True
                        except Exception as ex:
                            _log_op_error(u"create_doors.flipHand(id={})".format(eid_value(inst.Id)), ex)

                    try:
                        doc.Regenerate()
                    except Exception as ex:
                        _log_op_error(u"create_doors.Regenerate(pass3)", ex)

                # Collect final telemetry for debug log
                for inst, item, wall_w_mm, f_flipped, h_flipped in placed:
                    try:
                        fo = inst.FacingOrientation
                        af = [round(float(fo.X), 4), round(float(fo.Y), 4)]
                    except Exception:
                        af = [0.0, 0.0]
                    try:
                        ho = inst.HandOrientation
                        ah = [round(float(ho.X), 4), round(float(ho.Y), 4)]
                    except Exception:
                        ah = [0.0, 0.0]
                    try:
                        mirrored = bool(inst.Mirrored)
                    except Exception:
                        mirrored = False
                    placed_debug.append({
                        "x_mm": round(geo.to_mm(item["cx"]), 1),
                        "y_mm": round(geo.to_mm(item["cy"]), 1),
                        "kind": item["kind"],
                        "width_mm": int(item["width_mm"]),
                        "wall_width_mm": wall_w_mm,
                        "wall_dir": [round(float(item.get("wall_dir", (0, 0))[0]), 4),
                                     round(float(item.get("wall_dir", (0, 0))[1]), 4)],
                        "target_facing": [round(float(item["facing"][0]), 4),
                                          round(float(item["facing"][1]), 4)],
                        "target_hand": [round(float(item["hand"][0]), 4),
                                        round(float(item["hand"][1]), 4)],
                        "actual_facing": af,
                        "actual_hand": ah,
                        "facing_flipped": f_flipped,
                        "hand_flipped": h_flipped,
                        "mirrored": mirrored,
                    })

        run_transaction(doc, "T3Lab Pro: Place Doors", body, result)
        if result.created > 0:
            grp.Assimilate()
        else:
            grp.RollBack()

    if failed_types:
        names = u", ".join(u"{} {}mm".format(ft["kind"], ft["width_mm"]) for ft in failed_types[:5])
        result.notes.append(
            u"Skipped {} incompatible door type(s) ({}) — try a simpler flush family (e.g. M_Single-Flush)."
            .format(len(failed_types), names)
        )
    if failed_instances:
        thin = [fi for fi in failed_instances if fi.get("host_wall_width_mm", 999) <= 120.0]
        if thin:
            result.notes.append(
                u"Thin-wall placement failures ({} on <=120 mm walls): check door frame depth."
                .format(len(thin))
            )
        sample = u", ".join(u"({:.0f}, {:.0f} mm)".format(fi["x_mm"], fi["y_mm"]) for fi in failed_instances[:5])
        more = u" (+{} more)".format(len(failed_instances) - 5) if len(failed_instances) > 5 else u""
        result.notes.append(u"Failed placement coordinates: {}{}".format(sample, more))

    ctx = debug_context or {}
    debug_payload = {
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "cad_name": ctx.get("cad_name", ""),
        "level_name": ctx.get("level_name", elem_name(level) if level is not None else ""),
        "selected_layers": list(ctx.get("selected_layers") or ()),
        "options": dict(ctx.get("options") or {}),
        "summary": {
            "created": result.created,
            "failed": result.failed,
            "skipped": result.skipped,
            "failed_types_count": len(failed_types),
            "skipped_windows": int(ctx.get("skipped_windows", 0)),
        },
        "placed_doors": placed_debug,
        "failed_types": failed_types,
        "failed_instances": failed_instances,
        "rejected_arcs": list(ctx.get("rejected_arcs") or ())[:100],
        "skipped_windows": list(ctx.get("skipped_windows_list") or ()),
    }
    log_path = _write_door_debug_log(debug_payload)
    if log_path:
        result.notes.append(u"Debug log: {}".format(log_path))
    return result


# ── Windows ──

WINDOW_WIDTH_BIPS = (
    DB.BuiltInParameter.WINDOW_WIDTH,
    DB.BuiltInParameter.FAMILY_WIDTH_PARAM,
)
WINDOW_WIDTH_NAMES = ("Width", "Rough Width", "W", "b")
WINDOW_HEIGHT_BIPS = (
    DB.BuiltInParameter.WINDOW_HEIGHT,
    DB.BuiltInParameter.FAMILY_HEIGHT_PARAM,
)
WINDOW_HEIGHT_NAMES = ("Height", "Rough Height", "H", "h")


def window_read_width(elem):
    return _read_double_param(elem, WINDOW_WIDTH_BIPS, WINDOW_WIDTH_NAMES)


def window_type_has_writable_width(symbol):
    for bip in WINDOW_WIDTH_BIPS:
        try:
            p = symbol.get_Parameter(bip)
            if p is not None and not p.IsReadOnly and p.StorageType == DB.StorageType.Double:
                return True
        except Exception:
            pass
    for n in WINDOW_WIDTH_NAMES:
        try:
            p = symbol.LookupParameter(n)
            if p is not None and not p.IsReadOnly and p.StorageType == DB.StorageType.Double:
                return True
        except Exception:
            pass
    return False


def _existing_window_points(doc, wall):
    pts = []
    try:
        win_bic = eid_value(DB.BuiltInCategory.OST_Windows)
        for ins_id in wall.FindInserts(True, False, False, False):
            el = doc.GetElement(ins_id)
            if el is None:
                continue
            cat = getattr(el, "Category", None)
            if cat is None or eid_value(cat.Id) != win_bic:
                continue
            loc = getattr(el, "Location", None)
            pt = getattr(loc, "Point", None) if loc is not None else None
            if pt is not None:
                pts.append((float(pt.X), float(pt.Y)))
    except Exception as ex:
        _log_op_error(u"_existing_window_points(wall={})".format(eid_value(wall.Id)), ex)
    return pts


def _write_window_debug_log(payload):
    try:
        log_path = get_log_path("window_run_debug.json")
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return log_path
    except Exception:
        return None


def _preflight_validate_window_type(doc, base_symbol, width_mm, height_mm, cache):
    """Validate/create a window type in its own short transaction with silent rollback on error.

    Returns (symbol, is_instance_sized, error_msg_or_None).
    """
    fam_id = eid_value(base_symbol.Family.Id)
    key = (fam_id, int(width_mm), int(round(height_mm)))
    if key in cache:
        return cache[key][0], cache[key][1], None

    tname = u"{} - {}x{}mm".format(elem_name(base_symbol), int(width_mm), int(round(height_mm)))
    for s in _family_symbols(doc, base_symbol):
        if elem_name(s) == tname:
            w_ft = window_read_width(s)
            if w_ft is not None and abs(geo.to_mm(w_ft) - float(width_mm)) <= 1.0:
                cache[key] = (s, False)
                return s, False, None

    if not window_type_has_writable_width(base_symbol):
        cache[key] = (base_symbol, True)
        return base_symbol, True, None

    _DOOR_VAL_ERRORS["errors"] = []
    dup_sym = None
    is_inst = False
    err_msg = None
    with disposing(DB.Transaction(doc, "T3Lab Pro: Validate Window Type")) as t:
        t.Start()
        try:
            opts = t.GetFailureHandlingOptions()
            opts.SetFailuresPreprocessor(T3ProSilentRollbackOnError())
            opts.SetClearAfterRollback(True)
            t.SetFailureHandlingOptions(opts)
        except Exception:
            pass
        try:
            dup = base_symbol.Duplicate(tname)
            w_ok = _write_double_param(dup, WINDOW_WIDTH_BIPS, WINDOW_WIDTH_NAMES, geo.mm(width_mm))
            if not w_ok:
                try:
                    doc.Delete(dup.Id)
                except Exception as ex:
                    _log_op_error(u"_preflight_validate_window_type.Delete({})".format(tname), ex)
                dup_sym = base_symbol
                is_inst = True
            else:
                _write_double_param(dup, WINDOW_HEIGHT_BIPS, WINDOW_HEIGHT_NAMES, geo.mm(height_mm))
                doc.Regenerate()
                dup_sym = dup
        except Exception as ex:
            err_msg = str(ex).strip().splitlines()[0] if str(ex).strip() else type(ex).__name__
        if err_msg is not None:
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()
            return None, False, err_msg
        status = t.Commit()
        if status != DB.TransactionStatus.Committed or dup_sym is None:
            reason = ("; ".join(_DOOR_VAL_ERRORS["errors"][:2])
                      if _DOOR_VAL_ERRORS["errors"]
                      else u"Transaction status: {}".format(status))
            return None, False, reason

    cache[key] = (dup_sym, is_inst)
    return dup_sym, is_inst, None


def create_windows(doc, items, level, base_sym, height_ft=None, sill_ft=None,
                   match_width=True, skip_existing=True, progress=None,
                   debug_context=None):
    """Place windows on host walls in one TransactionGroup (1 Ctrl+Z):
    Phase 1: Pre-flight validate/create types silently (no Error dialog).
    Phase 2: Place valid windows, set sill height, write window_run_debug.json.
    """
    result = RunResult("windows")
    height_ft = geo.mm(1400) if height_ft is None else height_ft
    sill_ft = geo.mm(900) if sill_ft is None else sill_ft
    height_mm = geo.to_mm(height_ft)
    dup_tol = geo.mm(300)
    cache = {}
    failed_types = []
    bad_type_keys = set()
    failed_instances = []
    placed_debug = []

    with disposing(DB.TransactionGroup(doc, "T3Lab Pro: CAD to Windows")) as grp:
        grp.Start()

        if match_width and base_sym is not None:
            seen_widths = set()
            for item in items:
                w_mm = int(item["width_mm"])
                if w_mm in seen_widths:
                    continue
                seen_widths.add(w_mm)
                sym, _is_inst, err_msg = _preflight_validate_window_type(
                    doc, base_sym, w_mm, height_mm, cache
                )
                if sym is None:
                    bad_type_keys.add(w_mm)
                    failed_types.append({
                        "base_family": elem_name(base_sym),
                        "width_mm": w_mm,
                        "height_mm": round(height_mm, 1),
                        "error": err_msg,
                        "suggestion": "Try a simpler fixed window family or check minimum family width.",
                    })

        def body():
            z = level.Elevation
            wall_cache = {}
            existing_by_wall = {}
            for i, item in enumerate(items):
                _tick(progress, i, len(items))
                if base_sym is None:
                    result.skipped += 1
                    continue
                w_mm = int(item["width_mm"])
                if match_width and w_mm in bad_type_keys:
                    result.skipped += 1
                    continue

                wid = item["wall_id"]
                if wid not in wall_cache:
                    wall_cache[wid] = doc.GetElement(make_eid(wid))
                host_wall = wall_cache[wid]
                if host_wall is None:
                    result.fail()
                    continue

                wall_w_mm = item.get("wall_width_mm")
                if wall_w_mm is None:
                    try:
                        wall_w_mm = round(geo.to_mm(host_wall.WallType.Width), 1)
                    except Exception:
                        wall_w_mm = 0.0

                cx, cy = item["cx"], item["cy"]
                if skip_existing:
                    if wid not in existing_by_wall:
                        existing_by_wall[wid] = _existing_window_points(doc, host_wall)
                    if any(math.hypot(cx - ex, cy - ey) < dup_tol for ex, ey in existing_by_wall[wid]):
                        result.skipped += 1
                        continue

                try:
                    if match_width:
                        ckey = (eid_value(base_sym.Family.Id), w_mm, int(round(height_mm)))
                        sym, is_inst_sized = cache.get(ckey, (base_sym, False))
                    else:
                        sym, is_inst_sized = base_sym, False
                    _ensure_active(doc, sym)
                    inst = doc.Create.NewFamilyInstance(
                        DB.XYZ(cx, cy, z + float(sill_ft)), sym, host_wall, level,
                        DB.Structure.StructuralType.NonStructural,
                    )
                    if inst is None:
                        result.fail()
                        failed_instances.append({
                            "x_mm": round(geo.to_mm(cx), 1),
                            "y_mm": round(geo.to_mm(cy), 1),
                            "width_mm": w_mm,
                            "host_wall_width_mm": wall_w_mm,
                            "error": "NewFamilyInstance returned None",
                        })
                        continue
                    _set_param(inst, DB.BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM, float(sill_ft))
                    if is_inst_sized and match_width:
                        _write_double_param(inst, WINDOW_WIDTH_BIPS, WINDOW_WIDTH_NAMES, geo.mm(w_mm))
                        _write_double_param(inst, WINDOW_HEIGHT_BIPS, WINDOW_HEIGHT_NAMES, height_ft)
                    if skip_existing:
                        existing_by_wall.setdefault(wid, []).append((cx, cy))
                    result.created += 1
                    result.created_ids.append(inst.Id)
                    placed_debug.append({
                        "x_mm": round(geo.to_mm(cx), 1),
                        "y_mm": round(geo.to_mm(cy), 1),
                        "width_mm": w_mm,
                        "sill_mm": round(geo.to_mm(sill_ft), 1),
                        "height_mm": round(height_mm, 1),
                        "wall_width_mm": wall_w_mm,
                    })
                except Exception as ex:
                    result.fail(ex)
                    msg = str(ex).strip().splitlines()[0] if str(ex).strip() else type(ex).__name__
                    _log_op_error(u"create_windows.NewFamilyInstance(w={}mm)".format(w_mm), ex)
                    failed_instances.append({
                        "x_mm": round(geo.to_mm(cx), 1),
                        "y_mm": round(geo.to_mm(cy), 1),
                        "width_mm": w_mm,
                        "host_wall_width_mm": wall_w_mm,
                        "error": msg,
                    })

        run_transaction(doc, "T3Lab Pro: Place Windows", body, result)
        if result.created > 0:
            grp.Assimilate()
        else:
            grp.RollBack()

    if failed_types:
        names = u", ".join(u"{}mm".format(ft["width_mm"]) for ft in failed_types[:5])
        result.notes.append(
            u"Skipped {} incompatible window type(s) ({}).".format(len(failed_types), names)
        )
    if failed_instances:
        result.notes.append(
            u"Failed to place {} window instance(s) (see debug log).".format(len(failed_instances))
        )

    ctx = debug_context or {}
    debug_payload = {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "cad_name": ctx.get("cad_name", ""),
        "level_name": ctx.get("level_name", ""),
        "selected_layers": list(ctx.get("selected_layers") or ()),
        "options": dict(ctx.get("options") or {}),
        "summary": {
            "created": result.created,
            "failed": result.failed,
            "skipped": result.skipped,
            "failed_types_count": len(failed_types),
            "skipped_doors_or_sliding": int(ctx.get("skipped_doors_or_sliding", 0)),
        },
        "placed_windows": placed_debug,
        "failed_types": failed_types,
        "failed_instances": failed_instances,
        "debug_skipped_doors_or_sliding": list(ctx.get("debug_skipped_doors_or_sliding") or ()),
    }
    log_path = _write_window_debug_log(debug_payload)
    if log_path:
        result.notes.append(u"Debug log: {}".format(log_path))
    return result


def create_parts(doc, profiles, bic, tx_name, progress=None):
    """profiles: [(outer_loop, [hole loops], bottom_z_ft, height_ft)] -> DirectShapes."""
    result = RunResult("parts")

    def body():
        for i, (outer, holes, z_ft, height_ft) in enumerate(profiles):
            _tick(progress, i, len(profiles))
            try:
                ds = directshape_extrusion(doc, bic, profile(outer, holes, 0.0), z_ft, height_ft)
                if ds is None:
                    result.fail()
                else:
                    result.created += 1
            except Exception as ex:
                result.fail(ex)

    return run_transaction(doc, tx_name, body, result)


def create_floors(doc, groups, floor_type_id, level, offset_ft, structural, progress=None):
    """groups: [(outer_loop, [hole loops])]."""
    result = RunResult("floors")
    holes_dropped = [0]

    def make(loops):
        return DB.Floor.Create(doc, loops, floor_type_id, level.Id, bool(structural), None, 0.0)

    def body():
        z = level.Elevation
        for i, (outer, holes) in enumerate(groups):
            _tick(progress, i, len(groups))
            try:
                try:
                    floor = make(profile(outer, holes, z))
                except Exception:
                    if not holes:
                        raise
                    floor = make(profile(outer, [], z))
                    holes_dropped[0] += len(holes)
                if floor is None:
                    result.fail()
                    continue
                if offset_ft:
                    _set_param(floor, DB.BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM, offset_ft)
                result.created += 1
            except Exception as ex:
                result.fail(ex)

    run_transaction(doc, "T3Lab Pro: CAD to Floors", body, result)
    if holes_dropped[0]:
        result.notes.append("Openings Revit rejected (floor made without them): {}"
                            .format(holes_dropped[0]))
    return result


def create_ceilings(doc, groups, ceiling_type_id, level, offset_ft, progress=None):
    result = RunResult("ceilings")
    holes_dropped = [0]

    def body():
        z = level.Elevation
        for i, (outer, holes) in enumerate(groups):
            _tick(progress, i, len(groups))
            try:
                try:
                    ceiling = DB.Ceiling.Create(doc, profile(outer, holes, z), ceiling_type_id, level.Id)
                except Exception:
                    if not holes:
                        raise
                    ceiling = DB.Ceiling.Create(doc, profile(outer, [], z), ceiling_type_id, level.Id)
                    holes_dropped[0] += len(holes)
                if ceiling is None:
                    result.fail()
                    continue
                _set_param(ceiling, DB.BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM, offset_ft)
                result.created += 1
            except Exception as ex:
                result.fail(ex)

    run_transaction(doc, "T3Lab Pro: CAD to Ceilings", body, result)
    if holes_dropped[0]:
        result.notes.append("Openings Revit rejected (ceiling made without them): {}"
                            .format(holes_dropped[0]))
    return result


def create_rooms(doc, level, view, edges, points, make_lines, make_rooms,
                 room_name, skip_existing, progress=None):
    """Room separation lines along `edges` (in `view`) and rooms at `points`."""
    result = RunResult("rooms" if make_rooms else "room separation lines")
    lines_made = [0]
    stats = {"occupied": 0, "open": 0}

    def body():
        z = level.Elevation
        total = len(points) + (1 if make_lines else 0)
        if make_lines and edges:
            _tick(progress, 0, total)
            plane = DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, DB.XYZ(0, 0, z))
            sp = DB.SketchPlane.Create(doc, plane)
            carr = DB.CurveArray()
            short = doc.Application.ShortCurveTolerance
            for e in edges:
                try:
                    c = curve_from_edge(e, z)
                    if c.Length > short:
                        carr.Append(c)
                    else:
                        result.skipped += 1
                except Exception:
                    result.skipped += 1
            made = doc.Create.NewRoomBoundaryLines(sp, carr, view)
            lines_made[0] = made.Size if made is not None else 0
            if not make_rooms:
                result.created = lines_made[0]
            doc.Regenerate()
        if not make_rooms:
            return
        new_rooms = []
        for i, (x, y) in enumerate(points):
            _tick(progress, i + 1, total)
            try:
                if skip_existing and doc.GetRoomAtPoint(DB.XYZ(x, y, z + 1.0)) is not None:
                    stats["occupied"] += 1
                    result.skipped += 1
                    continue
                room = doc.Create.NewRoom(level, DB.UV(x, y))
                if room is None:
                    result.fail()
                    continue
                if room_name:
                    _set_param(room, DB.BuiltInParameter.ROOM_NAME, room_name)
                new_rooms.append(room)
            except Exception as ex:
                result.fail(ex)
        doc.Regenerate()
        for room in new_rooms:
            try:
                if room.Area <= 1e-6:
                    doc.Delete(room.Id)          # not enclosed: do not leave junk
                    stats["open"] += 1
                    result.skipped += 1
                else:
                    result.created += 1
            except Exception:
                result.created += 1

    run_transaction(doc, "T3Lab Pro: CAD to Rooms", body, result)
    if make_rooms and make_lines:
        result.notes.append("Room separation lines drawn: {}".format(lines_made[0]))
    if stats["occupied"]:
        result.notes.append("Outlines that already hold a room: {}".format(stats["occupied"]))
    if stats["open"]:
        result.notes.append("Outlines that are not enclosed in Revit (room removed): {}"
                            .format(stats["open"]))
    return result


RECT_WIDTH_PARAMS = ("b", "Width", "B", "W")
RECT_DEPTH_PARAMS = ("h", "Depth", "H", "D")
ROUND_PARAMS = ("d", "Diameter", "D", "b")


def create_columns(doc, footprints, level, top_level, height_ft, rect_symbol,
                   round_symbol, structural, match_size, rotate, step_ft, progress=None,
                   size_unit=None, base_offset_ft=0.0, top_offset_ft=0.0):
    """Sizes are rounded to `step_ft` (feet); per-size types are named in
    `size_unit` (mm or inches, see `geo.footprint_type_name`)."""
    result = RunResult("columns")
    stype = DB.Structure.StructuralType.Column if structural \
        else DB.Structure.StructuralType.NonStructural
    caches = {}
    size_failed = [0]

    def symbol_for(fp):
        base = rect_symbol if fp["shape"] == "rect" else round_symbol
        if base is None:
            return None
        if not match_size:
            return base
        key = eid_value(base.Family.Id)
        cache = caches.setdefault(key, {})
        fam_syms = cache.setdefault("__symbols__", _family_symbols(doc, base))
        w, d = geo.footprint_size(fp, step_ft)
        if fp["shape"] == "round":
            sizes = [(ROUND_PARAMS, w)]
        else:
            sizes = [(RECT_WIDTH_PARAMS, w), (RECT_DEPTH_PARAMS, d)]
        sym, ok = _duplicate_sized(doc, base, geo.footprint_type_name(fp, step_ft, size_unit),
                                   sizes, cache, fam_syms)
        if not ok:
            size_failed[0] += 1
        return sym

    def body():
        z = level.Elevation
        for i, fp in enumerate(footprints):
            _tick(progress, i, len(footprints))
            try:
                sym = symbol_for(fp)
                if sym is None:
                    result.skipped += 1
                    continue
                _ensure_active(doc, sym)
                p = DB.XYZ(fp["cx"], fp["cy"], z)
                inst = doc.Create.NewFamilyInstance(p, sym, level, stype)
                if inst is None:
                    result.fail()
                    continue
                _set_param(inst, DB.BuiltInParameter.FAMILY_BASE_LEVEL_OFFSET_PARAM, base_offset_ft)
                if top_level is not None:
                    _set_param(inst, DB.BuiltInParameter.FAMILY_TOP_LEVEL_PARAM, top_level.Id)
                    _set_param(inst, DB.BuiltInParameter.FAMILY_TOP_LEVEL_OFFSET_PARAM, top_offset_ft)
                else:
                    _set_param(inst, DB.BuiltInParameter.FAMILY_TOP_LEVEL_PARAM, level.Id)
                    _set_param(inst, DB.BuiltInParameter.FAMILY_TOP_LEVEL_OFFSET_PARAM, base_offset_ft + height_ft)
                if rotate and abs(fp["angle"]) > 1e-6:
                    axis = DB.Line.CreateBound(p, p + DB.XYZ.BasisZ)
                    DB.ElementTransformUtils.RotateElement(doc, inst.Id, axis, fp["angle"])
                result.created += 1
            except Exception as ex:
                result.fail(ex)

    run_transaction(doc, "T3Lab Pro: CAD to Columns", body, result)
    if size_failed[0]:
        result.notes.append("Placed with the chosen type because its family has no "
                            "size parameter (b/h, Width/Depth, d/Diameter): {}".format(size_failed[0]))
    return result


BEAM_WIDTH_PARAMS = ("b", "Width", "B", "W")
BEAM_HEIGHT_PARAMS = ("h", "Height", "H", "Depth", "d")


def create_beams(doc, items, level, base_symbol, z_offset_ft, match_size, progress=None):
    """items: [(x0, y0, x1, y1, width_mm, height_mm)]."""
    result = RunResult("beams")
    cache = {}
    fam_syms = _family_symbols(doc, base_symbol)
    size_failed = [0]

    def body():
        z = level.Elevation + z_offset_ft
        for i, (x0, y0, x1, y1, w_mm, h_mm) in enumerate(items):
            _tick(progress, i, len(items))
            if math.hypot(x1 - x0, y1 - y0) < geo.mm(100):
                result.skipped += 1
                continue
            try:
                sym = base_symbol
                if match_size:
                    sym, ok = _duplicate_sized(
                        doc, base_symbol, "{}x{}mm".format(int(w_mm), int(h_mm)),
                        [(BEAM_WIDTH_PARAMS, geo.mm(w_mm)), (BEAM_HEIGHT_PARAMS, geo.mm(h_mm))],
                        cache, fam_syms)
                    if not ok:
                        size_failed[0] += 1
                _ensure_active(doc, sym)
                line = DB.Line.CreateBound(DB.XYZ(x0, y0, z), DB.XYZ(x1, y1, z))
                beam = doc.Create.NewFamilyInstance(line, sym, level,
                                                    DB.Structure.StructuralType.Beam)
                if beam is None:
                    result.fail()
                else:
                    result.created += 1
            except Exception as ex:
                result.fail(ex)

    run_transaction(doc, "T3Lab Pro: CAD to Beams", body, result)
    if size_failed[0]:
        result.notes.append("Placed with the chosen type because its family has no "
                            "b/h (Width/Height) parameter: {}".format(size_failed[0]))
    return result


def create_grids(doc, lines, names, grid_type_id, taken_names, progress=None):
    """lines: [(x0, y0, x1, y1)] already extended; names aligned (None = Revit's)."""
    result = RunResult("grids")
    renamed = [0]

    def body():
        for i, (x0, y0, x1, y1) in enumerate(lines):
            _tick(progress, i, len(lines))
            try:
                grid = DB.Grid.Create(doc, DB.Line.CreateBound(DB.XYZ(x0, y0, 0), DB.XYZ(x1, y1, 0)))
                if grid is None:
                    result.fail()
                    continue
                if grid_type_id is not None:
                    try:
                        grid.ChangeTypeId(grid_type_id)
                    except Exception:
                        pass
                name = names[i] if names else None
                if name:
                    if name in taken_names:
                        renamed[0] += 1
                    else:
                        try:
                            grid.Name = name
                            taken_names.add(name)
                        except Exception:
                            renamed[0] += 1
                result.created += 1
            except Exception as ex:
                result.fail(ex)

    run_transaction(doc, "T3Lab Pro: CAD to Grids", body, result)
    if renamed[0]:
        result.notes.append("Grids that kept Revit's name because the planned name "
                            "is already used: {}".format(renamed[0]))
    return result


def create_lines(doc, edges, detail_view, z_ft, line_style, progress=None):
    """Model lines at z_ft, or detail lines in `detail_view` when given."""
    result = RunResult("detail lines" if detail_view is not None else "model lines")

    def body():
        short = doc.Application.ShortCurveTolerance
        sp = None
        if detail_view is None:
            sp = DB.SketchPlane.Create(
                doc, DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, DB.XYZ(0, 0, z_ft)))
        for i, e in enumerate(edges):
            _tick(progress, i, len(edges))
            try:
                c = curve_from_edge(e, z_ft)
                if c.Length <= short:
                    result.skipped += 1
                    continue
                if detail_view is None:
                    el = doc.Create.NewModelCurve(c, sp)
                else:
                    el = doc.Create.NewDetailCurve(detail_view, c)
                if el is None:
                    result.fail()
                    continue
                if line_style is not None:
                    try:
                        el.LineStyle = line_style
                    except Exception:
                        pass
                result.created += 1
            except Exception as ex:
                result.fail(ex)

    tx = "T3Lab Pro: CAD to Detail Lines" if detail_view is not None else "T3Lab Pro: CAD to Model Lines"
    return run_transaction(doc, tx, body, result)


# ── MEP ─────────────────────────────────────────────────────────────────────

def _set_mep_size(elem, key, width_ft, height_ft):
    """Best-effort sizing; False = the type kept its default size."""
    B = DB.BuiltInParameter
    if not width_ft:
        return True
    if key == "duct":
        if _set_param(elem, B.RBS_CURVE_WIDTH_PARAM, width_ft):
            if height_ft:
                _set_param(elem, B.RBS_CURVE_HEIGHT_PARAM, height_ft)
            return True
        return _set_param(elem, B.RBS_CURVE_DIAMETER_PARAM, width_ft)
    if key == "pipe":
        return _set_param(elem, B.RBS_PIPE_DIAMETER_PARAM, width_ft)
    if key == "tray":
        ok = _set_param(elem, B.RBS_CABLETRAY_WIDTH_PARAM, width_ft)
        if height_ft:
            ok = _set_param(elem, B.RBS_CABLETRAY_HEIGHT_PARAM, height_ft) and ok
        return ok
    if key == "conduit":
        return _set_param(elem, B.RBS_CONDUIT_DIAMETER_PARAM, width_ft)
    return False


def _free_end_connector(elem, point, tol):
    best, best_d = None, None
    try:
        for c in elem.ConnectorManager.Connectors:
            try:
                if c.ConnectorType != DB.ConnectorType.End or c.IsConnected:
                    continue
                d = c.Origin.DistanceTo(point)
                if d <= tol and (best_d is None or d < best_d):
                    best, best_d = c, d
            except Exception:
                pass
    except Exception:
        pass
    return best


def connect_with_elbows(doc, created, tol=0.03):
    """Elbows where exactly two new runs meet at an angle. (placed, skipped)."""
    placed = skipped = 0
    ends = []
    for idx, (elem, p0, p1) in enumerate(created):
        if p0.DistanceTo(p1) < TOL:
            continue
        d = (p1 - p0).Normalize()
        ends.append((idx, p0, d))
        ends.append((idx, p1, d.Negate()))
    used = [False] * len(ends)
    for i in range(len(ends)):
        if used[i]:
            continue
        group = [i] + [j for j in range(i + 1, len(ends))
                       if not used[j] and ends[i][1].DistanceTo(ends[j][1]) <= tol]
        if len(group) < 2:
            continue
        for gi in group:
            used[gi] = True
        if len(group) > 2:
            skipped += 1            # T / X junction: needs a tee or cross
            continue
        a, b = ends[group[0]], ends[group[1]]
        if a[0] == b[0] or abs(a[2].DotProduct(b[2])) > 0.985:
            skipped += 1            # straight continuation: no elbow possible
            continue
        c1 = _free_end_connector(created[a[0]][0], a[1], tol)
        c2 = _free_end_connector(created[b[0]][0], b[1], tol)
        if c1 is None or c2 is None:
            skipped += 1
            continue
        try:
            doc.Create.NewElbowFitting(c1, c2)
            placed += 1
        except Exception:
            skipped += 1
    return placed, skipped


def create_mep_runs(doc, key, segments, level, offset_ft, type_id, system_id,
                    width_ft, height_ft, auto_elbow, noun, tx_name, progress=None):
    """segments: [(x0, y0, x1, y1, width_ft or None)] — a detected width wins."""
    result = RunResult(noun)
    stats = {"size": 0, "elbows": 0, "elbow_skipped": 0}

    def body():
        z = level.Elevation + offset_ft
        created = []
        for i, (x0, y0, x1, y1, w) in enumerate(segments):
            _tick(progress, i, len(segments))
            p0, p1 = DB.XYZ(x0, y0, z), DB.XYZ(x1, y1, z)
            if p0.DistanceTo(p1) < TOL:
                result.skipped += 1
                continue
            try:
                if key == "duct":
                    el = DB.Mechanical.Duct.Create(doc, system_id, type_id, level.Id, p0, p1)
                elif key == "pipe":
                    el = DB.Plumbing.Pipe.Create(doc, system_id, type_id, level.Id, p0, p1)
                elif key == "tray":
                    el = DB.Electrical.CableTray.Create(doc, type_id, p0, p1, level.Id)
                else:
                    el = DB.Electrical.Conduit.Create(doc, type_id, p0, p1, level.Id)
                if el is None:
                    result.fail()
                    continue
                if not _set_mep_size(el, key, w or width_ft, height_ft):
                    stats["size"] += 1
                created.append((el, p0, p1))
                result.created += 1
            except Exception as ex:
                result.fail(ex)
        if auto_elbow and len(created) >= 2:
            doc.Regenerate()            # connector origins follow the new sizes
            stats["elbows"], stats["elbow_skipped"] = connect_with_elbows(doc, created)

    run_transaction(doc, tx_name, body, result)
    if stats["size"]:
        result.notes.append("Size not applied (not in the type's size catalog): {}"
                            .format(stats["size"]))
    if auto_elbow:
        result.notes.append("Elbows placed: {} · junctions left to connect by hand: {}"
                            .format(stats["elbows"], stats["elbow_skipped"]))
    return result
