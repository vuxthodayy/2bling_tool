# -*- coding: utf-8 -*-
"""Unit & integration tests for SheetGen interactive 2D room preview
(Crop View, Interior Elevation, Section)."""

import ast
import math
import os
import re
import sys
import types
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
EXT_ROOT = os.path.join(REPO_ROOT, "pyrevit_ext", "2Bling_tool.extension")
LIB_DIR = os.path.join(EXT_ROOT, "lib")
T3PRO_DIR = os.path.join(LIB_DIR, "t3pro")

PREVIEW_MOD_PATH = os.path.join(T3PRO_DIR, "Snippets", "_sheetgen_preview.py")
SHEETGEN_PATH = os.path.join(T3PRO_DIR, "Snippets", "sheetgen.py")
DIALOG_PATH = os.path.join(T3PRO_DIR, "GUI", "SheetGenDialog.py")
XAML_PATH = os.path.join(T3PRO_DIR, "GUI", "Tools", "SheetGen.xaml")

if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from t3pro.Snippets import _sheetgen_preview as sp
from t3pro.Snippets import sheetgen as sg


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _det3(bx, by, bz):
    """Determinant of 3x3 matrix with column vectors (bx, by, bz)."""
    return (
        bx[0] * (by[1] * bz[2] - by[2] * bz[1])
        - by[0] * (bx[1] * bz[2] - bx[2] * bz[1])
        + bz[0] * (bx[1] * by[2] - bx[2] * by[1])
    )


def _dot3(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm3(a):
    return math.sqrt(_dot3(a, a))


class _XYZ(object):
    def __init__(self, x, y, z):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)


class _Transform(object):
    def __init__(self, origin=None, basis_x=None, basis_y=None, basis_z=None):
        self.Origin = origin or _XYZ(0.0, 0.0, 0.0)
        self.BasisX = basis_x or _XYZ(1.0, 0.0, 0.0)
        self.BasisY = basis_y or _XYZ(0.0, 1.0, 0.0)
        self.BasisZ = basis_z or _XYZ(0.0, 0.0, 1.0)


class _BBox(object):
    def __init__(self, mn=None, mx=None, tf=None):
        self.Min = mn or _XYZ(0.0, 0.0, 0.0)
        self.Max = mx or _XYZ(1.0, 1.0, 1.0)
        self.Transform = tf or _Transform()


class _FakeParam(object):
    def __init__(self, value=None):
        self.value = value
        self.IsReadOnly = False

    def Set(self, val):
        self.value = val
        return True

    def AsString(self):
        return self.value

    def AsDouble(self):
        return float(self.value) if self.value is not None else 0.0


class _FakeStatus(object):
    Started = 1
    Committed = 2
    RolledBack = 3
    Pending = 4


class _FakeTx(object):
    def __init__(self, _doc, name="tx"):
        self.name = name
        self.status = 0

    def Start(self):
        self.status = _FakeStatus.Started

    def HasStarted(self):
        return self.status == _FakeStatus.Started

    def GetStatus(self):
        return self.status

    def GetFailureHandlingOptions(self):
        return types.SimpleNamespace(
            SetForcedModalHandling=lambda _v: None,
            SetClearAfterRollback=lambda _v: None,
        )

    def SetFailureHandlingOptions(self, _opts):
        pass

    def Commit(self):
        self.status = _FakeStatus.Committed
        return _FakeStatus.Committed

    def Assimilate(self):
        self.status = _FakeStatus.Committed
        return _FakeStatus.Committed

    def RollBack(self):
        self.status = _FakeStatus.RolledBack

    def Dispose(self):
        pass


class _FakeView(object):
    def __init__(self, name, view_type, level_id=1, view_dir=None, basis_x=None, origin=None):
        self.Name = name
        self.ViewType = view_type
        self.GenLevel = types.SimpleNamespace(Id=level_id)
        self.IsTemplate = False
        self.CropBoxActive = False
        self.CropBoxVisible = False
        self.Scale = 50
        self.Id = id(self)
        self.ViewDirection = view_dir or _XYZ(0.0, -1.0, 0.0)
        self.CropBox = _BBox(
            _XYZ(-10.0, -20.0, -10.0),
            _XYZ(10.0, 20.0, 0.0),
            _Transform(origin=origin or _XYZ(6.0, 5.0, 0.0), basis_x=basis_x or _XYZ(1.0, 0.0, 0.0)),
        )
        self.ViewTemplateId = None
        self.params = {
            "FAR_CLIP": _FakeParam(0),
            "FAR_OFF": _FakeParam(0.0),
        }

    def get_Parameter(self, bip):
        return self.params.get(bip)


class _FakeCollector(object):
    def __init__(self, doc, *_args):
        self._doc = doc
        self._cls = None
        self._cat = None

    def OfClass(self, cls):
        self._cls = cls
        return self

    def OfCategory(self, cat):
        self._cat = cat
        return self

    def WherePasses(self, _flt):
        return self

    def WhereElementIsNotElementType(self):
        return self

    def WhereElementIsElementType(self):
        return self

    def ToElements(self):
        if self._cls == "ViewPlan":
            return list(getattr(self._doc, "plans", []))
        if self._cls == "ViewFamilyType":
            return list(getattr(self._doc, "view_types", []))
        if self._cat is not None:
            return list(getattr(self._doc, "by_cat", {}).get(self._cat, []))
        return []


class TestSheetGenPreview(unittest.TestCase):

    def setUp(self):
        self._orig_api = sg._API.copy()

    def tearDown(self):
        sg._API.clear()
        sg._API.update(self._orig_api)

    def test_01_pure_python_and_namespace_isolation(self):
        src = _read(PREVIEW_MOD_PATH)
        tree = ast.parse(src)
        forbidden = {"clr", "Autodesk", "pyrevit", "System"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)
        for bare in ("Snippets", "GUI", "Services", "core"):
            self.assertNotIn(bare, sys.modules)

    def test_02_room_preview_defaults_4_elevations_and_far_clip(self):
        off = 1000.0 / 304.8
        cfg = sp.RoomPreviewConfig(101, (0.0, 0.0, 12.0, 10.0), offset_ft=off, room_z=(0.0, 9.0))
        self.assertTrue(cfg.elevations_enabled)
        self.assertEqual(len(cfg.enabled_elevation_dirs()), 4)
        self.assertEqual(cfg.cuts_summary(), "4E")
        self.assertAlmostEqual(cfg.marker_center[0], 6.0)
        self.assertAlmostEqual(cfg.marker_center[1], 5.0)
        self.assertEqual(cfg.crop_rect, (-off, -off, 12.0 + off, 10.0 + off))
        self.assertFalse(cfg.custom_crop)

        # Far clip = distance from center to room boundary + offset
        self.assertAlmostEqual(cfg.elevations["N"].far_clip_ft, 5.0 + off)
        self.assertAlmostEqual(cfg.elevations["S"].far_clip_ft, 5.0 + off)
        self.assertAlmostEqual(cfg.elevations["E"].far_clip_ft, 6.0 + off)
        self.assertAlmostEqual(cfg.elevations["W"].far_clip_ft, 6.0 + off)
        self.assertAlmostEqual(cfg.elevations["N"].left_extent_ft, 6.0 + off)
        self.assertAlmostEqual(cfg.elevations["N"].right_extent_ft, 6.0 + off)

    def test_03_crop_edge_drag_and_reset(self):
        cfg = sp.RoomPreviewConfig(1, (0.0, 0.0, 10.0, 8.0), offset_ft=2.0)
        cfg.update_crop_edge("left", -5.0)
        cfg.update_crop_edge("right", 14.0)
        cfg.update_crop_edge("bottom", -3.0)
        cfg.update_crop_edge("top", 12.0)
        self.assertEqual(cfg.crop_rect, (-5.0, -3.0, 14.0, 12.0))
        self.assertTrue(cfg.custom_crop)

        # Minimum extent clamp prevents inverting crop box
        cfg.update_crop_edge("left", 99.0)
        self.assertAlmostEqual(cfg.crop_rect[0], 14.0 - sp.MIN_EXTENT_FT)

        # Reset restores room_bbox +/- offset
        cfg.reset_crop(offset_ft=1.5)
        self.assertEqual(cfg.crop_rect, (-1.5, -1.5, 11.5, 9.5))
        self.assertFalse(cfg.custom_crop)

    def test_04_elevation_geometry_handles_and_revit_params(self):
        cfg = sp.RoomPreviewConfig(2, (0.0, 0.0, 10.0, 10.0), offset_ft=1.0, room_z=(2.0, 12.0))
        cfg.update_elevation_handle("N", "cut_p1", (-3.0, 5.0))
        cfg.update_elevation_handle("N", "cut_p2", (12.0, 5.0))
        cfg.update_elevation_handle("N", "far_clip", (5.0, 14.0))
        self.assertAlmostEqual(cfg.elevations["N"].left_extent_ft, 8.0)
        self.assertAlmostEqual(cfg.elevations["N"].right_extent_ft, 7.0)
        self.assertAlmostEqual(cfg.elevations["N"].far_clip_ft, 9.0)

        g = sp.compute_elevation_2d_geometry(cfg.marker_center, cfg.elevations["N"])
        self.assertAlmostEqual(g["cut_p1"][0], -3.0)
        self.assertAlmostEqual(g["cut_p2"][0], 12.0)
        self.assertAlmostEqual(g["far_mid"][1], 14.0)

        rp = sp.compute_elevation_revit_params(cfg.marker_center, cfg.elevations["N"], 2.0, 12.0, 1.0)
        self.assertEqual(rp["full_name"], "North")
        self.assertAlmostEqual(rp["min_z_world"], 1.0)
        self.assertAlmostEqual(rp["max_z_world"], 13.0)
        self.assertAlmostEqual(rp["far_clip_ft"], 9.0)

    def test_05_compute_section_box_3d_right_handed_and_flip(self):
        cases = [
            ((0.0, 0.0), (10.0, 0.0)),   # horizontal
            ((3.0, 1.0), (3.0, 11.0)),   # vertical
            ((1.0, 2.0), (9.0, 8.0)),    # diagonal (length 10)
        ]
        for p1, p2 in cases:
            sec = sp.SectionConfig(1, p1, p2, far_clip_ft=7.5, flipped=False)
            expected_len = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            for flipped in (False, True):
                if flipped:
                    sp.flip_section(sec)
                box = sp.compute_section_box_3d(sec, bottom_z_ft=-1.0, top_z_ft=12.0)
                bx, by, bz = box["basis_x"], box["basis_y"], box["basis_z"]
                self.assertAlmostEqual(_det3(bx, by, bz), 1.0, places=6)
                self.assertAlmostEqual(_norm3(bx), 1.0, places=6)
                self.assertAlmostEqual(_norm3(by), 1.0, places=6)
                self.assertAlmostEqual(_norm3(bz), 1.0, places=6)
                self.assertAlmostEqual(_dot3(bx, by), 0.0, places=6)
                self.assertAlmostEqual(_dot3(by, bz), 0.0, places=6)
                self.assertAlmostEqual(_dot3(bz, bx), 0.0, places=6)
                self.assertEqual(by, (0.0, 0.0, 1.0))

                mn, mx = box["min_pt"], box["max_pt"]
                self.assertLess(mn[0], mx[0])
                self.assertLess(mn[1], mx[1])
                self.assertLess(mn[2], mx[2])
                self.assertAlmostEqual(mx[0] - mn[0], expected_len, places=6)
                self.assertAlmostEqual(mx[1] - mn[1], 13.0, places=6)
                self.assertAlmostEqual(mx[2] - mn[2], 7.5, places=6)
                if flipped:
                    self.assertAlmostEqual(bz[0], -prev_bz[0], places=6)
                    self.assertAlmostEqual(bz[1], -prev_bz[1], places=6)
                else:
                    prev_bz = bz

    def test_06_resolve_z_bounds_auto_override_and_fallback(self):
        # Auto mode
        self.assertEqual(sp.resolve_z_bounds(0.0, 9.0, 2.0), (-2.0, 11.0))
        # Explicit overrides
        self.assertEqual(
            sp.resolve_z_bounds(0.0, 9.0, 2.0, top_override_ft=1.5, bottom_override_ft=0.5),
            (-0.5, 10.5),
        )
        # Invalid room height (<= 0.1) falls back to 10.0 ft
        self.assertEqual(sp.resolve_z_bounds(5.0, 5.05, 1.0), (4.0, 16.0))
        # Mixed override + fallback
        self.assertEqual(
            sp.resolve_z_bounds(5.0, 5.0, 1.0, top_override_ft=2.0, bottom_override_ft=None),
            (4.0, 17.0),
        )

    def test_07_viewport_snap_and_hit_testing(self):
        vp = sp.CanvasViewport(400.0, 300.0)
        vp.fit_to_rect(-2.0, -2.0, 12.0, 10.0, padding_px=20.0)
        cx, cy = vp.world_to_canvas(5.0, 4.0)
        wx, wy = vp.canvas_to_world(cx, cy)
        self.assertAlmostEqual(wx, 5.0, places=5)
        self.assertAlmostEqual(wy, 4.0, places=5)

        # Snap orthogonal within 5 deg
        self.assertEqual(sp.snap_orthogonal((0.0, 0.0), (10.0, 0.4), 5.0, free=False), (10.0, 0.0))
        self.assertEqual(sp.snap_orthogonal((0.0, 0.0), (0.3, 10.0), 5.0, free=False), (0.0, 10.0))
        self.assertEqual(sp.snap_orthogonal((0.0, 0.0), (10.0, 0.4), 5.0, free=True), (10.0, 0.4))

        # Hit test checkbox, section handles, crop edge
        cfg = sp.RoomPreviewConfig(7, (0.0, 0.0, 10.0, 10.0), offset_ft=1.0)
        mcx, mcy = vp.world_to_canvas(*cfg.marker_center)
        ui = sp.elevation_marker_ui_positions(mcx, mcy)
        hit = sp.hit_test_preview(cfg, vp, *ui["E"]["checkbox"])
        self.assertEqual(hit, {"kind": "elev_checkbox", "dir": "E"})

        sec = cfg.add_section((1.0, 5.0), (9.0, 5.0), far_clip_ft=4.0)
        self.assertEqual(cfg.cuts_summary(), "4E + 1S")
        p1c = vp.world_to_canvas(*sec.p1)
        self.assertEqual(
            sp.hit_test_preview(cfg, vp, *p1c),
            {"kind": "section_handle", "sec_id": sec.id, "handle": "p1"},
        )

    def test_08_sheetgen_integration_crop_partial_elevs_sections_layout(self):
        created_plans = []
        created_sections = []
        kept_elevs = []

        class _FakeViewPlanAPI(object):
            @staticmethod
            def Create(_doc, _type_id, _level_id):
                vp = _FakeView("Plan", "FloorPlan", 101)
                created_plans.append(vp)
                return vp

        class _FakeViewSectionAPI(object):
            @staticmethod
            def CreateSection(_doc, _type_id, section_box):
                tf = section_box.Transform
                bx = (tf.BasisX.X, tf.BasisX.Y, tf.BasisX.Z)
                by = (tf.BasisY.X, tf.BasisY.Y, tf.BasisY.Z)
                bz = (tf.BasisZ.X, tf.BasisZ.Y, tf.BasisZ.Z)
                self.assertAlmostEqual(_det3(bx, by, bz), 1.0, places=6)
                vs = _FakeView("Sec", "Section", 101)
                vs.CropBox = section_box
                created_sections.append(vs)
                return vs

        dir_specs = [
            (_XYZ(0, -1, 0), _XYZ(1, 0, 0)),   # North
            (_XYZ(-1, 0, 0), _XYZ(0, -1, 0)),  # East
            (_XYZ(0, 1, 0), _XYZ(-1, 0, 0)),   # South
            (_XYZ(1, 0, 0), _XYZ(0, 1, 0)),    # West
        ]

        class _FakeMarker(object):
            MaximumViewCount = 4

            def IsAvailableIndex(self, _idx):
                return True

            def CreateElevation(self, _doc, _host_id, idx):
                vdir, bx = dir_specs[idx]
                ev = _FakeView("E{}".format(idx), "Elevation", 101, view_dir=vdir, basis_x=bx)
                kept_elevs.append(ev)
                return ev

        fake_db = types.SimpleNamespace(
            BoundingBoxXYZ=_BBox,
            XYZ=_XYZ,
            Transform=_Transform("dummy"),
            BuiltInParameter=types.SimpleNamespace(
                VIEWER_BOUND_FAR_CLIPPING="FAR_CLIP",
                VIEWER_BOUND_OFFSET_FAR="FAR_OFF",
                SHEET_NUMBER="SH_NUM",
            ),
            ViewPlan=_FakeViewPlanAPI,
            ViewSection=_FakeViewSectionAPI,
            ViewType=types.SimpleNamespace(
                FloorPlan="FloorPlan",
                CeilingPlan="CeilingPlan",
                Elevation="Elevation",
                Section="Section",
                DrawingSheet="DrawingSheet",
            ),
            FilteredElementCollector=_FakeCollector,
            Transaction=lambda doc, name: _FakeTx(doc, name),
            SubTransaction=lambda doc: _FakeTx(doc, "sub"),
            TransactionStatus=_FakeStatus,
            ElevationMarker=types.SimpleNamespace(CreateElevationMarker=lambda *_a: _FakeMarker()),
        )
        # Provide fresh Identity Transform on each access
        class _TransformCls(object):
            @property
            def Identity(self):
                return _Transform()
        fake_db.Transform = _TransformCls()
        # Fake ViewPlan collector check
        fake_db.ViewPlan.Create = _FakeViewPlanAPI.Create
        sg._API["DB"] = fake_db

        # Make collector recognize ViewPlan class
        orig_to_elements = _FakeCollector.ToElements
        def _patched_to_elements(col_self):
            if col_self._cls is fake_db.ViewPlan:
                return list(col_self._doc.plans)
            return orig_to_elements(col_self)
        _FakeCollector.ToElements = _patched_to_elements
        try:
            host_plan = _FakeView("Level 1", "FloorPlan", 101)
            doc = types.SimpleNamespace(plans=[host_plan], view_types=[], Regenerate=lambda: None)

            cfg = sp.RoomPreviewConfig(999, (0.0, 0.0, 12.0, 10.0), offset_ft=1.0, room_z=(0.0, 9.0))
            cfg.update_crop_edge("left", -4.0)
            cfg.toggle_elevation_direction("E")  # disable E
            cfg.toggle_elevation_direction("W")  # disable W
            cfg.update_elevation_handle("N", "far_clip", (6.0, 13.0))  # far = 8.0
            cfg.add_section((1.0, 5.0), (11.0, 5.0), far_clip_ft=6.0)

            room = types.SimpleNamespace(
                Id=999,
                LevelId=101,
                Location=types.SimpleNamespace(Point=_XYZ(6.0, 5.0, 0.0)),
                get_BoundingBox=lambda _v: _BBox(_XYZ(0.0, 0.0, 0.0), _XYZ(12.0, 10.0, 9.0)),
            )
            room_item = types.SimpleNamespace(
                Element=room, Number="101", Name="Living", RoomType="", GenQty=1
            )
            gen = sg.RoomSheetGen(doc, {
                "floor": True,
                "ceiling": True,
                "elevations": True,
                "sections": True,
                "floor_type_id": 1,
                "ceiling_type_id": 2,
                "elevation_type_id": 3,
                "section_type_id": 4,
                "offset_ft": 1.0,
                "preview_configs": {999: cfg},
            })
            gen._resolved_elev_type = (3, "Interior", 4)
            res = gen.create_room(room_item)

            # Floor Plan & RCP both inherit custom crop_rect
            self.assertEqual(len(created_plans), 2)
            for vp in created_plans:
                self.assertAlmostEqual(vp.CropBox.Min.X, -4.0)
                self.assertAlmostEqual(vp.CropBox.Max.X, 13.0)

            # Only N and S elevations kept; N has custom far clip 8.0
            self.assertEqual(len(res["elevations"]), 2)
            names = [ev.Name for ev in res["elevations"]]
            self.assertTrue(any("North" in n for n in names))
            self.assertTrue(any("South" in n for n in names))
            north_ev = [ev for ev in res["elevations"] if "North" in ev.Name][0]
            self.assertAlmostEqual(north_ev.params["FAR_OFF"].value, 8.0)

            # 1 right-handed Section created with unique name
            self.assertEqual(len(res["sections"]), 1)
            self.assertEqual(res["sections"][0].Name, "SECTION - Living - 1 (101)")

            # When elevations=False and sections=False, neither is created even if cfg has them
            gen_off = sg.RoomSheetGen(doc, {
                "floor": False,
                "ceiling": False,
                "elevations": False,
                "sections": False,
                "floor_type_id": 1,
                "ceiling_type_id": 2,
                "elevation_type_id": 3,
                "section_type_id": 4,
                "offset_ft": 1.0,
                "preview_configs": {999: cfg},
            })
            res_off = gen_off.create_room(room_item)
            self.assertEqual(res_off["elevations"], [])
            self.assertEqual(res_off["sections"], [])

            # When sections=True and no preview_cfg exists, 1 default right-handed section is created
            gen_def_sec = sg.RoomSheetGen(doc, {
                "floor": False,
                "ceiling": False,
                "elevations": False,
                "sections": True,
                "section_type_id": 4,
                "offset_ft": 1.0,
            })
            res_def_sec = gen_def_sec.create_room(room_item)
            self.assertEqual(len(res_def_sec["sections"]), 1)

            # slot_centers supports > 4 combined detail views
            plans_c, det_c = sg.slot_centers((0.0, 0.0, 10.0, 6.0), 2, True, detail_count=6)
            self.assertEqual(len(plans_c), 2)
            self.assertEqual(len(det_c), 6)
        finally:
            _FakeCollector.ToElements = orig_to_elements

    def test_09_xaml_xml_names_no_integer_value_and_textbox_guard(self):
        tree = ET.parse(XAML_PATH)
        root = tree.getroot()
        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        names = {
            el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
            for el in root.iter()
            if el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
        }
        required_new = {
            "btn_toggle_preview",
            "rooms_split_grid", "row_room_grid", "row_preview_splitter", "row_room_preview",
            "preview_splitter", "room_preview_panel", "lbl_preview_room", "lbl_preview_hint",
            "room_preview_canvas",
            "chk_floor_plan", "chk_ceiling_plan", "chk_elevations", "chk_sections",
            "pnl_plan_template", "pnl_rcp_template", "pnl_elev_template", "pnl_section_template",
            "cmb_plan_template", "cmb_rcp_template", "cmb_elev_template", "cmb_section_template",
            "lbl_top_offset", "txt_top_offset", "lbl_bottom_offset", "txt_bottom_offset",
        }
        self.assertFalse(required_new - names, "Missing x:Names: {}".format(sorted(required_new - names)))

        removed_header_btns = {
            "btn_add_elevation", "btn_add_section", "btn_reset_preview", "btn_hide_preview",
        }
        self.assertFalse(removed_header_btns & names,
                         "Removed preview header buttons still present: {}".format(sorted(removed_header_btns & names)))

        # Verify PLAN TYPE labels, defaults, and inline template panel visibility
        by_name = {
            (el.attrib.get(x_ns + "Name") or el.attrib.get("Name")): el
            for el in root.iter()
            if el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
        }
        self.assertEqual(by_name["chk_floor_plan"].attrib.get("Content"), "Floor Plan")
        self.assertEqual(by_name["chk_floor_plan"].attrib.get("IsChecked"), "True")
        self.assertEqual(by_name["chk_ceiling_plan"].attrib.get("Content"), "Ceiling Plan")
        self.assertEqual(by_name["chk_ceiling_plan"].attrib.get("IsChecked"), "False")
        self.assertEqual(by_name["chk_elevations"].attrib.get("Content"), "Elevation")
        self.assertEqual(by_name["chk_elevations"].attrib.get("IsChecked"), "False")
        self.assertEqual(by_name["chk_sections"].attrib.get("Content"), "Section")
        self.assertEqual(by_name["chk_sections"].attrib.get("IsChecked"), "False")

        self.assertEqual(by_name["pnl_plan_template"].attrib.get("Visibility"), "Visible")
        self.assertEqual(by_name["pnl_rcp_template"].attrib.get("Visibility"), "Collapsed")
        self.assertEqual(by_name["pnl_elev_template"].attrib.get("Visibility"), "Collapsed")
        self.assertEqual(by_name["pnl_section_template"].attrib.get("Visibility"), "Collapsed")

        xaml_src = _read(XAML_PATH)
        self.assertNotIn("T3Lab", xaml_src)
        self.assertNotIn('Text="VIEW TEMPLATES"', xaml_src)
        self.assertIn('Binding="{Binding CutsSummary}"', xaml_src)
        self.assertIn("Shift+Drag: New Section", xaml_src)

        for path in (PREVIEW_MOD_PATH, SHEETGEN_PATH, DIALOG_PATH):
            src = _read(path)
            self.assertIsNone(re.search(r"\.IntegerValue\b", src), ".IntegerValue in " + path)

        dialog_src = _read(DIALOG_PATH)
        for old_sym in ("btn_add_elevation", "btn_add_section", "btn_reset_preview", "btn_hide_preview",
                        "add_elevation_clicked", "add_section_toggled", "reset_preview_clicked",
                        "_add_dim_badge", "Crop {}x{} mm", "W {} / D {} mm"):
            self.assertNotIn(old_sym, dialog_src, "Stale reference left in SheetGenDialog.py: " + old_sym)
        hdr_fn = self._extract_method(dialog_src, "_update_preview_header")
        self.assertNotIn("mm", hdr_fn)
        self.assertIn('"#{} - {}{}"', hdr_fn)
        self.assertIn("isinstance(focused, TextBox)", dialog_src)
        self.assertIn("Key.Back", dialog_src)
        self.assertIn("Key.Delete", dialog_src)

    def test_10_preview_panel_in_rooms_tab_python_wiring_and_no_silent_except(self):
        tree = ET.parse(XAML_PATH)
        root = tree.getroot()
        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        p_ns = "{http://schemas.microsoft.com/winfx/2006/xaml/presentation}"

        def _name(el):
            return el.attrib.get(x_ns + "Name") or el.attrib.get("Name")

        # Locate Rooms TabItem and verify rooms_split_grid layout
        rooms_tab = None
        for el in root.iter(p_ns + "TabItem"):
            if el.attrib.get("Header") == "Rooms":
                rooms_tab = el
                break
        self.assertIsNotNone(rooms_tab, "Rooms TabItem missing")

        split_grid = next((el for el in rooms_tab.iter() if _name(el) == "rooms_split_grid"), None)
        self.assertIsNotNone(split_grid, "rooms_split_grid missing in Rooms tab")

        row_defs = list(split_grid.find(p_ns + "Grid.RowDefinitions"))
        self.assertEqual(
            [_name(r) for r in row_defs],
            ["row_room_grid", "row_preview_splitter", "row_room_preview"],
        )

        # Direct child row assignments must be 0 (grid), 1 (splitter), 2 (preview)
        direct_rows = {}
        for child in split_grid:
            if child.tag.endswith("RowDefinitions"):
                continue
            row_idx = child.attrib.get("Grid.Row", "0")
            self.assertNotIn("Grid.RowSpan", child.attrib)
            for desc in child.iter():
                nm = _name(desc)
                if nm in ("room_datagrid", "preview_splitter", "room_preview_panel", "room_preview_canvas"):
                    direct_rows[nm] = row_idx
        self.assertEqual(direct_rows.get("room_datagrid"), "0")
        self.assertEqual(direct_rows.get("preview_splitter"), "1")
        self.assertEqual(direct_rows.get("room_preview_panel"), "2")
        self.assertEqual(direct_rows.get("room_preview_canvas"), "2")

        # Toolbar has btn_toggle_preview
        self.assertTrue(any(_name(el) == "btn_toggle_preview" for el in rooms_tab.iter()))

        # 4 Template ComboBoxes have no hardcoded SelectedIndex/Text in XAML
        for cb_name in ("cmb_plan_template", "cmb_rcp_template", "cmb_elev_template", "cmb_section_template"):
            cb = next((el for el in root.iter() if _name(el) == cb_name), None)
            self.assertIsNotNone(cb, "Missing " + cb_name)
            self.assertNotIn("SelectedIndex", cb.attrib)
            self.assertNotIn("Text", cb.attrib)

        # Dialog imports WPF layout & dispatcher types and wires events with +=
        dialog_src = _read(DIALOG_PATH)
        for sym in ("GridLength", "GridUnitType", "Visibility", "DispatcherPriority", "Action"):
            self.assertRegex(dialog_src, r"\b" + sym + r"\b")
        for evt in ("ctrl.SelectionChanged += handler",
                    "ctrl.PreviewMouseLeftButtonDown += handler",
                    "ctrl.SizeChanged += handler",
                    "ctrl.Click += handler",
                    "chk.Checked += self.plan_type_changed",
                    "chk.Unchecked += self.plan_type_changed",
                    "chk_crop.Checked += self.cropbox_visible_changed",
                    "chk_crop.Unchecked += self.cropbox_visible_changed"):
            self.assertIn(evt, dialog_src)

        crop_fn = self._extract_method(dialog_src, "_should_show_crop_box")
        self.assertIn("chk_floor_plan", crop_fn)
        self.assertIn("chk_ceiling_plan", crop_fn)
        self.assertIn("chk_cropbox_visible", crop_fn)

        # All 4 templates cleared and default to "<None>" (SelectedIndex = 0)
        tpl_fn = self._extract_method(dialog_src, "_load_view_templates")
        self.assertIn("combo.Items.Clear()", tpl_fn)
        self.assertIn('combo.Items.Add("<None>")', tpl_fn)
        self.assertIn("combo.SelectedIndex = 0", tpl_fn)

        # Expand panel BEFORE extracting geometry, with 0.9* / 6 / 1.3* (MinHeight 260)
        open_fn = self._extract_method(dialog_src, "_open_preview_for_room")
        self.assertLess(open_fn.index("_expand_preview_panel()"), open_fn.index("_ensure_preview_config("))
        expand_fn = self._extract_method(dialog_src, "_expand_preview_panel")
        self.assertIn("GridLength(0.9, GridUnitType.Star)", expand_fn)
        self.assertIn("GridLength(6.0)", expand_fn)
        self.assertIn("GridLength(1.3, GridUnitType.Star)", expand_fn)
        self.assertIn("MinHeight = 260.0", expand_fn)

        # Every trigger calls _open_preview_for_room; NO silent except: pass in preview methods
        for fn_name in ("room_selection_changed", "room_row_checkbox_clicked",
                        "room_row_clicked", "toggle_preview_clicked"):
            body = self._extract_method(dialog_src, fn_name)
            self.assertIn("_open_preview_for_room(", body, fn_name + " must open preview")

        for fn_name in ("_expand_preview_panel", "_open_preview_for_room", "_redraw_room_preview",
                        "_render_room_preview_shapes", "_deferred_preview_redraw",
                        "_ensure_preview_config", "preview_size_changed",
                        "room_row_clicked", "room_row_checkbox_clicked", "toggle_preview_clicked"):
            body = self._extract_method(dialog_src, fn_name)
            self.assertIsNone(
                re.search(r"except\b[^\n]*:\s*\n\s*pass\b", body),
                "Silent except: pass found in " + fn_name,
            )

    def test_11_extract_room_plan_geometry_handles_flat_z_and_boundary_error(self):
        captured = {}

        class _Outline(object):
            def __init__(self, mn, mx):
                if mx.X <= mn.X or mx.Y <= mn.Y or mx.Z <= mn.Z:
                    raise ValueError("Invalid Outline bounds")
                captured["min"] = mn
                captured["max"] = mx

        class _EmptyCollector(_FakeCollector):
            def ToElements(self):
                return []

        fake_db = types.SimpleNamespace(
            XYZ=_XYZ,
            Outline=_Outline,
            BoundingBoxIntersectsFilter=lambda o: o,
            SpatialElementBoundaryOptions=lambda: object(),
            FilteredElementCollector=_EmptyCollector,
            BuiltInCategory=types.SimpleNamespace(
                OST_Walls="W", OST_Doors="D", OST_Windows="Win",
                OST_Columns="C", OST_StructuralColumns="SC",
            ),
        )
        sg._API["DB"] = fake_db

        def _boom_boundaries(_opts):
            raise RuntimeError("boundary failed")

        room = types.SimpleNamespace(
            Id=100,
            Location=types.SimpleNamespace(Point=_XYZ(5.0, 5.0, 0.0)),
            get_BoundingBox=lambda _v: _BBox(_XYZ(0.0, 0.0, 4.0), _XYZ(10.0, 8.0, 4.0)),
            GetBoundarySegments=_boom_boundaries,
        )
        geom = sg.extract_room_plan_geometry(object(), room, 0.0)
        self.assertEqual(geom["room_bbox"], (0.0, 0.0, 10.0, 8.0))
        self.assertGreater(geom["room_z"][1], geom["room_z"][0])
        self.assertGreater(captured["max"].Z, captured["min"].Z)
        self.assertTrue(any("GetBoundarySegments" in w for w in geom["warnings"]))

    def test_12_default_section_visibility_hit_test_and_offset_sync(self):
        cfg = sp.RoomPreviewConfig(42, (0.0, 0.0, 12.0, 10.0), offset_ft=2.0, room_z=(0.0, 9.0))
        self.assertEqual(cfg.sections, [])
        self.assertEqual(cfg.cuts_summary(show_elevations=False, show_sections=False), u"\u2014")
        self.assertEqual(cfg.cuts_summary(show_elevations=True, show_sections=False), "4E")

        sec = cfg.ensure_default_section()
        self.assertIsNotNone(sec)
        self.assertFalse(sec.custom)
        self.assertAlmostEqual(sec.p1[0], -1.0)
        self.assertAlmostEqual(sec.p2[0], 13.0)
        self.assertAlmostEqual(sec.p1[1], 5.0)
        self.assertAlmostEqual(sec.p2[1], 5.0)
        self.assertAlmostEqual(sec.far_clip_ft, 7.0)  # half depth (5) + offset (2)
        self.assertEqual(cfg.cuts_summary(show_elevations=True, show_sections=True), "4E + 1S")
        self.assertEqual(cfg.cuts_summary(show_elevations=False, show_sections=True), "1S")

        # Default section box must be right-handed (det == +1)
        box = sp.compute_section_box_3d(sec, -2.0, 11.0)
        self.assertAlmostEqual(_det3(box["basis_x"], box["basis_y"], box["basis_z"]), 1.0, places=6)

        # Live offset sync updates non-custom crop, elevations, and default section
        cfg.sync_default_offset(4.0)
        self.assertEqual(cfg.crop_rect, (-4.0, -4.0, 16.0, 14.0))
        self.assertAlmostEqual(cfg.elevations["N"].far_clip_ft, 9.0)
        self.assertAlmostEqual(sec.p1[0], -2.0)
        self.assertAlmostEqual(sec.p2[0], 14.0)
        self.assertAlmostEqual(sec.far_clip_ft, 9.0)

        # Visibility-aware hit-testing disables hidden layers completely
        vp = sp.CanvasViewport(500.0, 400.0)
        vp.fit_to_rect(-6.0, -6.0, 18.0, 16.0, padding_px=20.0)

        crop_left_px = vp.world_to_canvas(cfg.crop_rect[0], 5.0)
        self.assertEqual(
            sp.hit_test_preview(cfg, vp, *crop_left_px, show_crop=True, show_elevations=False, show_sections=False)["kind"],
            "crop_edge",
        )
        self.assertIsNone(
            sp.hit_test_preview(cfg, vp, *crop_left_px, show_crop=False, show_elevations=False, show_sections=False)
        )

        mcx, mcy = vp.world_to_canvas(*cfg.marker_center)
        ui = sp.elevation_marker_ui_positions(mcx, mcy)
        self.assertEqual(
            sp.hit_test_preview(cfg, vp, *ui["E"]["checkbox"], show_elevations=True)["kind"],
            "elev_checkbox",
        )
        self.assertIsNone(
            sp.hit_test_preview(cfg, vp, *ui["E"]["checkbox"], show_crop=False, show_elevations=False, show_sections=False)
        )

        sec_p1_px = vp.world_to_canvas(*sec.p1)
        self.assertEqual(
            sp.hit_test_preview(cfg, vp, *sec_p1_px, show_sections=True)["kind"],
            "section_handle",
        )
        self.assertIsNone(
            sp.hit_test_preview(cfg, vp, *sec_p1_px, show_crop=False, show_elevations=False, show_sections=False)
        )

    def test_13_search_debounce_filter_guard_and_perf(self):
        import time

        dialog_src = _read(DIALOG_PATH)
        self.assertIn("from System import Action, TimeSpan", dialog_src)
        self.assertIn("from System.Windows.Threading import DispatcherPriority, DispatcherTimer", dialog_src)
        self.assertIn("self._search_blob", dialog_src)

        init_timer_fn = self._extract_method(dialog_src, "_init_search_timer")
        self.assertIn("DispatcherTimer()", init_timer_fn)
        self.assertIn("TimeSpan.FromMilliseconds(150)", init_timer_fn)
        self.assertIn("timer.Tick += self._on_search_timer_tick", init_timer_fn)

        search_fn = self._extract_method(dialog_src, "search_changed")
        self.assertIn("timer.Stop()", search_fn)
        self.assertIn("timer.Start()", search_fn)

        closing_fn = self._extract_method(dialog_src, "_on_window_closing")
        self.assertIn("_stop_search_timer()", closing_fn)
        self.assertIn("self.Closing += self._on_window_closing", dialog_src)

        # _filtering_rooms must guard selection, preview, and mockup
        sel_fn = self._extract_method(dialog_src, "room_selection_changed")
        self.assertIn("_filtering_rooms", sel_fn)
        self.assertLess(sel_fn.index("_filtering_rooms"), sel_fn.index("_open_preview_for_room"))

        open_fn = self._extract_method(dialog_src, "_open_preview_for_room")
        self.assertIn("_filtering_rooms", open_fn)
        self.assertLess(open_fn.index("_filtering_rooms"), open_fn.index("_ensure_preview_config"))

        mockup_fn = self._extract_method(dialog_src, "_update_mockup")
        self.assertIn("_filtering_rooms", mockup_fn)

        filter_fn = self._extract_method(dialog_src, "_apply_room_filter")
        self.assertIn("self._filtering_rooms = True", filter_fn)
        self.assertIn("self._filtering_rooms = False", filter_fn)
        self.assertIn("finally:", filter_fn)
        self.assertIn("_search_blob", filter_fn)
        self.assertNotIn("extract_room_plan_geometry", filter_fn)

        # Pure-Python filtering of 1,000 rooms must be < 50 ms and preserve IsSelected
        rooms = []
        for i in range(1000):
            num = str(100 + i)
            name = "Living Room" if i % 10 == 0 else "Bedroom {}".format(i)
            rtype = "Wet" if i % 5 == 0 else "Dry"
            lvl = "Level {}".format((i % 4) + 1)
            rooms.append(types.SimpleNamespace(
                RoomId=i,
                Number=num,
                Name=name,
                RoomType=rtype,
                Level=lvl,
                IsSelected=(i % 7 == 0),
                _search_blob=" ".join((num, name, rtype, lvl)).lower(),
            ))

        t0 = time.perf_counter()
        filtered = [r for r in rooms if "living room" in r._search_blob]
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(len(filtered), 100)
        self.assertLess(elapsed_ms, 50.0)
        self.assertEqual([r.IsSelected for r in filtered], [r.RoomId % 7 == 0 for r in filtered])

    def test_14_xaml_virtualization_and_no_esc_close(self):
        import compileall
        xaml_src = _read(XAML_PATH)
        dialog_src = _read(DIALOG_PATH)
        wpf_base_path = os.path.join(T3PRO_DIR, "GUI", "WPF_Base.py")
        wpf_base_src = _read(wpf_base_path)

        # Valid XML
        root = ET.fromstring(xaml_src)
        self.assertIsNotNone(root)

        # No IsCancel="True" anywhere in SheetGen.xaml
        self.assertNotIn('IsCancel="True"', xaml_src)

        # Row virtualization enabled on room_datagrid
        self.assertIn('EnableRowVirtualization="True"', xaml_src)
        self.assertIn('VirtualizingPanel.IsVirtualizing="True"', xaml_src)
        self.assertIn('VirtualizingPanel.VirtualizationMode="Recycling"', xaml_src)

        # WPF_Base supports CLOSE_ON_ESCAPE (default True) and guards _handle_esc_key
        self.assertIn("CLOSE_ON_ESCAPE = True", wpf_base_src)
        base_esc_fn = self._extract_method(wpf_base_src, "_handle_esc_key")
        self.assertIn("CLOSE_ON_ESCAPE", base_esc_fn)

        # SheetGenDialog disables CLOSE_ON_ESCAPE and never closes on Key.Escape
        self.assertIn("CLOSE_ON_ESCAPE = False", dialog_src)
        dlg_esc_fn = self._extract_method(dialog_src, "_handle_esc_key")
        self.assertNotIn("self.Close()", dlg_esc_fn)
        self.assertIn("args.Handled = True", dlg_esc_fn)

        # btn_close still closes the window via close_button_clicked
        self.assertIn('Click="close_button_clicked"', xaml_src)
        close_fn = self._extract_method(dialog_src, "close_button_clicked")
        self.assertIn("self.Close()", close_fn)

        # No deprecated .IntegerValue and compileall passes
        self.assertIsNone(re.search(r"\.IntegerValue\b", dialog_src))
        self.assertIsNone(re.search(r"\.IntegerValue\b", wpf_base_src))
        self.assertTrue(compileall.compile_dir(EXT_ROOT, quiet=1, force=False))

    def test_15_move_elevation_center_preserves_all_world_bounds_and_clamps(self):
        cfg = sp.RoomPreviewConfig(15, (0.0, 0.0, 16.0, 12.0), offset_ft=2.0, room_z=(0.0, 10.0))
        self.assertAlmostEqual(cfg.elev_center_x, 8.0)
        self.assertAlmostEqual(cfg.elev_center_y, 6.0)
        self.assertFalse(cfg.custom_marker_center)

        # Snapshot world-space left/right cut bounds (projected onto U) and far clip (projected onto L)
        def _snapshot_world_bounds(c):
            snap = {}
            for d in sp.ELEV_DIRS:
                dcfg = c.elevations[d]
                g = sp.compute_elevation_2d_geometry(c.marker_center, dcfg)
                ux, uy = sp.DIR_RIGHT[d]
                lx, ly = sp.DIR_LOOK[d]
                left_u = g["cut_p1"][0] * ux + g["cut_p1"][1] * uy
                right_u = g["cut_p2"][0] * ux + g["cut_p2"][1] * uy
                far_l = g["far_mid"][0] * lx + g["far_mid"][1] * ly
                snap[d] = (left_u, right_u, far_l)
            return snap

        before = _snapshot_world_bounds(cfg)
        dx, dy = 2.5, -1.75
        new_x, new_y = cfg.move_elevation_center(cfg.elev_center_x + dx, cfg.elev_center_y + dy)
        self.assertAlmostEqual(new_x, 10.5, places=6)
        self.assertAlmostEqual(new_y, 4.25, places=6)
        self.assertAlmostEqual(cfg.elev_center_x, 10.5, places=6)
        self.assertAlmostEqual(cfg.elev_center_y, 4.25, places=6)
        self.assertTrue(cfg.custom_marker_center)

        after = _snapshot_world_bounds(cfg)
        for d in sp.ELEV_DIRS:
            for i, label in enumerate(("left_u", "right_u", "far_l")):
                self.assertAlmostEqual(
                    after[d][i], before[d][i], delta=1e-6,
                    msg="World {} changed for direction {}".format(label, d),
                )

        # sync_default_offset must NOT override custom moved center
        saved_center = (cfg.elev_center_x, cfg.elev_center_y)
        saved_far_n = cfg.elevations["N"].far_clip_ft
        cfg.sync_default_offset(5.0)
        self.assertEqual((cfg.elev_center_x, cfg.elev_center_y), saved_center)
        self.assertAlmostEqual(cfg.elevations["N"].far_clip_ft, saved_far_n, places=6)

        # Drag far beyond Far Clip boundary: safely clamped with min_margin_ft
        min_margin = 0.5
        cfg.move_elevation_center(500.0, -500.0, min_margin_ft=min_margin)
        for d in sp.ELEV_DIRS:
            dcfg = cfg.elevations[d]
            self.assertGreaterEqual(dcfg.far_clip_ft, min_margin - 1e-6)
            self.assertGreaterEqual(dcfg.left_extent_ft, min_margin - 1e-6)
            self.assertGreaterEqual(dcfg.right_extent_ft, min_margin - 1e-6)
            self.assertGreater(dcfg.left_extent_ft, 0.0)
            self.assertGreater(dcfg.right_extent_ft, 0.0)

        # World invariants still hold after clamped drag
        after_clamp = _snapshot_world_bounds(cfg)
        for d in sp.ELEV_DIRS:
            for i, label in enumerate(("left_u", "right_u", "far_l")):
                self.assertAlmostEqual(
                    after_clamp[d][i], before[d][i], delta=1e-6,
                    msg="World {} changed after clamp for {}".format(label, d),
                )

    def test_16_elev_center_arrow_checkbox_hit_test_and_active_color(self):
        cfg = sp.RoomPreviewConfig(16, (0.0, 0.0, 12.0, 10.0), offset_ft=1.0)
        vp = sp.CanvasViewport(500.0, 400.0)
        vp.fit_to_rect(-2.0, -2.0, 14.0, 12.0, padding_px=20.0)
        mcx, mcy = vp.world_to_canvas(cfg.elev_center_x, cfg.elev_center_y)
        ui = sp.elevation_marker_ui_positions(mcx, mcy)

        # Center circle hit-test returns elev_center
        self.assertEqual(sp.hit_test_preview(cfg, vp, mcx, mcy), {"kind": "elev_center"})
        self.assertEqual(sp.hit_test_preview(cfg, vp, mcx + 6.0, mcy - 5.0), {"kind": "elev_center"})

        # All 4 arrows return elev_arrow and all 4 checkboxes return elev_checkbox
        for d in sp.ELEV_DIRS:
            ax, ay = ui[d]["arrow"]
            bx, by = ui[d]["checkbox"]
            self.assertEqual(sp.hit_test_preview(cfg, vp, ax, ay), {"kind": "elev_arrow", "dir": d})
            self.assertEqual(sp.hit_test_preview(cfg, vp, bx, by), {"kind": "elev_checkbox", "dir": d})

        # Dialog source wiring: Cursors.SizeAll, #0C104A active navy, arrow enables & activates dir
        dialog_src = _read(DIALOG_PATH)
        self.assertIn("Cursors.SizeAll", dialog_src)
        self.assertIn("#0C104A", dialog_src)
        self.assertIn("self._brush(0x0C, 0x10, 0x4A)", dialog_src)
        self.assertIn("move_elevation_center(", dialog_src)

        md_fn = self._extract_method(dialog_src, "preview_mouse_down")
        self.assertIn("kind == 'elev_center'", md_fn)
        self.assertIn("kind == 'elev_arrow'", md_fn)
        self.assertIn("cfg.active_elevation = d", md_fn)
        self.assertIn("dcfg.enabled = True", md_fn)

        # sheetgen.py reads elev_center_x / elev_center_y when placing ElevationMarker
        sg_src = _read(SHEETGEN_PATH)
        create_elev_fn = self._extract_method(sg_src, "_create_elevations")
        self.assertIn("elev_center_x", create_elev_fn)
        self.assertIn("elev_center_y", create_elev_fn)

    def test_17_sheetgen_places_elevation_marker_at_moved_center(self):
        marker_positions = []
        dir_specs = [
            (_XYZ(0, -1, 0), _XYZ(1, 0, 0)),   # North
            (_XYZ(-1, 0, 0), _XYZ(0, -1, 0)),  # East
            (_XYZ(0, 1, 0), _XYZ(-1, 0, 0)),   # South
            (_XYZ(1, 0, 0), _XYZ(0, 1, 0)),    # West
        ]

        class _FakeMarker(object):
            MaximumViewCount = 4

            def IsAvailableIndex(self, _idx):
                return True

            def CreateElevation(self, _doc, _host_id, idx):
                vdir, bx = dir_specs[idx]
                return _FakeView("E{}".format(idx), "Elevation", 101, view_dir=vdir, basis_x=bx)

        def _create_marker(_doc, _type_id, pt, _scale):
            marker_positions.append((pt.X, pt.Y, pt.Z))
            return _FakeMarker()

        fake_db = types.SimpleNamespace(
            BoundingBoxXYZ=_BBox,
            XYZ=_XYZ,
            BuiltInParameter=types.SimpleNamespace(
                VIEWER_BOUND_FAR_CLIPPING="FAR_CLIP",
                VIEWER_BOUND_OFFSET_FAR="FAR_OFF",
                SHEET_NUMBER="SH_NUM",
            ),
            ViewPlan=object,
            ViewType=types.SimpleNamespace(
                FloorPlan="FloorPlan",
                CeilingPlan="CeilingPlan",
                Elevation="Elevation",
                Section="Section",
                DrawingSheet="DrawingSheet",
            ),
            FilteredElementCollector=_FakeCollector,
            Transaction=lambda doc, name: _FakeTx(doc, name),
            SubTransaction=lambda doc: _FakeTx(doc, "sub"),
            TransactionStatus=_FakeStatus,
            ElevationMarker=types.SimpleNamespace(CreateElevationMarker=_create_marker),
        )
        sg._API["DB"] = fake_db
        orig_to_elements = _FakeCollector.ToElements
        _FakeCollector.ToElements = lambda col_self: (
            list(col_self._doc.plans) if col_self._cls is fake_db.ViewPlan else orig_to_elements(col_self)
        )
        try:
            host_plan = _FakeView("Level 1", "FloorPlan", 101)
            doc = types.SimpleNamespace(plans=[host_plan], view_types=[], Regenerate=lambda: None)
            cfg = sp.RoomPreviewConfig(777, (0.0, 0.0, 12.0, 10.0), offset_ft=1.0, room_z=(0.0, 9.0))
            cfg.move_elevation_center(8.0, 6.5)

            room = types.SimpleNamespace(
                Id=777,
                LevelId=101,
                Location=types.SimpleNamespace(Point=_XYZ(6.0, 5.0, 0.0)),
                get_BoundingBox=lambda _v: _BBox(_XYZ(0.0, 0.0, 0.0), _XYZ(12.0, 10.0, 9.0)),
            )
            room_item = types.SimpleNamespace(Element=room, Number="102", Name="Office", RoomType="", GenQty=1)
            gen = sg.RoomSheetGen(doc, {
                "floor": False,
                "ceiling": False,
                "elevations": True,
                "sections": False,
                "elevation_type_id": 3,
                "offset_ft": 1.0,
                "preview_configs": {777: cfg},
            })
            gen._resolved_elev_type = (3, "Interior", 4)
            res = gen.create_room(room_item)

            self.assertEqual(len(marker_positions), 1)
            self.assertAlmostEqual(marker_positions[0][0], 8.0, places=6)
            self.assertAlmostEqual(marker_positions[0][1], 6.5, places=6)
            self.assertAlmostEqual(marker_positions[0][2], 0.0, places=6)
            self.assertEqual(len(res["elevations"]), 4)
        finally:
            _FakeCollector.ToElements = orig_to_elements

    @staticmethod
    def _extract_method(src, name):
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                lines = src.splitlines()
                return "\n".join(lines[node.lineno - 1:node.end_lineno])
        raise AssertionError("Method not found: " + name)


if __name__ == "__main__":
    unittest.main()
