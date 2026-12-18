# -*- coding: utf-8 -*-
"""Finish walls around Room boundaries (Room to Object) for Revit 2026 (.NET 8).

Each finish wall has its Location Line (Finish Face: Exterior) aligned directly
on the Room boundary curve, with its thickness extending INWARD into the Room.
Supports Revit-style Top Constraint (Unconnected + Height, or Level + Top Offset)
and Wall/Floor Join Geometry priority (Floor cuts Wall / Wall cuts Floor).
"""

import logging
import Autodesk.Revit.DB as DB
from bh_Snippets._compat import eid_value, elem_name, clr_namespace

_log = logging.getLogger("BIMHybrid.finish_walls")
_SWALLOWER = None


def _to_ft(mm_val):
    return DB.UnitUtils.ConvertToInternalUnits(float(mm_val), DB.UnitTypeId.Millimeters)


def _warning_swallower():
    global _SWALLOWER
    if _SWALLOWER is None:
        class FinishWallWarnings(DB.IFailuresPreprocessor):
            __namespace__ = clr_namespace("T3ProFinishWalls")

            def PreprocessFailures(self, accessor):
                for failure in accessor.GetFailureMessages():
                    if failure.GetSeverity() == DB.FailureSeverity.Warning:
                        accessor.DeleteWarning(failure)
                return DB.FailureProcessingResult.Continue

        _SWALLOWER = FinishWallWarnings
    return _SWALLOWER()


def _silence(tx):
    opts = tx.GetFailureHandlingOptions()
    opts.SetFailuresPreprocessor(_warning_swallower())
    tx.SetFailureHandlingOptions(opts)


def wall_type_label(wall_type):
    try:
        p = wall_type.LookupParameter("Type Name")
        tname = p.AsString() if p else elem_name(wall_type)
    except Exception:
        tname = elem_name(wall_type)
    return u"{}: {}".format(wall_type.FamilyName or u"Basic Wall", tname or u"")


def basic_wall_types(doc):
    """{'Family: Type': WallType} for Basic walls."""
    result = {}
    try:
        types = DB.FilteredElementCollector(doc).OfClass(DB.WallType).ToElements()
    except Exception:
        types = []
    for t in types:
        try:
            if t.Kind == DB.WallKind.Basic:
                result[wall_type_label(t)] = t
        except Exception:
            continue
    return result


def _inward_normal_xy(room, crv, z_test, half_w_ft):
    """Return unit XY normal vector pointing INTO the Room at curve midpoint."""
    mid = crv.Evaluate(0.5, True)
    deriv = crv.ComputeDerivatives(0.5, True)
    tan = deriv.BasisX
    tx, ty = tan.X, tan.Y
    ln = (tx * tx + ty * ty) ** 0.5
    if ln < 1e-9:
        return None
    # Left normal in XY plane (for CCW outer boundary, left = inward)
    n_left = DB.XYZ(-ty / ln, tx / ln, 0.0)
    n_right = DB.XYZ(ty / ln, -tx / ln, 0.0)

    eps = max(min(half_w_ft, _to_ft(80.0)), _to_ft(15.0))
    pt_l = DB.XYZ(mid.X + n_left.X * eps, mid.Y + n_left.Y * eps, z_test)
    pt_r = DB.XYZ(mid.X + n_right.X * eps, mid.Y + n_right.Y * eps, z_test)
    try:
        in_l = room.IsPointInRoom(pt_l)
        in_r = room.IsPointInRoom(pt_r)
        if in_l and not in_r:
            return n_left
        if in_r and not in_l:
            return n_right
    except Exception:
        pass
    # Fallback: test with smaller probe
    eps2 = _to_ft(5.0)
    try:
        if room.IsPointInRoom(DB.XYZ(mid.X + n_left.X * eps2, mid.Y + n_left.Y * eps2, z_test)):
            return n_left
        if room.IsPointInRoom(DB.XYZ(mid.X + n_right.X * eps2, mid.Y + n_right.Y * eps2, z_test)):
            return n_right
    except Exception:
        pass
    # Default Revit outer room boundary is CCW -> left is inward
    return n_left


def _offset_curve_inward(crv, inward, half_w_ft):
    """Offset curve by half_w_ft along `inward` so wall body lies inside Room."""
    if half_w_ft <= 1e-9:
        return crv
    if isinstance(crv, DB.Line):
        shift = DB.XYZ(inward.X * half_w_ft, inward.Y * half_w_ft, 0.0)
        p0 = crv.GetEndPoint(0) + shift
        p1 = crv.GetEndPoint(1) + shift
        return DB.Line.CreateBound(p0, p1)

    mid = crv.Evaluate(0.5, True)
    target = DB.XYZ(mid.X + inward.X * half_w_ft, mid.Y + inward.Y * half_w_ft, mid.Z)
    cands = []
    for sign in (1.0, -1.0):
        try:
            oc = crv.CreateOffset(sign * half_w_ft, DB.XYZ.BasisZ)
            if oc is not None:
                cands.append((oc.Evaluate(0.5, True).DistanceTo(target), oc))
        except Exception:
            continue
    if cands:
        cands.sort(key=lambda x: x[0])
        return cands[0][1]
    return crv


def _bboxes_overlap(bb1, bb2, pad_ft):
    if bb1 is None or bb2 is None:
        return False
    return (
        bb1.Min.X - pad_ft <= bb2.Max.X and bb1.Max.X + pad_ft >= bb2.Min.X and
        bb1.Min.Y - pad_ft <= bb2.Max.Y and bb1.Max.Y + pad_ft >= bb2.Min.Y and
        bb1.Min.Z - pad_ft <= bb2.Max.Z and bb1.Max.Z + pad_ft >= bb2.Min.Z
    )


class FinishWallGenerator(object):
    """Create inward-facing finish walls along Room boundaries."""

    def __init__(self, doc):
        self.doc = doc

    def generate_walls(
        self,
        rooms,
        wall_type,
        base_offset_mm=0.0,
        top_level=None,
        unconnected_height_mm=3000.0,
        top_offset_mm=0.0,
        use_finish_boundary=True,
        progress_callback=None,
        cancel_check=None,
    ):
        """Returns (created_walls, created_count, errors)."""
        created_walls = []
        errors = []
        if not rooms or wall_type is None:
            return created_walls, 0, errors

        base_off_ft = _to_ft(base_offset_mm)
        top_off_ft = _to_ft(top_offset_mm)
        unconn_h_ft = _to_ft(unconnected_height_mm)
        half_w_ft = float(wall_type.Width) * 0.5
        min_len_ft = max(self.doc.Application.ShortCurveTolerance * 2.0, _to_ft(10.0))

        opts = DB.SpatialElementBoundaryOptions()
        opts.SpatialElementBoundaryLocation = (
            DB.SpatialElementBoundaryLocation.Finish
            if use_finish_boundary
            else DB.SpatialElementBoundaryLocation.Center
        )

        tx = DB.Transaction(self.doc, "Create Room Finish Walls")
        _silence(tx)
        tx.Start()
        try:
            total = len(rooms)
            for idx, room in enumerate(rooms):
                if cancel_check and cancel_check():
                    break
                if progress_callback:
                    progress_callback(idx, total)

                if room is None or not room.IsValidObject:
                    continue
                if getattr(room, "Area", 0.0) <= 1e-6:
                    continue
                level_id = room.LevelId
                if level_id is None or eid_value(level_id) < 0:
                    continue
                base_level = self.doc.GetElement(level_id)
                if base_level is None:
                    continue

                # Determine creation height
                if top_level is not None:
                    calc_h = (top_level.Elevation + top_off_ft) - (base_level.Elevation + base_off_ft)
                    create_h = calc_h if calc_h > _to_ft(50.0) else _to_ft(3000.0)
                else:
                    create_h = unconn_h_ft if unconn_h_ft > _to_ft(50.0) else _to_ft(3000.0)

                z_test = base_level.Elevation + _to_ft(500.0)
                loops = room.GetBoundarySegments(opts)
                if not loops:
                    continue

                for loop in loops:
                    for seg in loop:
                        try:
                            crv = seg.GetCurve()
                            if crv is None or crv.Length < min_len_ft:
                                continue
                            inward = _inward_normal_xy(room, crv, z_test, half_w_ft)
                            if inward is None:
                                continue

                            # Offset centerline inward by W/2 so Exterior Face sits ON room boundary
                            offset_crv = _offset_curve_inward(crv, inward, half_w_ft)
                            if offset_crv.Length < min_len_ft:
                                continue

                            wall = DB.Wall.Create(
                                self.doc,
                                offset_crv,
                                wall_type.Id,
                                base_level.Id,
                                create_h,
                                base_off_ft,
                                False,
                                False,
                            )

                            # Ensure wall Exterior face sits on boundary (Orientation points OUTWARD)
                            # Because Location Line is still Centerline, Flip() keeps wall body in place!
                            try:
                                if wall.Orientation.DotProduct(inward) > 0.0:
                                    wall.Flip()
                            except Exception:
                                pass

                            # Set Location Line = Finish Face: Exterior (2) -> coincides with Room Boundary!
                            p_loc = wall.get_Parameter(DB.BuiltInParameter.WALL_KEY_REF_PARAM)
                            if p_loc and not p_loc.IsReadOnly:
                                p_loc.Set(2)

                            # Prevent finish wall from breaking the Room boundary itself
                            p_rb = wall.get_Parameter(DB.BuiltInParameter.WALL_ATTR_ROOM_BOUNDING)
                            if p_rb and not p_rb.IsReadOnly:
                                p_rb.Set(0)

                            # Apply Top Constraint (Revit-style)
                            p_top = wall.get_Parameter(DB.BuiltInParameter.WALL_HEIGHT_TYPE)
                            if top_level is not None:
                                if p_top and not p_top.IsReadOnly:
                                    p_top.Set(top_level.Id)
                                p_toff = wall.get_Parameter(DB.BuiltInParameter.WALL_TOP_OFFSET)
                                if p_toff and not p_toff.IsReadOnly:
                                    p_toff.Set(top_off_ft)
                            else:
                                if p_top and not p_top.IsReadOnly:
                                    p_top.Set(DB.ElementId.InvalidElementId)
                                p_uh = wall.get_Parameter(DB.BuiltInParameter.WALL_USER_HEIGHT_PARAM)
                                if p_uh and not p_uh.IsReadOnly:
                                    p_uh.Set(create_h)

                            created_walls.append(wall)
                        except Exception as ex:
                            errors.append(str(ex))

            tx.Commit()
        except Exception:
            if tx.HasStarted():
                tx.RollBack()
            raise

        return created_walls, len(created_walls), errors

    def resolve_wall_floor_joins(self, walls, floors, priority="floor"):
        """Join intersecting walls and floors with priority ('floor', 'wall', or 'none').

        - priority == 'floor': Floor cuts Wall (Uu tien San)
        - priority == 'wall':  Wall cuts Floor (Uu tien Tuong)
        Returns (joined_count, error_count).
        """
        if priority not in ("floor", "wall") or not walls:
            return 0, 0

        valid_walls = [w for w in walls if w is not None and w.IsValidObject]
        if not valid_walls:
            return 0, 0

        # If floors list is empty (e.g., user ran Finish Wall only), collect existing floors
        target_floors = [f for f in (floors or []) if f is not None and f.IsValidObject]
        if not target_floors:
            try:
                target_floors = list(
                    DB.FilteredElementCollector(self.doc)
                    .OfClass(DB.Floor)
                    .WhereElementIsNotElementType()
                    .ToElements()
                )
            except Exception:
                target_floors = []

        if not target_floors:
            return 0, 0

        pad_ft = _to_ft(25.0)
        floor_bbs = [(f, f.get_BoundingBox(None)) for f in target_floors]
        wall_bbs = [(w, w.get_BoundingBox(None)) for w in valid_walls]

        joined = 0
        errs = 0
        tx = DB.Transaction(self.doc, "Join Finish Walls and Floors")
        _silence(tx)
        tx.Start()
        try:
            for w, wbb in wall_bbs:
                for f, fbb in floor_bbs:
                    if not _bboxes_overlap(wbb, fbb, pad_ft):
                        continue
                    cutter, cuttee = (f, w) if priority == "floor" else (w, f)
                    try:
                        if not DB.JoinGeometryUtils.AreElementsJoined(self.doc, cutter, cuttee):
                            DB.JoinGeometryUtils.JoinGeometry(self.doc, cutter, cuttee)
                        if DB.JoinGeometryUtils.AreElementsJoined(self.doc, cutter, cuttee):
                            if not DB.JoinGeometryUtils.IsCuttingElementInJoin(self.doc, cutter, cuttee):
                                DB.JoinGeometryUtils.SwitchJoinOrder(self.doc, cutter, cuttee)
                            joined += 1
                    except Exception:
                        errs += 1
            tx.Commit()
        except Exception:
            if tx.HasStarted():
                tx.RollBack()
            raise

        return joined, errs
