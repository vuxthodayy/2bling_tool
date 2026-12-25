# -*- coding: utf-8 -*-
"""Unit tests for Room to Object Ceiling & Skirting (geometry, isolation, XAML)."""

import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

EXT_LIB = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "pyrevit_ext", "2Bling_tool.extension", "lib")
)
if EXT_LIB not in sys.path:
    sys.path.insert(0, EXT_LIB)

from t3pro.Snippets import _room_geometry as rg


class TestRoomToElements(unittest.TestCase):
    def test_1_subtract_openings_from_segments(self):
        """4000 mm wall with 900 mm door in center splits into 2 accurate segments."""
        segs = [((0.0, 0.0), (rg.mm(4000.0), 0.0), "wall_1")]
        door_ivs = {"wall_1": [(rg.mm(1550.0), rg.mm(2450.0))]}
        out = rg.subtract_openings_from_segments(segs, door_ivs)
        self.assertEqual(len(out), 2)
        self.assertAlmostEqual(rg.to_mm(out[0][0][0]), 0.0, places=3)
        self.assertAlmostEqual(rg.to_mm(out[0][1][0]), 1550.0, places=3)
        self.assertAlmostEqual(rg.to_mm(out[1][0][0]), 2450.0, places=3)
        self.assertAlmostEqual(rg.to_mm(out[1][1][0]), 4000.0, places=3)

        # Tiny sliver < 30 mm near start should be dropped
        sliver_ivs = {"wall_1": [(rg.mm(20.0), rg.mm(920.0))]}
        out2 = rg.subtract_openings_from_segments(segs, sliver_ivs)
        self.assertEqual(len(out2), 1)
        self.assertAlmostEqual(rg.to_mm(out2[0][0][0]), 920.0, places=3)

    def test_2_offset_segment_inward(self):
        """CCW 4000x3000 mm room offset inward 10 mm stays inside [10..3990] x [10..2990]."""
        w, h = rg.mm(4000.0), rg.mm(3000.0)
        pts = [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)]
        self.assertTrue(rg.loop_is_ccw(pts))
        off = rg.mm(10.0)
        edges = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
        shifted = [rg.offset_segment_inward(a, b, off, is_ccw=True) for a, b in edges]

        # Bottom edge y goes from 0 -> +10 mm
        self.assertAlmostEqual(rg.to_mm(shifted[0][0][1]), 10.0, places=3)
        self.assertAlmostEqual(rg.to_mm(shifted[0][1][1]), 10.0, places=3)
        # Right edge x goes from 4000 -> 3990 mm
        self.assertAlmostEqual(rg.to_mm(shifted[1][0][0]), 3990.0, places=3)
        # Top edge y goes from 3000 -> 2990 mm
        self.assertAlmostEqual(rg.to_mm(shifted[2][0][1]), 2990.0, places=3)
        # Left edge x goes from 0 -> +10 mm
        self.assertAlmostEqual(rg.to_mm(shifted[3][0][0]), 10.0, places=3)

        # CW loop with is_ccw=False offsets to the right (+x for +y edge)
        cw_pts = [(rg.mm(1000.0), rg.mm(1000.0)), (rg.mm(1000.0), rg.mm(2000.0)),
                  (rg.mm(2000.0), rg.mm(2000.0)), (rg.mm(2000.0), rg.mm(1000.0))]
        self.assertFalse(rg.loop_is_ccw(cw_pts))
        q0, q1 = rg.offset_segment_inward(cw_pts[0], cw_pts[1], off, is_ccw=False)
        self.assertAlmostEqual(rg.to_mm(q0[0]), 1010.0, places=3)
        self.assertAlmostEqual(rg.to_mm(q1[0]), 1010.0, places=3)

    def test_3_chain_segments_to_polylines(self):
        """4 room edges with 1 door opening cut chain into 1 continuous polyline."""
        w, h = rg.mm(4000.0), rg.mm(3000.0)
        segs = [
            ((0.0, 0.0), (w, 0.0), "w_bot"),
            ((w, 0.0), (w, h), "w_right"),
            ((w, h), (0.0, h), "w_top"),
            ((0.0, h), (0.0, 0.0), "w_left"),
        ]
        # Door on bottom wall [1550..2450]
        cut = rg.subtract_openings_from_segments(
            segs, {"w_bot": [(rg.mm(1550.0), rg.mm(2450.0))]}
        )
        self.assertEqual(len(cut), 5)
        polylines = rg.chain_segments_to_polylines(cut)
        self.assertEqual(len(polylines), 1)
        self.assertEqual(len(polylines[0]), 6)

        # Uncut 4 edges chain into 1 closed polyline
        closed = rg.chain_segments_to_polylines(segs)
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0][0], closed[0][-1])

    def test_4_namespace_isolation(self):
        """Importing t3pro.Snippets._room_geometry must not pollute bare GUI/Snippets."""
        self.assertNotIn("GUI", sys.modules)
        self.assertNotIn("Snippets", sys.modules)

    def test_5_xaml_and_dialog_bindings(self):
        """All Ceiling/Skirting x:Names exist in RoomToFloor.xaml and match RoomToFloorDialog.py."""
        xaml_path = os.path.join(EXT_LIB, "bh_GUI", "Tools", "RoomToFloor.xaml")
        py_path = os.path.join(EXT_LIB, "bh_GUI", "RoomToFloorDialog.py")

        tree = ET.parse(xaml_path)
        root = tree.getroot()
        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        xaml_names = set()
        for el in root.iter():
            name = el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
            if name:
                xaml_names.add(name)

        required_names = {
            "chk_create_ceiling",
            "cmb_ceiling_type",
            "txt_ceiling_offset",
            "chk_ceiling_apply_thickness",
            "txt_ceiling_thickness",
            "chk_create_skirting",
            "rb_skirting_wall",
            "rb_skirting_railing",
            "pnl_skirting_wall",
            "cmb_skirting_wall_type",
            "txt_skirting_height",
            "txt_skirting_base_offset",
            "chk_skirting_join_host",
            "pnl_skirting_railing",
            "cmb_skirting_railing_type",
            "txt_skirting_railing_offset",
            "chk_skirting_skip_doors",
        }
        missing = required_names - xaml_names
        self.assertFalse(missing, "Missing x:Name in RoomToFloor.xaml: {}".format(sorted(missing)))

        with open(py_path, "r", encoding="utf-8") as fh:
            py_src = fh.read()
        for nm in required_names:
            self.assertIn(nm, py_src, "Control '{}' not referenced in RoomToFloorDialog.py".format(nm))

        # Every self.<ui_prefix>_* referenced in Dialog must exist in XAML
        ui_refs = set(re.findall(r"\bself\.((?:chk|cmb|txt|lbl|rb|pnl|btn)_[a-zA-Z0-9_]+)\b", py_src))
        missing_refs = ui_refs - xaml_names
        self.assertFalse(missing_refs, "Dialog references unknown XAML controls: {}".format(sorted(missing_refs)))

    def test_6_no_integer_value_in_room_revit(self):
        """Revit 2026 (.NET 8) safety: _room_revit.py must not use .IntegerValue."""
        revit_py = os.path.join(EXT_LIB, "t3pro", "Snippets", "_room_revit.py")
        with open(revit_py, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("IntegerValue", src)

    def test_7_dynamic_log_path_no_hardcode(self):
        """get_log_path returns writable sibling/LOCALAPPDATA path; no E:\\ hardcode left."""
        from t3pro.Snippets._compat import get_log_path
        lp = get_log_path("unit_test_probe.log")
        self.assertTrue(lp.endswith("unit_test_probe.log"))
        self.assertTrue(os.path.isdir(os.path.dirname(lp)))

        for rel in (
            os.path.join("t3pro", "Snippets", "_cad_revit.py"),
            os.path.join("bh_Snippets", "room_model_text.py"),
        ):
            with open(os.path.join(EXT_LIB, rel), "r", encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn(r"E:\CAD_to_Revit_WF", src, "Hardcoded E:\\ path left in {}".format(rel))

    def test_8_package1_ui_and_single_tx_group(self):
        """Verify GLOBAL ROOM OPTIONS, dynamic unit labels, Expander, and single TransactionGroup."""
        r2f_xaml = os.path.join(EXT_LIB, "bh_GUI", "Tools", "RoomToFloor.xaml")
        with open(r2f_xaml, "r", encoding="utf-8") as fh:
            r2f_src = fh.read()
        self.assertIn("GLOBAL ROOM OPTIONS", r2f_src)
        self.assertIn('Width="1020"', r2f_src)
        self.assertIn('Width="390"', r2f_src)

        cad_xaml = os.path.join(EXT_LIB, "t3pro", "GUI", "Tools", "CADToElements.xaml")
        with open(cad_xaml, "r", encoding="utf-8") as fh:
            cad_src = fh.read()
        self.assertIn('<Expander Header="Join Wall Settings" IsExpanded="False"', cad_src)

        dlg_py = os.path.join(EXT_LIB, "bh_GUI", "RoomToFloorDialog.py")
        with open(dlg_py, "r", encoding="utf-8") as fh:
            dlg_src = fh.read()
        self.assertIn("2Bling: Room to Object", dlg_src)
        self.assertIn("use_transaction_group=False", dlg_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
