# -*- coding: utf-8 -*-
"""Verification tests for the 6 SheetGen Revit 2026 (.NET 8) bug fixes."""

import ast
import compileall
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

DIALOG_PATH = os.path.join(T3PRO_DIR, "GUI", "SheetGenDialog.py")
XAML_PATH = os.path.join(T3PRO_DIR, "GUI", "Tools", "SheetGen.xaml")
SHEETGEN_PATH = os.path.join(T3PRO_DIR, "Snippets", "sheetgen.py")

if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from t3pro.Snippets import sheetgen as sg


class _XYZ(object):
    def __init__(self, x, y, z):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)


class _Transform(object):
    def __init__(self, origin_z=0.0):
        self.Origin = _XYZ(0.0, 0.0, origin_z)


class _BBox(object):
    def __init__(self, mn=None, mx=None, origin_z=0.0):
        self.Min = mn or _XYZ(0.0, 0.0, 0.0)
        self.Max = mx or _XYZ(1.0, 1.0, 1.0)
        self.Transform = _Transform(origin_z)


class _FakeParam(object):
    def __init__(self, value=None):
        self.value = value
        self.IsReadOnly = False

    def Set(self, v):
        self.value = v
        return True

    def AsString(self):
        return self.value


class _FakeView(object):
    def __init__(self, name, view_type, level_id, is_template=False, cropped=False, scale=50):
        self.Name = name
        self.ViewType = view_type
        self.GenLevel = types.SimpleNamespace(Id=level_id) if level_id is not None else None
        self.IsTemplate = is_template
        self.CropBoxActive = cropped
        self.CropBoxVisible = False
        self.Scale = scale
        self.Id = id(self)
        self.CropBox = _BBox(_XYZ(-5.0, -5.0, -1.0), _XYZ(5.0, 5.0, 1.0), origin_z=10.0)
        self.ViewDirection = _XYZ(0.0, -1.0, 0.0)

    def get_Parameter(self, _bip):
        return _FakeParam(0)


class _FakeStatus(object):
    Started = 1
    Committed = 2
    RolledBack = 3
    Pending = 4


class _FakeTx(object):
    def __init__(self, _doc, name="tx", log=None):
        self.name = name
        self.status = 0
        self.disposed = False
        self.rolled_back = False
        self.committed = False
        self.log = log if log is not None else []
        self.log.append(("new", name))

    def Start(self):
        self.status = _FakeStatus.Started
        self.log.append(("start", self.name))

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
        self.committed = True
        self.status = _FakeStatus.Committed
        self.log.append(("commit", self.name))
        return _FakeStatus.Committed

    def Assimilate(self):
        self.committed = True
        self.status = _FakeStatus.Committed
        self.log.append(("assimilate", self.name))
        return _FakeStatus.Committed

    def RollBack(self):
        self.rolled_back = True
        self.status = _FakeStatus.RolledBack
        self.log.append(("rollback", self.name))

    def Dispose(self):
        self.disposed = True
        self.log.append(("dispose", self.name))


class _FakeCollector(object):
    def __init__(self, doc, *_args):
        self._doc = doc
        self._cls = None

    def OfClass(self, cls):
        self._cls = cls
        return self

    def WhereElementIsNotElementType(self):
        return self

    def WhereElementIsElementType(self):
        return self

    def ToElements(self):
        if self._cls == "ViewPlan":
            return list(self._doc.plans)
        if self._cls == "ViewFamilyType":
            return list(self._doc.view_types)
        return []


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _method_source(src, name):
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            lines = src.splitlines()
            return "\n".join(lines[node.lineno - 1:node.end_lineno])
    raise AssertionError("Method not found: {}".format(name))


class TestSheetGenFixes(unittest.TestCase):

    def setUp(self):
        self._orig_api = sg._API.copy()

    def tearDown(self):
        sg._API.clear()
        sg._API.update(self._orig_api)

    def test_01_compileall_extension(self):
        ok = compileall.compile_dir(EXT_ROOT, quiet=1, force=False)
        self.assertTrue(ok, "compileall failed on 2Bling_tool.extension")

    def test_02_sheetgen_xaml_valid_and_preserves_names(self):
        tree = ET.parse(XAML_PATH)
        root = tree.getroot()
        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        names = {
            el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
            for el in root.iter()
            if el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
        }
        required = {
            "nav_rooms", "nav_layout", "main_tab_control",
            "btn_select_all", "btn_select_none", "txt_search",
            "room_datagrid", "chk_all_room_datagrid", "row_is_selected_text",
            "chk_floor_plan", "chk_ceiling_plan", "chk_elevations", "chk_sections",
            "pnl_plan_template", "pnl_rcp_template", "pnl_elev_template", "pnl_section_template",
            "cmb_plan_template", "cmb_rcp_template", "cmb_elev_template", "cmb_section_template",
            "chk_cropbox_visible", "lbl_offset", "txt_offset",
            "chk_layout_on_sheet", "pnl_layout_options", "cmb_titleblock",
            "cmb_strip_side", "lbl_strip_size", "txt_strip_mm",
            "rdo_layout_combined", "cmb_generated_sheets", "btn_open_sheet",
            "combined_canvas", "plans_canvas", "elevations_canvas",
            "sg_progress_panel", "sg_pb", "sg_btn_pause", "sg_btn_stop",
            "status_count", "status_text",
        }
        missing = required - names
        self.assertFalse(missing, "Missing x:Name(s) in SheetGen.xaml: {}".format(sorted(missing)))

        xaml_src = _read(XAML_PATH)
        self.assertIn('Click="room_row_checkbox_clicked"', xaml_src)
        self.assertIn('ElementName=row_is_selected_text, Mode=OneWay', xaml_src)

    def test_03_static_revit2026_and_cleanup_checks(self):
        dialog_src = _read(DIALOG_PATH)
        sg_src = _read(SHEETGEN_PATH)

        # No deprecated .IntegerValue
        self.assertIsNone(re.search(r"\.IntegerValue\b", dialog_src))
        self.assertIsNone(re.search(r"\.IntegerValue\b", sg_src))

        # Fix 1: checkbox handler + templated click wiring
        self.assertIn("WIRE_TEMPLATED_CLICKS = True", dialog_src)
        self.assertIn("def room_row_checkbox_clicked(", dialog_src)
        row_cb_src = _method_source(dialog_src, "room_row_checkbox_clicked")
        self.assertIn("IsSelected", row_cb_src)
        self.assertIn("_update_status()", row_cb_src)
        self.assertIn("sync_header_checkbox", row_cb_src)
        sel_all_hdr = _method_source(dialog_src, "select_all_room_datagrid_clicked")
        self.assertIn("_update_status()", sel_all_hdr)

        # Fix 2: Dispose() on probes, IsModifiable guard, eid_value cache key
        tb_src = _method_source(dialog_src, "_get_titleblock_size")
        self.assertIn("eid_value(tb_id)", tb_src)
        self.assertIn("IsModifiable", tb_src)
        self.assertIn("t.RollBack()", tb_src)
        self.assertIn("t.Dispose()", tb_src)

        resolve_src = _method_source(sg_src, "_resolve_elevation_type")
        self.assertIn("probe.RollBack()", resolve_src)
        self.assertIn("probe.Dispose()", resolve_src)

        # Fix 3: TransactionGroup wrapping create_plans_clicked, no TaskDialog in SheetGenPending
        click_src = _method_source(dialog_src, "create_plans_clicked")
        self.assertIn('DB.TransactionGroup(doc, "2Bling: SheetGen")', click_src)
        self.assertIn("tg.Assimilate()", click_src)
        self.assertIn("tg.RollBack()", click_src)
        self.assertIn("tg.Dispose()", click_src)
        pending_block = click_src.split("except sg.SheetGenPending", 1)[1].split("except Exception", 1)[0]
        self.assertNotIn("TaskDialog.Show", pending_block)
        self.assertIn("status_text.Text", pending_block)
        log_src = _method_source(dialog_src, "_log_sheetgen_error")
        self.assertIn('get_log_path("sheetgen_errors.log")', log_src)
        layout_helper_src = _method_source(dialog_src, "_layout_views_on_sheets")
        self.assertIn("use_group=False", layout_helper_src)

        # Fix 4: _offset_bbox keeps Z unchanged
        offset_src = _method_source(sg_src, "_offset_bbox")
        self.assertNotIn("bbox.Min.Z - offset", offset_src)
        self.assertNotIn("bbox.Max.Z + offset", offset_src)

        # Fix 6: unused import removed, offset_ft reused
        self.assertNotIn("ProgressPauseMixin import ProgressPauseMixin", dialog_src)
        create_src = _method_source(dialog_src, "_create_plans")
        self.assertIn("'offset_ft': offset_ft", create_src)
        self.assertNotIn("self._get_offset()", create_src)

    def test_04_offset_bbox_preserves_z(self):
        sg._API["DB"] = types.SimpleNamespace(BoundingBoxXYZ=_BBox, XYZ=_XYZ)
        bbox = _BBox(_XYZ(10.0, 20.0, 3.0), _XYZ(25.0, 35.0, 12.0))
        out = sg.RoomSheetGen._offset_bbox(bbox, 2.5)
        self.assertAlmostEqual(out.Min.X, 7.5)
        self.assertAlmostEqual(out.Min.Y, 17.5)
        self.assertAlmostEqual(out.Min.Z, 3.0)
        self.assertAlmostEqual(out.Max.X, 27.5)
        self.assertAlmostEqual(out.Max.Y, 37.5)
        self.assertAlmostEqual(out.Max.Z, 12.0)

    def test_05_find_plan_view_for_level_fallback(self):
        fake_db = types.SimpleNamespace(
            ViewPlan="ViewPlan",
            ViewType=types.SimpleNamespace(FloorPlan="FloorPlan"),
            FilteredElementCollector=_FakeCollector,
        )
        sg._API["DB"] = fake_db
        lvl = 101

        # Prefer non-ENLARGED uncropped over everything else
        p_enl_unc = _FakeView("ENLARGED PLAN - Room 1", "FloorPlan", lvl, cropped=False)
        p_norm_crp = _FakeView("Level 1 - Furniture", "FloorPlan", lvl, cropped=True)
        p_norm_unc = _FakeView("Level 1", "FloorPlan", lvl, cropped=False)
        doc = types.SimpleNamespace(plans=[p_enl_unc, p_norm_crp, p_norm_unc])
        gen = sg.RoomSheetGen(doc)
        self.assertIs(gen._find_plan_view_for_level(lvl), p_norm_unc)

        # Prefer non-ENLARGED cropped over ENLARGED uncropped
        doc.plans = [p_enl_unc, p_norm_crp]
        self.assertIs(gen._find_plan_view_for_level(lvl), p_norm_crp)

        # Fallback to ENLARGED when only ENLARGED exists (prefer uncropped ENLARGED)
        p_enl_crp = _FakeView("ENLARGED PLAN - Room 2", "FloorPlan", lvl, cropped=True)
        doc.plans = [p_enl_crp, p_enl_unc]
        self.assertIs(gen._find_plan_view_for_level(lvl), p_enl_unc)

        doc.plans = [p_enl_crp]
        self.assertIs(gen._find_plan_view_for_level(lvl), p_enl_crp)

        # None when no plans on level
        doc.plans = [_FakeView("Level 2", "FloorPlan", 202, cropped=False)]
        self.assertIsNone(gen._find_plan_view_for_level(lvl))

    def test_06_resolve_elevation_type_disposes_probe_on_error(self):
        tx_log = []

        class _Tx(_FakeTx):
            def __init__(self, doc, name):
                super(_Tx, self).__init__(doc, name, tx_log)

        class _BrokenMarker(object):
            @staticmethod
            def CreateElevationMarker(*_args):
                raise RuntimeError("boom")

        fake_db = types.SimpleNamespace(
            ViewFamilyType="ViewFamilyType",
            ViewFamily=types.SimpleNamespace(Elevation="Elevation"),
            FilteredElementCollector=_FakeCollector,
            Transaction=_Tx,
            ElevationMarker=_BrokenMarker,
            XYZ=_XYZ,
        )
        sg._API["DB"] = fake_db
        vt = types.SimpleNamespace(Id=55, Name="Interior Elevation", ViewFamily="Elevation",
                                   get_Parameter=lambda _p: None)
        doc = types.SimpleNamespace(view_types=[vt], plans=[])
        gen = sg.RoomSheetGen(doc, {"elevation_type_id": 55})
        res = gen._resolve_elevation_type()
        self.assertEqual(res[0], 55)
        ops = [op for op, _ in tx_log]
        self.assertIn("rollback", ops)
        self.assertIn("dispose", ops)
        self.assertLess(ops.index("rollback"), ops.index("dispose"))

    def test_07_create_elevations_sets_cropbox_height_and_default(self):
        created_views = []

        class _FakeMarker(object):
            MaximumViewCount = 4

            def IsAvailableIndex(self, _idx):
                return True

            def CreateElevation(self, _doc, _host_id, _idx):
                ev = _FakeView("E", "Elevation", 101)
                ev.CropBox = _BBox(_XYZ(-8.0, -50.0, -10.0), _XYZ(8.0, 50.0, 0.0), origin_z=10.0)
                created_views.append(ev)
                return ev

        class _FakeElevFactory(object):
            @staticmethod
            def CreateElevationMarker(*_args):
                return _FakeMarker()

        fake_db = types.SimpleNamespace(
            BoundingBoxXYZ=_BBox,
            XYZ=_XYZ,
            BuiltInParameter=types.SimpleNamespace(
                VIEWER_BOUND_FAR_CLIPPING=1,
                VIEWER_BOUND_OFFSET_FAR=2,
            ),
            ViewPlan="ViewPlan",
            ViewType=types.SimpleNamespace(FloorPlan="FloorPlan", Elevation="Elevation"),
            FilteredElementCollector=_FakeCollector,
            Transaction=lambda doc, name: _FakeTx(doc, name),
            SubTransaction=lambda doc: _FakeTx(doc, "sub"),
            TransactionStatus=_FakeStatus,
            ElevationMarker=_FakeElevFactory,
        )
        sg._API["DB"] = fake_db
        host_plan = _FakeView("Level 1", "FloorPlan", 101, cropped=False)
        doc = types.SimpleNamespace(plans=[host_plan], view_types=[], Regenerate=lambda: None)
        gen = sg.RoomSheetGen(doc, {"elevation_type_id": 1})
        gen._resolved_elev_type = (1, "Interior", 4)
        room_item = types.SimpleNamespace(Number="101", Name="Living")
        room = types.SimpleNamespace(LevelId=101, Location=types.SimpleNamespace(Point=_XYZ(0, 0, 10)))

        # Valid room height (10 -> 19 => 9 ft) with offset 1.0 ft
        res = {"elevations": []}
        gen._create_elevations(room_item, room, _BBox(_XYZ(0, 0, 10), _XYZ(12, 10, 19)), 1.0, res)
        self.assertEqual(len(res["elevations"]), 4)
        for ev in res["elevations"]:
            self.assertAlmostEqual(ev.CropBox.Min.Y, 10.0 - 1.0 - 10.0)
            self.assertAlmostEqual(ev.CropBox.Max.Y, 19.0 + 1.0 - 10.0)

        # Invalid room height (0 ft) -> fallback to DEFAULT_ELEV_HEIGHT_FT (10.0) +/- offset 1.0 ft
        res2 = {"elevations": []}
        gen._create_elevations(room_item, room, _BBox(_XYZ(0, 0, 10), _XYZ(12, 10, 10)), 1.0, res2)
        for ev in res2["elevations"]:
            self.assertAlmostEqual(ev.CropBox.Min.Y, 10.0 - 1.0 - 10.0)
            self.assertAlmostEqual(ev.CropBox.Max.Y, 20.0 + 1.0 - 10.0)

    def test_08_layout_use_group_flag(self):
        tx_log = []
        fake_db = types.SimpleNamespace(
            TransactionGroup=lambda doc, name: _FakeTx(doc, name, tx_log),
            TransactionStatus=_FakeStatus,
        )
        sg._API["DB"] = fake_db
        gen = sg.RoomSheetGen(object())
        gen._layout_room_sheets = lambda *_args: ["sh1"]

        self.assertEqual(gen.layout({}, 1, True, use_group=False), ["sh1"])
        self.assertEqual(tx_log, [])

        self.assertEqual(gen.layout({}, 1, True), ["sh1"])
        self.assertEqual([op for op, _ in tx_log], ["new", "start", "assimilate", "dispose"])


if __name__ == "__main__":
    unittest.main()
