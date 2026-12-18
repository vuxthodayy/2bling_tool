# -*- coding: utf-8 -*-
"""Native Revit ModelText generator for Room to Object (Revit 2026 / .NET 8).

ZERO Generic Model families, ZERO .rfa files!
Clones a native Revit `DB.ModelText` (Architecture -> Model Text) directly onto
each selected Room's Level & exact X-mark (`room.Location.Point`), setting:
- `mt.Text` = Room `Name` (`BuiltInParameter.ROOM_NAME`)
- `mt.Depth` = 3D Depth (mm)
- `mt.ModelTextType` = native `ModelTextType` sized to `text_size_mm`
- Centered dead-on the Room's X-mark using regenerated BoundingBox XY center.
"""

import os
import traceback
import Autodesk.Revit.DB as DB
from bh_Snippets._compat import eid_value, net_list

_DEBUG_LOG = r"E:\CAD_to_Revit_WF\projects\room_text_debug.log"


def _log_line(msg):
    try:
        d = os.path.dirname(_DEBUG_LOG)
        if not os.path.isdir(d):
            os.makedirs(d)
        with open(_DEBUG_LOG, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass


def _to_ft(mm_val):
    return DB.UnitUtils.ConvertToInternalUnits(float(mm_val), DB.UnitTypeId.Millimeters)


def _get_or_create_mt_type(doc, base_type, text_size_mm):
    """Return a native ModelTextType matching `text_size_mm` (duplicate if needed)."""
    size_tag = int(round(float(text_size_mm)))
    if size_tag < 10:
        size_tag = 300
    size_ft = _to_ft(size_tag)
    target_name = "2B_ModelText_{}mm".format(size_tag)

    types = list(DB.FilteredElementCollector(doc).OfClass(DB.ModelTextType).ToElements())
    for t in types:
        try:
            p_nm = t.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
            nm = p_nm.AsString() if p_nm else ""
            if nm == target_name:
                return t
        except Exception:
            continue

    src = base_type or (types[0] if types else None)
    if src is None:
        raise RuntimeError("Khong tim thay ModelTextType nao trong du an.")

    dup = src.Duplicate(target_name)
    for bip_name in ("MODEL_TEXT_SIZE", "TEXT_SIZE"):
        bip = getattr(DB.BuiltInParameter, bip_name, None)
        if bip is not None:
            p = dup.get_Parameter(bip)
            if p is not None and not p.IsReadOnly:
                p.Set(size_ft)
                break
    return dup


def _room_x_point(room):
    """Exact Room X-mark coordinate (`room.Location.Point`)."""
    loc = room.Location
    if isinstance(loc, DB.LocationPoint):
        return loc.Point
    bb = room.get_BoundingBox(None)
    if bb is not None:
        return DB.XYZ(
            (bb.Min.X + bb.Max.X) * 0.5,
            (bb.Min.Y + bb.Max.Y) * 0.5,
            bb.Min.Z,
        )
    return None


def _room_name(room):
    """Strictly the Room's `Name` parameter (`BuiltInParameter.ROOM_NAME`)."""
    p = room.get_Parameter(DB.BuiltInParameter.ROOM_NAME)
    if p is not None:
        val = p.AsString()
        if val and val.strip():
            return val.strip()
    p2 = room.LookupParameter("Name")
    if p2 is not None:
        val = p2.AsString()
        if val and val.strip():
            return val.strip()
    return ""


def _floor_plans_by_level(doc):
    """Map {level_eid_val: ViewPlan} for non-template FloorPlan views."""
    by_lvl = {}
    for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan).ToElements():
        try:
            if v.IsTemplate:
                continue
            if v.ViewType != DB.ViewType.FloorPlan:
                continue
            gl = v.GenLevel
            if gl is None:
                continue
            lid = eid_value(gl.Id)
            if lid not in by_lvl:
                by_lvl[lid] = v
        except Exception:
            continue
    return by_lvl


def _seed_level_id(doc, mt):
    """Best-effort LevelId of a native ModelText."""
    try:
        lid = mt.LevelId
        if lid is not None and eid_value(lid) > 0:
            return eid_value(lid)
    except Exception:
        pass
    try:
        sp = mt.SketchPlane
        if sp is not None:
            z = sp.GetPlane().Origin.Z
            best_lid, best_d = None, 1e9
            for lv in DB.FilteredElementCollector(doc).OfClass(DB.Level).ToElements():
                d = abs(lv.Elevation - z)
                if d < best_d:
                    best_d = d
                    best_lid = eid_value(lv.Id)
            if best_d < _to_ft(50.0):
                return best_lid
    except Exception:
        pass
    return None


class RoomModelTextGenerator(object):
    """Clone native Revit ModelText directly onto each Room's X-mark (zero Family)."""

    def __init__(self, doc):
        self.doc = doc

    def create_room_texts(self, rooms, text_size_mm=300.0, depth_mm=30.0, offset_mm=0.0):
        """Returns (created_model_texts, created_count, skipped_count, error_messages)."""
        _log_line("=== Native ModelText start: n={}, size={}, depth={}, offset={} ===".format(
            len(rooms or []), text_size_mm, depth_mm, offset_mm
        ))
        created_items = []
        skipped = 0
        errors = []

        if not rooms:
            return created_items, 0, 0, errors

        seeds = list(
            DB.FilteredElementCollector(self.doc)
            .OfClass(DB.ModelText)
            .WhereElementIsNotElementType()
            .ToElements()
        )
        if not seeds:
            raise RuntimeError(
                "Chua co Model Text goc nao trong du an. "
                "Hay dat truoc 1 Model Text (Architecture -> Model Text) bat ky vao du an roi chay lai "
                "(tool se nhan ban thang Model Text goc cua Revit, KHONG tao Family)."
            )

        # Map seeds by level so we prefer a seed already on the Room's level
        seeds_by_lvl = {}
        for s in seeds:
            slid = _seed_level_id(self.doc, s)
            if slid is not None and slid not in seeds_by_lvl:
                seeds_by_lvl[slid] = s
        default_seed = seeds[0]
        default_seed_lvl = _seed_level_id(self.doc, default_seed)
        plans_by_lvl = _floor_plans_by_level(self.doc)

        depth_ft = _to_ft(depth_mm)
        offset_ft = _to_ft(offset_mm)

        t = DB.Transaction(self.doc, "Auto Native 3D Room Name Text")
        t.Start()
        try:
            mt_type = _get_or_create_mt_type(self.doc, default_seed.ModelTextType, text_size_mm)

            # Pass 1: clone native ModelText and set Text / Depth / Type
            pending_moves = []  # [(mt, target_pt, level_elev)]
            for room in rooms:
                try:
                    if room is None or not room.IsValidObject:
                        skipped += 1
                        continue
                    if getattr(room, "Area", 0.0) <= 1e-6:
                        skipped += 1
                        continue
                    name = _room_name(room)
                    if not name:
                        skipped += 1
                        continue
                    pt = _room_x_point(room)
                    if pt is None:
                        skipped += 1
                        continue
                    level_id = room.LevelId
                    if level_id is None or eid_value(level_id) < 0:
                        skipped += 1
                        continue
                    lid = eid_value(level_id)
                    level = self.doc.GetElement(level_id)
                    if level is None:
                        skipped += 1
                        continue

                    new_mt = None
                    if lid in seeds_by_lvl:
                        # Fast path: seed is already on this Level
                        seed = seeds_by_lvl[lid]
                        new_ids = DB.ElementTransformUtils.CopyElement(self.doc, seed.Id, DB.XYZ.Zero)
                        if new_ids and new_ids.Count > 0:
                            new_mt = self.doc.GetElement(list(new_ids)[0])
                    else:
                        # Cross-level copy via FloorPlan views so Revit rehosts Work Plane to Room's Level
                        src_v = plans_by_lvl.get(default_seed_lvl)
                        dst_v = plans_by_lvl.get(lid)
                        if src_v is not None and dst_v is not None:
                            new_ids = DB.ElementTransformUtils.CopyElements(
                                src_v,
                                net_list(DB.ElementId, [default_seed.Id]),
                                dst_v,
                                DB.Transform.Identity,
                                DB.CopyPasteOptions(),
                            )
                            if new_ids and new_ids.Count > 0:
                                new_mt = self.doc.GetElement(list(new_ids)[0])
                        else:
                            # Fallback: direct copy from default_seed
                            new_ids = DB.ElementTransformUtils.CopyElement(
                                self.doc, default_seed.Id, DB.XYZ.Zero
                            )
                            if new_ids and new_ids.Count > 0:
                                new_mt = self.doc.GetElement(list(new_ids)[0])

                    if new_mt is None or not isinstance(new_mt, DB.ModelText):
                        errors.append("Khong nhan ban duoc ModelText cho room '{}'".format(name))
                        continue

                    new_mt.ModelTextType = mt_type
                    new_mt.Text = name
                    new_mt.Depth = depth_ft
                    pending_moves.append((new_mt, pt, level.Elevation))
                    created_items.append(new_mt)
                except Exception as ex:
                    _log_line("ROOM ERROR:\n" + traceback.format_exc())
                    errors.append(str(ex))

            # Single Regenerate for the entire batch so every BoundingBox reflects final Text & Size!
            if pending_moves:
                self.doc.Regenerate()

                # Pass 2: center each ModelText dead-on the Room's X-mark (+ optional Z offset)
                for mt, target_pt, lvl_elev in pending_moves:
                    try:
                        bb = mt.get_BoundingBox(None)
                        if bb is not None:
                            cx = (bb.Min.X + bb.Max.X) * 0.5
                            cy = (bb.Min.Y + bb.Max.Y) * 0.5
                            dx = target_pt.X - cx
                            dy = target_pt.Y - cy
                        else:
                            loc = mt.Location
                            if isinstance(loc, DB.LocationPoint):
                                dx = target_pt.X - loc.Point.X
                                dy = target_pt.Y - loc.Point.Y
                            else:
                                dx, dy = 0.0, 0.0

                        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
                            DB.ElementTransformUtils.MoveElement(
                                self.doc, mt.Id, DB.XYZ(dx, dy, 0.0)
                            )

                        # Apply Z offset if requested (works when ModelText is on a free SketchPlane)
                        if abs(offset_ft) > 1e-6:
                            try:
                                DB.ElementTransformUtils.MoveElement(
                                    self.doc, mt.Id, DB.XYZ(0.0, 0.0, offset_ft)
                                )
                            except Exception:
                                pass
                    except Exception as ex:
                        _log_line("MOVE ERROR:\n" + traceback.format_exc())
                        errors.append(str(ex))

            t.Commit()
        except Exception:
            _log_line("TX ERROR:\n" + traceback.format_exc())
            if t.HasStarted():
                t.RollBack()
            raise

        _log_line("Native ModelText done: created={}, skipped={}, errors={}".format(
            len(created_items), skipped, len(errors)
        ))
        return created_items, len(created_items), skipped, errors
