# -*- coding: utf-8 -*-
"""SheetGen without the window: per room floor / ceiling plans, four interior
elevations, sheets and viewport layout.

Used by GUI/SheetGenDialog.py (options read from its controls) and the MCP tool
generate_room_views (core/tools/room_views.py). Revit is reached through api()
so tests run it on fakes; the MCP server imports it, so IronPython 2.7-safe.
Tests: dev/test_sheetgen_logic.py, dev/test_tools_views_domain.py.
"""
from __future__ import unicode_literals

from contextlib import contextmanager
import math

from t3pro.Snippets._compat import eid_value
from t3pro.Snippets._sheetgen_preview import (
    RoomPreviewConfig,
    resolve_z_bounds,
    compute_elevation_2d_geometry,
    compute_section_box_3d,
)
from t3pro.Snippets._sheetgen_layout import (
    DEFAULT_GAP_FT,
    DEFAULT_MARGIN_FT,
    OVERFLOW_AUTO_SPLIT,
    ManualLayoutStore,
    pack_views_on_sheets,
    safe_view_scale,
)

# Printable margin inside the title block (~20 mm), shared by the dialog's
# layout preview and the real placement so they can never drift apart.
SHEET_MARGIN_FT = 0.066
A1_FT = (2.759, 1.949)                  # 841 x 594 mm
DEFAULT_ELEV_HEIGHT_FT = 10.0           # matches SheetGenDialog mockup preview
ELEV_Z_MARGIN_FT = 0.5                  # small top/bottom margin (~150 mm)
DIRECTIONS = ('North', 'East', 'South', 'West')
ENLARGED_PREFIX = 'ENLARGED PLAN'

_API = {}


def api():
    """Autodesk.Revit.DB (tests put a fake in _API['DB'])."""
    if 'DB' not in _API:
        from Autodesk.Revit import DB
        _API['DB'] = DB
    return _API['DB']


class SheetGenPending(BaseException):
    """Abort the batch without further API writes while Revit resolves failures."""


class _NoLog(object):
    def _skip(self, *_args):
        pass

    debug = info = warning = error = _skip


@contextmanager
def transaction(doc, name, subtransaction=False, group=False):
    """Only expose committed results; roll back failed SheetGen operations."""
    DB = api()
    if group:
        t = DB.TransactionGroup(doc, "T3Lab: " + name)
    elif subtransaction:
        t = DB.SubTransaction(doc)
    else:
        t = DB.Transaction(doc, "T3Lab: " + name)
    try:
        t.Start()
        if t.GetStatus() != DB.TransactionStatus.Started:
            raise RuntimeError("Could not start " + name)
        if not group and not subtransaction:
            options = t.GetFailureHandlingOptions()
            options.SetForcedModalHandling(True)
            options.SetClearAfterRollback(True)
            t.SetFailureHandlingOptions(options)
        yield t
        status = t.Assimilate() if group else t.Commit()
        if status == DB.TransactionStatus.Pending:
            raise SheetGenPending("Revit is awaiting failure resolution: " + name)
        if status != DB.TransactionStatus.Committed:
            raise RuntimeError("{} was not committed: {}".format(name, status))
    except SheetGenPending:
        # Pending child transactions also prevent rolling back their group.
        raise
    except BaseException:
        if t.GetStatus() == DB.TransactionStatus.Started:
            t.RollBack()
        raise
    finally:
        if t.GetStatus() not in (DB.TransactionStatus.Started,
                                 DB.TransactionStatus.Pending):
            t.Dispose()


# ── pure geometry / naming (preview and placement share these) ─────────────
def usable_rect(x0, y0, w, h, margin, strip_side, strip):
    """Printable rect (x0, y0, w, h) inside a sheet after the margin and
    the title-block header strip (vertical right / horizontal bottom)."""
    ux0 = x0 + margin
    uy0 = y0 + margin
    uw = w - 2.0 * margin
    uh = h - 2.0 * margin
    if strip_side == 'right':
        uw -= strip
    elif strip_side == 'bottom':
        uy0 += strip
        uh -= strip
    return ux0, uy0, max(uw, 0.1), max(uh, 0.1)


def clamp_center(cx, cy, w_paper, h_paper, usable):
    """Clamp a box center so the whole box stays inside the usable rect.
    Returns (cx, cy, fits) - fits is False when the box is larger than
    the rect (it then gets centered so the spill is symmetric)."""
    ux0, uy0, uw, uh = usable
    fits = True
    if w_paper >= uw:
        cx = ux0 + uw / 2.0
        fits = False
    else:
        cx = min(max(cx, ux0 + w_paper / 2.0), ux0 + uw - w_paper / 2.0)
    if h_paper >= uh:
        cy = uy0 + uh / 2.0
        fits = False
    else:
        cy = min(max(cy, uy0 + h_paper / 2.0), uy0 + uh - h_paper / 2.0)
    return cx, cy, fits


def slot_centers(usable, plan_count, combined, detail_count=4):
    """Viewport slot centers inside a usable rect: (plan_centers, elev_centers)
    as (x, y) sheet-feet tuples. Supports >4 detail views (elevations + sections)."""
    ux0, uy0, uw, uh = usable
    plans, elevs = [], []
    n_det = max(int(detail_count), 0)
    if combined:
        px = ux0 + uw * 0.225  # middle of the left 45% plan zone
        if plan_count == 1:
            plans.append((px, uy0 + uh * 0.5))
        elif plan_count >= 2:
            plans.append((px, uy0 + uh * 0.72))
            plans.append((px, uy0 + uh * 0.28))
        if n_det <= 4:
            for fx, fy in ((0.625, 0.75), (0.875, 0.75), (0.625, 0.25), (0.875, 0.25)):
                elevs.append((ux0 + uw * fx, uy0 + uh * fy))
        else:
            dx0 = ux0 + uw * 0.45
            dw = uw * 0.55
            cols = int(math.ceil(math.sqrt(n_det)))
            rows = int(math.ceil(float(n_det) / cols))
            for idx in range(n_det):
                r, c = divmod(idx, cols)
                fx = (c + 0.5) / cols
                fy = 1.0 - (r + 0.5) / rows
                elevs.append((dx0 + dw * fx, uy0 + uh * fy))
    else:
        if plan_count == 1:
            plans.append((ux0 + uw * 0.5, uy0 + uh * 0.5))
        elif plan_count >= 2:
            plans.append((ux0 + uw * 0.5, uy0 + uh * 0.70))
            plans.append((ux0 + uw * 0.5, uy0 + uh * 0.28))
        if n_det <= 4:
            for fx, fy in ((0.25, 0.75), (0.75, 0.75), (0.25, 0.25), (0.75, 0.25)):
                elevs.append((ux0 + uw * fx, uy0 + uh * fy))
        else:
            cols = int(math.ceil(math.sqrt(n_det)))
            rows = int(math.ceil(float(n_det) / cols))
            for idx in range(n_det):
                r, c = divmod(idx, cols)
                fx = (c + 0.5) / cols
                fy = 1.0 - (r + 0.5) / rows
                elevs.append((ux0 + uw * fx, uy0 + uh * fy))
    return plans, elevs


def build_view_name(room, copy_index=0):
    """Plan view (and sheet) name from room info."""
    if "UNIT" in room.Name.upper() and room.RoomType:
        base = "ENLARGED PLAN - TYPE {} ({})".format(room.RoomType, room.Name)
    else:
        base = "ENLARGED PLAN - {} - (#{})".format(room.Name, room.Number)
    if copy_index > 0:
        return "{} - Copy {}".format(base, copy_index)
    return base


def build_sheet_number(room, suffix=""):
    """EPL-101, EPL-101-P or EPL-101-E."""
    base = "EPL-{}".format(room.Number)
    return "{}-{}".format(base, suffix) if suffix else base


def elevation_name(room, label):
    return "INTERIOR ELEV - {} - {} ({})".format(room.Name, label, room.Number)


def section_name(room, index):
    return "SECTION - {} - {} ({})".format(room.Name, index, room.Number)


def direction_label(view):
    """Label from the elevation's real ViewDirection (marker index order is not
    guaranteed by the API). ViewDirection points toward the viewer: a view of
    the north wall reports -Y."""
    try:
        d = view.ViewDirection
        if abs(d.Y) >= abs(d.X):
            return "North" if d.Y < 0 else "South"
        return "East" if d.X < 0 else "West"
    except Exception:
        return "View"


def view_type_name(vt):
    """Type name of a ViewFamilyType, defensively."""
    try:
        p = vt.get_Parameter(api().BuiltInParameter.SYMBOL_NAME_PARAM)
        name = p.AsString() if p else None
        if name:
            return name
    except Exception:
        pass
    try:
        return vt.Name
    except Exception:
        return str(vt.Id)


# ── model lookups (the dialog's combo boxes and the tool read the same) ──
class RoomInfo(object):
    """What SheetGen needs from a room (the dialog's RoomItem has the same fields)."""

    def __init__(self, room, doc=None):
        DB = api()
        self.Element = room
        p = room.get_Parameter(DB.BuiltInParameter.ROOM_NUMBER)
        self.Number = (p.AsString() or "") if p else ""
        p = room.get_Parameter(DB.BuiltInParameter.ROOM_NAME)
        self.Name = (p.AsString() or "") if p else ""
        p = room.LookupParameter("Room Type")
        self.RoomType = (p.AsString() or "") if p else ""
        self.GenQty = 1


def find_view_types(doc):
    """(floor plan, ceiling plan, elevation) ViewFamilyType ids, None when missing."""
    DB = api()
    floor = ceiling = elevation = None
    for vt in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType) \
            .WhereElementIsElementType().ToElements():
        # ViewFamily, not FamilyName: the family name is translated on a localized Revit.
        if vt.ViewFamily == DB.ViewFamily.FloorPlan and floor is None:
            floor = vt.Id
        elif vt.ViewFamily == DB.ViewFamily.CeilingPlan and ceiling is None:
            ceiling = vt.Id
        elif vt.ViewFamily == DB.ViewFamily.Elevation and elevation is None:
            elevation = vt.Id
    return floor, ceiling, elevation


def find_section_type(doc):
    """First Section ViewFamilyType id, or None when missing."""
    DB = api()
    for vt in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType) \
            .WhereElementIsElementType().ToElements():
        if vt.ViewFamily == DB.ViewFamily.Section:
            return vt.Id
    return None


def template_maps(doc):
    """{'floor' | 'ceiling' | 'elevation' | 'section': {template name: id}}."""
    DB = api()
    kinds = (('floor', DB.ViewType.FloorPlan), ('ceiling', DB.ViewType.CeilingPlan),
             ('elevation', DB.ViewType.Elevation), ('section', DB.ViewType.Section))
    out = {'floor': {}, 'ceiling': {}, 'elevation': {}, 'section': {}}
    for v in DB.FilteredElementCollector(doc).OfClass(DB.View) \
            .WhereElementIsNotElementType().ToElements():
        if not v.IsTemplate:
            continue
        for kind, view_type in kinds:
            if v.ViewType == view_type:
                out[kind][v.Name] = v.Id
    return out


def extract_room_plan_geometry(doc, room, offset_ft, cache=None):
    """Read lightweight 2D architectural context (room boundary, walls, doors,
    windows, columns) around ``room`` expanded by ``offset_ft``.

    Uses ``BoundingBoxIntersectsFilter`` and stores only plain Python tuples so
    no Revit element references are retained in ``cache``.
    """
    DB = api()
    rid = eid_value(getattr(room, 'Id', None))
    if cache is not None and rid in cache:
        return cache[rid]

    empty = {
        'room_id': rid,
        'room_bbox': (0.0, 0.0, 15.0, 12.0),
        'room_z': (0.0, DEFAULT_ELEV_HEIGHT_FT),
        'marker_center': (7.5, 6.0),
        'room_loops': [],
        'walls': [],
        'doors': [],
        'windows': [],
        'columns': [],
    }
    warnings = []
    if doc is None or room is None:
        return empty
    try:
        bbox = room.get_BoundingBox(None)
    except Exception as ex:
        warnings.append("get_BoundingBox: {}".format(ex))
        bbox = None
    if bbox is None:
        empty['warnings'] = warnings
        return empty

    rx0, ry0, rz0 = float(bbox.Min.X), float(bbox.Min.Y), float(bbox.Min.Z)
    rx1, ry1, rz1 = float(bbox.Max.X), float(bbox.Max.Y), float(bbox.Max.Z)
    if not all(math.isfinite(v) for v in (rx0, ry0, rz0, rx1, ry1, rz1)):
        warnings.append("Non-finite room bounding box")
        empty['warnings'] = warnings
        return empty
    if rx1 < rx0:
        rx0, rx1 = rx1, rx0
    if ry1 < ry0:
        ry0, ry1 = ry1, ry0
    if rz1 <= rz0:
        rz1 = rz0 + DEFAULT_ELEV_HEIGHT_FT
    marker_center = ((rx0 + rx1) * 0.5, (ry0 + ry1) * 0.5)
    try:
        loc = room.Location
        if loc is not None and hasattr(loc, 'Point') and loc.Point is not None:
            marker_center = (float(loc.Point.X), float(loc.Point.Y))
    except Exception as ex:
        warnings.append("room.Location: {}".format(ex))

    room_loops = []
    try:
        opts = DB.SpatialElementBoundaryOptions()
        for seg_list in (room.GetBoundarySegments(opts) or ()):
            pts = []
            for seg in seg_list:
                try:
                    c = seg.GetCurve()
                    p0 = c.GetEndPoint(0)
                    pts.append((float(p0.X), float(p0.Y)))
                except Exception:
                    continue
            if len(pts) >= 3:
                room_loops.append(pts)
    except Exception as ex:
        warnings.append("GetBoundarySegments: {}".format(ex))

    off = max(float(offset_ft), 0.0)
    ox0, ox1 = rx0 - off, rx1 + off
    oy0, oy1 = ry0 - off, ry1 + off
    oz0, oz1 = rz0 - 1.0, rz1 + 1.0
    if ox1 <= ox0:
        ox1 = ox0 + 1.0
    if oy1 <= oy0:
        oy1 = oy0 + 1.0
    if oz1 <= oz0:
        oz1 = oz0 + DEFAULT_ELEV_HEIGHT_FT
    walls, doors, windows, columns = [], [], [], []
    try:
        outline = DB.Outline(
            DB.XYZ(ox0, oy0, oz0),
            DB.XYZ(ox1, oy1, oz1),
        )
        bb_filter = DB.BoundingBoxIntersectsFilter(outline)

        # Walls
        try:
            for w in DB.FilteredElementCollector(doc) \
                    .OfCategory(DB.BuiltInCategory.OST_Walls) \
                    .WherePasses(bb_filter) \
                    .WhereElementIsNotElementType().ToElements():
                try:
                    loc = w.Location
                    if loc is None or not hasattr(loc, 'Curve') or loc.Curve is None:
                        continue
                    curve = loc.Curve
                    p0 = curve.GetEndPoint(0)
                    p1 = curve.GetEndPoint(1)
                    thickness = 0.5
                    try:
                        if hasattr(w, 'Width') and w.Width > 0:
                            thickness = float(w.Width)
                    except Exception:
                        pass
                    walls.append(((float(p0.X), float(p0.Y)),
                                  (float(p1.X), float(p1.Y)),
                                  thickness))
                except Exception:
                    continue
        except Exception:
            pass

        # Doors
        try:
            for d in DB.FilteredElementCollector(doc) \
                    .OfCategory(DB.BuiltInCategory.OST_Doors) \
                    .WherePasses(bb_filter) \
                    .WhereElementIsNotElementType().ToElements():
                try:
                    loc = d.Location
                    if loc is None or not hasattr(loc, 'Point') or loc.Point is None:
                        continue
                    pt = loc.Point
                    width = 3.0
                    try:
                        pw = d.Symbol.get_Parameter(DB.BuiltInParameter.DOOR_WIDTH)
                        if pw and pw.AsDouble() > 0:
                            width = float(pw.AsDouble())
                    except Exception:
                        pass
                    facing = (0.0, 1.0)
                    hand = (1.0, 0.0)
                    try:
                        fo = d.FacingOrientation
                        ho = d.HandOrientation
                        facing = (float(fo.X), float(fo.Y))
                        hand = (float(ho.X), float(ho.Y))
                    except Exception:
                        pass
                    doors.append({
                        'center': (float(pt.X), float(pt.Y)),
                        'width': width,
                        'facing': facing,
                        'hand': hand,
                    })
                except Exception:
                    continue
        except Exception:
            pass

        # Windows
        try:
            for win in DB.FilteredElementCollector(doc) \
                    .OfCategory(DB.BuiltInCategory.OST_Windows) \
                    .WherePasses(bb_filter) \
                    .WhereElementIsNotElementType().ToElements():
                try:
                    loc = win.Location
                    if loc is None or not hasattr(loc, 'Point') or loc.Point is None:
                        continue
                    pt = loc.Point
                    width = 4.0
                    try:
                        pw = win.Symbol.get_Parameter(DB.BuiltInParameter.WINDOW_WIDTH)
                        if pw and pw.AsDouble() > 0:
                            width = float(pw.AsDouble())
                    except Exception:
                        pass
                    hand = (1.0, 0.0)
                    try:
                        ho = win.HandOrientation
                        hand = (float(ho.X), float(ho.Y))
                    except Exception:
                        pass
                    windows.append({
                        'center': (float(pt.X), float(pt.Y)),
                        'width': width,
                        'hand': hand,
                    })
                except Exception:
                    continue
        except Exception:
            pass

        # Columns (Architectural + Structural)
        for cat_name in ('OST_Columns', 'OST_StructuralColumns'):
            cat = getattr(DB.BuiltInCategory, cat_name, None)
            if cat is None:
                continue
            try:
                for col in DB.FilteredElementCollector(doc) \
                        .OfCategory(cat) \
                        .WherePasses(bb_filter) \
                        .WhereElementIsNotElementType().ToElements():
                    try:
                        cb = col.get_BoundingBox(None)
                        if cb is None:
                            continue
                        columns.append((
                            float(cb.Min.X), float(cb.Min.Y),
                            float(cb.Max.X), float(cb.Max.Y),
                        ))
                    except Exception:
                        continue
            except Exception:
                continue
    except Exception as ex:
        warnings.append("BoundingBoxIntersectsFilter: {}".format(ex))

    data = {
        'room_id': rid,
        'room_bbox': (rx0, ry0, rx1, ry1),
        'room_z': (rz0, rz1),
        'marker_center': marker_center,
        'room_loops': room_loops,
        'walls': walls,
        'doors': doors,
        'windows': windows,
        'columns': columns,
        'warnings': warnings,
    }
    if cache is not None:
        cache[rid] = data
    return data


def titleblock_map(doc):
    """{'Family: Type': type id} of every title block type."""
    DB = api()
    out = {}
    for tb in DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_TitleBlocks) \
            .WhereElementIsElementType().ToElements():
        try:
            fam_name = tb.Family.Name
            p = tb.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
            type_name = p.AsString() if p else ""
            display = "{}: {}".format(fam_name, type_name) if type_name else fam_name
        except Exception:
            display = str(tb.Id)
        out[display] = tb.Id
    return out


DEFAULTS = {
    'floor': True, 'ceiling': False, 'elevations': False, 'sections': False,
    'floor_type_id': None, 'ceiling_type_id': None, 'elevation_type_id': None,
    'section_type_id': None,
    'floor_template_id': None, 'ceiling_template_id': None,
    'elevation_template_id': None, 'section_template_id': None,
    'offset_ft': 1000.0 / 304.8, 'cropbox_visible': True,
    'top_offset_ft': None, 'bottom_offset_ft': None,
    'preview_configs': None,
    'strip_side': 'right', 'strip_ft': 70.0 / 304.8,
    'margin_ft': SHEET_MARGIN_FT,
    'gap_ft': DEFAULT_GAP_FT,
    'overflow_mode': OVERFLOW_AUTO_SPLIT,
    'manual_layouts': None,
}


def _is_valid_template_id(template_id):
    """True when ``template_id`` is a usable Revit ElementId (not None / <None> / invalid)."""
    if template_id is None or template_id == "" or template_id == "<None>":
        return False
    return eid_value(template_id) > 0


class RoomSheetGen(object):
    """One SheetGen run on `doc`; options: see DEFAULTS. Counts views in
    `created`, failures in `errors` (messages in `problems`)."""

    def __init__(self, doc, options=None, log=None):
        self.doc = doc
        self.opt = dict(DEFAULTS)
        self.opt.update(options or {})
        self.log = log or _NoLog()
        self.created = 0
        self.errors = 0
        self.problems = []
        self._used_view_names = {}
        self._used_sheet_numbers = set()
        self._resolved_elev_type = None

    def _fail(self, text):
        self.errors += 1
        self.problems.append(text)
        self.log.error(text)

    def seed_names(self):
        """Seed name/number trackers from the document, so a re-run on a room
        that has views/sheets auto-suffixes instead of "Name must be unique"."""
        DB = api()
        self._used_view_names = {}
        for v in DB.FilteredElementCollector(self.doc).OfClass(DB.View) \
                .WhereElementIsNotElementType().ToElements():
            self._used_view_names.setdefault(v.ViewType, set()).add(v.Name)
        self._used_sheet_numbers = set()
        for sh in DB.FilteredElementCollector(self.doc).OfClass(DB.ViewSheet).ToElements():
            p = sh.get_Parameter(DB.BuiltInParameter.SHEET_NUMBER)
            if p:
                self._used_sheet_numbers.add(p.AsString())
        self._resolved_elev_type = None          # model may have changed

    def _unique_view_name(self, base_name, view_type):
        """base_name, else "base_name (n)"; unique per ViewType (a Floor Plan and
        a Ceiling Plan may share a name), including names handed out this run."""
        used = self._used_view_names.setdefault(view_type, set())
        name = base_name
        i = 2
        while name in used:
            name = "{} ({})".format(base_name, i)
            i += 1
        used.add(name)
        return name

    def _unique_sheet_number(self, base_number):
        number = base_number
        i = 2
        while number in self._used_sheet_numbers:
            number = "{}-{}".format(base_number, i)
            i += 1
        self._used_sheet_numbers.add(number)
        return number

    @staticmethod
    def _offset_bbox(bbox, offset=1):
        DB = api()
        new_bbox = DB.BoundingBoxXYZ()
        new_bbox.Min = DB.XYZ(bbox.Min.X - offset, bbox.Min.Y - offset, bbox.Min.Z)
        new_bbox.Max = DB.XYZ(bbox.Max.X + offset, bbox.Max.Y + offset, bbox.Max.Z)
        return new_bbox

    def _find_plan_view_for_level(self, level_id):
        """A floor plan of the level to host the elevation marker; prefers a
        non-ENLARGED uncropped plan, then non-ENLARGED cropped, then ENLARGED."""
        DB = api()
        fallback = None
        enlarged_fallback = None
        for v in DB.FilteredElementCollector(self.doc).OfClass(DB.ViewPlan) \
                .WhereElementIsNotElementType().ToElements():
            if (v.IsTemplate or v.ViewType != DB.ViewType.FloorPlan
                    or v.GenLevel is None or v.GenLevel.Id != level_id):
                continue
            if v.Name.upper().startswith(ENLARGED_PREFIX):
                if enlarged_fallback is None or (not v.CropBoxActive and enlarged_fallback.CropBoxActive):
                    enlarged_fallback = v
                continue
            if not v.CropBoxActive:
                return v
            if fallback is None:
                fallback = v
        return fallback if fallback is not None else enlarged_fallback

    def _create_interior_elevation_view(self, marker, host_plan, idx,
                                        cropbox_visible, max_dim, offset, elev_template_id):
        """One elevation at the marker index; named later by _finalize_elevation_name
        (after the fallback rotation)."""
        DB = api()
        ev = marker.CreateElevation(self.doc, host_plan.Id, idx)
        ev.CropBoxActive = True
        ev.CropBoxVisible = cropbox_visible
        p_far = ev.get_Parameter(DB.BuiltInParameter.VIEWER_BOUND_FAR_CLIPPING)
        if p_far:
            p_far.Set(1)
        p_off = ev.get_Parameter(DB.BuiltInParameter.VIEWER_BOUND_OFFSET_FAR)
        if p_off:
            p_off.Set(max_dim / 2 + offset)
        if _is_valid_template_id(elev_template_id):
            ev.ViewTemplateId = elev_template_id
        return ev

    def _finalize_elevation_name(self, ev, room_item):
        """Name from ViewDirection; call after the marker's final rotation + Regenerate."""
        label = direction_label(ev)
        ev.Name = self._unique_view_name(elevation_name(room_item, label), ev.ViewType)
        return label

    def _resolve_elevation_type(self):
        """(type_id, type_name, capacity) of the elevation type whose marker hosts
        the most views. A single-slot marker ('Building Elevation') makes
        CreateElevation on index 1..3 throw, and capacity is an instance property,
        so each type is probed with a temp marker in a rolled-back transaction.
        Prefers capacity >= 4 with 'interior' in the name. Cached per run."""
        if self._resolved_elev_type:
            return self._resolved_elev_type
        DB = api()
        candidates = []
        elev_types = [vt for vt in DB.FilteredElementCollector(self.doc)
                      .OfClass(DB.ViewFamilyType).WhereElementIsElementType().ToElements()
                      if vt.ViewFamily == DB.ViewFamily.Elevation]
        probe = DB.Transaction(self.doc, "T3Lab: Probe Elevation Marker Capacity")
        try:
            probe.Start()
            for vt in elev_types:
                name = view_type_name(vt)
                try:
                    m = DB.ElevationMarker.CreateElevationMarker(
                        self.doc, vt.Id, DB.XYZ(0, 0, 0), 50)
                    candidates.append((vt.Id, name, m.MaximumViewCount))
                except Exception as ex:
                    self.log.debug("Elevation type '{}' probe failed: {}".format(name, ex))
        except Exception as ex:
            self.log.debug("Elevation capacity probe failed: {}".format(ex))
        finally:
            try:
                if probe.HasStarted():
                    probe.RollBack()
            except Exception:
                pass
            try:
                probe.Dispose()
            except Exception:
                pass
        if candidates:
            self._resolved_elev_type = max(candidates, key=lambda c: (
                c[2] >= 4, "INTERIOR" in c[1].upper() if c[2] >= 4 else False, c[2]))
        else:
            # Nothing usable: first-found type, single-slot fallback path.
            self._resolved_elev_type = (self.opt['elevation_type_id'], "<first found>", 1)
        return self._resolved_elev_type

    def _log_marker_debug(self, marker, type_name):
        try:
            cap = marker.MaximumViewCount
        except Exception:
            cap = "?"
        states = []
        for idx in range(4):
            try:
                states.append("{}={}".format(idx, marker.IsAvailableIndex(idx)))
            except Exception as ex:
                states.append("{}=err({})".format(idx, ex))
        self.log.debug("Elevation marker (type '{}'): MaximumViewCount={}, "
                       "IsAvailableIndex[{}]".format(type_name, cap, ", ".join(states)))

    # ── views per room ──────────────────────────────────────────────────────
    def _create_plan(self, label, type_id, level_id, bbox, name, template_id):
        DB = api()
        with transaction(self.doc, "Create " + label):
            vp = DB.ViewPlan.Create(self.doc, type_id, level_id)
            vp.CropBoxActive = True
            vp.CropBoxVisible = self.opt['cropbox_visible']
            vp.CropBox = bbox
            vp.Name = name
            if _is_valid_template_id(template_id):
                vp.ViewTemplateId = template_id
        return vp

    def _get_preview_config(self, room):
        cfgs = self.opt.get('preview_configs')
        if not cfgs:
            return None
        rid = eid_value(getattr(room, 'Id', None))
        return cfgs.get(rid)

    @staticmethod
    def _bbox_from_rect(rect, z_min, z_max):
        DB = api()
        bb = DB.BoundingBoxXYZ()
        bb.Min = DB.XYZ(float(rect[0]), float(rect[1]), float(z_min))
        bb.Max = DB.XYZ(float(rect[2]), float(rect[3]), float(z_max))
        return bb

    def create_room(self, room_item):
        """Views for one room: {'room_item', 'floor_plan', 'ceiling_plan',
        'elevations', 'sections'}, or None when the room has no bounding box.
        Each view is its own committed transaction; SheetGenPending propagates."""
        DB = api()
        o = self.opt
        room = room_item.Element
        room_level_id = room.LevelId
        room_bbox = room.get_BoundingBox(None)
        if room_bbox is None:
            self._fail("Room {} ('{}') has no bounding box - it is most likely unplaced, "
                       "unenclosed or redundant. Nothing was created for it.".format(
                           room_item.Number, room_item.Name))
            return None
        offset = o['offset_ft']
        preview_cfg = self._get_preview_config(room)
        if preview_cfg is not None:
            new_bbox = self._bbox_from_rect(preview_cfg.crop_rect,
                                            room_bbox.Min.Z, room_bbox.Max.Z)
        else:
            new_bbox = self._offset_bbox(room_bbox, offset)
        try:
            qty = max(int(room_item.GenQty), 0)
        except Exception:
            qty = 1
        result = {'room_item': room_item, 'floor_plan': None, 'ceiling_plan': None,
                  'elevations': [], 'sections': []}

        if o['floor'] and o['floor_type_id'] and qty > 0:
            for idx in range(qty):
                view_name = self._unique_view_name(
                    build_view_name(room_item, copy_index=idx), DB.ViewType.FloorPlan)
                try:
                    vp = self._create_plan("Floor Plan", o['floor_type_id'], room_level_id,
                                           new_bbox, view_name, o['floor_template_id'])
                    if result['floor_plan'] is None:   # first copy goes on the sheet
                        result['floor_plan'] = vp
                    self.created += 1
                except Exception as ex:
                    self._fail("Floor plan error for {}: {}".format(view_name, ex))

        if o['ceiling'] and o['ceiling_type_id']:
            name = self._unique_view_name(build_view_name(room_item), DB.ViewType.CeilingPlan)
            try:
                result['ceiling_plan'] = self._create_plan(
                    "Ceiling Plan", o['ceiling_type_id'], room_level_id, new_bbox, name,
                    o['ceiling_template_id'])
                self.created += 1
            except Exception as ex:
                self._fail("Ceiling plan error for {}: {}".format(name, ex))

        if o['elevations'] and o['elevation_type_id']:
            try:
                self._create_elevations(room_item, room, room_bbox, offset, result)
            except Exception as ex:
                result['elevations'] = []
                self._fail("Elevation error for room {}: {}".format(room_item.Number, ex))

        if o.get('sections', False) and o.get('section_type_id'):
            sec_cfg = preview_cfg
            if sec_cfg is None:
                sec_cfg = RoomPreviewConfig(
                    eid_value(getattr(room, 'Id', None)),
                    (room_bbox.Min.X, room_bbox.Min.Y, room_bbox.Max.X, room_bbox.Max.Y),
                    offset_ft=offset,
                    room_z=(room_bbox.Min.Z, room_bbox.Max.Z),
                )
                sec_cfg.ensure_default_section()
            if getattr(sec_cfg, 'sections', None):
                try:
                    self._create_sections(room_item, room, room_bbox, offset, sec_cfg, result)
                except Exception as ex:
                    self._fail("Section error for room {}: {}".format(room_item.Number, ex))
        return result

    def _apply_elevation_crop(self, ev, z_min, z_max, world_left_pt=None, world_right_pt=None):
        """Fit elevation CropBox vertical range (local Y) and optional horizontal
        extents (local X from world cut endpoints)."""
        DB = api()
        try:
            cb = ev.CropBox
            origin = cb.Transform.Origin
            min_x, max_x = cb.Min.X, cb.Max.X
            if world_left_pt is not None and world_right_pt is not None and hasattr(cb.Transform, 'BasisX'):
                bx = cb.Transform.BasisX
                dx1 = float(world_left_pt[0]) - float(origin.X)
                dy1 = float(world_left_pt[1]) - float(origin.Y)
                dx2 = float(world_right_pt[0]) - float(origin.X)
                dy2 = float(world_right_pt[1]) - float(origin.Y)
                px1 = dx1 * float(bx.X) + dy1 * float(bx.Y)
                px2 = dx2 * float(bx.X) + dy2 * float(bx.Y)
                lo_x, hi_x = min(px1, px2), max(px1, px2)
                if hi_x > lo_x + 0.05:
                    min_x, max_x = lo_x, hi_x
            local_y_min = z_min - origin.Z
            local_y_max = z_max - origin.Z
            if local_y_max > local_y_min:
                cb.Min = DB.XYZ(min_x, local_y_min, cb.Min.Z)
                cb.Max = DB.XYZ(max_x, local_y_max, cb.Max.Z)
                ev.CropBox = cb
        except Exception as ex:
            self.log.debug("Elevation CropBox skipped: {}".format(ex))

    def _apply_elevation_crop_height(self, ev, z_min, z_max):
        """Backward-compatible wrapper for vertical elevation CropBox fitting."""
        self._apply_elevation_crop(ev, z_min, z_max)

    def _create_elevations(self, room_item, room, room_bbox, offset, result):
        DB = api()
        host_plan = self._find_plan_view_for_level(room.LevelId)
        if host_plan is None:
            self._fail("No floor plan found for level to host elevation marker")
            return

        cfg = self._get_preview_config(room)
        if cfg is None:
            loc_pt = room.Location.Point
            eff_cfg = RoomPreviewConfig(
                eid_value(getattr(room, 'Id', None)),
                (room_bbox.Min.X, room_bbox.Min.Y, room_bbox.Max.X, room_bbox.Max.Y),
                offset_ft=offset,
                room_z=(room_bbox.Min.Z, room_bbox.Max.Z),
                marker_center=(loc_pt.X, loc_pt.Y),
            )
            center = loc_pt
        else:
            if not cfg.elevations_enabled:
                return
            eff_cfg = cfg
            cx = float(getattr(cfg, 'elev_center_x', cfg.marker_center[0]))
            cy = float(getattr(cfg, 'elev_center_y', cfg.marker_center[1]))
            center = DB.XYZ(cx, cy, room_bbox.Min.Z)

        enabled_map = {d.direction: d for d in eff_cfg.enabled_elevation_dirs()}
        if not enabled_map:
            return

        z_min, z_max = resolve_z_bounds(
            room_bbox.Min.Z, room_bbox.Max.Z, offset,
            top_override_ft=self.opt.get('top_offset_ft'),
            bottom_override_ft=self.opt.get('bottom_offset_ft'),
        )
        max_dim = max(room_bbox.Max.X - room_bbox.Min.X,
                      room_bbox.Max.Y - room_bbox.Min.Y) + offset * 2
        elev_template_id = self.opt['elevation_template_id']
        cropbox_visible = self.opt['cropbox_visible']
        elev_type_id, elev_type_name, elev_capacity = self._resolve_elevation_type()
        use_fallback = elev_capacity < 4
        if use_fallback:
            self.log.warning(
                "No elevation type with a 4-view marker in this model (best: '{}' hosts {}). "
                "Using 4 single markers rotated 90 degrees apart.".format(
                    elev_type_name, elev_capacity))

        def _configure_or_discard(ev, sub_tx):
            label = direction_label(ev)
            dir_key = label[0] if label else None
            dir_cfg = enabled_map.get(dir_key)
            if dir_cfg is None:
                if sub_tx.GetStatus() == DB.TransactionStatus.Started:
                    sub_tx.RollBack()
                return None
            geom2d = compute_elevation_2d_geometry(eff_cfg.marker_center, dir_cfg)
            p_off = ev.get_Parameter(DB.BuiltInParameter.VIEWER_BOUND_OFFSET_FAR)
            if p_off:
                p_off.Set(dir_cfg.far_clip_ft)
            self.doc.Regenerate()
            self._apply_elevation_crop(ev, z_min, z_max, geom2d['cut_p1'], geom2d['cut_p2'])
            self._finalize_elevation_name(ev, room_item)
            return ev

        with transaction(self.doc, "Create Interior Elevations"):
            scale = host_plan.Scale
            if not use_fallback:
                marker = DB.ElevationMarker.CreateElevationMarker(
                    self.doc, elev_type_id, center, scale)
                self.doc.Regenerate()
                self._log_marker_debug(marker, elev_type_name)
                for idx in range(4):
                    sub = DB.SubTransaction(self.doc)
                    try:
                        sub.Start()
                        ev = self._create_interior_elevation_view(
                            marker, host_plan, idx, cropbox_visible, max_dim,
                            offset, elev_template_id)
                        self.doc.Regenerate()
                        kept = _configure_or_discard(ev, sub)
                        if kept is not None:
                            sub.Commit()
                            result['elevations'].append(kept)
                    except Exception as ex:
                        if sub.GetStatus() == DB.TransactionStatus.Started:
                            sub.RollBack()
                        self._fail(
                            "Elevation index {} failed for room {} [host plan: '{}', type: "
                            "'{}', marker capacity: {}]: {}: {}".format(
                                idx, room_item.Number, host_plan.Name, elev_type_name,
                                elev_capacity, type(ex).__name__, ex))
                    finally:
                        if sub.GetStatus() not in (DB.TransactionStatus.Started,
                                                   DB.TransactionStatus.Pending):
                            sub.Dispose()
            else:
                z_axis_top = DB.XYZ(center.X, center.Y, center.Z + 1.0)
                for i in range(4):
                    sub = DB.SubTransaction(self.doc)
                    try:
                        sub.Start()
                        marker_i = DB.ElevationMarker.CreateElevationMarker(
                            self.doc, elev_type_id, center, scale)
                        ev = self._create_interior_elevation_view(
                            marker_i, host_plan, 0, cropbox_visible, max_dim,
                            offset, elev_template_id)
                        if i > 0:
                            axis = DB.Line.CreateBound(center, z_axis_top)
                            DB.ElementTransformUtils.RotateElement(
                                self.doc, marker_i.Id, axis, i * math.pi / 2.0)
                        self.doc.Regenerate()
                        kept = _configure_or_discard(ev, sub)
                        if kept is not None:
                            sub.Commit()
                            result['elevations'].append(kept)
                    except Exception as ex:
                        if sub.GetStatus() == DB.TransactionStatus.Started:
                            sub.RollBack()
                        self._fail(
                            "Fallback elevation {} of 4 failed for room {} [host plan: "
                            "'{}', type: '{}']: {}: {}".format(
                                i + 1, room_item.Number, host_plan.Name, elev_type_name,
                                type(ex).__name__, ex))
                    finally:
                        if sub.GetStatus() not in (DB.TransactionStatus.Started,
                                                   DB.TransactionStatus.Pending):
                            sub.Dispose()
            if not result['elevations']:
                raise RuntimeError("No interior elevations could be created")
        self.created += len(result['elevations'])

    def _create_sections(self, room_item, room, room_bbox, offset, cfg, result):
        """Create Revit ViewSection views for every user-drawn green section line."""
        DB = api()
        section_type_id = self.opt.get('section_type_id')
        if not section_type_id:
            return
        section_template_id = self.opt.get('section_template_id')
        cropbox_visible = self.opt['cropbox_visible']
        z_min, z_max = resolve_z_bounds(
            room_bbox.Min.Z, room_bbox.Max.Z, offset,
            top_override_ft=self.opt.get('top_offset_ft'),
            bottom_override_ft=self.opt.get('bottom_offset_ft'),
        )
        for idx, sec in enumerate(cfg.sections, 1):
            view_name = self._unique_view_name(
                section_name(room_item, idx), DB.ViewType.Section)
            try:
                box_data = compute_section_box_3d(sec, z_min, z_max)
                tf = DB.Transform.Identity
                tf.Origin = DB.XYZ(*box_data['origin'])
                tf.BasisX = DB.XYZ(*box_data['basis_x'])
                tf.BasisY = DB.XYZ(*box_data['basis_y'])
                tf.BasisZ = DB.XYZ(*box_data['basis_z'])
                section_box = DB.BoundingBoxXYZ()
                section_box.Transform = tf
                section_box.Min = DB.XYZ(*box_data['min_pt'])
                section_box.Max = DB.XYZ(*box_data['max_pt'])
                with transaction(self.doc, "Create Section"):
                    vs = DB.ViewSection.CreateSection(
                        self.doc, section_type_id, section_box)
                    vs.CropBoxActive = True
                    vs.CropBoxVisible = cropbox_visible
                    vs.Name = view_name
                    p_far = vs.get_Parameter(DB.BuiltInParameter.VIEWER_BOUND_FAR_CLIPPING)
                    if p_far:
                        p_far.Set(1)
                    p_off = vs.get_Parameter(DB.BuiltInParameter.VIEWER_BOUND_OFFSET_FAR)
                    if p_off:
                        p_off.Set(float(sec.far_clip_ft))
                    if _is_valid_template_id(section_template_id):
                        vs.ViewTemplateId = section_template_id
                result['sections'].append(vs)
                self.created += 1
            except Exception as ex:
                self._fail("Section error for {}: {}".format(view_name, ex))

    # ── sheets ──────────────────────────────────────────────────────────────
    def _get_sheet_rect(self, sheet):
        """(x0, y0, w, h) of the title block on a sheet in feet, from its real bbox:
        title blocks do not always start at (0,0). A1 at the origin otherwise."""
        DB = api()
        try:
            tb_elems = DB.FilteredElementCollector(self.doc, sheet.Id) \
                .OfCategory(DB.BuiltInCategory.OST_TitleBlocks).ToElements()
            if tb_elems:
                bb = tb_elems[0].get_BoundingBox(sheet)
                if bb:
                    w = bb.Max.X - bb.Min.X
                    h = bb.Max.Y - bb.Min.Y
                    if w > 0 and h > 0:
                        return (bb.Min.X, bb.Min.Y, w, h)
        except Exception:
            pass
        return (0.0, 0.0) + A1_FT

    def _sheet_name(self, room_item, name_suffix=""):
        name = build_view_name(room_item)
        if name_suffix:
            name = "{} — {}".format(name, name_suffix)
        return self._unique_view_name(name, api().ViewType.DrawingSheet)

    def _create_sheet(self, room_item, titleblock_id, name_suffix="", num_suffix=""):
        DB = api()
        sheet_name = self._sheet_name(room_item, name_suffix)
        sheet_num = self._unique_sheet_number(build_sheet_number(room_item, num_suffix))
        with transaction(self.doc, "Create Sheet"):
            sheet = DB.ViewSheet.Create(self.doc, titleblock_id)
            sheet.Name = sheet_name
            p_num = sheet.get_Parameter(DB.BuiltInParameter.SHEET_NUMBER)
            if p_num is None or p_num.IsReadOnly:
                raise RuntimeError("Sheet number is unavailable or read-only")
            if not p_num.Set(sheet_num):
                raise RuntimeError("Could not assign sheet number " + sheet_num)
        return sheet

    def _place_viewport_centered(self, sheet, view_id, cx, cy, usable=None, preserve_exact=False):
        """Viewport at (cx, cy). When ``preserve_exact`` is True (manual drag/align),
        place verbatim via SetBoxCenter; otherwise nudge inside ``usable``."""
        DB = api()
        try:
            with transaction(self.doc, "Place Viewport"):
                vp = DB.Viewport.Create(self.doc, sheet.Id, view_id, DB.XYZ(cx, cy, 0))
                if vp is None:
                    raise RuntimeError("Revit did not create a viewport")
                if preserve_exact:
                    self.doc.Regenerate()
                    vp.SetBoxCenter(DB.XYZ(cx, cy, 0))
                elif usable is not None:
                    self.doc.Regenerate()
                    try:
                        box = vp.GetBoxOutline()
                        w_p = box.MaximumPoint.X - box.MinimumPoint.X
                        h_p = box.MaximumPoint.Y - box.MinimumPoint.Y
                        bcx = (box.MaximumPoint.X + box.MinimumPoint.X) / 2.0
                        bcy = (box.MaximumPoint.Y + box.MinimumPoint.Y) / 2.0
                        nx, ny, fits = clamp_center(bcx, bcy, w_p, h_p, usable)
                        if abs(nx - bcx) > 1e-6 or abs(ny - bcy) > 1e-6:
                            vp.SetBoxCenter(DB.XYZ(nx, ny, 0))
                        if not fits:
                            self.log.debug("Viewport of view {} is larger than the usable "
                                           "area of sheet {}.".format(view_id, sheet.Id))
                    except Exception as ex:
                        self.log.debug("Viewport clamp skipped: {}".format(ex))
            return vp
        except Exception as ex:
            self.log.error("Viewport place error: {}".format(ex))
            raise

    def _usable(self, sheet):
        x0, y0, w, h = self._get_sheet_rect(sheet)
        margin_ft = self.opt.get('margin_ft', SHEET_MARGIN_FT)
        return usable_rect(x0, y0, w, h, margin_ft, self.opt['strip_side'],
                           self.opt['strip_ft'])

    @staticmethod
    def _view_paper_size(view):
        """Estimate (w_ft, h_ft) on paper from view CropBox / Scale."""
        try:
            scale = float(safe_view_scale(getattr(view, 'Scale', 50), 50))
            cb = view.CropBox
            if cb is not None and cb.Min is not None and cb.Max is not None:
                w = abs(float(cb.Max.X) - float(cb.Min.X)) / scale
                h = abs(float(cb.Max.Y) - float(cb.Min.Y)) / scale
                if w > 0.01 and h > 0.01:
                    return w, h
        except Exception:
            pass
        return 0.30, 0.25

    def _build_layout_items(self, result):
        """Build layout item dicts for _sheetgen_layout.pack_views_on_sheets."""
        items = []
        fp = result.get('floor_plan')
        if fp is not None:
            w, h = self._view_paper_size(fp)
            items.append({
                'key': 'floor_plan',
                'kind': 'plan',
                'title': 'Floor Plan',
                'w_ft': w,
                'h_ft': h,
                'scale': safe_view_scale(getattr(fp, 'Scale', 50), 50),
                'view': fp,
            })
        cp = result.get('ceiling_plan')
        if cp is not None:
            w, h = self._view_paper_size(cp)
            items.append({
                'key': 'ceiling_plan',
                'kind': 'plan',
                'title': 'Ceiling Plan',
                'w_ft': w,
                'h_ft': h,
                'scale': safe_view_scale(getattr(cp, 'Scale', 50), 50),
                'view': cp,
            })
        seen_elev_keys = set()
        for idx, ev in enumerate(result.get('elevations') or [], 1):
            label = direction_label(ev)
            d_key = 'elev_{}'.format(label[0] if label else idx)
            if d_key in seen_elev_keys:
                d_key = 'elev_{}_{}'.format(label[0] if label else 'V', idx)
            seen_elev_keys.add(d_key)
            w, h = self._view_paper_size(ev)
            items.append({
                'key': d_key,
                'kind': 'detail',
                'title': 'Elev {}'.format(label),
                'w_ft': w,
                'h_ft': h,
                'scale': safe_view_scale(getattr(ev, 'Scale', 50), 50),
                'view': ev,
            })
        for idx, sec in enumerate(result.get('sections') or [], 1):
            w, h = self._view_paper_size(sec)
            items.append({
                'key': 'sec_{}'.format(idx),
                'kind': 'detail',
                'title': 'Section {}'.format(idx),
                'w_ft': w,
                'h_ft': h,
                'scale': safe_view_scale(getattr(sec, 'Scale', 50), 50),
                'view': sec,
            })
        return items

    def _get_manual_positions(self, room_item):
        store = self.opt.get('manual_layouts')
        if not store or room_item is None:
            return {}
        room = getattr(room_item, 'Element', None)
        rid = eid_value(getattr(room, 'Id', None))
        if rid < 0:
            rid = getattr(room_item, 'RoomId', -1)
        if hasattr(store, 'get_room_positions'):
            return store.get_room_positions(rid)
        if isinstance(store, dict):
            return {
                (sh_idx, vkey): pos
                for (r_id, sh_idx, vkey), pos in store.items()
                if r_id == rid
            }
        return {}

    @staticmethod
    def _plan_views(result):
        return [v for v in (result.get('floor_plan'), result.get('ceiling_plan'))
                if v is not None]

    @staticmethod
    def _detail_views(result):
        return list(result.get('elevations') or []) + list(result.get('sections') or [])

    def _layout_combined(self, result, sheet):
        """Plans left, elevations + sections right."""
        usable = self._usable(sheet)
        plan_views = self._plan_views(result)
        detail_views = self._detail_views(result)
        plan_centers, detail_centers = slot_centers(
            usable, len(plan_views), True, detail_count=len(detail_views))
        for v, c in zip(plan_views, plan_centers):
            self._place_viewport_centered(sheet, v.Id, c[0], c[1], usable)
        for dv, c in zip(detail_views, detail_centers):
            self._place_viewport_centered(sheet, dv.Id, c[0], c[1], usable)

    def _layout_separate(self, result, plan_sheet, elev_sheet):
        if plan_sheet:
            usable = self._usable(plan_sheet)
            plan_views = self._plan_views(result)
            plan_centers, _unused = slot_centers(usable, len(plan_views), False)
            for v, c in zip(plan_views, plan_centers):
                self._place_viewport_centered(plan_sheet, v.Id, c[0], c[1], usable)
        if elev_sheet:
            usable = self._usable(elev_sheet)
            detail_views = self._detail_views(result)
            _unused, detail_centers = slot_centers(
                usable, 0, False, detail_count=len(detail_views))
            for dv, c in zip(detail_views, detail_centers):
                self._place_viewport_centered(elev_sheet, dv.Id, c[0], c[1], usable)

    def layout(self, result, titleblock_id, combined, use_group=True):
        """Sheets of one room (in its own TransactionGroup by default)."""
        if use_group:
            with transaction(self.doc, "Layout room sheets", group=True):
                return self._layout_room_sheets(result, titleblock_id, combined)
        return self._layout_room_sheets(result, titleblock_id, combined)

    def _layout_room_sheets(self, result, titleblock_id, combined):
        room_item = result['room_item']
        items = self._build_layout_items(result)
        if not items:
            return []

        margin_ft = self.opt.get('margin_ft', SHEET_MARGIN_FT)
        gap_ft = self.opt.get('gap_ft', DEFAULT_GAP_FT)
        strip_side = self.opt.get('strip_side', 'right')
        strip_ft = self.opt.get('strip_ft', 0.0)
        overflow_mode = self.opt.get('overflow_mode', OVERFLOW_AUTO_SPLIT)
        manual_pos = self._get_manual_positions(room_item)

        preset_size = self.opt.get('sheet_size_ft')
        created_sheets = []
        if preset_size:
            plan = pack_views_on_sheets(
                (0.0, 0.0, float(preset_size[0]), float(preset_size[1])),
                items,
                margin_ft=margin_ft,
                strip_side=strip_side,
                strip_ft=strip_ft,
                gap_ft=gap_ft,
                combined=combined,
                overflow_mode=overflow_mode,
                manual_positions=manual_pos,
            )
            for sh_spec in plan['sheets']:
                sheet = self._create_sheet(
                    room_item, titleblock_id,
                    name_suffix=sh_spec['name_suffix'],
                    num_suffix=sh_spec['num_suffix'],
                )
                rx0, ry0, rw, rh = self._get_sheet_rect(sheet)
                usable = usable_rect(rx0, ry0, rw, rh, margin_ft, strip_side, strip_ft)
                for it in sh_spec['items']:
                    v = it['view']
                    cx = rx0 + float(it['cx_ft'])
                    cy = ry0 + float(it['cy_ft'])
                    self._place_viewport_centered(
                        sheet, v.Id, cx, cy, usable, preserve_exact=bool(it.get('manual')))
                created_sheets.append(sheet)
            return created_sheets

        # Headless fallback: create sheet 0 first to probe real titleblock rect
        has_plans = any(it['kind'] == 'plan' for it in items)
        if combined:
            base_name_suf, base_num_suf = "", ""
        elif has_plans:
            base_name_suf, base_num_suf = "Plans", "P"
        else:
            base_name_suf, base_num_suf = "Elevations", "E"
        sheet0 = self._create_sheet(
            room_item, titleblock_id,
            name_suffix=base_name_suf,
            num_suffix=base_num_suf,
        )
        rect0 = self._get_sheet_rect(sheet0)
        plan = pack_views_on_sheets(
            rect0,
            items,
            margin_ft=margin_ft,
            strip_side=strip_side,
            strip_ft=strip_ft,
            gap_ft=gap_ft,
            combined=combined,
            overflow_mode=overflow_mode,
            manual_positions=manual_pos,
        )
        for idx, sh_spec in enumerate(plan['sheets']):
            if idx == 0:
                sheet = sheet0
            else:
                sheet = self._create_sheet(
                    room_item, titleblock_id,
                    name_suffix=sh_spec['name_suffix'],
                    num_suffix=sh_spec['num_suffix'],
                )
            usable = self._usable(sheet)
            for it in sh_spec['items']:
                v = it['view']
                self._place_viewport_centered(
                    sheet, v.Id, float(it['cx_ft']), float(it['cy_ft']),
                    usable, preserve_exact=bool(it.get('manual')))
            created_sheets.append(sheet)
        return created_sheets

    # ── dry run ─────────────────────────────────────────────────────────────
    def plan(self, room_item, layout=None):
        """What create_room + layout would make for one room, without writing:
        {'room', 'views': [names], 'sheets': ['number - name'], 'problems'?}.
        Elevation directions are only known once the marker exists."""
        DB = api()
        o = self.opt
        row = {'room': '{} {}'.format(room_item.Number, room_item.Name).strip(),
               'views': [], 'sheets': []}
        room = room_item.Element
        if room.get_BoundingBox(None) is None:
            row['problems'] = ['no bounding box (unplaced or unenclosed room)']
            return row
        has_plans = False
        if o['floor'] and o['floor_type_id']:
            for idx in range(max(int(room_item.GenQty or 0), 0)):
                row['views'].append(self._unique_view_name(
                    build_view_name(room_item, copy_index=idx), DB.ViewType.FloorPlan))
                has_plans = True
        if o['ceiling'] and o['ceiling_type_id']:
            row['views'].append(self._unique_view_name(build_view_name(room_item),
                                                       DB.ViewType.CeilingPlan))
            has_plans = True
        has_elevs = False
        if o['elevations'] and o['elevation_type_id']:
            if self._find_plan_view_for_level(room.LevelId) is None:
                row['problems'] = ['no floor plan on its level to host the elevation marker']
            else:
                has_elevs = True
                for label in DIRECTIONS:
                    row['views'].append(self._unique_view_name(
                        elevation_name(room_item, label), DB.ViewType.Elevation))
        if layout == 'combined' and (has_plans or has_elevs):
            parts = [("", "")]
        elif layout == 'separate':
            parts = ([("Plans", "P")] if has_plans else []) + \
                    ([("Elevations", "E")] if has_elevs else [])
        else:
            parts = []
        for name_suffix, num_suffix in parts:
            number = self._unique_sheet_number(build_sheet_number(room_item, num_suffix))
            row['sheets'].append('{} - {}'.format(number, self._sheet_name(room_item,
                                                                           name_suffix)))
        return row
