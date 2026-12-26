# -*- coding: utf-8 -*-
"""Verification tests for shared 2BlingTheme.xaml, WPF_Base loader, and SheetGen.xaml."""

import ast
import compileall
import glob
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
EXT_ROOT = os.path.join(REPO_ROOT, "pyrevit_ext", "2Bling_tool.extension")
LIB_DIR = os.path.join(EXT_ROOT, "lib")
GUI_DIR = os.path.join(LIB_DIR, "t3pro", "GUI")
THEME_PATH = os.path.join(GUI_DIR, "Themes", "2BlingTheme.xaml")
SHEETGEN_XAML = os.path.join(GUI_DIR, "Tools", "SheetGen.xaml")
AGENTS_MD = os.path.join(REPO_ROOT, "AGENTS.md")

if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from t3pro.GUI import WPF_Base, t3_code_ui
from bh_GUI import WPF_Base as BH_WPF_Base

BARE_IMPORT_ROOTS = frozenset((
    "GUI",
    "Snippets",
    "Services",
    "core",
    "config",
    "Intelligence",
    "tracking",
    "Utils",
    "_cpython_bootstrap",
    "open_timing",
))

CTRL_PREFIXES = (
    "btn_", "lbl_", "txt_", "cmb_", "chk_", "rb_", "dg_", "lv_",
    "pb_", "pnl_", "grd_", "tab_", "cb_", "tb_", "lst_", "grid_",
    "border_", "prog_", "img_", "status_", "search_",
)

DIALOG_XAML_PAIRS = (
    ("lib/t3pro/GUI/Tools/SheetGen.xaml", "lib/t3pro/GUI/SheetGenDialog.py"),
    ("lib/t3pro/GUI/Tools/CADToElements.xaml", "lib/t3pro/GUI/CADToElementsDialog.py"),
    ("lib/t3pro/GUI/Tools/WallThicknessPicker.xaml", "lib/t3pro/GUI/WallThicknessPickerDialog.py"),
    ("lib/t3pro/GUI/Tools/GapLayerPicker.xaml", "lib/t3pro/GUI/GapLayerPickerDialog.py"),
    ("lib/t3pro/GUI/Tools/DoorPlacementPicker.xaml", "lib/t3pro/GUI/DoorPlacementPickerDialog.py"),
    ("lib/t3pro/GUI/Tools/WindowPlacementPicker.xaml", "lib/t3pro/GUI/WindowPlacementPickerDialog.py"),
    ("lib/bh_GUI/Tools/RoomToFloor.xaml", "lib/bh_GUI/RoomToFloorDialog.py"),
    ("lib/t3pro/GUI/Tools/RoomToFloor.xaml", "lib/t3pro/GUI/RoomToFloorDialog.py"),
    ("lib/t3pro/GUI/Tools/CropSync.xaml", "lib/t3pro/GUI/CropSyncDialog.py"),
    ("lib/t3pro/GUI/Tools/DatumSync.xaml", "lib/t3pro/GUI/DatumSyncDialog.py"),
    ("lib/t3pro/GUI/Tools/PDFImport.xaml", "lib/t3pro/GUI/PDFImportDialog.py"),
    ("lib/t3pro/GUI/Tools/ManaSheets.xaml", "lib/t3pro/GUI/ManaSheetsDialog.py"),
    ("lib/t3pro/GUI/Tools/ManaViews.xaml", "lib/t3pro/GUI/ManaViewsDialog.py"),
    ("lib/t3pro/GUI/Tools/AutoDimension.xaml", "lib/t3pro/GUI/AutoDimensionDialog.py"),
    ("lib/t3pro/GUI/Tools/ManaAnno.xaml", "lib/t3pro/GUI/ManaAnnoDialog.py"),
    ("lib/t3pro/GUI/Tools/ExportManager.xaml", "lib/t3pro/GUI/BatchOutDialog.py"),
    ("lib/t3pro/GUI/Tools/AdvancedViewManager.xaml", "lib/t3pro/GUI/AdvancedViewManagerDialog.py"),
    ("lib/t3pro/GUI/Tools/AdvancedViewManagerBatchRename.xaml", "lib/t3pro/GUI/AdvancedViewManagerDialog.py"),
    ("lib/t3pro/GUI/Tools/DimText.xaml", "lib/t3pro/GUI/DimTextDialog.py"),
    ("lib/t3pro/GUI/Tools/ParameterSelector.xaml", "lib/t3pro/GUI/ParameterSelectorDialog.py"),
    ("lib/t3pro/GUI/Tools/SelectFromDict.xaml", "lib/t3pro/GUI/SelectFromDict.py"),
    ("lib/bh_GUI/Tools/T3Dialog.xaml", "lib/bh_GUI/T3Dialog.py"),
    ("lib/t3pro/GUI/Tools/T3Dialog.xaml", "lib/t3pro/GUI/T3Dialog.py"),
)


def _read(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return fh.read()


class Test2BlingTheme(unittest.TestCase):

    def test_01_theme_xml_valid_and_datagrid_contrast(self):
        self.assertTrue(os.path.isfile(THEME_PATH), "2BlingTheme.xaml missing")
        tree = ET.parse(THEME_PATH)
        root = tree.getroot()
        self.assertTrue(root.tag.endswith("ResourceDictionary"))

        src = _read(THEME_PATH)
        self.assertIn('x:Key="T3.RowSelected.Bg" Color="#E8EEF7"', src)
        self.assertIn('x:Key="T3.RowSelected.Fg" Color="#111827"', src)
        self.assertIn('SystemColors.HighlightBrushKey', src)
        self.assertIn('SystemColors.HighlightTextBrushKey', src)
        self.assertIn('SystemColors.InactiveSelectionHighlightBrushKey', src)
        self.assertIn('SystemColors.InactiveSelectionHighlightTextBrushKey', src)
        self.assertIn('Value="© 2Bling"', src)
        self.assertNotIn("T3Lab", src)

        # Ensure key DataGrid, TabControl, ScrollBar, and input styles exist
        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        keys = {
            el.attrib.get(x_ns + "Key")
            for el in root.iter()
            if el.attrib.get(x_ns + "Key")
        }
        for key in (
            "T3.Button.Primary", "T3.Button.Secondary", "T3.Button.Ghost", "T3.Button.Danger",
            "T3.TextBox", "T3.ComboBox", "T3.CheckBox", "T3.RadioButton",
            "T3.DataGrid", "T3.DataGridRow", "T3.DataGridCell", "T3.DataGridColumnHeader",
            "T3.ScrollBar.Thumb", "T3.TabItem.Hidden", "T3.Copyright",
            "T3.RowSelected.Bg", "T3.RowSelected.Fg",
        ):
            self.assertIn(key, keys, "Missing resource key in 2BlingTheme.xaml: {}".format(key))

    def test_02_sheetgen_xaml_clean_uses_theme_and_rebranded(self):
        tree = ET.parse(SHEETGEN_XAML)
        root = tree.getroot()
        src = _read(SHEETGEN_XAML)

        self.assertNotIn("T3Lab", src)
        self.assertNotIn("Copyright by T3Lab", src)
        self.assertIn("<!-- 2BlingTheme -->", src)
        # Inline style block must be gone
        self.assertNotIn('x:Key="T3.DataGridRow"', src)

        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        names = {
            el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
            for el in root.iter()
            if el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
        }
        required_names = {
            "logo_image", "lbl_subtitle",
            "btn_minimize", "btn_maximize", "btn_close",
            "nav_rooms", "nav_layout", "main_tab_control",
            "btn_select_all", "btn_select_none", "txt_search",
            "room_datagrid", "chk_all_room_datagrid", "row_is_selected_text", "room_grid_empty",
            "settings_scrollviewer", "layout_scrollviewer",
            "chk_floor_plan", "chk_ceiling_plan", "chk_elevations", "chk_sections",
            "pnl_plan_template", "pnl_rcp_template", "pnl_elev_template", "pnl_section_template",
            "cmb_plan_template", "cmb_rcp_template", "cmb_elev_template", "cmb_section_template",
            "chk_cropbox_visible", "lbl_offset", "txt_offset",
            "CombinedSheetMockup", "combined_canvas",
            "PlansSheetMockup", "plans_canvas",
            "ElevationsSheetMockup", "elevations_canvas",
            "chk_layout_on_sheet", "pnl_layout_options",
            "cmb_titleblock", "cmb_strip_side", "lbl_strip_size", "txt_strip_mm",
            "rdo_layout_combined", "rdo_layout_separate",
            "cmb_generated_sheets", "btn_open_sheet",
            "status_text", "status_count",
            "sg_progress_panel", "sg_pb", "sg_btn_pause", "sg_btn_pause_icon",
            "sg_btn_pause_label", "sg_btn_stop", "btn_create",
        }
        missing = required_names - names
        self.assertFalse(missing, "Missing x:Name(s) in SheetGen.xaml: {}".format(sorted(missing)))

    def test_03_wpf_base_theme_resolver_uses_absolute_uri(self):
        resolved_path = WPF_Base.get_theme_path()
        self.assertTrue(os.path.isabs(resolved_path))
        self.assertTrue(os.path.isfile(resolved_path))

        uri = WPF_Base.theme_file_uri(resolved_path)
        self.assertTrue(uri.startswith("file:///"), "Expected file:/// URI, got: {}".format(uri))

        sheetgen_src = _read(SHEETGEN_XAML)
        clean, _, _ = WPF_Base._sanitize_xaml(sheetgen_src)
        resolved_xaml = WPF_Base._resolve_theme_references(clean, resolved_path)
        self.assertNotIn("<!-- 2BlingTheme -->", resolved_xaml)
        self.assertIn('<ResourceDictionary Source="{}"/>'.format(uri), resolved_xaml)

        # Resolved XAML must remain valid XML
        ET.fromstring(resolved_xaml)

        # Relative Source rewriting must also yield absolute file:/// URI
        rel_sample = '<ResourceDictionary Source="../Themes/2BlingTheme.xaml"/>'
        rewritten = WPF_Base._resolve_theme_references(rel_sample, resolved_path)
        self.assertIn(uri, rewritten)

        # merge_theme helper exists and guards against duplicate merge
        self.assertTrue(callable(WPF_Base.load_theme_dictionary))
        self.assertTrue(callable(WPF_Base.merge_theme))

    def test_04_agents_md_updated(self):
        self.assertTrue(os.path.isfile(AGENTS_MD))
        md = _read(AGENTS_MD)
        self.assertIn("E:\\CAD_to_Revit_WF\\pyrevit_ext\\2Bling_tool.extension\\", md)
        self.assertIn("2BlingTheme.xaml", md)
        self.assertIn("#111827", md)
        self.assertIn("#E8EEF7", md)

    def test_05_compileall_extension(self):
        ok = compileall.compile_dir(EXT_ROOT, quiet=1, force=False)
        self.assertTrue(ok, "compileall failed on 2Bling_tool.extension")

    def test_06_all_extension_xamls_valid_themed_and_rebranded(self):
        theme_src = _read(THEME_PATH)
        theme_keys = set(re.findall(r'x:Key="([^"]+)"', theme_src))
        theme_uri = WPF_Base.theme_file_uri(THEME_PATH)
        bh_theme_path = BH_WPF_Base.get_theme_path()
        self.assertEqual(os.path.normcase(bh_theme_path), os.path.normcase(THEME_PATH))

        all_xamls = sorted(glob.glob(os.path.join(EXT_ROOT, "**", "*.xaml"), recursive=True))
        self.assertGreaterEqual(len(all_xamls), 70)

        tool_count = 0
        for path in all_xamls:
            rel = os.path.relpath(path, EXT_ROOT).replace("\\", "/")
            src = _read(path)
            # 100% valid XML
            ET.fromstring(src)
            # No legacy copyright string in any XAML file
            self.assertNotIn("Copyright by T3Lab", src, "Legacy copyright in " + rel)

            if "/GUI/Tools/" in rel or "/bh_GUI/Tools/" in rel:
                tool_count += 1
                self.assertIn("<!-- 2BlingTheme -->", src, "Missing 2BlingTheme marker in " + rel)
                self.assertNotIn("<!-- ═══ T3 STYLES", src, "Inline T3 STYLES block left in " + rel)
                self.assertNotIn('x:Key="T3.DataGridRow"', src, "Inline DataGridRow style left in " + rel)

                resolver = BH_WPF_Base if rel.startswith("lib/bh_GUI/") else WPF_Base
                resolved = resolver._resolve_theme_references(src, THEME_PATH)
                self.assertIn('<ResourceDictionary Source="{}"/>'.format(theme_uri), resolved, rel)
                ET.fromstring(resolved)

                local_keys = set(re.findall(r'x:Key="([^"]+)"', src))
                refs = set(re.findall(r'\{(?:StaticResource|DynamicResource)\s+([^}\s,]+)\}', src))
                missing = sorted(r for r in refs if r not in theme_keys and r not in local_keys)
                self.assertEqual(missing, [], "{} missing resource key(s): {}".format(rel, missing))

        self.assertEqual(tool_count, 69, "Expected 69 tool/dialog XAMLs under GUI/Tools + bh_GUI/Tools")

        # Code-built dialogs (SheetManager, etc.) must read 2BlingTheme.xaml
        sheet_text = t3_code_ui.stylesheet_text()
        ET.fromstring(sheet_text)
        self.assertIn('x:Key="T3.RowSelected.Bg" Color="#E8EEF7"', sheet_text)
        self.assertIn('x:Key="T3.RowSelected.Fg" Color="#111827"', sheet_text)

    def test_07_all_xnames_preserved_for_all_tool_dialogs(self):
        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}"
        for xaml_rel, py_rel in DIALOG_XAML_PAIRS:
            xaml_path = os.path.join(EXT_ROOT, xaml_rel.replace("/", os.sep))
            py_path = os.path.join(EXT_ROOT, py_rel.replace("/", os.sep))
            root = ET.parse(xaml_path).getroot()
            names = {
                el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
                for el in root.iter()
                if el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
            }
            self.assertIn("logo_image", names, "Missing logo_image in " + xaml_rel)

            # Skip cross-file ctrl check when one Python file owns two XAMLs
            if xaml_rel.endswith("AdvancedViewManagerBatchRename.xaml"):
                continue

            py_src = _read(py_path)
            defined_methods = set(re.findall(r"\bdef\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", py_src))
            used_attrs = set(re.findall(r"\bself\.([a-zA-Z_][a-zA-Z0-9_]*)\b", py_src))
            # Allow AdvancedViewManagerDialog to reference controls owned by its batch-rename sub-dialog
            if xaml_rel.endswith("AdvancedViewManager.xaml"):
                sub_path = os.path.join(EXT_ROOT, "lib/t3pro/GUI/Tools/AdvancedViewManagerBatchRename.xaml".replace("/", os.sep))
                sub_root = ET.parse(sub_path).getroot()
                names |= {
                    el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
                    for el in sub_root.iter()
                    if el.attrib.get(x_ns + "Name") or el.attrib.get("Name")
                }

            missing = sorted(
                a for a in used_attrs
                if a.startswith(CTRL_PREFIXES) and a not in names and a not in defined_methods
            )
            self.assertEqual(
                missing, [],
                "{} missing x:Name(s) referenced by {}: {}".format(xaml_rel, py_rel, missing),
            )

    def test_08_zero_integer_value_and_zero_bare_imports_in_extension(self):
        intval_hits = []
        bare_hits = []
        for path in sorted(glob.glob(os.path.join(EXT_ROOT, "**", "*.py"), recursive=True)):
            rel = os.path.relpath(path, EXT_ROOT).replace("\\", "/")
            src = _read(path)
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr == "IntegerValue":
                    intval_hits.append((rel, node.lineno))
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in BARE_IMPORT_ROOTS:
                            bare_hits.append((rel, node.lineno, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module and node.module.split(".")[0] in BARE_IMPORT_ROOTS:
                        bare_hits.append((rel, node.lineno, node.module))

        self.assertEqual(intval_hits, [], "Found .IntegerValue attribute access: {}".format(intval_hits))
        self.assertEqual(bare_hits, [], "Found bare internal imports: {}".format(bare_hits))


if __name__ == "__main__":
    unittest.main()
