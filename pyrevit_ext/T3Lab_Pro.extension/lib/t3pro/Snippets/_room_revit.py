# -*- coding: utf-8 -*-
"""Revit 2026 (.NET 8) API helpers for Room Ceiling & Skirting (Wall / Railing)."""

import datetime
import math
import Autodesk.Revit.DB as DB

from t3pro.Snippets._compat import clr_namespace, disposing, eid_value, elem_name, get_log_path, net_list
from t3pro.Snippets import _room_geometry as rg


def _log_op_error(op, exc):
    """Append contextual Room Revit API error to dynamic log file."""
    try:
        log_path = get_log_path("revit_ops_errors.log")
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(u"{} | {} | {}\n".format(ts, op, exc))
    except Exception:
        pass


class T3ProRoomElementWarnings(DB.IFailuresPreprocessor):
    """Dismiss Revit warnings while creating ceilings or skirting."""
    __namespace__ = clr_namespace('T3ProRoomElementWarnings')

    def PreprocessFailures(self, accessor):
        try:
            for failure in accessor.GetFailureMessages():
                if failure.GetSeverity() == DB.FailureSeverity.Warning:
                    accessor.DeleteWarning(failure)
        except Exception as ex:
            _log_op_error(u"T3ProRoomElementWarnings.PreprocessFailures", ex)
        return DB.FailureProcessingResult.Continue


class T3ProRoomSilentRollback(DB.IFailuresPreprocessor):
    """Silently roll back failing type-validation transactions."""
    __namespace__ = clr_namespace('T3ProRoomCeilingValidator')

    def PreprocessFailures(self, accessor):
        has_error = False
        try:
            for failure in accessor.GetFailureMessages():
                sev = failure.GetSeverity()
                if sev == DB.FailureSeverity.Warning:
                    accessor.DeleteWarning(failure)
                elif sev == DB.FailureSeverity.Error:
                    has_error = True
        except Exception as ex:
            _log_op_error(u"T3ProRoomSilentRollback.PreprocessFailures", ex)
        if has_error:
            try:
                accessor.SetClearAfterRollback(True)
            except Exception:
                pass
            return DB.FailureProcessingResult.ProceedWithRollBack
        return DB.FailureProcessingResult.Continue


def _silence_warnings(tx):
    try:
        opts = tx.GetFailureHandlingOptions()
        opts.SetFailuresPreprocessor(T3ProRoomElementWarnings())
        tx.SetFailureHandlingOptions(opts)
    except Exception:
        pass


def _type_label(elem):
    try:
        p = elem.LookupParameter("Type Name")
        tname = p.AsString() if p else elem_name(elem)
    except Exception:
        tname = elem_name(elem)
    if not tname:
        tname = elem_name(elem) or u""
    try:
        fam = elem.FamilyName or u""
    except Exception:
        fam = u""
    return u"{}: {}".format(fam, tname) if fam else tname


def get_ceiling_types(doc):
    """Return {'Family: Type': CeilingType}."""
    out = {}
    try:
        types = DB.FilteredElementCollector(doc).OfClass(DB.CeilingType).ToElements()
    except Exception:
        types = []
    for t in types:
        try:
            out[_type_label(t)] = t
        except Exception:
            continue
    return out


def get_railing_types(doc):
    """Return {'Family: Type': RailingType}."""
    out = {}
    seen = set()
    collectors = []
    try:
        collectors.extend(
            DB.FilteredElementCollector(doc).OfClass(DB.Architecture.RailingType).ToElements()
        )
    except Exception:
        pass
    try:
        collectors.extend(
            DB.FilteredElementCollector(doc)
            .OfCategory(DB.BuiltInCategory.OST_StairsRailing)
            .WhereElementIsElementType()
            .ToElements()
        )
    except Exception:
        pass
    for t in collectors:
        try:
            tid = eid_value(t.Id)
            if tid in seen:
                continue
            seen.add(tid)
            out[_type_label(t)] = t
        except Exception:
            continue
    return out


def _door_width_ft(door_inst):
    """Read door width in feet from instance or symbol, fallback 900 mm."""
    targets = [door_inst]
    try:
        if door_inst.Symbol is not None:
            targets.append(door_inst.Symbol)
    except Exception:
        pass
    bips = (
        DB.BuiltInParameter.DOOR_WIDTH,
        DB.BuiltInParameter.FAMILY_WIDTH_PARAM,
    )
    names = ("Width", "Rough Width", "W")
    for obj in targets:
        for bip in bips:
            try:
                p = obj.get_Parameter(bip)
                if p and p.HasValue:
                    v = float(p.AsDouble())
                    if v > 0.0:
                        return v
            except Exception:
                pass
        for nm in names:
            try:
                p = obj.LookupParameter(nm)
                if p and p.HasValue:
                    v = float(p.AsDouble())
                    if v > 0.0:
                        return v
            except Exception:
                pass
    return rg.mm(900.0)


def _wall_doors_xy_width(doc, wall, cache):
    """Return cached [(cx, cy, width_ft), ...] of OST_Doors hosted on `wall`."""
    wid = eid_value(wall.Id)
    if wid in cache:
        return cache[wid]
    doors = []
    door_cat_val = eid_value(DB.ElementId(DB.BuiltInCategory.OST_Doors))
    try:
        insert_ids = wall.FindInserts(True, False, False, False)
    except Exception:
        insert_ids = []
    for iid in insert_ids:
        try:
            inst = doc.GetElement(iid)
            if inst is None or inst.Category is None:
                continue
            if eid_value(inst.Category.Id) != door_cat_val:
                continue
            loc = inst.Location
            if loc is None or not hasattr(loc, "Point") or loc.Point is None:
                continue
            pt = loc.Point
            doors.append((float(pt.X), float(pt.Y), _door_width_ft(inst)))
        except Exception:
            continue
    cache[wid] = doors
    return doors


def _room_level_z(doc, room, fallback_z=0.0):
    try:
        lv = doc.GetElement(room.LevelId)
        if lv is not None:
            return float(lv.Elevation)
    except Exception:
        pass
    return float(fallback_z)


def _room_loops_and_segments(doc, room, use_finish=True, skip_doors=True, door_cache=None):
    """Read room boundary CurveLoops and 2D segments (optionally subtracting doors).

    Returns (z, raw_curve_loops, processed_loops) where each item in processed_loops
    is {"is_ccw": bool, "segments": [(q0, q1, host_wall_or_None), ...]}.
    """
    if door_cache is None:
        door_cache = {}
    opts = DB.SpatialElementBoundaryOptions()
    try:
        opts.SpatialElementBoundaryLocation = (
            DB.SpatialElementBoundaryLocation.Finish
            if use_finish
            else DB.SpatialElementBoundaryLocation.Center
        )
    except Exception:
        pass

    try:
        boundaries = room.GetBoundarySegments(opts)
    except Exception:
        boundaries = None
    if not boundaries:
        return 0.0, [], []

    z = _room_level_z(doc, room, 0.0)
    raw_curve_loops = []
    processed_loops = []

    for seg_list in boundaries:
        cl = DB.CurveLoop()
        loop_pts = []
        raw_segs = []
        door_intervals = {}
        host_by_key = {}
        seg_idx = 0

        for bseg in seg_list:
            try:
                crv = bseg.GetCurve()
            except Exception:
                continue
            if crv is None:
                continue
            try:
                cl.Append(crv)
            except Exception:
                pass

            host_wall = None
            try:
                eid = bseg.ElementId
                if eid is not None and eid != DB.ElementId.InvalidElementId:
                    el = doc.GetElement(eid)
                    if isinstance(el, DB.Wall):
                        host_wall = el
            except Exception:
                host_wall = None

            if isinstance(crv, DB.Line):
                pts = [crv.GetEndPoint(0), crv.GetEndPoint(1)]
            else:
                try:
                    pts = list(crv.Tessellate())
                except Exception:
                    pts = [crv.GetEndPoint(0), crv.GetEndPoint(1)]

            if not pts:
                continue
            if z == 0.0:
                try:
                    z = float(pts[0].Z)
                except Exception:
                    pass

            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                p0 = (float(a.X), float(a.Y))
                p1 = (float(b.X), float(b.Y))
                if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 1e-6:
                    continue
                loop_pts.append(p0)
                seg_key = (eid_value(host_wall.Id) if host_wall is not None else -1, seg_idx)
                seg_idx += 1
                raw_segs.append((p0, p1, seg_key))
                host_by_key[seg_key] = host_wall

                if skip_doors and host_wall is not None:
                    doors = _wall_doors_xy_width(doc, host_wall, door_cache)
                    if doors:
                        max_perp = float(host_wall.Width) / 2.0 + rg.mm(350.0)
                        for cx, cy, w_ft in doors:
                            iv = rg.project_opening_to_segment(p0, p1, (cx, cy), w_ft, max_perp_ft=max_perp)
                            if iv is not None:
                                door_intervals.setdefault(seg_key, []).append(iv)

        if cl.NumberOfCurves() > 0:
            raw_curve_loops.append(cl)
        if not raw_segs:
            continue

        is_ccw = rg.loop_is_ccw(loop_pts)
        # Verify inward side against Revit room when possible (handles CW hole loops)
        if raw_segs:
            try:
                sp0, sp1, _ = raw_segs[0]
                smx, smy = 0.5 * (sp0[0] + sp1[0]), 0.5 * (sp0[1] + sp1[1])
                q0_l, _ = rg.offset_segment_inward(sp0, sp1, rg.mm(25.0), is_ccw=True)
                q0_r, _ = rg.offset_segment_inward(sp0, sp1, rg.mm(25.0), is_ccw=False)
                in_l = room.IsPointInRoom(DB.XYZ(smx + (q0_l[0] - sp0[0]), smy + (q0_l[1] - sp0[1]), z))
                in_r = room.IsPointInRoom(DB.XYZ(smx + (q0_r[0] - sp0[0]), smy + (q0_r[1] - sp0[1]), z))
                if in_l and not in_r:
                    is_ccw = True
                elif in_r and not in_l:
                    is_ccw = False
            except Exception:
                pass
        cut_segs = rg.subtract_openings_from_segments(raw_segs, door_intervals) if skip_doors else raw_segs
        resolved_segs = [(q0, q1, host_by_key.get(sk)) for q0, q1, sk in cut_segs]
        processed_loops.append({"is_ccw": is_ccw, "segments": resolved_segs})

    return z, raw_curve_loops, processed_loops


def _ensure_ceiling_type_thickness(doc, base_type, thickness_ft, notes):
    """Return a CeilingType whose total thickness matches `thickness_ft`, or `base_type`."""
    try:
        cs = base_type.GetCompoundStructure()
    except Exception:
        cs = None
    if cs is None:
        notes.append(u"Ceiling type '{}' has no CompoundStructure; thickness ignored.".format(elem_name(base_type)))
        return base_type

    try:
        cur_w = float(cs.GetWidth())
    except Exception:
        cur_w = 0.0
    if abs(cur_w - thickness_ft) <= rg.mm(1.0):
        return base_type

    target_mm = int(round(rg.to_mm(thickness_ft)))
    target_name = u"{} - {}mm".format(elem_name(base_type), target_mm)

    for existing in DB.FilteredElementCollector(doc).OfClass(DB.CeilingType).ToElements():
        try:
            if elem_name(existing) == target_name:
                ecs = existing.GetCompoundStructure()
                if ecs is not None and abs(float(ecs.GetWidth()) - thickness_ft) <= rg.mm(1.0):
                    return existing
        except Exception:
            continue

    layers = list(cs.GetLayers())
    if not layers:
        notes.append(u"Ceiling type '{}' has 0 layers; thickness ignored.".format(elem_name(base_type)))
        return base_type

    # Pick primary Structure layer (or thickest non-membrane layer, or layer 0)
    target_idx = None
    best_w = -1.0
    for idx, lyr in enumerate(layers):
        try:
            if lyr.Function == DB.MaterialFunctionAssignment.Structure and float(lyr.Width) > best_w:
                best_w = float(lyr.Width)
                target_idx = idx
        except Exception:
            pass
    if target_idx is None:
        for idx, lyr in enumerate(layers):
            try:
                if lyr.Function != DB.MaterialFunctionAssignment.Membrane and float(lyr.Width) >= best_w:
                    best_w = float(lyr.Width)
                    target_idx = idx
            except Exception:
                pass
    if target_idx is None:
        target_idx = 0

    others_w = sum(float(layers[i].Width) for i in range(len(layers)) if i != target_idx)
    new_layer_w = float(thickness_ft) - others_w
    if new_layer_w <= rg.mm(1.0):
        notes.append(
            u"Requested ceiling thickness ({} mm) is smaller than other layers ({} mm); kept base type."
            .format(target_mm, int(round(rg.to_mm(others_w))))
        )
        return base_type

    new_type = None
    with disposing(DB.Transaction(doc, "T3Lab Pro: Duplicate Ceiling Type")) as t:
        t.Start()
        try:
            opts = t.GetFailureHandlingOptions()
            opts.SetFailuresPreprocessor(T3ProRoomSilentRollback())
            t.SetFailureHandlingOptions(opts)
        except Exception:
            pass
        try:
            dup = base_type.Duplicate(target_name)
            dcs = dup.GetCompoundStructure()
            dcs.SetLayerWidth(target_idx, new_layer_w)
            dup.SetCompoundStructure(dcs)
            doc.Regenerate()
            if t.Commit() == DB.TransactionStatus.Committed:
                new_type = dup
        except Exception as ex:
            notes.append(u"Could not customize ceiling thickness ({}); kept base type.".format(ex))
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()
    return new_type if new_type is not None else base_type


def create_room_ceilings(doc, rooms, ceiling_type, height_offset_ft, thickness_ft=None, apply_thickness=False):
    """Create ceilings for `rooms`. Returns (created_list, errors_list, notes_list)."""
    created = []
    errors = []
    notes = []
    if not rooms or ceiling_type is None:
        return created, errors, notes

    target_type = ceiling_type
    if apply_thickness and thickness_ft is not None and float(thickness_ft) > 0.0:
        target_type = _ensure_ceiling_type_thickness(doc, ceiling_type, float(thickness_ft), notes)

    door_cache = {}
    with disposing(DB.Transaction(doc, "T3Lab Pro: Create Room Ceilings")) as t:
        t.Start()
        _silence_warnings(t)
        for room in rooms:
            try:
                _, raw_loops, _ = _room_loops_and_segments(
                    doc, room, use_finish=True, skip_doors=False, door_cache=door_cache
                )
                if not raw_loops:
                    errors.append(u"Room {}: no valid boundary loops.".format(eid_value(room.Id)))
                    continue
                loops_net = net_list(DB.CurveLoop, raw_loops)
                c = DB.Ceiling.Create(doc, loops_net, target_type.Id, room.LevelId)
                p = c.get_Parameter(DB.BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM)
                if p and not p.IsReadOnly:
                    p.Set(float(height_offset_ft))
                created.append(c)
            except Exception as ex:
                errors.append(u"Room {}: {}".format(eid_value(room.Id), ex))
        if created:
            t.Commit()
        else:
            t.RollBack()
    return created, errors, notes


def create_room_skirting_walls(
    doc, rooms, wall_type, height_ft, base_offset_ft=0.0,
    skip_doors=True, join_host=False, use_finish=True
):
    """Create skirting walls along room perimeters (non-room-bounding).

    Returns (created_list, errors_list).
    """
    created = []
    errors = []
    if not rooms or wall_type is None:
        return created, errors

    half_w = float(wall_type.Width) / 2.0
    try:
        short_tol = max(float(doc.Application.ShortCurveTolerance), rg.mm(10.0))
    except Exception:
        short_tol = rg.mm(10.0)

    door_cache = {}
    with disposing(DB.Transaction(doc, "T3Lab Pro: Create Skirting Walls")) as t:
        t.Start()
        _silence_warnings(t)
        for room in rooms:
            try:
                z, _, proc_loops = _room_loops_and_segments(
                    doc, room, use_finish=use_finish, skip_doors=skip_doors, door_cache=door_cache
                )
                for loop in proc_loops:
                    is_ccw = loop["is_ccw"]
                    for p0, p1, host_wall in loop["segments"]:
                        q0, q1 = rg.offset_segment_inward(p0, p1, half_w, is_ccw=is_ccw)
                        if math.hypot(q1[0] - q0[0], q1[1] - q0[1]) < short_tol:
                            continue
                        try:
                            line = DB.Line.CreateBound(
                                DB.XYZ(q0[0], q0[1], z),
                                DB.XYZ(q1[0], q1[1], z),
                            )
                            w = DB.Wall.Create(
                                doc, line, wall_type.Id, room.LevelId,
                                float(height_ft), float(base_offset_ft), False, False
                            )
                            rb = w.get_Parameter(DB.BuiltInParameter.WALL_ATTR_ROOM_BOUNDING)
                            if rb and not rb.IsReadOnly:
                                rb.Set(0)
                            if join_host and host_wall is not None:
                                try:
                                    DB.JoinGeometryUtils.JoinGeometry(doc, w, host_wall)
                                except Exception as ex:
                                    _log_op_error(
                                        u"Skirting.JoinGeometry(room={}, host={})".format(
                                            eid_value(room.Id), eid_value(host_wall.Id)
                                        ),
                                        ex,
                                    )
                            created.append(w)
                        except Exception as ex:
                            errors.append(u"Skirting wall: {}".format(ex))
            except Exception as ex:
                errors.append(u"Room {}: {}".format(eid_value(room.Id), ex))
        if created:
            t.Commit()
        else:
            t.RollBack()
    return created, errors


def create_room_skirting_railings(
    doc, rooms, railing_type, base_offset_ft=0.0, skip_doors=True, use_finish=True
):
    """Create skirting using Railing.Create along chained room polylines.

    Returns (created_list, errors_list).
    """
    created = []
    errors = []
    if not rooms or railing_type is None:
        return created, errors

    try:
        short_tol = max(float(doc.Application.ShortCurveTolerance), rg.mm(10.0))
    except Exception:
        short_tol = rg.mm(10.0)

    door_cache = {}
    with disposing(DB.Transaction(doc, "T3Lab Pro: Create Skirting Railings")) as t:
        t.Start()
        _silence_warnings(t)
        for room in rooms:
            try:
                z, _, proc_loops = _room_loops_and_segments(
                    doc, room, use_finish=use_finish, skip_doors=skip_doors, door_cache=door_cache
                )
                for loop in proc_loops:
                    polylines = rg.chain_segments_to_polylines(loop["segments"])
                    for poly in polylines:
                        if len(poly) < 2:
                            continue
                        cl = DB.CurveLoop()
                        added = 0
                        for i in range(len(poly) - 1):
                            a, b = poly[i], poly[i + 1]
                            if math.hypot(b[0] - a[0], b[1] - a[1]) < short_tol:
                                continue
                            cl.Append(DB.Line.CreateBound(
                                DB.XYZ(a[0], a[1], z),
                                DB.XYZ(b[0], b[1], z),
                            ))
                            added += 1
                        if added == 0:
                            continue
                        try:
                            r = DB.Architecture.Railing.Create(doc, cl, railing_type.Id, room.LevelId)
                            if abs(float(base_offset_ft)) > 1e-9:
                                try:
                                    p_off = r.get_Parameter(
                                        DB.BuiltInParameter.STAIRS_RAILING_BASE_LEVEL_OFFSET
                                    )
                                    if p_off and not p_off.IsReadOnly:
                                        p_off.Set(float(base_offset_ft))
                                except Exception:
                                    pass
                            created.append(r)
                        except Exception as ex:
                            errors.append(u"Skirting railing: {}".format(ex))
            except Exception as ex:
                errors.append(u"Room {}: {}".format(eid_value(room.Id), ex))
        if created:
            t.Commit()
        else:
            t.RollBack()
    return created, errors


def run_room_ceiling_and_skirting(
    doc, rooms, ceiling_opts=None, skirting_opts=None, use_transaction_group=True
):
    """Run Ceiling + Skirting, optionally inside its own TransactionGroup."""
    out = {
        "ceilings": [],
        "skirting": [],
        "skirting_mode": None,
        "ceiling_errors": [],
        "skirting_errors": [],
        "notes": [],
    }
    if not rooms or (not ceiling_opts and not skirting_opts):
        return out

    def _run_body():
        if ceiling_opts:
            cs, cerrs, cnotes = create_room_ceilings(
                doc,
                rooms,
                ceiling_opts["ceiling_type"],
                ceiling_opts.get("height_offset_ft", 0.0),
                thickness_ft=ceiling_opts.get("thickness_ft"),
                apply_thickness=bool(ceiling_opts.get("apply_thickness", False)),
            )
            out["ceilings"] = cs
            out["ceiling_errors"] = cerrs
            out["notes"].extend(cnotes)

        if skirting_opts:
            mode = skirting_opts.get("mode", "wall")
            out["skirting_mode"] = mode
            if mode == "railing":
                sks, serrs = create_room_skirting_railings(
                    doc,
                    rooms,
                    skirting_opts["railing_type"],
                    base_offset_ft=skirting_opts.get("base_offset_ft", 0.0),
                    skip_doors=bool(skirting_opts.get("skip_doors", True)),
                    use_finish=bool(skirting_opts.get("use_finish", True)),
                )
            else:
                sks, serrs = create_room_skirting_walls(
                    doc,
                    rooms,
                    skirting_opts["wall_type"],
                    skirting_opts["height_ft"],
                    base_offset_ft=skirting_opts.get("base_offset_ft", 0.0),
                    skip_doors=bool(skirting_opts.get("skip_doors", True)),
                    join_host=bool(skirting_opts.get("join_host", False)),
                    use_finish=bool(skirting_opts.get("use_finish", True)),
                )
            out["skirting"] = sks
            out["skirting_errors"] = serrs

    if use_transaction_group:
        with disposing(DB.TransactionGroup(doc, "T3Lab Pro: Room to Elements")) as grp:
            grp.Start()
            _run_body()
            if out["ceilings"] or out["skirting"]:
                grp.Assimilate()
            else:
                grp.RollBack()
    else:
        _run_body()
    return out
