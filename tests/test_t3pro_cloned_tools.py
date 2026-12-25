# -*- coding: utf-8 -*-
"""Static & structural verification for cloned Layout & Sheets and Dim & Anno tools:
SheetGen, CropSync, DatumSync, PDF Import, ManaSheets, ManaViews, BatchOut,
Auto Dimension, ManaAnno.
"""

import ast
import compileall
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
EXT_ROOT = os.path.join(REPO_ROOT, "pyrevit_ext", "2Bling_tool.extension")
LIB_DIR = os.path.join(EXT_ROOT, "lib")
T3PRO_DIR = os.path.join(LIB_DIR, "t3pro")
PANEL_DIR = os.path.join(EXT_ROOT, "2Bling tool.tab", "Layout & Sheets.panel")
DIM_PANEL_DIR = os.path.join(EXT_ROOT, "2Bling tool.tab", "Dim & Anno.panel")

if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

BARE_ROOTS = frozenset((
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

TOOLS = [
    ("SheetGen", PANEL_DIR, "SheetGen.pushbutton", "GUI/SheetGenDialog.py", "GUI/Tools/SheetGen.xaml"),
    ("CropSync", PANEL_DIR, "CropSync.pushbutton", "GUI/CropSyncDialog.py", "GUI/Tools/CropSync.xaml"),
    ("DatumSync", PANEL_DIR, "DatumSync.pushbutton", "GUI/DatumSyncDialog.py", "GUI/Tools/DatumSync.xaml"),
    ("PDF Import", PANEL_DIR, "PDF Import.pushbutton", "GUI/PDFImportDialog.py", "GUI/Tools/PDFImport.xaml"),
    ("ManaSheets", PANEL_DIR, "ManaSheets.pushbutton", "GUI/ManaSheetsDialog.py", "GUI/Tools/ManaSheets.xaml"),
    ("ManaViews", PANEL_DIR, "ManaViews.pushbutton", "GUI/ManaViewsDialog.py", "GUI/Tools/ManaViews.xaml"),
    ("BatchOut", PANEL_DIR, "BatchOut.pushbutton", "GUI/BatchOutDialog.py", "GUI/Tools/ExportManager.xaml"),
    ("Auto Dimension", DIM_PANEL_DIR, "Auto Dimension.pushbutton", "GUI/AutoDimensionDialog.py", "GUI/Tools/AutoDimension.xaml"),
    ("ManaAnno", DIM_PANEL_DIR, "ManaAnno.pushbutton", "GUI/ManaAnnoDialog.py", "GUI/Tools/ManaAnno.xaml"),
]

EXTRA_XAMLS = [
    ("AdvancedViewManager", "GUI/Tools/AdvancedViewManager.xaml"),
    ("AdvancedViewManagerBatchRename", "GUI/Tools/AdvancedViewManagerBatchRename.xaml"),
    ("DimText", "GUI/Tools/DimText.xaml"),
    ("ParameterSelector", "GUI/Tools/ParameterSelector.xaml"),
]

SHARED_PY = [
    "GUI/ProgressPauseMixin.py",
    "GUI/AdvancedViewManagerDialog.py",
    "GUI/DataGridColumnFilter.py",
    "GUI/DimTextDialog.py",
    "GUI/GridPendingEdits.py",
    "GUI/InputLock.py",
    "GUI/ParameterSelectorDialog.py",
    "GUI/bulk_tick.py",
    "GUI/ErrorGuard.py",
    "GUI/t3_code_ui.py",
    "Snippets/sheetgen.py",
    "Snippets/crop_sync.py",
    "Snippets/datum_sync.py",
    "Snippets/schedule_data.py",
    "Snippets/xlsx_table.py",
    "Snippets/_auto_dimension.py",
    "Snippets/_host.py",
    "Snippets/_units.py",
    "core/advanced_view_manager.py",
    "core/mana_sheets.py",
    "core/mana_views.py",
    "core/paths.py",
    "core/tool_cli.py",
    "core/view_template.py",
    "Services/__init__.py",
    "Services/batchout_executor.py",
    "Services/batchout_handler.py",
    "Services/batchout_pdf24.py",
    "Services/batchout_profiles.py",
    "Services/batchout_refs.py",
    "Services/batchout_report.py",
    "Services/sheet_export.py",
    "Services/SheetManager/__init__.py",
    "Services/SheetManager/custom_parameters_dialog.py",
    "Services/SheetManager/custom_parameters_service.py",
    "Services/SheetManager/excel_service.py",
    "Services/SheetManager/place_views_dialog.py",
    "Services/SheetManager/place_views_service.py",
    "Services/SheetManager/viewsheet_sets_dialog.py",
    "Services/SheetManager/viewsheet_sets_service.py",
    "Services/SheetManager/sheet_core/__init__.py",
    "Services/SheetManager/sheet_core/data_models.py",
    "Services/SheetManager/sheet_core/revit_service.py",
]


def _all_cloned_py_paths():
    paths = [os.path.join(panel_dir, btn, "script.py") for _, panel_dir, btn, _, _ in TOOLS]
    paths += [os.path.join(T3PRO_DIR, rel.replace("/", os.sep)) for _, _, _, rel, _ in TOOLS]
    paths += [os.path.join(T3PRO_DIR, rel.replace("/", os.sep)) for rel in SHARED_PY]
    return paths


class TestT3ProClonedTools(unittest.TestCase):

    def test_01_pushbuttons_and_assets_exist(self):
        self.assertTrue(os.path.isfile(os.path.join(PANEL_DIR, "bundle.yaml")))
        self.assertTrue(os.path.isfile(os.path.join(DIM_PANEL_DIR, "bundle.yaml")))
        for name, panel_dir, btn, dialog_rel, xaml_rel in TOOLS:
            btn_dir = os.path.join(panel_dir, btn)
            self.assertTrue(os.path.isdir(btn_dir), "Missing pushbutton dir: " + name)
            for asset in ("script.py", "bundle.yaml", "icon.png", "icon.dark.png", "icon.svg", "icon.dark.svg"):
                self.assertTrue(os.path.isfile(os.path.join(btn_dir, asset)), "Missing {} in {}".format(asset, name))
            self.assertTrue(os.path.isfile(os.path.join(T3PRO_DIR, dialog_rel.replace("/", os.sep))))
            self.assertTrue(os.path.isfile(os.path.join(T3PRO_DIR, xaml_rel.replace("/", os.sep))))

    def test_02_compileall_extension(self):
        ok = compileall.compile_dir(EXT_ROOT, quiet=1, force=False, rx=re.compile(r"__pycache__"))
        self.assertTrue(ok, "compileall failed on 2Bling_tool.extension")

    def test_03_xaml_valid_branding_and_xnames(self):
        theme_path = os.path.join(T3PRO_DIR, "GUI", "Themes", "2BlingTheme.xaml")
        theme_text = ""
        if os.path.isfile(theme_path):
            with open(theme_path, "r", encoding="utf-8") as f:
                theme_text = f.read()

        for name, _, _, dialog_rel, xaml_rel in TOOLS:
            xaml_path = os.path.join(T3PRO_DIR, xaml_rel.replace("/", os.sep))
            py_path = os.path.join(T3PRO_DIR, dialog_rel.replace("/", os.sep))
            with open(xaml_path, "r", encoding="utf-8") as f:
                xml_text = f.read()
            ET.fromstring(xml_text)

            effective_text = (xml_text + "\n" + theme_text) if "<!-- 2BlingTheme -->" in xml_text else xml_text
            self.assertIn('x:Name="logo_image"', xml_text, name + " missing logo_image")
            self.assertTrue(
                ("2Bling tool" in effective_text) or ("© 2Bling" in effective_text),
                name + " missing 2Bling branding",
            )
            self.assertNotIn("© Copyright by T3Lab", effective_text, name + " still has T3Lab copyright")
            self.assertIn('x:Key="T3.Copyright.Fg"   Color="#094471"', effective_text, name + " copyright color mismatch")

            keys = set(re.findall(r'x:Key="([^"]+)"', effective_text))
            refs = set(re.findall(r'\{(?:StaticResource|DynamicResource)\s+([^}\s,]+)\}', xml_text))
            missing_res = sorted(r for r in refs if r not in keys)
            self.assertEqual(missing_res, [], "{} missing XAML resources: {}".format(name, missing_res))

            xnames = set(re.findall(r'x:Name="([^"]+)"', xml_text))
            with open(py_path, "r", encoding="utf-8") as f:
                py_text = f.read()
            defined_methods = set(re.findall(r"\bdef\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", py_text))
            used_attrs = set(re.findall(r"\bself\.([a-zA-Z_][a-zA-Z0-9_]*)\b", py_text))
            missing_names = sorted(
                a for a in used_attrs
                if a.startswith(CTRL_PREFIXES) and a not in xnames and a not in defined_methods
            )
            self.assertEqual(missing_names, [], "{} missing x:Name controls: {}".format(name, missing_names))

        for name, xaml_rel in EXTRA_XAMLS:
            xaml_path = os.path.join(T3PRO_DIR, xaml_rel.replace("/", os.sep))
            with open(xaml_path, "r", encoding="utf-8") as f:
                xml_text = f.read()
            ET.fromstring(xml_text)
            effective_text = (xml_text + "\n" + theme_text) if "<!-- 2BlingTheme -->" in xml_text else xml_text
            self.assertIn('x:Name="logo_image"', xml_text, name + " missing logo_image")
            self.assertTrue(
                ("2Bling tool" in effective_text) or ("© 2Bling" in effective_text),
                name + " missing 2Bling branding",
            )
            self.assertNotIn("© Copyright by T3Lab", effective_text, name + " still has T3Lab copyright")
            self.assertIn('x:Key="T3.Copyright.Fg"   Color="#094471"', effective_text, name + " copyright color mismatch")
            keys = set(re.findall(r'x:Key="([^"]+)"', effective_text))
            refs = set(re.findall(r'\{(?:StaticResource|DynamicResource)\s+([^}\s,]+)\}', xml_text))
            missing_res = sorted(r for r in refs if r not in keys)
            self.assertEqual(missing_res, [], "{} missing XAML resources: {}".format(name, missing_res))

    def test_04_zero_bare_imports_and_zero_integer_value(self):
        bare_hits = []
        intval_hits = []
        unresolved = []

        for path in _all_cloned_py_paths():
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            if ".IntegerValue" in src:
                intval_hits.append(path)
            tree = ast.parse(src, filename=path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in BARE_ROOTS:
                            bare_hits.append((path, node.lineno, alias.name))
                        elif alias.name.startswith("t3pro."):
                            self._assert_t3pro_exists(path, node.lineno, alias.name, unresolved)
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        if node.module.split(".")[0] in BARE_ROOTS:
                            bare_hits.append((path, node.lineno, node.module))
                        elif node.module.startswith("t3pro."):
                            self._assert_t3pro_exists(path, node.lineno, node.module, unresolved)

        self.assertEqual(intval_hits, [], "Found .IntegerValue in: {}".format(intval_hits))
        self.assertEqual(bare_hits, [], "Found bare internal imports: {}".format(bare_hits))
        self.assertEqual(unresolved, [], "Found unresolved t3pro imports: {}".format(unresolved))

    def _assert_t3pro_exists(self, src_path, lineno, mod_name, unresolved):
        rel = mod_name[len("t3pro."):].replace(".", os.sep)
        py_file = os.path.join(T3PRO_DIR, rel + ".py")
        pkg_init = os.path.join(T3PRO_DIR, rel, "__init__.py")
        if not (os.path.isfile(py_file) or os.path.isfile(pkg_init)):
            unresolved.append((src_path, lineno, mod_name))

    def test_05_clr_namespace_t3pro_prefix(self):
        from t3pro.Snippets import _compat
        ns = _compat.clr_namespace("LayoutTest")
        self.assertTrue(ns.startswith("T3Pro.LayoutTest_"), "Unexpected clr_namespace: " + ns)

    def test_06_panel_layout_stylesheet_and_pure_local(self):
        panel_bundles = {}
        for panel_dir in (PANEL_DIR, DIM_PANEL_DIR):
            with open(os.path.join(panel_dir, "bundle.yaml"), "r", encoding="utf-8") as f:
                panel_bundles[panel_dir] = f.read()
        for tool_name, panel_dir, _, _, _ in TOOLS:
            self.assertIn("- " + tool_name, panel_bundles[panel_dir], "Panel bundle.yaml missing " + tool_name)

        from t3pro.GUI import t3_code_ui
        sheet = t3_code_ui.stylesheet_text()
        ET.fromstring(sheet)
        self.assertIn('x:Key="T3.Button.Primary"', sheet)
        self.assertIn('x:Key="T3.TextMuted"', sheet)

        forbidden = (
            "T3LabAssistant", "MCPControl", "ai_bridge",
            "btn_txt_ai_qa", "ai_mode_badge", "run_ai_async",
        )
        for rel in (
            "GUI/ManaSheetsDialog.py",
            "GUI/ManaViewsDialog.py",
            "GUI/AutoDimensionDialog.py",
            "GUI/ManaAnnoDialog.py",
            "GUI/BatchOutDialog.py",
            "GUI/Tools/ManaSheets.xaml",
            "GUI/Tools/ManaViews.xaml",
            "GUI/Tools/AutoDimension.xaml",
            "GUI/Tools/ManaAnno.xaml",
            "GUI/Tools/ExportManager.xaml",
            "GUI/Tools/ParameterSelector.xaml",
        ):
            with open(os.path.join(T3PRO_DIR, rel.replace("/", os.sep)), "r", encoding="utf-8") as f:
                txt = f.read()
            for token in forbidden:
                self.assertNotIn(token, txt, "{} should be pure local (found {})".format(rel, token))

        batchout_forbidden = ("SmartAPIAdapter", "RevitAPILearner", "T3LabAI", "from t3pro.Intelligence.api_learner", "import api_learner")
        for rel in (
            "GUI/BatchOutDialog.py",
            "GUI/ErrorGuard.py",
            "Services/batchout_executor.py",
            "Services/batchout_handler.py",
            "Services/batchout_pdf24.py",
            "Services/batchout_profiles.py",
            "Services/batchout_refs.py",
            "Services/batchout_report.py",
            "Services/sheet_export.py",
            "core/paths.py",
        ):
            with open(os.path.join(T3PRO_DIR, rel.replace("/", os.sep)), "r", encoding="utf-8") as f:
                txt = f.read()
            for token in batchout_forbidden:
                self.assertNotIn(token, txt, "{} should not reference {} (local-only)".format(rel, token))

        from t3pro.core import paths as t3_paths
        from t3pro.Services import batchout_pdf24, sheet_export
        for label, resolved in (
            ("settings_dir", t3_paths.settings_dir()),
            ("pdf24_state_dir", batchout_pdf24._state_dir()),
            ("PROFILES_FOLDER", sheet_export.PROFILES_FOLDER),
        ):
            self.assertIn("2Bling", resolved, "{} should live under 2Bling: {}".format(label, resolved))
            self.assertNotIn("T3LabAI", resolved, "{} must not use T3LabAI: {}".format(label, resolved))
            self.assertNotIn("T3Lab_BatchOut_Profiles", resolved, "{} must not use legacy T3Lab folder: {}".format(label, resolved))


if __name__ == "__main__":
    unittest.main()
