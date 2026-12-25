# -*- coding: utf-8 -*-
"""Comprehensive unit test suite for 2Bling tool CAD to Elements."""
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

EXT_ROOT = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "pyrevit_ext", "2Bling_tool.extension")
)
LIB_DIR = os.path.join(EXT_ROOT, "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

# Import strictly via isolated t3pro namespace
import t3pro.Snippets._cad_geometry as geo
import t3pro.Snippets._cad_plan as cp


def _mm(v):
    return geo.mm(v)


class TestT3ProCADToElements(unittest.TestCase):

    def test_01_namespace_isolation(self):
        """Test 1: Importing t3pro modules never pollutes sys.modules with bare GUI/Snippets."""
        self.assertIn("t3pro.Snippets._cad_geometry", sys.modules)
        self.assertIn("t3pro.Snippets._cad_plan", sys.modules)
        self.assertNotIn("GUI", sys.modules)
        self.assertNotIn("Snippets", sys.modules)
        self.assertNotIn("Services", sys.modules)

    def test_02_plaster_line_20mm_ignored(self):
        """Test 2: 20 mm plaster line is skipped with min_sep=60 mm; 100 mm wall is built cleanly."""
        segs = [
            (0.0, _mm(0), _mm(4000), _mm(0), "A-WALL"),        # wall face A
            (0.0, _mm(20), _mm(4000), _mm(20), "A-WALL"),      # 20 mm plaster line
            (0.0, _mm(100), _mm(4000), _mm(100), "A-WALL"),    # wall face B (100 mm from A, 80 mm from plaster)
        ]
        pairs, _unpaired = geo.find_parallel_pairs(
            segs, max_sep=_mm(450), min_sep=_mm(60), same_layer=True
        )
        # Expect 1 wall, thickness ~80 or 100 mm (never 20 mm)
        self.assertEqual(len(pairs), 1)
        thk_mm = geo.to_mm(pairs[0][4])
        self.assertGreaterEqual(thk_mm, 60.0)
        # When plaster is outside face A (y=-20), wall faces at y=0 and y=100:
        segs2 = [
            (0.0, _mm(-20), _mm(4000), _mm(-20), "A-WALL"),    # outer plaster (20 mm from face A)
            (0.0, _mm(0), _mm(4000), _mm(0), "A-WALL"),        # wall face A
            (0.0, _mm(100), _mm(4000), _mm(100), "A-WALL"),    # wall face B
        ]
        pairs2, _ = geo.find_parallel_pairs(
            segs2, max_sep=_mm(450), min_sep=_mm(60), same_layer=True
        )
        self.assertEqual(len(pairs2), 1)
        self.assertAlmostEqual(geo.to_mm(pairs2[0][4]), 100.0, delta=1.0)

    def test_03_same_side_opposite_sides_not_swallowed(self):
        """Test 3: Middle line flanked by two lines on opposite sides (<15 mm sep diff) doesn't swallow the second wall."""
        # Wall 1: y=0 and y=+100 (sep=100, side=+1)
        # Wall 2: y=-105 and y=-205 (sep=100); note y=-105 is 105 mm from y=0 on side=-1 (diff=5 mm < 15 mm!)
        segs = [
            (0.0, _mm(0), _mm(5000), _mm(0), "A-WALL"),
            (0.0, _mm(100), _mm(5000), _mm(100), "A-WALL"),
            (0.0, _mm(-105), _mm(5000), _mm(-105), "A-WALL"),
            (0.0, _mm(-205), _mm(5000), _mm(-205), "A-WALL"),
        ]
        pairs, unpaired = geo.find_parallel_pairs(
            segs, max_sep=_mm(450), min_sep=_mm(60), same_layer=True
        )
        self.assertEqual(len(pairs), 2, "Both walls must be created; opposite-side line must not be swallowed")
        self.assertEqual(len(unpaired), 0)

    def test_04_merge_collinear_perp_tol_5mm(self):
        """Test 4: Plaster line offset 20 mm laterally is NOT merged into wall face by merge_collinear."""
        segs = [
            (0.0, _mm(0), _mm(3000), _mm(0), "A-WALL"),
            (_mm(3020), _mm(0), _mm(6000), _mm(0), "A-WALL"),     # 20 mm longitudinal gap -> SHOULD merge
            (0.0, _mm(20), _mm(3000), _mm(20), "A-WALL"),         # 20 mm perpendicular offset -> MUST NOT merge
        ]
        merged = geo.merge_collinear(segs)
        self.assertEqual(len(merged), 2)
        lengths = sorted(round(geo.to_mm(geo.seg_length(s))) for s in merged)
        self.assertEqual(lengths, [3000, 6000])

    def test_05_intersection_and_leftovers_stepped_wall(self):
        """Test 5: Long wall stepping from 200 mm to 100 mm splits into 2 accurate wall segments."""
        segs = [
            (0.0, _mm(0), _mm(6000), _mm(0), "A-WALL"),           # continuous top face
            (0.0, _mm(200), _mm(3000), _mm(200), "A-WALL"),       # 200 mm section (0..3000)
            (_mm(3000), _mm(100), _mm(6000), _mm(100), "A-WALL"), # 100 mm section (3000..6000)
        ]
        pairs, unpaired = geo.find_parallel_pairs(
            segs, max_sep=_mm(450), min_sep=_mm(60), same_layer=True, max_passes=3
        )
        self.assertEqual(len(pairs), 2)
        self.assertEqual(len(unpaired), 0)
        thks = sorted(round(geo.to_mm(p[4])) for p in pairs)
        self.assertEqual(thks, [100, 200])
        lens = sorted(round(geo.to_mm(geo.seg_length(p))) for p in pairs)
        self.assertEqual(lens, [3000, 3000])

    def test_06_same_layer_only(self):
        """Test 6: Parallel lines on different layers do NOT pair when same_layer=True."""
        segs = [
            (0.0, _mm(0), _mm(4000), _mm(0), "A-WALL"),
            (0.0, _mm(200), _mm(4000), _mm(200), "S-BEAM"),
        ]
        pairs_strict, unp_strict = geo.find_parallel_pairs(
            segs, max_sep=_mm(450), min_sep=_mm(60), same_layer=True
        )
        self.assertEqual(len(pairs_strict), 0)
        self.assertEqual(len(unp_strict), 2)

        pairs_cross, _ = geo.find_parallel_pairs(
            segs, max_sep=_mm(450), min_sep=_mm(60), same_layer=False
        )
        self.assertEqual(len(pairs_cross), 1)

    def test_07_snap_thickness_and_column_keep_mode(self):
        """Test 7: snap_thickness_mm standard/step/exact + filter_footprints smallest vs largest."""
        self.assertEqual(geo.snap_thickness_mm(103.0, "standard"), 100)
        self.assertEqual(geo.snap_thickness_mm(197.0, "standard"), 200)
        self.assertEqual(geo.snap_thickness_mm(176.0, "standard"), 180)
        self.assertEqual(geo.snap_thickness_mm(176.0, "step", step_mm=5), 175)
        self.assertEqual(geo.snap_thickness_mm(176.4, "exact"), 176)

        fps = [
            dict(shape="rect", cx=0.0, cy=0.0, width=_mm(400), depth=_mm(400), angle=0.0),
            dict(shape="rect", cx=0.0, cy=0.0, width=_mm(430), depth=_mm(430), angle=0.0),
        ]
        small = geo.filter_footprints(fps, keep_mode="smallest")
        large = geo.filter_footprints(fps, keep_mode="largest")
        self.assertEqual(len(small), 1)
        self.assertAlmostEqual(geo.to_mm(small[0]["width"]), 400.0, delta=0.5)
        self.assertEqual(len(large), 1)
        self.assertAlmostEqual(geo.to_mm(large[0]["width"]), 430.0, delta=0.5)

    def test_08_wall_thickness_grouping_and_filtering(self):
        """Test 8: group_wall_items_by_thickness & filter_wall_items group, range, and filter cleanly."""
        raw_items = [
            (0, 0, _mm(3000), 0, _mm(99.0), False),
            (0, _mm(500), _mm(3000), _mm(500), _mm(101.0), False),
            (0, _mm(1000), _mm(3000), _mm(1000), _mm(385.0), False),
            (0, _mm(1500), _mm(3000), _mm(1500), _mm(200.0), True),
        ]
        base_type = {"name": "Generic - 200mm", "element": None}
        groups = cp.group_wall_items_by_thickness(
            None, raw_items, base_type, match=True, snap_mode="standard", step_mm=10
        )
        by_key = {g["key"]: g for g in groups}
        self.assertIn(("pair", 100), by_key)
        self.assertIn(("pair", 390), by_key)   # 385 rounds to 390 in standard mode (step=10)
        self.assertIn(("unpaired", 200), by_key)

        g100 = by_key[("pair", 100)]
        self.assertEqual(g100["count"], 2)
        self.assertEqual(g100["raw_range"], u"99–101 mm")
        self.assertTrue(g100["is_standard"])
        self.assertEqual(g100["type_name"], "Generic - 100mm")

        g390 = by_key[("pair", 390)]
        self.assertEqual(g390["count"], 1)
        self.assertFalse(g390["is_standard"])

        # Filter: keep only 100 mm, untick 385/390 mm and unpaired
        filtered = cp.filter_wall_items(groups, [("pair", 100)])
        self.assertEqual(len(filtered), 2)
        for it in filtered:
            self.assertAlmostEqual(geo.to_mm(it[4]), 100.0, delta=0.1)

    def test_09_xaml_valid_and_all_xnames_exist(self):
        """Test 9: Both XAMLs parse cleanly and every x:Name referenced in the dialogs exists."""
        xaml_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        pairs = [
            (
                os.path.join(LIB_DIR, "t3pro", "GUI", "Tools", "CADToElements.xaml"),
                os.path.join(LIB_DIR, "t3pro", "GUI", "CADToElementsDialog.py"),
            ),
            (
                os.path.join(LIB_DIR, "t3pro", "GUI", "Tools", "WallThicknessPicker.xaml"),
                os.path.join(LIB_DIR, "t3pro", "GUI", "WallThicknessPickerDialog.py"),
            ),
            (
                os.path.join(LIB_DIR, "t3pro", "GUI", "Tools", "GapLayerPicker.xaml"),
                os.path.join(LIB_DIR, "t3pro", "GUI", "GapLayerPickerDialog.py"),
            ),
            (
                os.path.join(LIB_DIR, "t3pro", "GUI", "Tools", "DoorPlacementPicker.xaml"),
                os.path.join(LIB_DIR, "t3pro", "GUI", "DoorPlacementPickerDialog.py"),
            ),
        ]
        # Patterns matching control names accessed via self.<ctrl> or self._pick("<ctrl>") / self._fill("<ctrl>")
        ctrl_prefixes = (
            "opt_", "btn_", "cmb_", "cb_", "txt_", "lbl_", "chk_", "rb_", "grid_", "dot_"
        )
        re_self = re.compile(r"\bself\.((?:" + "|".join(ctrl_prefixes) + r")[A-Za-z0-9_]+)\b")
        re_str = re.compile(r'["\']((?:' + "|".join(ctrl_prefixes) + r')[A-Za-z0-9_]+)["\']')

        for xaml_path, py_path in pairs:
            tree = ET.parse(xaml_path)
            root = tree.getroot()
            names = set()
            for elem in root.iter():
                xn = elem.attrib.get(xaml_ns + "Name")
                if xn:
                    names.add(xn)
            self.assertGreater(len(names), 5, f"Too few x:Name elements in {xaml_path}")

            with open(py_path, "r", encoding="utf-8") as f:
                code = f.read()

            referenced = set(re_self.findall(code))
            # Also check explicit string references in _pick / _fill / LENGTH_FIELDS
            for m in re_str.findall(code):
                if m.startswith(("cmb_", "cb_", "txt_wall_", "txt_floor_", "txt_part_",
                                 "txt_ceiling_", "txt_column_", "txt_beam_", "txt_grid_",
                                 "txt_lines_", "lbl_")):
                    referenced.add(m)
            # Exclude dynamic prefix patterns like "btn_mode_" or "opt_"
            referenced = {n for n in referenced if not n.endswith("_")}

            missing = sorted(referenced - names)
            self.assertEqual(
                missing, [],
                f"Missing x:Name in {os.path.basename(xaml_path)} referenced by {os.path.basename(py_path)}: {missing}"
            )

    def _make_wall(self, wid, x0_mm, y0_mm, x1_mm, y1_mm, width_mm=200,
                   type_id=1, level_id=10, base_offset_mm=0, top_level_id=20,
                   height_mm=3000, has_inserts=False):
        return {
            "id": wid,
            "x0": _mm(x0_mm), "y0": _mm(y0_mm),
            "x1": _mm(x1_mm), "y1": _mm(y1_mm),
            "width": _mm(width_mm),
            "type_id": type_id,
            "level_id": level_id,
            "base_offset": _mm(base_offset_mm),
            "top_level_id": top_level_id,
            "height": _mm(height_mm),
            "has_inserts": has_inserts,
        }

    def test_10_analyze_layers_in_gaps_and_axis_rejection(self):
        """Test 10: A-CUA, A-CUASO, S-COT hit 1 gap each; 20m A-TRUC crossing corridor hits 0."""
        walls = [
            # Gap 1: x=3000..3900 (900 mm door)
            self._make_wall(1, 0, 0, 3000, 0),
            self._make_wall(2, 3900, 0, 7000, 0),
            # Gap 2: x=7000..8200? Put on y=4000 so each gap is distinct
            self._make_wall(3, 0, 4000, 3000, 4000),
            self._make_wall(4, 4200, 4000, 7000, 4000),
            # Gap 3: y=8000, x=3000..3600 (600 mm column)
            self._make_wall(5, 0, 8000, 3000, 8000),
            self._make_wall(6, 3600, 8000, 7000, 8000),
            # Gap 4: y=12000, x=3000..4000 (1000 mm corridor with 20 m grid line)
            self._make_wall(7, 0, 12000, 3000, 12000),
            self._make_wall(8, 4000, 12000, 7000, 12000),
        ]
        # Door arc (r=900) in Gap 1
        arc_door = ("A", (_mm(3000), _mm(0)), (_mm(3900), _mm(900)),
                    (_mm(3000 + 900 * 0.7071), _mm(900 * (1 - 0.7071))))
        # Window lines in Gap 2
        win_line = ("L", (_mm(3000), _mm(4000)), (_mm(4200), _mm(4000)), None)
        # Column rectangle in Gap 3
        col_lines = [
            ("L", (_mm(3100), _mm(7900)), (_mm(3500), _mm(7900)), None),
            ("L", (_mm(3500), _mm(7900)), (_mm(3500), _mm(8100)), None),
            ("L", (_mm(3500), _mm(8100)), (_mm(3100), _mm(8100)), None),
            ("L", (_mm(3100), _mm(8100)), (_mm(3100), _mm(7900)), None),
        ]
        # 20 m long grid line crossing Gap 4
        grid_20m = ("L", (_mm(3500), _mm(-2000)), (_mm(3500), _mm(18000)), None)

        layers_map = {
            "A-CUA": [arc_door],
            "A-CUASO": [win_line],
            "S-COT": col_lines,
            "A-TRUC": [grid_20m],
        }
        res = geo.analyze_layers_in_gaps(walls, layers_map, extend_corners=False)
        self.assertEqual(res["total_inline_candidates"], 4)
        self.assertEqual(res["layer_hits"]["A-CUA"]["inline"], 1)
        self.assertEqual(res["layer_hits"]["A-CUASO"]["inline"], 1)
        self.assertEqual(res["layer_hits"]["S-COT"]["inline"], 1)
        self.assertEqual(res["layer_hits"]["A-TRUC"]["inline"], 0)

        # Verify auto_detect_gap_layers includes A-CUA & A-CUASO, excludes A-DIM-CUA
        auto = cp.auto_detect_gap_layers(["A-CUA", "A-CUASO", "S-COT", "A-TRUC", "A-DIM-CUA"])
        self.assertEqual(set(auto), {"A-CUA", "A-CUASO"})

    def test_11_selective_gap_layers_plan(self):
        """Test 11: Selecting A-CUA + S-COT (omitting A-CUASO) joins only Gap 1 and Gap 3."""
        walls = [
            self._make_wall(1, 0, 0, 3000, 0),
            self._make_wall(2, 3900, 0, 7000, 0),
            self._make_wall(3, 0, 4000, 3000, 4000),
            self._make_wall(4, 4200, 4000, 7000, 4000),
            self._make_wall(5, 0, 8000, 3000, 8000),
            self._make_wall(6, 3600, 8000, 7000, 8000),
            self._make_wall(7, 0, 12000, 3000, 12000),
            self._make_wall(8, 4000, 12000, 7000, 12000),
        ]
        selected_edges = [
            ("A", (_mm(3000), _mm(0)), (_mm(3900), _mm(900)),
             (_mm(3000 + 900 * 0.7071), _mm(900 * (1 - 0.7071)))),
            ("L", (_mm(3100), _mm(7900)), (_mm(3500), _mm(7900)), None),
        ]
        plan = geo.plan_wall_joins(walls, mode="gap_layers", gap_edges=selected_edges,
                                   extend_corners=False)
        self.assertEqual(plan["stats"]["collinear_gaps"], 2)
        self.assertEqual(plan["stats"]["walls_removed"], 2)
        self.assertEqual(plan["stats"]["skipped_no_evidence"], 2)
        merged_pairs = sorted(tuple(sorted([m["master_id"]] + m["delete_ids"])) for m in plan["merges"])
        self.assertEqual(merged_pairs, [(1, 2), (5, 6)])

    def test_12_has_inserts_protection(self):
        """Test 12: Wall with inserts is kept as master; two walls both with inserts are skipped."""
        # Case A: shorter wall (id=10) has inserts -> must stay master over longer wall (id=11)
        walls_a = [
            self._make_wall(10, 0, 0, 1500, 0, has_inserts=True),
            self._make_wall(11, 2400, 0, 7000, 0, has_inserts=False),
        ]
        plan_a = geo.plan_wall_joins(walls_a, mode="any_gap", extend_corners=False)
        self.assertEqual(len(plan_a["merges"]), 1)
        self.assertEqual(plan_a["merges"][0]["master_id"], 10)
        self.assertEqual(plan_a["merges"][0]["delete_ids"], [11])

        # Case B: both have inserts -> skipped
        walls_b = [
            self._make_wall(20, 0, 0, 3000, 0, has_inserts=True),
            self._make_wall(21, 3900, 0, 7000, 0, has_inserts=True),
        ]
        plan_b = geo.plan_wall_joins(walls_b, mode="any_gap", extend_corners=False)
        self.assertEqual(len(plan_b["merges"]), 0)
        self.assertEqual(plan_b["stats"]["skipped_has_inserts"], 1)

    def test_13_chained_3_walls_and_corner_extension_and_any_gap(self):
        """Test 13: Chained 3-wall merge + L/T corner extension + any_gap ignores corners."""
        # 3 collinear walls along y=0: [0..2000], [2900..5000], [5900..8000]
        # Plus perpendicular wall along x=8900: [-1000..3000] -> 900 mm corner gap at x=8000..8900
        walls = [
            self._make_wall(1, 0, 0, 2000, 0),
            self._make_wall(2, 2900, 0, 5000, 0),
            self._make_wall(3, 5900, 0, 8000, 0),
            self._make_wall(4, 8900, -1000, 8900, 3000),
        ]
        edges = [
            ("L", (_mm(2000), _mm(0)), (_mm(2900), _mm(0)), None),
            ("L", (_mm(5000), _mm(0)), (_mm(5900), _mm(0)), None),
            ("L", (_mm(8000), _mm(0)), (_mm(8900), _mm(0)), None),
        ]
        plan_smart = geo.plan_wall_joins(walls, mode="gap_layers", gap_edges=edges, extend_corners=True)
        self.assertEqual(plan_smart["stats"]["collinear_gaps"], 2)
        self.assertEqual(plan_smart["stats"]["walls_removed"], 2)
        self.assertEqual(plan_smart["stats"]["corner_extended"], 1)
        self.assertEqual(len(plan_smart["merges"]), 1)
        self.assertEqual(len(plan_smart["extensions"]), 1)
        self.assertAlmostEqual(geo.to_mm(plan_smart["extensions"][0]["x1"]), 8900.0, delta=1.0)

        # any_gap mode must NOT run corner extensions
        plan_any = geo.plan_wall_joins(walls, mode="any_gap", extend_corners=True)
        self.assertEqual(plan_any["stats"]["collinear_gaps"], 2)
        self.assertEqual(plan_any["stats"]["corner_extended"], 0)
        self.assertEqual(len(plan_any["extensions"]), 0)

    def _swing_arc(self, hinge_mm, r_mm, start_deg, end_deg):
        """Build ('A', a, b, mid) from hinge center (mm), radius (mm), and angles (deg)."""
        import math
        cx, cy = _mm(hinge_mm[0]), _mm(hinge_mm[1])
        r = _mm(r_mm)
        a_rad = math.radians(start_deg)
        b_rad = math.radians(end_deg)
        m_rad = math.radians(0.5 * (start_deg + end_deg))
        a = (cx + r * math.cos(a_rad), cy + r * math.sin(a_rad))
        b = (cx + r * math.cos(b_rad), cy + r * math.sin(b_rad))
        mid = (cx + r * math.cos(m_rad), cy + r * math.sin(m_rad))
        return ("A", a, b, mid)

    def test_14_door_mode_and_snap_width(self):
        """Test 14: 'door' mode is in MODES right after 'wall' and snap_door_width_mm works."""
        self.assertEqual(geo.MODE_KEYS[0], "wall")
        self.assertEqual(geo.MODE_KEYS[1], "door")
        self.assertEqual(geo.snap_door_width_mm(885.0, "step50"), 900)
        self.assertEqual(geo.snap_door_width_mm(885.0, "step10"), 890)
        self.assertEqual(geo.snap_door_width_mm(885.4, "exact"), 885)

    def test_15_single_door_dedupe_and_ignore_bad_arcs(self):
        """Test 15: Single 900 mm door detected, duplicate 40mm-offset swing arc deduped, small/huge arcs ignored."""
        walls = [self._make_wall(1, 0, 0, 5000, 0, width_mm=200)]
        # Primary 900 mm swing: hinge at (1000, 0), closed latch at (1900, 0) [0 deg], open at (1000, 900) [90 deg]
        arc_main = self._swing_arc((1000, 0), 900, 0, 90)
        # Double-line duplicate 40 mm smaller (r=860, hinge shifted 20 mm)
        arc_dup = self._swing_arc((1020, 0), 860, 0, 90)
        # Too small (r=250 mm < 450) and too small sweep (20 deg < 55)
        arc_small = self._swing_arc((3000, 0), 250, 0, 90)
        arc_narrow = self._swing_arc((3500, 0), 900, 0, 20)

        cands, stats = geo.detect_doors_from_cad(
            walls, [arc_main, arc_dup, arc_small, arc_narrow], snap_mode="step50"
        )
        self.assertEqual(stats["arcs_scanned"], 4)
        self.assertEqual(stats["single"], 1)
        self.assertEqual(stats["ignored_arcs"], 2)
        self.assertEqual(len(cands), 1)
        c = cands[0]
        self.assertEqual(c["kind"], "single")
        self.assertEqual(c["width_mm"], 900)
        self.assertAlmostEqual(geo.to_mm(c["cx"]), 1450.0, delta=5.0)
        self.assertGreater(c["facing"][1], 0.9)   # opens toward +Y
        self.assertGreater(c["hand"][0], 0.9)     # latch is toward +X from hinge

    def test_16_double_door_symmetric_and_asymmetric(self):
        """Test 16: Symmetric (800+800) and asymmetric (900+300) double doors pair properly."""
        walls = [
            self._make_wall(1, 0, 0, 6000, 0, width_mm=200),
            self._make_wall(2, 0, 4000, 6000, 4000, width_mm=200),
        ]
        # Symmetric 800+800 on wall 1: hinges at x=1000 and x=2600, meeting at x=1800, opening +Y
        sym_l = self._swing_arc((1000, 0), 800, 0, 90)
        sym_r = self._swing_arc((2600, 0), 800, 90, 180)
        # Asymmetric 900+300 on wall 2: left leaf 900 (hinge x=1000 -> latch x=1900), right leaf 300 (hinge x=2200 -> latch x=1900)
        asym_l = self._swing_arc((1000, 4000), 900, 0, 90)
        asym_r = self._swing_arc((2200, 4000), 300, 90, 180)

        cands, stats = geo.detect_doors_from_cad(
            walls, [sym_l, sym_r, asym_l, asym_r], min_leaf_mm=250.0, snap_mode="step50"
        )
        self.assertEqual(stats["double"], 2)
        self.assertEqual(stats["single"], 0)
        by_wall = {c["wall_id"]: c for c in cands}
        self.assertEqual(by_wall[1]["width_mm"], 1600)
        self.assertAlmostEqual(geo.to_mm(by_wall[1]["cx"]), 1800.0, delta=5.0)
        self.assertEqual(by_wall[2]["width_mm"], 1200)
        self.assertAlmostEqual(geo.to_mm(by_wall[2]["cx"]), 1600.0, delta=5.0)
        # Wider leaf on wall 2 is asym_l (hand +X)
        self.assertGreater(by_wall[2]["hand"][0], 0.9)

    def test_17_sliding_door_detection_skips_swing_regions(self):
        """Test 17: detect_sliding=True finds sliding door cluster and ignores existing swing door."""
        walls = [self._make_wall(1, 0, 0, 7000, 0, width_mm=200)]
        arc_swing = self._swing_arc((1000, 0), 900, 0, 90)
        segs = [
            # Noise inside swing door region (x=1100..1800) -> must be ignored
            (_mm(1100), _mm(20), _mm(1800), _mm(20), "A-DOOR"),
            # Sliding door panels at x=4000..5600 (1600 mm)
            (_mm(4000), _mm(20), _mm(4850), _mm(20), "A-DOOR"),
            (_mm(4750), _mm(-20), _mm(5600), _mm(-20), "A-DOOR"),
        ]
        cands, stats = geo.detect_doors_from_cad(
            walls, [arc_swing], door_segments=segs, detect_sliding=True, snap_mode="step50"
        )
        self.assertEqual(stats["single"], 1)
        self.assertEqual(stats["sliding"], 1)
        sliding = [c for c in cands if c["kind"] == "sliding"][0]
        self.assertEqual(sliding["width_mm"], 1600)
        self.assertAlmostEqual(geo.to_mm(sliding["cx"]), 4800.0, delta=5.0)

    def test_18_group_and_filter_door_items(self):
        """Test 18: group_door_items and filter_door_items group, label, and filter correctly."""
        cands = [
            {"kind": "single", "wall_id": 1, "cx": 1.0, "cy": 0.0, "raw_width_ft": _mm(890), "width_mm": 900, "facing": (0, 1), "hand": (1, 0), "t_center": 1.0},
            {"kind": "single", "wall_id": 2, "cx": 2.0, "cy": 0.0, "raw_width_ft": _mm(905), "width_mm": 900, "facing": (0, 1), "hand": (1, 0), "t_center": 2.0},
            {"kind": "double", "wall_id": 3, "cx": 3.0, "cy": 0.0, "raw_width_ft": _mm(1600), "width_mm": 1600, "facing": (0, 1), "hand": (1, 0), "t_center": 3.0},
        ]
        single_sym = {"name": "M_Single-Flush : 0915 x 2134mm", "element": None}
        groups = cp.group_door_items(None, cands, single_sym, None, sliding_sym=None,
                                     height_mm=2200, match_width=True)
        by_key = {g["key"]: g for g in groups}
        self.assertEqual(by_key[("single", 900)]["count"], 2)
        self.assertEqual(by_key[("single", 900)]["raw_range"], u"890–905 mm")
        self.assertEqual(by_key[("double", 1600)]["status"], "Skipped (no family)")

        filtered = cp.filter_door_items(groups, [("single", 900)])
        self.assertEqual(len(filtered), 2)

    def test_19_room_to_object_panel_and_isolation(self):
        """Test 19: Both buttons sit in Tools.panel (blank title), old panels gone, logos synced, bh_* isolated."""
        tab_dir = os.path.join(EXT_ROOT, "2Bling tool.tab")
        tools_dir = os.path.join(tab_dir, "Tools.panel")
        cad_dir = os.path.join(tools_dir, "CADToElementsPro.pushbutton")
        pb_dir = os.path.join(tools_dir, "RoomToObject.pushbutton")
        self.assertFalse(os.path.exists(os.path.join(tab_dir, "Model & Datum.panel")))
        self.assertFalse(os.path.exists(os.path.join(tab_dir, "Room to Object.panel")))
        self.assertTrue(os.path.isfile(os.path.join(cad_dir, "script.py")))
        self.assertTrue(os.path.isfile(os.path.join(pb_dir, "script.py")))
        self.assertTrue(os.path.isfile(os.path.join(pb_dir, "bundle.yaml")))
        with open(os.path.join(tools_dir, "bundle.yaml"), "r", encoding="utf-8") as fh:
            byaml = fh.read()
        self.assertIn('title: " "', byaml)
        self.assertLess(byaml.index("CADToElementsPro"), byaml.index("RoomToObject"))
        # Logo files in t3pro/GUI match bh_GUI
        for fn in ("T3Lab_logo_tight.png", "T3Lab_logo.png"):
            with open(os.path.join(LIB_DIR, "bh_GUI", fn), "rb") as f1, \
                 open(os.path.join(LIB_DIR, "t3pro", "GUI", fn), "rb") as f2:
                self.assertEqual(f1.read(), f2.read())
        self.assertTrue(os.path.isfile(os.path.join(EXT_ROOT, "LICENSE")))
        rto_xaml = os.path.join(LIB_DIR, "bh_GUI", "Tools", "RoomToFloor.xaml")
        ET.parse(rto_xaml)
        import bh_config.settings  # noqa: F401
        self.assertNotIn("GUI", sys.modules)
        self.assertNotIn("Snippets", sys.modules)

    def test_20_door_hand_and_facing_invariance_16_combos(self):
        """Test 20: facing & hand are invariant across all 4 wall directions x 4 swing types (16 combos)."""
        import math
        wall_defs = [
            # (name, x0, y0, x1, y1, wall_axis_u, wall_normal_n)
            ("L->R", 0, 0, 6000, 0, (1.0, 0.0), (0.0, 1.0)),
            ("R->L", 6000, 0, 0, 0, (-1.0, 0.0), (0.0, -1.0)),
            ("B->T", 0, 0, 0, 6000, (0.0, 1.0), (-1.0, 0.0)),
            ("T->B", 0, 6000, 0, 0, (0.0, -1.0), (1.0, 0.0)),
        ]
        r_mm = 900.0
        tested = 0
        for label, x0, y0, x1, y1, (ux, uy), (nx, ny) in wall_defs:
            wall = self._make_wall(1, x0, y0, x1, y1, width_mm=200)
            # Place hinge at 2500 mm from (x0, y0) along (ux, uy)
            hx = x0 + ux * 2500.0
            hy = y0 + uy * 2500.0
            for hand_sign in (1.0, -1.0):
                for face_sign in (1.0, -1.0):
                    # True expected world vectors
                    exp_h = (ux * hand_sign, uy * hand_sign)
                    exp_f = (nx * face_sign, ny * face_sign)
                    a = (_mm(hx + exp_h[0] * r_mm), _mm(hy + exp_h[1] * r_mm))
                    b = (_mm(hx + exp_f[0] * r_mm), _mm(hy + exp_f[1] * r_mm))
                    mid = (
                        _mm(hx + (exp_h[0] + exp_f[0]) * r_mm / math.sqrt(2.0)),
                        _mm(hy + (exp_h[1] + exp_f[1]) * r_mm / math.sqrt(2.0)),
                    )
                    cands, _stats = geo.detect_doors_from_cad([wall], [("A", a, b, mid)])
                    self.assertEqual(len(cands), 1, f"Failed for {label} h={hand_sign} f={face_sign}")
                    c = cands[0]
                    dot_f = c["facing"][0] * exp_f[0] + c["facing"][1] * exp_f[1]
                    dot_h = c["hand"][0] * exp_h[0] + c["hand"][1] * exp_h[1]
                    self.assertGreater(dot_f, 0.999, f"Facing mismatch for {label} h={hand_sign} f={face_sign}")
                    self.assertGreater(dot_h, 0.999, f"Hand mismatch for {label} h={hand_sign} f={face_sign}")
                    self.assertIn("hinge_xy", c)
                    self.assertIn("latch_xy", c)
                    self.assertIn("open_xy", c)
                    self.assertIn("wall_dir", c)
                    tested += 1
        self.assertEqual(tested, 16)

    def test_21_window_cluster_filtered_as_possible_window(self):
        """Test 21: 3 full-span parallel lines across 1600 mm are rejected as possible_window."""
        walls = [self._make_wall(1, 0, 0, 6000, 0, width_mm=200)]
        win_segs = [
            (_mm(2000), _mm(-60), _mm(3600), _mm(-60), "A-DOOR-WIN"),
            (_mm(2000), _mm(0),   _mm(3600), _mm(0),   "A-DOOR-WIN"),
            (_mm(2000), _mm(60),  _mm(3600), _mm(60),  "A-DOOR-WIN"),
        ]
        cands, stats = geo.detect_doors_from_cad(
            walls, [], door_segments=win_segs, detect_sliding=True, snap_mode="step50"
        )
        self.assertEqual(len(cands), 0)
        self.assertEqual(stats["sliding"], 0)
        self.assertEqual(stats["skipped_windows"], 1)

    def test_22_staggered_sliding_door_detected(self):
        """Test 22: Two staggered 850 mm panels offset 40 mm laterally across 1600 mm -> sliding door."""
        walls = [self._make_wall(1, 0, 0, 6000, 0, width_mm=200)]
        slide_segs = [
            (_mm(2000), _mm(20),  _mm(2850), _mm(20),  "A-DOOR"),
            (_mm(2750), _mm(-20), _mm(3600), _mm(-20), "A-DOOR"),
        ]
        cands, stats = geo.detect_doors_from_cad(
            walls, [], door_segments=slide_segs, detect_sliding=True, snap_mode="step50"
        )
        self.assertEqual(stats["sliding"], 1)
        self.assertEqual(stats["skipped_windows"], 0)
        self.assertEqual(cands[0]["kind"], "sliding")
        self.assertEqual(cands[0]["width_mm"], 1600)

    def test_23_group_door_items_sliding_no_fallback_to_single(self):
        """Test 23: When sliding_sym is None, sliding group reports Skipped and never uses single_sym."""
        cands = [
            {"kind": "sliding", "wall_id": 1, "cx": 1.0, "cy": 0.0, "raw_width_ft": _mm(1600),
             "width_mm": 1600, "facing": (0, 1), "hand": (1, 0), "t_center": 1.0},
        ]
        single_sym = {"name": "M_Single-Flush : 0915 x 2134mm", "element": None}
        groups = cp.group_door_items(None, cands, single_sym, None, sliding_sym=None,
                                     height_mm=2200, match_width=True)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["status"], "Skipped (no sliding family)")
        self.assertEqual(groups[0]["type_name"], u"—")

    def test_24_xaml_has_sliding_door_combo(self):
        """Test 24: CADToElements.xaml defines x:Name='cmb_door_sliding_type'."""
        xaml_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        p = os.path.join(LIB_DIR, "t3pro", "GUI", "Tools", "CADToElements.xaml")
        root = ET.parse(p).getroot()
        names = {el.attrib.get(xaml_ns + "Name") for el in root.iter()}
        self.assertIn("cmb_door_sliding_type", names)

    def test_25_window_mode_and_1600mm_detection(self):
        """Test 25: 'window' mode sits right after 'door' (11 modes) and detects 1600 mm window."""
        keys = [m["key"] for m in geo.MODES]
        self.assertEqual(len(keys), 11)
        self.assertEqual(keys.index("window"), keys.index("door") + 1)

        walls = [self._make_wall(1, 0, 0, 6000, 0, width_mm=200)]
        win_segs = [
            (_mm(2000), _mm(-60), _mm(3600), _mm(-60), "A-WIN"),
            (_mm(2000), _mm(0),   _mm(3600), _mm(0),   "A-WIN"),
            (_mm(2000), _mm(60),  _mm(3600), _mm(60),  "A-WIN"),
        ]
        cands, stats = geo.detect_windows_from_cad(walls, win_segs, snap_mode="step50")
        self.assertEqual(len(cands), 1)
        self.assertEqual(stats["windows"], 1)
        self.assertEqual(cands[0]["width_mm"], 1600)
        self.assertAlmostEqual(geo.to_mm(cands[0]["cx"]), 2800.0, delta=5.0)
        self.assertAlmostEqual(geo.to_mm(cands[0]["cy"]), 0.0, delta=5.0)

    def test_26_window_skips_sliding_and_swing_doors_same_layer(self):
        """Test 26: Same layer has 1 window + 1 staggered sliding door + 1 swing door ARC -> only window detected."""
        walls = [self._make_wall(1, 0, 0, 12000, 0, width_mm=200)]
        # Opening 1: real 1600 mm window at [1000..2600]
        segs = [
            (_mm(1000), _mm(-50), _mm(2600), _mm(-50), "A-OPEN"),
            (_mm(1000), _mm(50),  _mm(2600), _mm(50),  "A-OPEN"),
        ]
        # Opening 2: staggered sliding door (2 x 850 mm panels offset 40 mm) at [4500..6100]
        segs += [
            (_mm(4500), _mm(20),  _mm(5350), _mm(20),  "A-OPEN"),
            (_mm(5250), _mm(-20), _mm(6100), _mm(-20), "A-OPEN"),
        ]
        # Opening 3: swing door frame lines + ARC at [8000..8900]
        segs += [
            (_mm(8000), _mm(0), _mm(8900), _mm(0), "A-OPEN"),
        ]
        import math
        r = _mm(900)
        hx, hy = _mm(8000), _mm(0)
        door_arc = ("A", (hx + r, hy), (hx, hy + r), (hx + r / math.sqrt(2.0), hy + r / math.sqrt(2.0)))

        cands, stats = geo.detect_windows_from_cad(walls, segs, door_arcs=[door_arc], snap_mode="step50")
        self.assertEqual(stats["windows"], 1)
        self.assertEqual(stats["skipped_doors_or_sliding"], 2)
        self.assertEqual(cands[0]["width_mm"], 1600)
        self.assertAlmostEqual(geo.to_mm(cands[0]["cx"]), 1800.0, delta=5.0)

    def test_27_group_and_filter_window_items(self):
        """Test 27: group_window_items & filter_window_items group, label, and filter correctly."""
        cands = [
            {"kind": "window", "wall_id": 1, "cx": 1.0, "cy": 0.0, "raw_width_ft": _mm(1590), "width_mm": 1600, "t_center": 1.0},
            {"kind": "window", "wall_id": 1, "cx": 3.0, "cy": 0.0, "raw_width_ft": _mm(1610), "width_mm": 1600, "t_center": 3.0},
            {"kind": "window", "wall_id": 1, "cx": 5.0, "cy": 0.0, "raw_width_ft": _mm(1200), "width_mm": 1200, "t_center": 5.0},
        ]
        sym = {"name": "M_Fixed : 1200 x 1400mm", "element": None}
        groups = cp.group_window_items(None, cands, sym, height_mm=1400, match_width=True)
        self.assertEqual([g["key"] for g in groups], [1200, 1600])
        self.assertEqual(groups[1]["count"], 2)
        self.assertEqual(groups[1]["raw_range"], u"1590–1610 mm")

        filtered = cp.filter_window_items(groups, [1600])
        self.assertEqual(len(filtered), 2)

        no_fam = cp.group_window_items(None, cands[:1], None, height_mm=1400, match_width=True)
        self.assertEqual(no_fam[0]["status"], "Skipped (no family)")

    def test_28_window_xaml_and_dialog_bindings(self):
        """Test 28: CADToElements.xaml & WindowPlacementPicker.xaml define all required Window x:Names."""
        xaml_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        cad_p = os.path.join(LIB_DIR, "t3pro", "GUI", "Tools", "CADToElements.xaml")
        cad_names = {el.attrib.get(xaml_ns + "Name") for el in ET.parse(cad_p).getroot().iter()}
        for nm in ("btn_mode_window", "opt_window", "cmb_window_type", "txt_window_height",
                   "txt_window_sill", "cmb_window_width_snap", "chk_window_match_width",
                   "chk_window_skip_existing"):
            self.assertIn(nm, cad_names, "Missing {} in CADToElements.xaml".format(nm))

        win_p = os.path.join(LIB_DIR, "t3pro", "GUI", "Tools", "WindowPlacementPicker.xaml")
        win_names = {el.attrib.get(xaml_ns + "Name") for el in ET.parse(win_p).getroot().iter()}
        for nm in ("txt_picker_title", "txt_summary", "btn_select_all", "btn_clear",
                   "btn_valid_only", "grid_windows", "chk_all_windows",
                   "txt_selected_summary", "btn_cancel", "btn_place"):
            self.assertIn(nm, win_names, "Missing {} in WindowPlacementPicker.xaml".format(nm))


if __name__ == "__main__":
    unittest.main(verbosity=2)
