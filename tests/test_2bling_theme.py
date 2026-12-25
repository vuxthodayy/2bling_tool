# -*- coding: utf-8 -*-
"""Verification tests for shared 2BlingTheme.xaml, WPF_Base loader, and SheetGen.xaml."""

import compileall
import os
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

from t3pro.GUI import WPF_Base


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
            "chk_floor_plan", "chk_ceiling_plan", "chk_elevations",
            "cmb_plan_template", "cmb_rcp_template", "cmb_elev_template",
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


if __name__ == "__main__":
    unittest.main()
