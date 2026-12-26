# -*- coding: utf-8 -*-
"""Unit & integration tests for SheetGen layout engine, anti-overlap auto-split,
warn/scale suggestion, alignment/distribution/snapping, optional 4 view templates,
and XAML/Revit 2026 checks."""

import ast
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

LAYOUT_MOD_PATH = os.path.join(T3PRO_DIR, "Snippets", "_sheetgen_layout.py")
SHEETGEN_PATH = os.path.join(T3PRO_DIR, "Snippets", "sheetgen.py")
DIALOG_PATH = os.path.join(T3PRO_DIR, "GUI", "SheetGenDialog.py")
XAML_PATH = os.path.join(T3PRO_DIR, "GUI", "Tools", "SheetGen.xaml")

if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from t3pro.Snippets import _sheetgen_layout as sl
from t3pro.Snippets import sheetgen as sg


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


class _XYZ(object):
    def __init__(self, x, y, z):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)


class _BBox(object):
    def __init__(self, mn=None, mx=None):
        self.Min = mn or _XYZ(0.0, 0.0, 0.0)
        self.Max = mx or _XYZ(1.0, 1.0, 1.0)


class _FakeParam(object):
    def __init__(self, value=None):
        self.value = value
        self.IsReadOnly = False

    def Set(self, val):
        self.value = val
        return True

    def AsString(self):
        return self.value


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
    def __init__(self, view_id, name, view_type, w_ft=20.0, h_ft=15.0, scale=50, view_dir=None):
        self.Id = view_id
        self.Name = name
        self.ViewType = view_type
        self.Scale = scale
        self.CropBoxActive = True
        self.CropBoxVisible = True
        self.CropBox = _BBox(_XYZ(0.0, 0.0, 0.0), _XYZ(w_ft, h_ft, 10.0))
        self.ViewTemplateId = "UNSET"
        self.ViewDirection = view_dir or _XYZ(0.0, -1.0, 0.0)

    def get_Parameter(self, _bip):
        return _FakeParam(0)


class _FakeSheet(object):
    def __init__(self, sheet_id):
        self.Id = sheet_id
        self.Name = ""
        self.params = {"SH_NUM": _FakeParam("")}

    def get_Parameter(self, bip):
        return self.params.get(bip)


class _FakeViewport(object):
    def __init__(self, sheet_id, view_id, pt, box_w=0.4, box_h=0.3):
        self.sheet_id = sheet_id
        self.view_id = view_id
        self.create_pt = (pt.X, pt.Y)
        self.box_center = (pt.X, pt.Y)
        self.set_box_center_calls = []
        self._box_w = box_w
        self._box_h = box_h

    def GetBoxOutline(self):
        cx, cy = self.box_center
        return types.SimpleNamespace(
            MinimumPoint=_XYZ(cx - self._box_w * 0.5, cy - self._box_h * 0.5, 0.0),
            MaximumPoint=_XYZ(cx + self._box_w * 0.5, cy + self._box_h * 0.5, 0.0),
        )

    def SetBoxCenter(self, pt):
        self.box_center = (pt.X, pt.Y)
        self.set_box_center_calls.append((pt.X, pt.Y))


class _FakeCollector(object):
    def __init__(self, _doc, *_args):
        pass

    def OfCategory(self, _cat):
        return self

    def ToElements(self):
        return []


def _make_room_items_8_views(w_plan=0.40, h_plan=0.32, w_det=0.36, h_det=0.24, scale=50):
    items = [
        {"key": "floor_plan", "kind": "plan", "title": "Floor Plan", "w_ft": w_plan, "h_ft": h_plan, "scale": scale},
        {"key": "ceiling_plan", "kind": "plan", "title": "Ceiling Plan", "w_ft": w_plan, "h_ft": h_plan, "scale": scale},
    ]
    for d in ("N", "E", "S", "W"):
        items.append({"key": "elev_" + d, "kind": "detail", "title": "Elev " + d, "w_ft": w_det, "h_ft": h_det, "scale": scale})
    for i in (1, 2):
        items.append({"key": "sec_{}".format(i), "kind": "detail", "title": "Section {}".format(i), "w_ft": w_det, "h_ft": h_det, "scale": scale})
    return items


class TestSheetGenLayout(unittest.TestCase):

    def setUp(self):
        self._orig_api = sg._API.copy()

    def tearDown(self):
        sg._API.clear()
        sg._API.update(self._orig_api)

    def test_01_pure_python_and_namespace_isolation(self):
        src = _read(LAYOUT_MOD_PATH)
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

    def test_02_pack_8_views_combined_and_separate_zero_overlap(self):
        items = _make_room_items_8_views()
        a1 = (2.759, 1.949)
        for combined in (True, False):
            plan = sl.pack_views_on_sheets(
                a1, items,
                margin_ft=sl.DEFAULT_MARGIN_FT,
                strip_side="right",
                strip_ft=70.0 / sl.MM_PER_FT,
                gap_ft=sl.DEFAULT_GAP_FT,
                combined=combined,
                overflow_mode=sl.OVERFLOW_AUTO_SPLIT,
            )
            placed_count = sum(len(sh["items"]) for sh in plan["sheets"])
            self.assertEqual(placed_count, 8)
            for sh in plan["sheets"]:
                self.assertEqual(sl.detect_overlaps(sh["items"], sl.DEFAULT_GAP_FT), [])
                self.assertEqual(sl.detect_out_of_bounds(sh["items"], plan["usable_rect"]), [])
                for it in sh["items"]:
                    self.assertTrue(it["fits"])
                    self.assertFalse(it["overlaps"])

    def test_03_auto_split_creates_multiple_non_overlapping_sheets(self):
        # 12 large views that cannot fit on one A1 sheet
        items = [
            {"key": "floor_plan", "kind": "plan", "title": "Floor Plan", "w_ft": 0.90, "h_ft": 0.75, "scale": 50},
            {"key": "ceiling_plan", "kind": "plan", "title": "Ceiling Plan", "w_ft": 0.90, "h_ft": 0.75, "scale": 50},
        ]
        for i in range(1, 11):
            items.append({
                "key": "elev_{}".format(i), "kind": "detail", "title": "Elev {}".format(i),
                "w_ft": 0.75, "h_ft": 0.55, "scale": 50,
            })
        plan = sl.pack_views_on_sheets(
            (2.759, 1.949), items,
            margin_ft=sl.DEFAULT_MARGIN_FT,
            strip_side="right",
            strip_ft=70.0 / sl.MM_PER_FT,
            gap_ft=sl.DEFAULT_GAP_FT,
            combined=True,
            overflow_mode=sl.OVERFLOW_AUTO_SPLIT,
        )
        self.assertGreaterEqual(len(plan["sheets"]), 2)
        self.assertTrue(plan["was_split"])
        suffixes = [sh["num_suffix"] for sh in plan["sheets"]]
        self.assertEqual(len(suffixes), len(set(suffixes)))
        self.assertEqual(sum(len(sh["items"]) for sh in plan["sheets"]), len(items))
        for sh in plan["sheets"]:
            self.assertEqual(sl.detect_overlaps(sh["items"], sl.DEFAULT_GAP_FT), [])
            self.assertEqual(sl.detect_out_of_bounds(sh["items"], plan["usable_rect"]), [])

    def test_04_warn_scale_detects_overflow_and_suggests_larger_scale(self):
        items = _make_room_items_8_views(w_plan=0.95, h_plan=0.80, w_det=0.85, h_det=0.65, scale=50)
        plan = sl.pack_views_on_sheets(
            (2.759, 1.949), items,
            margin_ft=sl.DEFAULT_MARGIN_FT,
            strip_side="right",
            strip_ft=70.0 / sl.MM_PER_FT,
            gap_ft=sl.DEFAULT_GAP_FT,
            combined=True,
            overflow_mode=sl.OVERFLOW_WARN_SCALE,
        )
        self.assertEqual(len(plan["sheets"]), 1)
        self.assertTrue(plan["has_overflow"])
        self.assertIn(plan["suggested_scale"], sl.STANDARD_SCALES)
        self.assertGreater(plan["suggested_scale"], 50)
        self.assertTrue(bool(plan["warning_message"]))

    def test_05_align_distribute_snap_and_manual_store(self):
        usable = (0.0, 0.0, 3.0, 2.0)
        items = [
            {"key": "a", "cx_ft": 0.4, "cy_ft": 1.0, "w_ft": 0.4, "h_ft": 0.4},
            {"key": "b", "cx_ft": 1.0, "cy_ft": 1.3, "w_ft": 0.4, "h_ft": 0.6},
            {"key": "c", "cx_ft": 2.2, "cy_ft": 0.7, "w_ft": 0.4, "h_ft": 0.4},
        ]
        # Left align
        left = sl.align_items(items, ["a", "b", "c"], "align_left", usable)
        self.assertAlmostEqual(left["a"][0] - 0.2, 0.2)
        self.assertAlmostEqual(left["b"][0] - 0.2, 0.2)
        self.assertAlmostEqual(left["c"][0] - 0.2, 0.2)
        # Right align
        right = sl.align_items(items, ["a", "b", "c"], "align_right", usable)
        self.assertAlmostEqual(right["a"][0] + 0.2, 2.4)
        self.assertAlmostEqual(right["c"][0] + 0.2, 2.4)
        # Top align
        top = sl.align_items(items, ["a", "b", "c"], "align_top", usable)
        self.assertAlmostEqual(top["a"][1] + 0.2, 1.6)
        self.assertAlmostEqual(top["b"][1] + 0.3, 1.6)
        # Bottom align
        bot = sl.align_items(items, ["a", "b", "c"], "align_bottom", usable)
        self.assertAlmostEqual(bot["a"][1] - 0.2, 0.5)
        self.assertAlmostEqual(bot["b"][1] - 0.3, 0.5)
        # Center H / V
        ch = sl.align_items(items, ["a", "c"], "align_center_h", usable)
        self.assertAlmostEqual(ch["a"][0], ch["c"][0])
        cv = sl.align_items(items, ["a", "c"], "align_center_v", usable)
        self.assertAlmostEqual(cv["a"][1], cv["c"][1])
        # Distribute H
        dh = sl.distribute_items(items, ["a", "b", "c"], "distribute_h", usable)
        gap1 = (dh["b"][0] - 0.2) - (dh["a"][0] + 0.2)
        gap2 = (dh["c"][0] - 0.2) - (dh["b"][0] + 0.2)
        self.assertAlmostEqual(gap1, gap2, places=6)
        # Distribute V
        dv = sl.distribute_items(items, ["a", "b", "c"], "distribute_v", usable)
        self.assertAlmostEqual(dv["c"][1], 0.7)
        self.assertAlmostEqual(dv["b"][1], 1.3)
        self.assertGreater(dv["a"][1], dv["c"][1])
        self.assertLess(dv["a"][1], dv["b"][1])

        # Snap moving rect to neighbor left edge + clamp inside usable
        sn_cx, sn_cy, guides = sl.snap_moving_rect(
            (0.42, 0.10, 0.4, 0.4), [items[0]], usable,
            snap_tol_ft=0.05, gap_ft=0.0, clamp_to_usable=True,
        )
        self.assertAlmostEqual(sn_cx, 0.4, places=6)
        self.assertAlmostEqual(sn_cy, 0.2, places=6)  # clamped to bottom margin
        self.assertTrue(any(kind == "v" for kind, _v in guides))

        # ManualLayoutStore & reset_manual_layout
        store = sl.ManualLayoutStore()
        store.set_position(10, 0, "floor_plan", 1.1, 0.9)
        store.set_position(20, 0, "floor_plan", 1.5, 0.8)
        self.assertTrue(store.has_manual_positions(10))
        self.assertEqual(store.get_room_positions(10), {(0, "floor_plan"): (1.1, 0.9)})
        sl.reset_manual_layout(store, room_id=10)
        self.assertFalse(store.has_manual_positions(10))
        self.assertTrue(store.has_manual_positions(20))

    def test_06_optional_four_templates_and_safe_scale(self):
        self.assertEqual(sl.safe_view_scale(None), 50)
        self.assertEqual(sl.safe_view_scale(0), 50)
        self.assertEqual(sl.safe_view_scale(-25), 50)
        self.assertEqual(sl.safe_view_scale("bad"), 50)
        self.assertEqual(sl.safe_view_scale(100), 100)

        self.assertFalse(sg._is_valid_template_id(None))
        self.assertFalse(sg._is_valid_template_id(""))
        self.assertFalse(sg._is_valid_template_id("<None>"))
        self.assertFalse(sg._is_valid_template_id(types.SimpleNamespace(Value=-1)))
        self.assertTrue(sg._is_valid_template_id(types.SimpleNamespace(Value=123)))

        # Verify _create_plan does NOT set ViewTemplateId when template is None / invalid
        created_plan = _FakeView(10, "Plan", "FloorPlan")
        fake_db = types.SimpleNamespace(
            ViewPlan=types.SimpleNamespace(Create=lambda *_a: created_plan),
            Transaction=lambda doc, name: _FakeTx(doc, name),
            TransactionStatus=_FakeStatus,
        )
        sg._API["DB"] = fake_db
        gen = sg.RoomSheetGen(object())
        gen._create_plan("Floor Plan", 1, 2, _BBox(), "P1", None)
        self.assertEqual(created_plan.ViewTemplateId, "UNSET")
        gen._create_plan("Floor Plan", 1, 2, _BBox(), "P2", types.SimpleNamespace(Value=-1))
        self.assertEqual(created_plan.ViewTemplateId, "UNSET")
        valid_tid = types.SimpleNamespace(Value=42)
        gen._create_plan("Floor Plan", 1, 2, _BBox(), "P3", valid_tid)
        self.assertIs(created_plan.ViewTemplateId, valid_tid)

        # Verify Dialog loads all 4 template ComboBoxes with "<None>" at SelectedIndex = 0
        dialog_src = _read(DIALOG_PATH)
        for name in ("cmb_plan_template", "cmb_rcp_template", "cmb_elev_template", "cmb_section_template"):
            self.assertIn("self." + name, dialog_src)
        self.assertIn('combo.Items.Add("<None>")', dialog_src)
        self.assertIn("combo.SelectedIndex = 0", dialog_src)

    def test_07_sheetgen_layout_auto_split_and_exact_manual_coords(self):
        created_sheets = []
        created_vps = []

        def _create_sheet(_doc, _tb_id):
            sh = _FakeSheet(100 + len(created_sheets))
            created_sheets.append(sh)
            return sh

        def _create_vp(_doc, sheet_id, view_id, pt):
            vp = _FakeViewport(sheet_id, view_id, pt)
            created_vps.append(vp)
            return vp

        fake_db = types.SimpleNamespace(
            XYZ=_XYZ,
            BuiltInParameter=types.SimpleNamespace(SHEET_NUMBER="SH_NUM"),
            BuiltInCategory=types.SimpleNamespace(OST_TitleBlocks="TB"),
            ViewType=types.SimpleNamespace(DrawingSheet="DrawingSheet"),
            ViewSheet=types.SimpleNamespace(Create=_create_sheet),
            Viewport=types.SimpleNamespace(Create=_create_vp),
            FilteredElementCollector=_FakeCollector,
            Transaction=lambda doc, name: _FakeTx(doc, name),
            TransactionStatus=_FakeStatus,
        )
        sg._API["DB"] = fake_db

        doc = types.SimpleNamespace(Regenerate=lambda: None)
        room = types.SimpleNamespace(Id=555)
        room_item = types.SimpleNamespace(Element=room, RoomId=555, Number="101", Name="Studio", RoomType="")

        # Force auto-split across >= 2 sheets with big views
        result = {
            "room_item": room_item,
            "floor_plan": _FakeView(1, "FP", "FloorPlan", w_ft=60.0, h_ft=50.0, scale=50),
            "ceiling_plan": _FakeView(2, "RCP", "CeilingPlan", w_ft=60.0, h_ft=50.0, scale=50),
            "elevations": [
                _FakeView(3, "EN", "Elevation", w_ft=60.0, h_ft=45.0, scale=50, view_dir=_XYZ(0, -1, 0)),
                _FakeView(4, "ES", "Elevation", w_ft=60.0, h_ft=45.0, scale=50, view_dir=_XYZ(0, 1, 0)),
            ],
            "sections": [],
        }

        store = sl.ManualLayoutStore()
        store.set_position(555, 0, "floor_plan", 0.77, 0.88)

        gen = sg.RoomSheetGen(doc, {
            "margin_ft": sl.DEFAULT_MARGIN_FT,
            "gap_ft": sl.DEFAULT_GAP_FT,
            "strip_side": "right",
            "strip_ft": 70.0 / sl.MM_PER_FT,
            "overflow_mode": sl.OVERFLOW_AUTO_SPLIT,
            "manual_layouts": store,
            "sheet_size_ft": (2.759, 1.949),
        })
        sheets = gen.layout(result, titleblock_id=1, combined=True, use_group=False)
        self.assertGreaterEqual(len(sheets), 2)
        nums = [sh.params["SH_NUM"].value for sh in sheets]
        self.assertEqual(len(nums), len(set(nums)))
        self.assertEqual(len(created_vps), 4)

        fp_vp = [vp for vp in created_vps if vp.view_id == 1][0]
        self.assertEqual(fp_vp.set_box_center_calls, [(0.77, 0.88)])

    def test_08_xaml_xml_names_and_no_integer_value(self):
        tree = ET.parse(XAML_PATH)
        root = tree.getroot()
        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        names = {
            el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
            for el in root.iter()
            if el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
        }
        required = {
            "chk_floor_plan", "chk_ceiling_plan", "chk_elevations", "chk_sections",
            "pnl_plan_template", "pnl_rcp_template", "pnl_elev_template", "pnl_section_template",
            "cmb_plan_template", "cmb_rcp_template", "cmb_elev_template", "cmb_section_template",
            "lbl_sheet_margin", "txt_sheet_margin_mm",
            "lbl_view_gap", "txt_view_gap_mm",
            "cmb_overflow_mode",
            "pnl_sheet_pager", "btn_sheet_prev", "lbl_sheet_page", "btn_sheet_next",
            "border_layout_warning", "lbl_layout_warning",
            "btn_align_left", "btn_align_right", "btn_align_top", "btn_align_bottom",
            "btn_distribute_h", "btn_distribute_v", "btn_reset_layout",
            "combined_canvas", "plans_canvas", "elevations_canvas",
        }
        missing = required - names
        self.assertFalse(missing, "Missing x:Name(s): {}".format(sorted(missing)))

        xaml_src = _read(XAML_PATH)
        self.assertNotIn("T3Lab", xaml_src)
        self.assertIn('MouseLeftButtonDown="mockup_mouse_down"', xaml_src)

        for path in (LAYOUT_MOD_PATH, SHEETGEN_PATH, DIALOG_PATH):
            src = _read(path)
            self.assertIsNone(re.search(r"\.IntegerValue\b", src), ".IntegerValue in " + path)


if __name__ == "__main__":
    unittest.main()
