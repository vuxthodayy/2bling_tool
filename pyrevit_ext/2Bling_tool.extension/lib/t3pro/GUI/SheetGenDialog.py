#! python3
# -*- coding: utf-8 -*-
"""
Create Room Plan

Create Plan Views from Room List with WPF UI.

Author: Tran Tien Thanh
Mail: trantienthanh909@gmail.com
Linkedin: linkedin.com/in/sunarch7899/
"""

__author__  = "Tran Tien Thanh"
__title__   = "Create Plan Views"

# ╦╔╦╗╔═╗╔═╗╦═╗╔╦╗╔═╗
# ║║║║╠═╝║ ║╠╦╝ ║ ╚═╗
# ╩╩ ╩╩  ╚═╝╩╚═ ╩ ╚═╝ IMPORTS
# ==================================================
import os
import sys
# ─── CPython 3 & lib bootstrap ────────────────────────────────────────────────
# CPython engine paths are injected by lib/_cpython_bootstrap.py below;
# it discovers the engine whatever the pyRevit clone is called.

_cur = os.path.dirname(os.path.abspath(__file__))
while _cur and not os.path.exists(os.path.join(_cur, 'lib')):
    _parent = os.path.dirname(_cur)
    if _parent == _cur:
        break
    _cur = _parent
_lib_dir = os.path.join(_cur, 'lib')
if os.path.exists(_lib_dir) and _lib_dir not in sys.path:
    sys.path.insert(0, _lib_dir)

try:
    import t3pro._cpython_bootstrap as _cpython_bootstrap
    _cpython_bootstrap.init_cpython_paths()
except Exception:
    pass
# ──────────────────────────────────────────────────────────────────────────────
import clr
import re
import math
import json

clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

from System import Action, TimeSpan
from System.Windows import (
    WindowState, Visibility, Thickness, CornerRadius,
    HorizontalAlignment, VerticalAlignment, FontWeights,
    GridLength, GridUnitType, Point, LogicalTreeHelper,
)
from System.Windows.Controls import Border, Grid, TextBlock, Canvas, DataGridRow, CheckBox, TextBox
from System.Windows.Input import Keyboard, Key, ModifierKeys, MouseButton, Cursors
from System.Windows.Media import (
    SolidColorBrush, Color, VisualTreeHelper, Visual, DoubleCollection, PointCollection,
)
from System.Windows.Shapes import Line, Rectangle, Ellipse, Polygon, Polyline
from System.Windows.Threading import DispatcherPriority, DispatcherTimer

from pyrevit import revit, DB, forms, script
from Autodesk.Revit.DB import (
    Transaction,
    View,
    FilteredElementCollector,
    BuiltInCategory,
    ViewType,
    ViewPlan,
    ViewSheet,
    SpatialElementBoundaryOptions,
    SpatialElementBoundaryLocation,
)
from Autodesk.Revit.UI import TaskDialog
from t3pro.GUI.WPF_Base import T3WPFWindow, to_items_source
# Crop offset = model length (project unit); header strip = paper size (mm
# in a metric project, inches in an imperial one). Read per window.
from t3pro.Snippets._compat import eid_value, get_log_path
from t3pro.Snippets._units import project_length_unit, paper_unit, MILLIMETERS
from t3pro.Snippets import sheetgen as sg     # the Revit side, shared with generate_room_views
from t3pro.Snippets._sheetgen_preview import (
    RoomPreviewConfig,
    CanvasViewport,
    flip_section,
    resolve_z_bounds,
    compute_elevation_2d_geometry,
    section_2d_geometry,
    snap_orthogonal,
    elevation_marker_ui_positions,
    hit_test_preview,
    ELEV_DIRS,
    MM_PER_FT,
)
from t3pro.Snippets._sheetgen_layout import (
    DEFAULT_MARGIN_MM,
    DEFAULT_GAP_MM,
    OVERFLOW_AUTO_SPLIT,
    OVERFLOW_WARN_SCALE,
    ManualLayoutStore,
    pack_views_on_sheets,
    align_items,
    distribute_items,
    snap_moving_rect,
    reset_manual_layout,
    safe_view_scale,
)

# ╦  ╦╔═╗╦═╗╦╔═╗╔╗ ╦  ╔═╗╔═╗
# ╚╗╔╝╠═╣╠╦╝║╠═╣╠╩╗║  ║╣ ╚═╗
#  ╚╝ ╩ ╩╩╚═╩╩ ╩╚═╝╩═╝╚═╝╚═╝ VARIABLES
# ==================================================
logger        = script.get_logger()
# CPython has no ScriptOutput.GetDefault; safe_output()
# returns a no-op window instead of killing the tool.
try:
    from t3pro._cpython_bootstrap import safe_output
    output = safe_output()
except Exception:
    output = script.get_output()
# `revit.doc` / `revit.uidoc` RAISE AttributeError (not return None) when no
# UIDocument is active. At module scope that kills the import outright, so the
# tool dies before it can explain itself. Resolve defensively and let the entry
# point report the real problem.
try:
    uidoc = revit.uidoc
except Exception:
    uidoc = None
try:
    doc = revit.doc
except Exception:
    doc = None
# Read from the Application, not the document: `revit.doc` is None when this
# tool is launched from the Assistant pane or with no project open, and the
# old `int(revit.doc.Application.VersionNumber)` raised at IMPORT time
# ('NoneType' object has no attribute 'Application') so the window never opened.
from t3pro.Snippets._host import get_revit_version
REVIT_VERSION = get_revit_version()

SCRIPT_DIR = os.path.dirname(__file__)
EXT_DIR    = os.path.dirname(os.path.dirname(SCRIPT_DIR))
lib_dir    = os.path.join(EXT_DIR, 'lib')
if lib_dir not in sys.path:
    sys.path.insert(0, lib_dir)

XAML_FILE  = os.path.join(os.path.dirname(__file__), 'Tools', 'SheetGen.xaml')

# Defaults the tool has always used, in mm: 1 m of model space around the
# room, a 70 mm title-block header strip on paper.
DEFAULT_OFFSET_MM = 1000.0
DEFAULT_STRIP_MM  = 70.0

# ╔═╗╦  ╔═╗╔═╗╔═╗╔═╗╔═╗
# ║  ║  ╠═╣╚═╗╚═╗║╣ ╚═╗
# ╚═╝╩═╝╩ ╩╚═╝╚═╝╚═╝╚═╝ CLASSES
# ==================================================

class RoomItem(object):
    """Represents a room item in the DataGrid."""
    def __init__(self, room_element, existing_plan_names=None):
        self.Element = room_element
        self.RoomId = eid_value(room_element.Id)
        self.IsSelected = False
        p_num = room_element.get_Parameter(DB.BuiltInParameter.ROOM_NUMBER)
        self.Number = p_num.AsString() if p_num else ""
        p_name = room_element.get_Parameter(DB.BuiltInParameter.ROOM_NAME)
        self.Name = p_name.AsString() if p_name else ""

        type_param = room_element.LookupParameter("Room Type")
        self.RoomType = type_param.AsString() if type_param else ""

        try:
            level = doc.GetElement(room_element.LevelId)
            self.Level = level.Name if level else ""
        except Exception:
            self.Level = ""

        # Count floor plans matching this room number suffix (#Number)
        search_suffix = "(#{})".format(self.Number)
        if existing_plan_names:
            self.FloorPlanCount = sum(1 for name in existing_plan_names if search_suffix in name)
        else:
            self.FloorPlanCount = 0

        # Preview cuts summary shown in DataGrid CUTS column
        self.CutsSummary = u"\u2014"

        # Quantity to generate
        self.GenQty = 1

        # Pre-indexed lowercase search blob (zero Revit API calls during filtering)
        self._search_blob = " ".join(
            str(part).lower()
            for part in (self.Number, self.Name, self.RoomType, self.Level)
            if part
        )


class CreateRoomPlanWindow(T3WPFWindow):
    """WPF window for creating plan views from rooms."""

    WIRE_TEMPLATED_CLICKS = True
    CLOSE_ON_ESCAPE = False

    # ProgressPauseMixin — SheetGen.xaml footer progress panel
    PP_PANEL      = "sg_progress_panel"
    PP_BAR        = "sg_pb"
    PP_PAUSE      = "sg_btn_pause"
    PP_STOP       = "sg_btn_stop"
    PP_PAUSE_ICON = "sg_btn_pause_icon"
    PP_PAUSE_TEXT = "sg_btn_pause_label"
    PP_STATUS     = "status_text"
    PP_STOP_MSG   = u"Stopping… finishing current room"

    def __init__(self, doc_param=None, uidoc_param=None):
        global doc, uidoc
        if doc_param:
            doc = doc_param
        if uidoc_param:
            uidoc = uidoc_param
        self._initializing = True
        self._filtering_rooms = False
        self._search_timer = None
        T3WPFWindow.__init__(self, XAML_FILE)
        self._all_rooms = []
        self._first_sheet = None
        self._generated_sheets = []
        self._tb_size_cache = {}  # titleblock type id -> (w, h) feet
        self._preview_configs = {}
        self._plan_geom_cache = {}
        self._preview_room = None
        self._preview_viewport = CanvasViewport(500.0, 320.0)
        self._preview_open = False
        self._section_draw_mode = False
        self._drag_state = None
        self._hover_target = None
        self._pan_state = None
        self._temp_section_pts = None
        self._manual_layouts = ManualLayoutStore()
        self._mockup_plan = None
        self._mockup_page = 0
        self._mockup_selected_keys = set()
        self._mockup_canvas_meta = {}
        self._mockup_drag = None
        self._load_rooms()
        self._load_view_templates()
        self._load_plan_type_options()
        self._load_title_blocks()
        self.cmb_strip_side.SelectedIndex = 0  # default: right (vertical) strip
        if getattr(self, 'cmb_overflow_mode', None) is not None:
            self.cmb_overflow_mode.SelectedIndex = 0  # default: Auto-Split
        self._unit = project_length_unit(doc)
        self._paper = paper_unit(self._unit)
        self._apply_units()
        self._wire_preview_events()
        self._init_search_timer()
        try:
            self.Closing += self._on_window_closing
        except Exception as ex:
            self._log_sheetgen_error(ex)
        self._sync_template_panels()
        self._sync_all_cuts_summaries()
        self._update_status()
        self._update_mockup()
        self._initializing = False

    def _wire_preview_events(self):
        """Attach preview & plan-type triggers directly in Python so XAML regex
        wiring cannot silently drop them on .NET 8 pythonnet."""
        pairs = (
            (getattr(self, 'room_datagrid', None), 'SelectionChanged', self.room_selection_changed),
            (getattr(self, 'room_datagrid', None), 'PreviewMouseLeftButtonDown', self.room_row_clicked),
            (getattr(self, 'room_preview_canvas', None), 'SizeChanged', self.preview_size_changed),
            (getattr(self, 'btn_toggle_preview', None), 'Click', self.toggle_preview_clicked),
        )
        for ctrl, evt_name, handler in pairs:
            if ctrl is None:
                continue
            try:
                if evt_name == 'SelectionChanged':
                    ctrl.SelectionChanged += handler
                elif evt_name == 'PreviewMouseLeftButtonDown':
                    ctrl.PreviewMouseLeftButtonDown += handler
                elif evt_name == 'SizeChanged':
                    ctrl.SizeChanged += handler
                elif evt_name == 'Click':
                    ctrl.Click += handler
            except Exception as ex:
                self._report_preview_error("wire {}".format(evt_name), ex)

        # Inline plan-type checkboxes (sync templates, preview, CUTS, mockup)
        for chk_name in ('chk_floor_plan', 'chk_ceiling_plan', 'chk_elevations', 'chk_sections'):
            chk = getattr(self, chk_name, None) or self.FindName(chk_name)
            if chk is None:
                continue
            try:
                chk.Checked += self.plan_type_changed
                chk.Unchecked += self.plan_type_changed
            except Exception as ex:
                self._report_preview_error("wire {}".format(chk_name), ex)

        # Show Crop Box checkbox (live redraw & hit-test toggle)
        chk_crop = getattr(self, 'chk_cropbox_visible', None) or self.FindName('chk_cropbox_visible')
        if chk_crop is not None:
            try:
                chk_crop.Checked += self.cropbox_visible_changed
                chk_crop.Unchecked += self.cropbox_visible_changed
            except Exception as ex:
                self._report_preview_error("wire chk_cropbox_visible", ex)

    def _is_checked(self, ctrl_name):
        ctrl = getattr(self, ctrl_name, None) or self.FindName(ctrl_name)
        return bool(getattr(ctrl, 'IsChecked', False)) if ctrl is not None else False

    def _should_show_crop_box(self):
        return (
            (self._is_checked('chk_floor_plan') or self._is_checked('chk_ceiling_plan'))
            and self._is_checked('chk_cropbox_visible')
        )

    def _sync_template_panels(self):
        """Show inline View Template ComboBox only when its plan-type CheckBox is checked."""
        mapping = (
            ('chk_floor_plan', 'pnl_plan_template'),
            ('chk_ceiling_plan', 'pnl_rcp_template'),
            ('chk_elevations', 'pnl_elev_template'),
            ('chk_sections', 'pnl_section_template'),
        )
        for chk_name, pnl_name in mapping:
            pnl = getattr(self, pnl_name, None) or self.FindName(pnl_name)
            if pnl is None:
                continue
            pnl.Visibility = Visibility.Visible if self._is_checked(chk_name) else Visibility.Collapsed

    def _compute_cuts_summary(self, room_item):
        show_elev = self._is_checked('chk_elevations')
        show_sec = self._is_checked('chk_sections')
        cfg = self._preview_configs.get(room_item.RoomId)
        if cfg is not None:
            return cfg.cuts_summary(show_elevations=show_elev, show_sections=show_sec)
        if show_elev:
            return "4E"
        return u"\u2014"

    def _sync_all_cuts_summaries(self):
        if not hasattr(self, '_all_rooms'):
            return
        for item in self._all_rooms:
            item.CutsSummary = self._compute_cuts_summary(item)
        try:
            self.room_datagrid.Items.Refresh()
        except Exception as ex:
            self._log_sheetgen_error(ex)

    def plan_type_changed(self, sender, e):
        """Sync inline template visibility, default section, preview, CUTS, and mockup."""
        if getattr(self, '_initializing', False):
            return
        self._sync_template_panels()
        if self._is_checked('chk_sections') and self._preview_room is not None:
            cfg, _geom = self._ensure_preview_config(self._preview_room)
            if not cfg.sections:
                cfg.ensure_default_section()
        self._sync_all_cuts_summaries()
        if self._preview_open:
            self._redraw_room_preview()
        self._update_mockup()

    def cropbox_visible_changed(self, sender, e):
        """Immediately show/hide the orange Crop Box on the preview canvas."""
        if getattr(self, '_initializing', False):
            return
        if self._preview_open:
            self._redraw_room_preview()

    def _apply_units(self):
        """Unit labels + defaults: crop offset in the project unit, header
        strip / margin / view gap in the paper unit. Runs after the data loads
        because setting the text boxes fires their TextChanged (mockup redraw)."""
        self.lbl_offset.Text = self._unit.label("OFFSET")
        self.txt_offset.Text = self._unit.default_text(DEFAULT_OFFSET_MM)
        self.lbl_top_offset.Text = self._unit.label("TOP OFFSET")
        self.lbl_bottom_offset.Text = self._unit.label("BOTTOM OFFSET")
        self.lbl_strip_size.Text = self._paper.label("HEADER SIZE")
        self.txt_strip_mm.Text = self._paper.default_text(DEFAULT_STRIP_MM)
        if getattr(self, 'lbl_sheet_margin', None) is not None:
            self.lbl_sheet_margin.Text = self._paper.label("MARGIN")
        if getattr(self, 'txt_sheet_margin_mm', None) is not None:
            self.txt_sheet_margin_mm.Text = self._paper.default_text(DEFAULT_MARGIN_MM)
        if getattr(self, 'lbl_view_gap', None) is not None:
            self.lbl_view_gap.Text = self._paper.label("VIEW GAP")
        if getattr(self, 'txt_view_gap_mm', None) is not None:
            self.txt_view_gap_mm.Text = self._paper.default_text(DEFAULT_GAP_MM)


    # ── Data loading ──────────────────────────────────
    def _load_rooms(self):
        """Collect all placed rooms from the document."""
        room_elements = FilteredElementCollector(doc) \
            .OfCategory(BuiltInCategory.OST_Rooms) \
            .ToElements()

        # Collect names of all existing floor plans in the document
        view_elements = FilteredElementCollector(doc) \
            .OfClass(ViewPlan) \
            .WhereElementIsNotElementType() \
            .ToElements()
        
        existing_plan_names = [
            v.Name for v in view_elements
            if not v.IsTemplate and v.ViewType == ViewType.FloorPlan
        ]

        self._all_rooms = []
        for r in room_elements:
            # Skip unplaced rooms (area == 0 or no location)
            try:
                if r.Location is None:
                    continue
            except Exception:
                continue
            self._all_rooms.append(RoomItem(r, existing_plan_names))

        # Sort by number
        self._all_rooms.sort(key=lambda x: x.Number)
        self.room_datagrid.ItemsSource = to_items_source(self._all_rooms)
        if self._all_rooms:
            self.room_datagrid.SelectedItem = self._all_rooms[0]

    def _load_view_templates(self):
        """Floor Plan / Ceiling Plan / Elevation / Section templates into combo boxes."""
        maps = sg.template_maps(doc)
        self._plan_template_map = maps['floor']
        self._rcp_template_map = maps['ceiling']
        self._elev_template_map = maps['elevation']
        self._section_template_map = maps.get('section', {})
        for combo, mapping in ((self.cmb_plan_template, self._plan_template_map),
                               (self.cmb_rcp_template, self._rcp_template_map),
                               (self.cmb_elev_template, self._elev_template_map),
                               (self.cmb_section_template, self._section_template_map)):
            combo.Items.Clear()
            combo.Items.Add("<None>")
            for name in sorted(mapping):
                combo.Items.Add(name)
            combo.SelectedIndex = 0

    def _load_plan_type_options(self):
        """Floor Plan / Ceiling Plan / Elevation / Section view family types."""
        (self._floor_plan_type_id, self._ceiling_plan_type_id,
         self._elevation_type_id) = sg.find_view_types(doc)
        self._section_type_id = sg.find_section_type(doc)

    def _load_title_blocks(self):
        """Load all title block types into cmb_titleblock."""
        self._titleblock_map = sg.titleblock_map(doc)  # display_name -> ElementId

        for name in sorted(self._titleblock_map.keys()):
            self.cmb_titleblock.Items.Add(name)
        if self._titleblock_map:
            self.cmb_titleblock.SelectedIndex = 0
        else:
            self.chk_layout_on_sheet.IsEnabled = False
            self.chk_layout_on_sheet.ToolTip = "No title blocks found in project"

    # ── Helpers ───────────────────────────────────────
    def _get_selected_rooms(self):
        """Return list of RoomItems that are checked."""
        return [r for r in self._all_rooms if r.IsSelected]

    def _update_status(self):
        """Update status bar text."""
        selected = len(self._get_selected_rooms())
        total = len(self._all_rooms)
        self.status_count.Text = "{} rooms".format(total)
        if selected > 0:
            self.status_text.Text = "{} room(s) selected".format(selected)
        else:
            self.status_text.Text = "Ready"

    def _get_offset(self):
        """Crop offset typed in the project unit (or with a unit: 1 m,
        3'-0\") → feet. Unreadable text falls back to the 1 m default
        (Create validates it first and says what is wrong)."""
        try:
            return self._unit.parse(self.txt_offset.Text)
        except (ValueError, TypeError, AttributeError):
            return MILLIMETERS.to_feet(DEFAULT_OFFSET_MM)

    # ── Window chrome handlers ────────────────────────
    def minimize_button_clicked(self, sender, e):
        self.WindowState = WindowState.Minimized

    def maximize_button_clicked(self, sender, e):
        if self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
            self.btn_maximize.ToolTip = "Maximize"
        else:
            self.WindowState = WindowState.Maximized
            self.btn_maximize.ToolTip = "Restore"

    def close_button_clicked(self, sender, e):
        self.Close()

    def nav_toggle_clicked(self, sender, e):
        """Handle sidebar toggle button clicks mutually exclusively, switch tabs, and update title subtitle."""
        try:
            # Set clicked button to checked, and all others to unchecked
            is_rooms = (sender.Name == "nav_rooms")
            self.nav_rooms.IsChecked = is_rooms
            self.nav_layout.IsChecked = not is_rooms

            # Switch TabControl index
            if is_rooms:
                self.main_tab_control.SelectedIndex = 0
                self.lbl_subtitle.Text = "Generate plan views from selected rooms"
            else:
                self.main_tab_control.SelectedIndex = 1
                self.lbl_subtitle.Text = "Configure sheet layout and preview viewport placement"
                self._update_mockup()
        except Exception as ex:
            logger.error("Navigation click error: {}".format(ex))

    # ── Layout / Preview handlers ─────────────────────
    def layout_toggle_changed(self, sender, e):
        """Enable/disable layout sub-options based on toggle."""
        enabled = bool(self.chk_layout_on_sheet.IsChecked)
        self.pnl_layout_options.IsEnabled = enabled
        self.pnl_layout_options.Opacity = 1.0 if enabled else 0.45

    def _report_preview_error(self, context, ex):
        """Log full preview traceback to sheetgen_errors.log and show brief status."""
        self._log_sheetgen_error(ex)
        logger.error("SheetGen preview error ({}): {}".format(context, ex))
        try:
            st = getattr(self, 'status_text', None)
            if st is not None:
                st.Text = "Preview error ({}) — see sheetgen_errors.log".format(context)
        except Exception:
            pass

    def _get_preview_rows(self):
        """Resolve the 3 split-grid RowDefinitions (attribute, FindName, or index fallback)."""
        grid = getattr(self, 'rooms_split_grid', None) or self.FindName('rooms_split_grid')
        defs = list(grid.RowDefinitions) if grid is not None and hasattr(grid, 'RowDefinitions') else []
        def _pick(name, idx):
            el = getattr(self, name, None) or self.FindName(name)
            if el is None and idx < len(defs):
                el = defs[idx]
            return el
        return (
            _pick('row_room_grid', 0),
            _pick('row_preview_splitter', 1),
            _pick('row_room_preview', 2),
        )

    def _expand_preview_panel(self):
        """Make the preview panel, splitter, and RowDefinitions visible immediately."""
        row_grid, row_split, row_prev = self._get_preview_rows()
        if row_grid is not None:
            row_grid.Height = GridLength(0.9, GridUnitType.Star)
        if row_split is not None:
            row_split.Height = GridLength(6.0)
        if row_prev is not None:
            row_prev.MinHeight = 260.0
            row_prev.Height = GridLength(1.3, GridUnitType.Star)
        splitter = getattr(self, 'preview_splitter', None) or self.FindName('preview_splitter')
        if splitter is not None:
            splitter.Visibility = Visibility.Visible
        panel = getattr(self, 'room_preview_panel', None) or self.FindName('room_preview_panel')
        if panel is not None:
            panel.Visibility = Visibility.Visible
        self._preview_open = True

    def _schedule_preview_redraw(self):
        """Defer viewport fit + redraw until WPF assigns real Canvas dimensions."""
        try:
            disp = getattr(self, 'Dispatcher', None)
            if disp is None:
                return
            disp.BeginInvoke(DispatcherPriority.Loaded, Action(self._deferred_preview_redraw))
        except Exception as ex:
            self._report_preview_error("schedule redraw", ex)

    def _deferred_preview_redraw(self):
        if not self._preview_open or self._preview_room is None:
            return
        try:
            canvas = getattr(self, 'room_preview_canvas', None)
            cw = float(getattr(canvas, 'ActualWidth', 0.0) or 0.0)
            ch = float(getattr(canvas, 'ActualHeight', 0.0) or 0.0)
            if cw <= 10.0 or ch <= 10.0:
                return
            cfg, _geom = self._ensure_preview_config(self._preview_room)
            self._fit_preview_viewport(cfg)
            self._redraw_room_preview()
        except Exception as ex:
            self._report_preview_error("deferred redraw", ex)

    def toggle_preview_clicked(self, sender, e):
        """Toolbar button: toggle interactive 2D room preview on/off."""
        try:
            if self._preview_open:
                self._collapse_preview_panel()
                return
            target = self._get_preview_room()
            if target is None:
                self.status_text.Text = "No rooms available to preview"
                return
            self.room_datagrid.SelectedItem = target
            self._open_preview_for_room(target)
        except Exception as ex:
            self._report_preview_error("toggle preview", ex)

    def room_selection_changed(self, sender, e):
        """Handle selected room change to open/update the interactive preview."""
        if getattr(self, '_filtering_rooms', False):
            return
        self._update_status()
        if hasattr(self, '_mockup_selected_keys'):
            self._mockup_selected_keys.clear()
        self._mockup_page = 0
        if not getattr(self, '_initializing', False):
            item = getattr(self.room_datagrid, 'SelectedItem', None)
            if item is not None:
                self._open_preview_for_room(item)
        self._update_mockup()

    def room_row_checkbox_clicked(self, sender, e):
        """Sync model when clicking directly on a row CheckBox and open Preview."""
        try:
            data_item = getattr(sender, 'DataContext', None)
            if data_item is not None and hasattr(data_item, 'IsSelected'):
                data_item.IsSelected = bool(sender.IsChecked)
                self.room_datagrid.Items.Refresh()
                self._update_status()
                self._update_mockup()
                self.sync_header_checkbox(
                    self.FindName("chk_all_room_datagrid"), self.room_datagrid, "IsSelected")
                if not getattr(self, '_initializing', False):
                    self._open_preview_for_room(data_item)
        except Exception as ex:
            self._report_preview_error("checkbox click", ex)

    def room_row_clicked(self, sender, e):
        """Clicking a row (or its CheckBox) opens the interactive 2D preview.

        Walks both visual and logical parents so ContentElements (e.g. Run
        inside DataGridTextColumn) never throw. Editable TextBoxes pass through.
        """
        try:
            row = None
            in_checkbox = False
            in_textbox = False
            element = e.OriginalSource
            while element is not None:
                if isinstance(element, TextBox):
                    in_textbox = True
                elif isinstance(element, CheckBox):
                    in_checkbox = True
                if isinstance(element, DataGridRow):
                    row = element
                    break
                parent = None
                if isinstance(element, Visual):
                    parent = VisualTreeHelper.GetParent(element)
                if parent is None:
                    parent = LogicalTreeHelper.GetParent(element)
                element = parent

            if in_textbox or row is None or row.Item is None:
                return
            data_item = row.Item
            if not in_checkbox:
                row.IsSelected = True
                self.room_datagrid.SelectedItem = data_item
            if not getattr(self, '_initializing', False):
                self._open_preview_for_room(data_item)
        except Exception as ex:
            self._report_preview_error("row click", ex)

    def mockup_setting_changed(self, sender, e):
        """Handle view checkbox or ComboBox changes to redraw mockup."""
        self._update_mockup()

    def offset_changed(self, sender, e):
        """Handle offset textbox text changes to sync preview defaults and mockup."""
        if getattr(self, '_initializing', False) or not hasattr(self, '_preview_configs'):
            return
        off = self._get_offset()
        for cfg in self._preview_configs.values():
            cfg.sync_default_offset(off)
        if self._preview_open:
            self._redraw_room_preview()
        self._update_mockup()

    # ── Interactive 2D Room Preview ───────────────────
    def _fallback_room_geometry(self, room_item):
        """Minimal room bbox + marker center fallback when full extraction fails."""
        rid = getattr(room_item, 'RoomId', -1)
        room_bbox = (0.0, 0.0, 15.0, 12.0)
        room_z = (0.0, sg.DEFAULT_ELEV_HEIGHT_FT)
        try:
            el = getattr(room_item, 'Element', None)
            bb = el.get_BoundingBox(None) if el is not None else None
            if bb is not None:
                x0, y0, z0 = float(bb.Min.X), float(bb.Min.Y), float(bb.Min.Z)
                x1, y1, z1 = float(bb.Max.X), float(bb.Max.Y), float(bb.Max.Z)
                if x1 < x0:
                    x0, x1 = x1, x0
                if y1 < y0:
                    y0, y1 = y1, y0
                if z1 <= z0:
                    z1 = z0 + sg.DEFAULT_ELEV_HEIGHT_FT
                if x1 > x0 and y1 > y0:
                    room_bbox = (x0, y0, x1, y1)
                    room_z = (z0, z1)
        except Exception as ex:
            self._log_sheetgen_error(ex)
        return {
            'room_id': rid,
            'room_bbox': room_bbox,
            'room_z': room_z,
            'marker_center': ((room_bbox[0] + room_bbox[2]) * 0.5,
                              (room_bbox[1] + room_bbox[3]) * 0.5),
            'room_loops': [],
            'walls': [],
            'doors': [],
            'windows': [],
            'columns': [],
        }

    def _ensure_preview_config(self, room_item):
        """Lazily build and cache RoomPreviewConfig + architectural plan geometry."""
        rid = room_item.RoomId
        off = self._get_offset()
        try:
            geom = sg.extract_room_plan_geometry(doc, room_item.Element, off, self._plan_geom_cache)
            if geom.get('warnings'):
                for w in geom['warnings']:
                    self._log_sheetgen_error(RuntimeError("Room {} preview warning: {}".format(rid, w)))
        except Exception as ex:
            self._report_preview_error("extract geometry", ex)
            geom = self._fallback_room_geometry(room_item)
        cfg = self._preview_configs.get(rid)
        if cfg is None:
            cfg = RoomPreviewConfig(
                rid,
                geom['room_bbox'],
                offset_ft=off,
                room_z=geom['room_z'],
                marker_center=geom['marker_center'],
            )
            self._preview_configs[rid] = cfg
        room_item.CutsSummary = cfg.cuts_summary(
            show_elevations=self._is_checked('chk_elevations'),
            show_sections=self._is_checked('chk_sections'),
        )
        return cfg, geom

    def _sync_cuts_summary(self, room_item):
        if room_item is None:
            return
        cfg = self._preview_configs.get(room_item.RoomId)
        if cfg is not None:
            room_item.CutsSummary = cfg.cuts_summary(
                show_elevations=self._is_checked('chk_elevations'),
                show_sections=self._is_checked('chk_sections'),
            )
            try:
                self.room_datagrid.Items.Refresh()
            except Exception as ex:
                self._log_sheetgen_error(ex)

    def _fit_preview_viewport(self, cfg):
        """Fit viewport to the room crop rect expanded slightly for far-clip lines."""
        cw = float(getattr(self.room_preview_canvas, 'ActualWidth', 0.0) or 0.0)
        ch = float(getattr(self.room_preview_canvas, 'ActualHeight', 0.0) or 0.0)
        if cw > 20.0 and ch > 20.0:
            self._preview_viewport.canvas_w = cw
            self._preview_viewport.canvas_h = ch
        x0, y0, x1, y1 = cfg.crop_rect
        pad_x = max((x1 - x0) * 0.18, 2.0)
        pad_y = max((y1 - y0) * 0.18, 2.0)
        self._preview_viewport.fit_to_rect(x0 - pad_x, y0 - pad_y, x1 + pad_x, y1 + pad_y, padding_px=28.0)

    def _update_preview_header(self, room_item, cfg):
        lvl = " ({})".format(room_item.Level) if room_item.Level else ""
        self.lbl_preview_room.Text = "#{} - {}{}".format(
            room_item.Number, room_item.Name, lvl)

    def _open_preview_for_room(self, room_item):
        """Expand the preview panel FIRST, then load geometry and render ``room_item``."""
        if getattr(self, '_filtering_rooms', False) or room_item is None:
            return
        self._preview_room = room_item
        try:
            self._expand_preview_panel()
            try:
                self.room_datagrid.ScrollIntoView(room_item)
            except Exception as ex:
                self._log_sheetgen_error(ex)
        except Exception as ex:
            self._report_preview_error("expand panel", ex)
            return

        try:
            cfg, _geom = self._ensure_preview_config(room_item)
            if self._is_checked('chk_sections') and not cfg.sections:
                cfg.ensure_default_section()
                self._sync_cuts_summary(room_item)
            self._update_preview_header(room_item, cfg)
            canvas = getattr(self, 'room_preview_canvas', None)
            cw = float(getattr(canvas, 'ActualWidth', 0.0) or 0.0)
            ch = float(getattr(canvas, 'ActualHeight', 0.0) or 0.0)
            if cw > 10.0 and ch > 10.0:
                self._fit_preview_viewport(cfg)
                self._redraw_room_preview()
            else:
                self._schedule_preview_redraw()
        except Exception as ex:
            self._report_preview_error("open preview", ex)

    def _collapse_preview_panel(self):
        """Collapse the interactive room preview back to 100% DataGrid."""
        self._set_section_draw_mode(False)
        self._drag_state = None
        self._hover_target = None
        self._pan_state = None
        self._preview_open = False
        panel = getattr(self, 'room_preview_panel', None) or self.FindName('room_preview_panel')
        if panel is not None:
            panel.Visibility = Visibility.Collapsed
        splitter = getattr(self, 'preview_splitter', None) or self.FindName('preview_splitter')
        if splitter is not None:
            splitter.Visibility = Visibility.Collapsed
        row_grid, row_split, row_prev = self._get_preview_rows()
        if row_prev is not None:
            row_prev.MinHeight = 0.0
            row_prev.Height = GridLength(0.0)
        if row_split is not None:
            row_split.Height = GridLength(0.0)
        if row_grid is not None:
            row_grid.Height = GridLength(1.0, GridUnitType.Star)

    def _set_section_draw_mode(self, active):
        self._section_draw_mode = bool(active)
        self._temp_section_pts = None
        try:
            self.room_preview_canvas.Cursor = Cursors.Cross if self._section_draw_mode else Cursors.Arrow
        except Exception as ex:
            self._log_sheetgen_error(ex)
        try:
            if self._section_draw_mode:
                self.lbl_preview_hint.Text = "Drag A\u2192B to draw Section \u00b7 Esc: cancel"
            else:
                self.lbl_preview_hint.Text = "Wheel: Zoom \u00b7 Mid-drag: Pan \u00b7 Shift+Drag: New Section \u00b7 Backspace: Flip \u00b7 Del: Delete"
        except Exception as ex:
            self._log_sheetgen_error(ex)

    def _handle_esc_key(self, sender, args):
        """Handle Esc (exit draw mode or close), Backspace (flip section),
        and Delete (remove section). Never intercepts Backspace/Delete while
        a TextBox has keyboard focus."""
        try:
            key = args.Key
            if key == Key.Escape:
                if self._section_draw_mode or self._drag_state is not None:
                    self._drag_state = None
                    self._set_section_draw_mode(False)
                    self._redraw_room_preview()
                elif self._preview_open and self._preview_room is not None:
                    cfg = self._preview_configs.get(self._preview_room.RoomId)
                    if cfg is not None and cfg.active_section_id is not None:
                        cfg.active_section_id = None
                        self._redraw_room_preview()
                args.Handled = True
                return

            if not self._preview_open or self._preview_room is None:
                return
            focused = Keyboard.FocusedElement
            if isinstance(focused, TextBox):
                return
            cfg = self._preview_configs.get(self._preview_room.RoomId)
            if cfg is None or cfg.active_section_id is None or not self._is_checked('chk_sections'):
                return

            if key == Key.Back:
                sec = cfg.get_section(cfg.active_section_id)
                if sec is not None:
                    flip_section(sec)
                    self._redraw_room_preview()
                    args.Handled = True
            elif key == Key.Delete:
                if cfg.remove_section(cfg.active_section_id):
                    self._sync_cuts_summary(self._preview_room)
                    self._redraw_room_preview()
                    self._update_mockup()
                    args.Handled = True
        except Exception:
            pass

    # ── Canvas drawing helpers ────────────────────────
    @staticmethod
    def _brush(r, g, b, a=255):
        return SolidColorBrush(Color.FromArgb(a, r, g, b))

    def _add_line(self, canvas, p1, p2, brush, thickness=1.0, dashed=False):
        ln = Line()
        ln.X1, ln.Y1 = float(p1[0]), float(p1[1])
        ln.X2, ln.Y2 = float(p2[0]), float(p2[1])
        ln.Stroke = brush
        ln.StrokeThickness = float(thickness)
        ln.IsHitTestVisible = False
        if dashed:
            dashes = DoubleCollection()
            dashes.Add(4.0)
            dashes.Add(3.0)
            ln.StrokeDashArray = dashes
        canvas.Children.Add(ln)
        return ln

    def _add_handle_dot(self, canvas, cx, cy, fill_brush, stroke_brush, radius=4.5, stroke_thickness=1.5):
        el = Ellipse()
        el.Width = radius * 2.0
        el.Height = radius * 2.0
        el.Fill = fill_brush
        el.Stroke = stroke_brush
        el.StrokeThickness = float(stroke_thickness)
        el.IsHitTestVisible = False
        Canvas.SetLeft(el, cx - radius)
        Canvas.SetTop(el, cy - radius)
        canvas.Children.Add(el)

    def _redraw_room_preview(self):
        """Render architectural plan context, Crop box, Elevation marker & cuts,
        and Section cuts onto ``room_preview_canvas``."""
        canvas = getattr(self, 'room_preview_canvas', None)
        if canvas is None or not self._preview_open or self._preview_room is None:
            return
        cw = float(getattr(canvas, 'ActualWidth', 0.0) or 0.0)
        ch = float(getattr(canvas, 'ActualHeight', 0.0) or 0.0)
        if cw <= 10.0 or ch <= 10.0:
            self._schedule_preview_redraw()
            return
        try:
            self._render_room_preview_shapes(canvas, cw, ch)
        except Exception as ex:
            self._report_preview_error("render canvas", ex)

    def _render_room_preview_shapes(self, canvas, cw, ch):
        canvas.Children.Clear()
        cfg, geom = self._ensure_preview_config(self._preview_room)
        vp = self._preview_viewport
        vp.canvas_w = cw
        vp.canvas_h = ch

        # Layer 1: Architectural background (room polygon, walls, columns, doors, windows)
        room_fill = self._brush(0xF1, 0xF5, 0xF9, 170)
        room_stroke = self._brush(0x94, 0xA3, 0xB8)
        for loop in geom.get('room_loops') or ():
            pg = Polygon()
            pts = PointCollection()
            for wx, wy in loop:
                px, py = vp.world_to_canvas(wx, wy)
                pts.Add(Point(px, py))
            pg.Points = pts
            pg.Fill = room_fill
            pg.Stroke = room_stroke
            pg.StrokeThickness = 1.0
            pg.IsHitTestVisible = False
            canvas.Children.Add(pg)
        if not geom.get('room_loops'):
            rx0, ry0, rx1, ry1 = cfg.room_bbox
            bl = vp.world_to_canvas(rx0, ry0)
            tr = vp.world_to_canvas(rx1, ry1)
            rect = Rectangle()
            rect.Width = max(tr[0] - bl[0], 1.0)
            rect.Height = max(bl[1] - tr[1], 1.0)
            rect.Fill = room_fill
            rect.Stroke = room_stroke
            rect.StrokeThickness = 1.0
            rect.IsHitTestVisible = False
            Canvas.SetLeft(rect, bl[0])
            Canvas.SetTop(rect, tr[1])
            canvas.Children.Add(rect)

        # Walls
        wall_brush = self._brush(0x52, 0x52, 0x5B)
        for p0, p1, thick in geom.get('walls') or ():
            c0 = vp.world_to_canvas(p0[0], p0[1])
            c1 = vp.world_to_canvas(p1[0], p1[1])
            self._add_line(canvas, c0, c1, wall_brush, max(thick * vp.scale, 2.0))

        # Columns
        col_fill = self._brush(0x3F, 0x3F, 0x46)
        for cx0, cy0, cx1, cy1 in geom.get('columns') or ():
            bl = vp.world_to_canvas(cx0, cy0)
            tr = vp.world_to_canvas(cx1, cy1)
            rc = Rectangle()
            rc.Width = max(tr[0] - bl[0], 3.0)
            rc.Height = max(bl[1] - tr[1], 3.0)
            rc.Fill = col_fill
            rc.IsHitTestVisible = False
            Canvas.SetLeft(rc, bl[0])
            Canvas.SetTop(rc, tr[1])
            canvas.Children.Add(rc)

        # Doors with swing arc
        door_brush = self._brush(0xA1, 0x62, 0x07)
        for d in geom.get('doors') or ():
            cx, cy = d['center']
            w = float(d['width'])
            hx, hy = d['hand']
            fx, fy = d['facing']
            hlen = math.hypot(hx, hy) or 1.0
            flen = math.hypot(fx, fy) or 1.0
            hx, hy = hx / hlen, hy / hlen
            fx, fy = fx / flen, fy / flen
            hinge_w = (cx - hx * w * 0.5, cy - hy * w * 0.5)
            open_w = (hinge_w[0] + fx * w, hinge_w[1] + fy * w)
            strike_w = (cx + hx * w * 0.5, cy + hy * w * 0.5)
            hinge_c = vp.world_to_canvas(hinge_w[0], hinge_w[1])
            open_c = vp.world_to_canvas(open_w[0], open_w[1])
            strike_c = vp.world_to_canvas(strike_w[0], strike_w[1])
            self._add_line(canvas, hinge_c, open_c, door_brush, 1.3)
            # Clean polyline arc (9 segments) avoids System.Windows.Size import quirks
            arc_pts = PointCollection()
            ang0 = math.atan2(hy, hx)
            ang1 = math.atan2(fy, fx)
            diff = ang1 - ang0
            while diff > math.pi:
                diff -= 2.0 * math.pi
            while diff < -math.pi:
                diff += 2.0 * math.pi
            for step in range(9):
                a = ang0 + diff * (step / 8.0)
                wx = hinge_w[0] + math.cos(a) * w
                wy = hinge_w[1] + math.sin(a) * w
                px, py = vp.world_to_canvas(wx, wy)
                arc_pts.Add(Point(px, py))
            pl = Polyline()
            pl.Points = arc_pts
            pl.Stroke = door_brush
            pl.StrokeThickness = 1.0
            pl.IsHitTestVisible = False
            canvas.Children.Add(pl)

        # Windows
        win_brush = self._brush(0x02, 0x84, 0xC7)
        for win in geom.get('windows') or ():
            cx, cy = win['center']
            w = float(win['width'])
            hx, hy = win['hand']
            hlen = math.hypot(hx, hy) or 1.0
            hx, hy = hx / hlen, hy / hlen
            p1 = vp.world_to_canvas(cx - hx * w * 0.5, cy - hy * w * 0.5)
            p2 = vp.world_to_canvas(cx + hx * w * 0.5, cy + hy * w * 0.5)
            self._add_line(canvas, p1, p2, win_brush, 3.0)

        show_crop = self._should_show_crop_box()
        show_elev = self._is_checked('chk_elevations')
        show_sec = self._is_checked('chk_sections')
        white_brush = self._brush(0xFF, 0xFF, 0xFF)

        # Layer 2: Crop View rectangle (orange dashed) + 4 round edge handles
        if show_crop:
            x0, y0, x1, y1 = cfg.crop_rect
            c_bl = vp.world_to_canvas(x0, y0)
            c_tr = vp.world_to_canvas(x1, y1)
            crop_w = max(c_tr[0] - c_bl[0], 1.0)
            crop_h = max(c_bl[1] - c_tr[1], 1.0)
            crop_stroke = self._brush(0xC2, 0x41, 0x0C, 200)
            crop_rect_el = Rectangle()
            crop_rect_el.Width = crop_w
            crop_rect_el.Height = crop_h
            crop_rect_el.Stroke = crop_stroke
            crop_rect_el.StrokeThickness = 1.5
            dashes = DoubleCollection()
            dashes.Add(5.0)
            dashes.Add(3.0)
            crop_rect_el.StrokeDashArray = dashes
            crop_rect_el.IsHitTestVisible = False
            Canvas.SetLeft(crop_rect_el, c_bl[0])
            Canvas.SetTop(crop_rect_el, c_tr[1])
            canvas.Children.Add(crop_rect_el)

            mid_x_px = (c_bl[0] + c_tr[0]) * 0.5
            mid_y_px = (c_tr[1] + c_bl[1]) * 0.5
            for hx, hy in (
                (c_bl[0], mid_y_px),
                (c_tr[0], mid_y_px),
                (mid_x_px, c_tr[1]),
                (mid_x_px, c_bl[1]),
            ):
                self._add_handle_dot(canvas, hx, hy, white_brush, crop_stroke, 4.0)

        # Layer 3: Interior Elevations (#0078D4 blue, #0C104A active navy)
        blue_main = self._brush(0x00, 0x78, 0xD4)
        blue_faint = self._brush(0x00, 0x78, 0xD4, 85)
        blue_soft_fill = self._brush(0xBF, 0xDB, 0xFE)
        navy_active = self._brush(0x0C, 0x10, 0x4A)
        gray_disabled_stroke = self._brush(0xCB, 0xD5, 0xE1)
        gray_disabled_fill = self._brush(0xFF, 0xFF, 0xFF, 160)
        if show_elev and cfg.elevations_enabled:
            for dcfg in cfg.enabled_elevation_dirs():
                is_active = (dcfg.direction == cfg.active_elevation)
                eg = compute_elevation_2d_geometry(cfg.marker_center, dcfg)
                cp1 = vp.world_to_canvas(*eg['cut_p1'])
                cp2 = vp.world_to_canvas(*eg['cut_p2'])
                if not is_active:
                    self._add_line(canvas, cp1, cp2, blue_faint, 1.1)
                else:
                    fp1 = vp.world_to_canvas(*eg['far_p1'])
                    fp2 = vp.world_to_canvas(*eg['far_p2'])
                    fmid = vp.world_to_canvas(*eg['far_mid'])
                    self._add_line(canvas, cp1, cp2, blue_main, 2.2)
                    self._add_line(canvas, fp1, fp2, blue_main, 1.2, dashed=True)
                    self._add_line(canvas, cp1, fp1, blue_faint, 1.0, dashed=True)
                    self._add_line(canvas, cp2, fp2, blue_faint, 1.0, dashed=True)
                    self._add_handle_dot(canvas, cp1[0], cp1[1], white_brush, blue_main, 5.0)
                    self._add_handle_dot(canvas, cp2[0], cp2[1], white_brush, blue_main, 5.0)
                    self._add_handle_dot(canvas, fmid[0], fmid[1], blue_main, white_brush, 4.5)

            # Draggable center marker circle + 4 directional arrows + 4 checkboxes
            mcx, mcy = vp.world_to_canvas(*cfg.marker_center)
            center_active = (
                (self._drag_state is not None and self._drag_state.get('kind') == 'elev_center')
                or self._hover_target == 'elev_center'
            )
            self._add_handle_dot(
                canvas, mcx, mcy, white_brush,
                navy_active if center_active else blue_main,
                10.0,
                stroke_thickness=2.0 if center_active else 1.5,
            )
            ui_pos = elevation_marker_ui_positions(mcx, mcy)
            arrow_dirs = {'N': (0, -1), 'E': (1, 0), 'S': (0, 1), 'W': (-1, 0)}
            for d in ELEV_DIRS:
                dcfg = cfg.elevations[d]
                ax, ay = ui_pos[d]['arrow']
                bx, by = ui_pos[d]['checkbox']
                ux, uy = arrow_dirs[d]
                px, py = -uy, ux
                tri = Polygon()
                tpts = PointCollection()
                tpts.Add(Point(ax + ux * 6.0, ay + uy * 6.0))
                tpts.Add(Point(ax - ux * 4.0 + px * 5.0, ay - uy * 4.0 + py * 5.0))
                tpts.Add(Point(ax - ux * 4.0 - px * 5.0, ay - uy * 4.0 - py * 5.0))
                tri.Points = tpts
                if dcfg.enabled and d == cfg.active_elevation:
                    tri.Fill = navy_active
                    tri.Stroke = navy_active
                    tri.StrokeThickness = 2.0
                elif dcfg.enabled:
                    tri.Fill = blue_soft_fill
                    tri.Stroke = blue_main
                    tri.StrokeThickness = 1.2
                else:
                    tri.Fill = gray_disabled_fill
                    tri.Stroke = gray_disabled_stroke
                    tri.StrokeThickness = 1.2
                tri.IsHitTestVisible = False
                canvas.Children.Add(tri)

                # Small checkbox square beside arrow
                cb_box = Rectangle()
                cb_box.Width = 11.0
                cb_box.Height = 11.0
                cb_box.RadiusX = 2.0
                cb_box.RadiusY = 2.0
                cb_box.Fill = blue_main if dcfg.enabled else white_brush
                cb_box.Stroke = blue_main
                cb_box.StrokeThickness = 1.1
                cb_box.IsHitTestVisible = False
                Canvas.SetLeft(cb_box, bx - 5.5)
                Canvas.SetTop(cb_box, by - 5.5)
                canvas.Children.Add(cb_box)
                if dcfg.enabled:
                    self._add_line(canvas, (bx - 3.0, by + 0.2), (bx - 0.8, by + 2.8), white_brush, 1.4)
                    self._add_line(canvas, (bx - 0.8, by + 2.8), (bx + 3.2, by - 2.6), white_brush, 1.4)

        # Layer 4: Sections (#16A34A green)
        green_main = self._brush(0x16, 0xA3, 0x4A)
        green_faint = self._brush(0x16, 0xA3, 0x4A, 110)
        if show_sec:
            for sec in cfg.sections:
                try:
                    sg_geom = section_2d_geometry(sec)
                except ValueError:
                    continue
                is_active = (sec.id == cfg.active_section_id)
                p1c = vp.world_to_canvas(*sg_geom['p1'])
                p2c = vp.world_to_canvas(*sg_geom['p2'])
                mid_c = vp.world_to_canvas(*sg_geom['mid'])
                look_x, look_y = sg_geom['look']
                tip_c = vp.world_to_canvas(
                    sg_geom['mid'][0] + look_x * (18.0 / vp.scale),
                    sg_geom['mid'][1] + look_y * (18.0 / vp.scale),
                )
                self._add_line(canvas, p1c, p2c, green_main if is_active else green_faint,
                               2.4 if is_active else 1.6)
                # Viewing direction indicator arrow from section midpoint
                self._add_line(canvas, mid_c, tip_c, green_main, 1.6)
                self._add_handle_dot(canvas, tip_c[0], tip_c[1], green_main, white_brush, 3.2)

                if is_active:
                    fp1 = vp.world_to_canvas(*sg_geom['far_p1'])
                    fp2 = vp.world_to_canvas(*sg_geom['far_p2'])
                    fmid = vp.world_to_canvas(*sg_geom['far_mid'])
                    self._add_line(canvas, fp1, fp2, green_main, 1.2, dashed=True)
                    self._add_line(canvas, p1c, fp1, green_faint, 1.0, dashed=True)
                    self._add_line(canvas, p2c, fp2, green_faint, 1.0, dashed=True)
                    self._add_handle_dot(canvas, p1c[0], p1c[1], white_brush, green_main, 5.0)
                    self._add_handle_dot(canvas, p2c[0], p2c[1], white_brush, green_main, 5.0)
                    self._add_handle_dot(canvas, fmid[0], fmid[1], green_main, white_brush, 4.5)

            # Live ghost section while dragging with Shift+Drag
            if self._temp_section_pts is not None:
                gp1, gp2 = self._temp_section_pts
                c1 = vp.world_to_canvas(*gp1)
                c2 = vp.world_to_canvas(*gp2)
                self._add_line(canvas, c1, c2, green_main, 2.0, dashed=True)

    # ── Canvas mouse handlers ─────────────────────────
    def preview_size_changed(self, sender, e):
        if self._preview_open and self._preview_room is not None:
            try:
                canvas = getattr(self, 'room_preview_canvas', None)
                cw = float(getattr(canvas, 'ActualWidth', 0.0) or 0.0)
                ch = float(getattr(canvas, 'ActualHeight', 0.0) or 0.0)
                if cw <= 10.0 or ch <= 10.0:
                    return
                cfg = self._preview_configs.get(self._preview_room.RoomId)
                if cfg is None:
                    cfg, _geom = self._ensure_preview_config(self._preview_room)
                self._fit_preview_viewport(cfg)
                self._redraw_room_preview()
            except Exception as ex:
                self._report_preview_error("resize", ex)

    def preview_any_mouse_down(self, sender, e):
        if e.ChangedButton == MouseButton.Middle:
            pos = e.GetPosition(self.room_preview_canvas)
            self._pan_state = (float(pos.X), float(pos.Y))
            try:
                self.room_preview_canvas.CaptureMouse()
            except Exception:
                pass
            e.Handled = True

    def preview_any_mouse_up(self, sender, e):
        if e.ChangedButton == MouseButton.Middle and self._pan_state is not None:
            self._pan_state = None
            try:
                self.room_preview_canvas.ReleaseMouseCapture()
            except Exception:
                pass
            e.Handled = True

    def preview_mouse_wheel(self, sender, e):
        if not self._preview_open or self._preview_room is None:
            return
        pos = e.GetPosition(self.room_preview_canvas)
        factor = 1.15 if e.Delta > 0 else (1.0 / 1.15)
        self._preview_viewport.zoom_at(float(pos.X), float(pos.Y), factor)
        self._redraw_room_preview()
        e.Handled = True

    def preview_mouse_down(self, sender, e):
        if not self._preview_open or self._preview_room is None:
            return
        try:
            self.room_preview_canvas.Focus()
        except Exception:
            pass
        pos = e.GetPosition(self.room_preview_canvas)
        mx, my = float(pos.X), float(pos.Y)
        cfg, _geom = self._ensure_preview_config(self._preview_room)
        wpt = self._preview_viewport.canvas_to_world(mx, my)

        show_crop = self._should_show_crop_box()
        show_elev = self._is_checked('chk_elevations')
        show_sec = self._is_checked('chk_sections')
        shift_held = bool(Keyboard.Modifiers & ModifierKeys.Shift)

        if show_sec and (self._section_draw_mode or shift_held):
            self._section_draw_mode = True
            self._temp_section_pts = (wpt, wpt)
            self._drag_state = {'kind': 'draw_section', 'p1': wpt}
            try:
                self.room_preview_canvas.CaptureMouse()
            except Exception:
                pass
            e.Handled = True
            return

        hit = hit_test_preview(
            cfg, self._preview_viewport, mx, my,
            show_crop=show_crop,
            show_elevations=show_elev,
            show_sections=show_sec,
        )
        if hit is None:
            return
        kind = hit['kind']
        if kind == 'elev_checkbox':
            cfg.toggle_elevation_direction(hit['dir'])
            self._sync_cuts_summary(self._preview_room)
            self._redraw_room_preview()
            self._update_mockup()
            e.Handled = True
            return
        if kind == 'elev_center':
            self._drag_state = {'kind': 'elev_center', 'last_wpt': wpt}
            try:
                self.room_preview_canvas.CaptureMouse()
                self.room_preview_canvas.Cursor = Cursors.SizeAll
            except Exception:
                pass
            self._redraw_room_preview()
            e.Handled = True
            return
        if kind == 'elev_arrow':
            d = hit['dir']
            dcfg = cfg.elevations[d]
            changed = False
            if not dcfg.enabled:
                dcfg.enabled = True
                changed = True
            cfg.elevations_enabled = True
            cfg.active_elevation = d
            if changed:
                self._sync_cuts_summary(self._preview_room)
                self._update_mockup()
            self._redraw_room_preview()
            e.Handled = True
            return
        if kind == 'elev_line':
            cfg.active_elevation = hit['dir']
            if cfg.elevations[hit['dir']].enabled:
                cfg.elevations_enabled = True
            self._redraw_room_preview()
            e.Handled = True
            return
        if kind == 'section_body':
            cfg.active_section_id = hit['sec_id']
            self._drag_state = {'kind': 'section_body', 'sec_id': hit['sec_id'], 'last_wpt': wpt}
            try:
                self.room_preview_canvas.CaptureMouse()
            except Exception:
                pass
            self._redraw_room_preview()
            e.Handled = True
            return

        self._drag_state = dict(hit)
        self._drag_state['last_wpt'] = wpt
        try:
            self.room_preview_canvas.CaptureMouse()
        except Exception:
            pass
        e.Handled = True

    def preview_mouse_move(self, sender, e):
        if not self._preview_open or self._preview_room is None:
            return
        pos = e.GetPosition(self.room_preview_canvas)
        mx, my = float(pos.X), float(pos.Y)

        if self._pan_state is not None:
            dx = mx - self._pan_state[0]
            dy = my - self._pan_state[1]
            self._pan_state = (mx, my)
            self._preview_viewport.pan_by_pixels(dx, dy)
            self._redraw_room_preview()
            return

        if self._drag_state is None:
            cfg, _geom = self._ensure_preview_config(self._preview_room)
            hit = hit_test_preview(
                cfg, self._preview_viewport, mx, my,
                show_crop=self._should_show_crop_box(),
                show_elevations=self._is_checked('chk_elevations'),
                show_sections=self._is_checked('chk_sections'),
            )
            new_hover = hit['kind'] if (hit is not None and hit['kind'] == 'elev_center') else None
            try:
                if new_hover == 'elev_center':
                    self.room_preview_canvas.Cursor = Cursors.SizeAll
                elif self._section_draw_mode:
                    self.room_preview_canvas.Cursor = Cursors.Cross
                else:
                    self.room_preview_canvas.Cursor = Cursors.Arrow
            except Exception:
                pass
            if new_hover != self._hover_target:
                self._hover_target = new_hover
                self._redraw_room_preview()
            return
        cfg, _geom = self._ensure_preview_config(self._preview_room)
        wpt = self._preview_viewport.canvas_to_world(mx, my)
        kind = self._drag_state['kind']

        if kind == 'draw_section':
            snapped = snap_orthogonal(self._drag_state['p1'], wpt, angle_tol_deg=3.0, free=False)
            self._temp_section_pts = (self._drag_state['p1'], snapped)
            self._redraw_room_preview()
        elif kind == 'elev_center':
            cfg.move_elevation_center(wpt[0], wpt[1])
            self._redraw_room_preview()
        elif kind == 'crop_edge':
            edge = self._drag_state['edge']
            val = wpt[0] if edge in ('min_x', 'max_x') else wpt[1]
            cfg.update_crop_edge(edge, val)
            self._redraw_room_preview()
            self._update_mockup()
        elif kind == 'elev_handle':
            cfg.update_elevation_handle(self._drag_state['dir'], self._drag_state['handle'], wpt)
            self._redraw_room_preview()
            self._update_mockup()
        elif kind == 'section_handle':
            cfg.update_section_handle(self._drag_state['sec_id'], self._drag_state['handle'], world_pt=wpt)
            self._redraw_room_preview()
            self._update_mockup()
        elif kind == 'section_body':
            last = self._drag_state['last_wpt']
            dx, dy = wpt[0] - last[0], wpt[1] - last[1]
            self._drag_state['last_wpt'] = wpt
            cfg.update_section_handle(self._drag_state['sec_id'], 'body', delta=(dx, dy))
            self._redraw_room_preview()

    def preview_mouse_up(self, sender, e):
        if self._drag_state is None:
            return
        drag = self._drag_state
        self._drag_state = None
        try:
            self.room_preview_canvas.ReleaseMouseCapture()
        except Exception:
            pass
        if drag['kind'] == 'elev_center':
            self._redraw_room_preview()
            e.Handled = True
            return
        if drag['kind'] == 'draw_section' and self._temp_section_pts is not None:
            p1, p2 = self._temp_section_pts
            self._temp_section_pts = None
            cfg, _geom = self._ensure_preview_config(self._preview_room)
            sec = cfg.add_section(p1, p2)
            if sec is not None:
                self._sync_cuts_summary(self._preview_room)
                self._update_mockup()
            self._set_section_draw_mode(False)
            self._redraw_room_preview()
            e.Handled = True

    def _get_preview_room(self):
        """Get the room item to use for the layout preview."""
        try:
            row = self.room_datagrid.SelectedItem
            if row:
                return row
        except Exception:
            pass
        
        checked_rooms = self._get_selected_rooms()
        if checked_rooms:
            return checked_rooms[0]
            
        if self._all_rooms:
            return self._all_rooms[0]
            
        return None

    def _get_room_dimensions(self, room_item):
        """Get room bounding box width and depth in feet, with a fallback."""
        if room_item is None or room_item.Element is None:
            return 15.0, 12.0
        try:
            active_view = doc.ActiveView
            bbox = room_item.Element.get_BoundingBox(active_view)
            if bbox:
                w = bbox.Max.X - bbox.Min.X
                h = bbox.Max.Y - bbox.Min.Y
                if w > 0 and h > 0:
                    return w, h
        except Exception:
            pass
        return 15.0, 12.0

    def _get_template_scale(self, template_name):
        """Get the scale factor of a view template by name, defaulting safely to 1:50."""
        def _active_scale():
            try:
                av = doc.ActiveView
                if av is not None and av.ViewType in (
                    ViewType.FloorPlan, ViewType.CeilingPlan,
                    ViewType.Elevation, ViewType.Section,
                ):
                    return safe_view_scale(getattr(av, 'Scale', 50), 50)
            except Exception:
                pass
            return 50

        if not template_name or template_name == "<None>":
            return _active_scale()

        t_id = None
        if hasattr(self, '_plan_template_map') and template_name in self._plan_template_map:
            t_id = self._plan_template_map[template_name]
        elif hasattr(self, '_rcp_template_map') and template_name in self._rcp_template_map:
            t_id = self._rcp_template_map[template_name]
        elif hasattr(self, '_elev_template_map') and template_name in self._elev_template_map:
            t_id = self._elev_template_map[template_name]
        elif hasattr(self, '_section_template_map') and template_name in self._section_template_map:
            t_id = self._section_template_map[template_name]

        if t_id is not None and eid_value(t_id) > 0:
            try:
                template_view = doc.GetElement(t_id)
                if template_view is not None:
                    return safe_view_scale(getattr(template_view, 'Scale', 50), 50)
            except Exception:
                pass

        return _active_scale()

    def _get_titleblock_size(self, tb_id):
        """Real paper size (w, h) in feet for a title block type.

        SHEET_WIDTH/SHEET_HEIGHT only exist on placed instances (verified:
        the FJX/WH custom families expose nothing on the type), so probe by
        creating a temp sheet inside a rolled-back transaction. Cached per
        type so each title block is probed at most once per window.
        """
        key = eid_value(tb_id)
        if key in self._tb_size_cache:
            return self._tb_size_cache[key]
        if doc is None or getattr(doc, 'IsModifiable', False):
            logger.debug("Document is unavailable or modifiable - falling back to A1")
            return (2.759, 1.949)
        size = None
        t = Transaction(doc, "T3Lab: Probe Title Block Size")
        try:
            t.Start()
            sheet = ViewSheet.Create(doc, tb_id)
            doc.Regenerate()
            inst = FilteredElementCollector(doc, sheet.Id) \
                .OfCategory(BuiltInCategory.OST_TitleBlocks) \
                .FirstElement()
            if inst:
                pw = inst.get_Parameter(DB.BuiltInParameter.SHEET_WIDTH)
                ph = inst.get_Parameter(DB.BuiltInParameter.SHEET_HEIGHT)
                if pw and ph and pw.AsDouble() > 0 and ph.AsDouble() > 0:
                    size = (pw.AsDouble(), ph.AsDouble())
                else:
                    bb = inst.get_BoundingBox(sheet)
                    if bb:
                        w = bb.Max.X - bb.Min.X
                        h = bb.Max.Y - bb.Min.Y
                        if w > 0 and h > 0:
                            size = (w, h)
        except Exception as ex:
            logger.debug("Title block size probe failed: {}".format(ex))
        finally:
            try:
                if t.HasStarted():
                    t.RollBack()
            except Exception:
                pass
            try:
                t.Dispose()
            except Exception:
                pass
        if not size:
            size = (2.759, 1.949)  # A1 fallback
            logger.debug("Title block size probe empty - falling back to A1")
        self._tb_size_cache[key] = size
        return size

    def _get_preview_sheet_size(self):
        """Sheet dimensions (w, h) in feet of the selected title block."""
        try:
            tb_name = self.cmb_titleblock.SelectedItem
            tb_id = self._titleblock_map.get(tb_name) if tb_name else None
        except Exception:
            tb_id = None
        if tb_id:
            return self._get_titleblock_size(tb_id)
        return 2.759, 1.949  # A1 default before title blocks are loaded

    def _get_strip_config(self):
        """Title-block header strip: ('right'|'bottom'|'none', size in feet)."""
        side = 'right'
        try:
            idx = self.cmb_strip_side.SelectedIndex
            if 0 <= idx <= 2:
                side = ('right', 'bottom', 'none')[idx]
        except Exception:
            pass
        try:
            strip = self._paper.parse(self.txt_strip_mm.Text)
        except (ValueError, TypeError, AttributeError):
            strip = MILLIMETERS.to_feet(DEFAULT_STRIP_MM)
        if strip < 0:
            strip = 0.0
        return side, strip

    def _get_margin_ft(self):
        """Sheet printable margin in feet."""
        try:
            val = self._paper.parse(self.txt_sheet_margin_mm.Text)
        except (ValueError, TypeError, AttributeError):
            return MILLIMETERS.to_feet(DEFAULT_MARGIN_MM)
        return max(float(val), 0.0) if math.isfinite(val) else MILLIMETERS.to_feet(DEFAULT_MARGIN_MM)

    def _get_gap_ft(self):
        """Minimum gap between viewports in feet."""
        try:
            val = self._paper.parse(self.txt_view_gap_mm.Text)
        except (ValueError, TypeError, AttributeError):
            return MILLIMETERS.to_feet(DEFAULT_GAP_MM)
        return max(float(val), 0.0) if math.isfinite(val) else MILLIMETERS.to_feet(DEFAULT_GAP_MM)

    def _get_overflow_mode(self):
        """Overflow handling mode for layout packing."""
        try:
            if self.cmb_overflow_mode.SelectedIndex == 1:
                return OVERFLOW_WARN_SCALE
        except Exception:
            pass
        return OVERFLOW_AUTO_SPLIT

    # Geometry shared with the real placement (Snippets/sheetgen.py).
    @staticmethod
    def _usable_rect(*args):
        return sg.usable_rect(*args)

    @staticmethod
    def _clamp_center(*args):
        return sg.clamp_center(*args)

    @staticmethod
    def _slot_centers(*args):
        return sg.slot_centers(*args)

    @staticmethod
    def _paper_label(w_ft, h_ft, paper=None):
        """Human label for a paper size, e.g. 'A1 (841 x 594 mm)'; the
        size is written in the paper unit (inches in an imperial project)."""
        paper = paper or MILLIMETERS
        size = "{} x {}".format(paper.text(w_ft), paper.show(h_ft))
        w_mm = int(round(MILLIMETERS.from_feet(w_ft)))   # ISO match, always mm
        h_mm = int(round(MILLIMETERS.from_feet(h_ft)))
        iso = ((1189, 841, "A0"), (841, 594, "A1"), (594, 420, "A2"),
               (420, 297, "A3"), (297, 210, "A4"))
        for iw, ih, name in iso:
            if abs(w_mm - iw) <= 6 and abs(h_mm - ih) <= 6:
                return "{}  ({})".format(name, size)
        return size

    def _draw_viewport(self, canvas, title, detail_num, w_px, h_px, x_px, y_px,
                       bg_color, border_color, border_thickness=1.5, is_selected=False):
        """Draw a viewport rectangle and Revit-style title mark on the WPF canvas."""
        # 1. Viewport Box
        box = Border()
        box.Width = max(w_px, 4.0)
        box.Height = max(h_px, 4.0)
        box.Background = SolidColorBrush(bg_color)
        box.BorderBrush = SolidColorBrush(border_color)
        box.BorderThickness = Thickness(border_thickness)
        box.CornerRadius = CornerRadius(4)
        box.IsHitTestVisible = False
        Canvas.SetLeft(box, x_px)
        Canvas.SetTop(box, y_px)
        canvas.Children.Add(box)

        if is_selected:
            # Corner dots highlight multi-selected viewports clearly
            sel_brush = SolidColorBrush(border_color)
            white_brush = SolidColorBrush(Color.FromRgb(0xFF, 0xFF, 0xFF))
            for hx, hy in (
                (x_px, y_px),
                (x_px + box.Width, y_px),
                (x_px, y_px + box.Height),
                (x_px + box.Width, y_px + box.Height),
            ):
                self._add_handle_dot(canvas, hx, hy, white_brush, sel_brush, 3.5)

        # 2. Revit Title Line
        line_y = y_px + box.Height + 6
        line = Line()
        line.X1 = x_px
        line.Y1 = line_y
        line.X2 = x_px + max(box.Width * 0.7, 40.0)
        line.Y2 = line_y
        line.Stroke = SolidColorBrush(Color.FromRgb(0x71, 0x71, 0x7A))
        line.StrokeThickness = 1
        line.IsHitTestVisible = False
        canvas.Children.Add(line)

        # 3. Detail Circle
        circle = Border()
        circle.Width = 14
        circle.Height = 14
        circle.CornerRadius = CornerRadius(7)
        circle.BorderBrush = SolidColorBrush(border_color)
        circle.BorderThickness = Thickness(1)
        circle.Background = SolidColorBrush(Color.FromRgb(0xFF, 0xFF, 0xFF))
        circle.IsHitTestVisible = False

        circle_text = TextBlock()
        circle_text.Text = str(detail_num)
        circle_text.FontSize = 8
        circle_text.FontWeight = FontWeights.Bold
        circle_text.Foreground = SolidColorBrush(border_color)
        circle_text.HorizontalAlignment = HorizontalAlignment.Center
        circle_text.VerticalAlignment = VerticalAlignment.Center
        circle.Child = circle_text

        Canvas.SetLeft(circle, x_px)
        Canvas.SetTop(circle, line_y + 3)
        canvas.Children.Add(circle)

        # 4. View Title Text
        title_text = TextBlock()
        title_text.Text = title
        title_text.FontSize = 8.5
        title_text.FontWeight = FontWeights.Bold
        title_text.Foreground = SolidColorBrush(Color.FromRgb(0x18, 0x18, 0x1B))
        title_text.IsHitTestVisible = False
        Canvas.SetLeft(title_text, x_px + 18)
        Canvas.SetTop(title_text, line_y + 2)
        canvas.Children.Add(title_text)

    def _setup_sheet_canvas(self, border, canvas, w_sheet, h_sheet,
                            max_w, max_h, strip_side, strip_ft,
                            usable=None, sheet_tag=None):
        """Size the mockup sheet to the true paper aspect ratio, draw the
        header strip band, dashed margin rect, and paper-size label."""
        scale_px = min(max_w / w_sheet, max_h / h_sheet)
        border.Width = w_sheet * scale_px
        border.Height = h_sheet * scale_px

        if strip_side != 'none' and strip_ft > 0:
            band = Border()
            band.Background = SolidColorBrush(Color.FromRgb(0xF8, 0xFA, 0xFC))
            band.BorderBrush = SolidColorBrush(Color.FromRgb(0xCB, 0xD5, 0xE1))
            band.IsHitTestVisible = False
            if strip_side == 'right':
                band.Width = strip_ft * scale_px
                band.Height = h_sheet * scale_px
                band.BorderThickness = Thickness(1, 0, 0, 0)
                Canvas.SetLeft(band, (w_sheet - strip_ft) * scale_px)
                Canvas.SetTop(band, 0)
            else:  # bottom
                band.Width = w_sheet * scale_px
                band.Height = strip_ft * scale_px
                band.BorderThickness = Thickness(0, 1, 0, 0)
                Canvas.SetLeft(band, 0)
                Canvas.SetTop(band, (h_sheet - strip_ft) * scale_px)
            canvas.Children.Add(band)

        if usable is not None:
            ux0, uy0, uw, uh = usable
            m_rect = Rectangle()
            m_rect.Width = max(uw * scale_px, 1.0)
            m_rect.Height = max(uh * scale_px, 1.0)
            m_rect.Stroke = SolidColorBrush(Color.FromArgb(140, 0x94, 0xA3, 0xB8))
            m_rect.StrokeThickness = 0.8
            dashes = DoubleCollection()
            dashes.Add(4.0)
            dashes.Add(3.0)
            m_rect.StrokeDashArray = dashes
            m_rect.IsHitTestVisible = False
            Canvas.SetLeft(m_rect, ux0 * scale_px)
            Canvas.SetTop(m_rect, (h_sheet - (uy0 + uh)) * scale_px)
            canvas.Children.Add(m_rect)

        lbl_text = self._paper_label(w_sheet, h_sheet, getattr(self, '_paper', None))
        if sheet_tag:
            lbl_text = "{}  ·  {}".format(lbl_text, sheet_tag)
        lbl = TextBlock()
        lbl.Text = lbl_text
        lbl.FontSize = 9
        lbl.FontWeight = FontWeights.Bold
        lbl.Foreground = SolidColorBrush(Color.FromRgb(0x94, 0xA3, 0xB8))
        lbl.IsHitTestVisible = False
        Canvas.SetLeft(lbl, 6)
        Canvas.SetTop(lbl, 4)
        canvas.Children.Add(lbl)
        return scale_px

    def _draw_viewport_to_canvas(self, canvas, title, detail_num, w_paper, h_paper,
                                 cx, cy, h_sheet, scale_px, fits,
                                 bg_color, border_color,
                                 has_overlap=False, is_selected=False):
        """Map sheet feet (origin bottom-left) to canvas px (origin top-left)
        and draw the viewport with conflict/selection styling."""
        thickness = 1.5
        if not fits or has_overlap:
            bg_color = Color.FromRgb(0xFE, 0xE2, 0xE2)
            border_color = Color.FromRgb(0xEF, 0x44, 0x44)
            thickness = 2.0
        if is_selected:
            border_color = Color.FromRgb(0x00, 0x66, 0xFF)
            thickness = 2.5
        x_px = (cx - w_paper / 2.0) * scale_px
        y_px = (h_sheet - (cy + h_paper / 2.0)) * scale_px
        w_px = w_paper * scale_px
        h_px = h_paper * scale_px
        self._draw_viewport(
            canvas, title, detail_num, w_px, h_px, x_px, y_px,
            bg_color, border_color, border_thickness=thickness, is_selected=is_selected,
        )

    def _render_mockup_sheet(self, border, canvas, sh_spec, w_sheet, h_sheet,
                             max_w, max_h, strip_side, strip_ft, usable,
                             active_guides=None, guide_canvas=None):
        """Render one packed sheet dict onto a mockup Canvas and save hit metadata."""
        sheet_tag = sh_spec.get('name_suffix') or ""
        scale_px = self._setup_sheet_canvas(
            border, canvas, w_sheet, h_sheet, max_w, max_h,
            strip_side, strip_ft, usable=usable, sheet_tag=sheet_tag,
        )
        sh_idx = sh_spec['sheet_index']
        items = sh_spec['items']
        for num, it in enumerate(items, 1):
            is_sel = (sh_idx, it['key']) in self._mockup_selected_keys
            self._draw_viewport_to_canvas(
                canvas,
                it['title'],
                str(num),
                it['w_ft'],
                it['h_ft'],
                it['cx_ft'],
                it['cy_ft'],
                h_sheet,
                scale_px,
                it.get('fits', True),
                it['bg_color'],
                it['border_color'],
                has_overlap=bool(it.get('overlaps')),
                is_selected=is_sel,
            )

        if active_guides and guide_canvas is canvas:
            guide_brush = SolidColorBrush(Color.FromArgb(210, 0x0E, 0xA5, 0xE9))
            for kind, coord in active_guides:
                if kind == 'v':
                    gx = float(coord) * scale_px
                    self._add_line(canvas, (gx, 0.0), (gx, h_sheet * scale_px), guide_brush, 1.0, dashed=True)
                elif kind == 'h':
                    gy = (h_sheet - float(coord)) * scale_px
                    self._add_line(canvas, (0.0, gy), (w_sheet * scale_px, gy), guide_brush, 1.0, dashed=True)

        self._mockup_canvas_meta[canvas] = {
            'sheet_index': sh_idx,
            'scale_px': scale_px,
            'w_sheet': w_sheet,
            'h_sheet': h_sheet,
            'usable': usable,
            'items': items,
        }

    def _update_mockup(self, active_guides=None, guide_canvas=None):
        """Update the real-time interactive layout mockup from current settings."""
        if getattr(self, '_filtering_rooms', False):
            return
        if not hasattr(self, "_all_rooms"):
            return
        if not hasattr(self, "combined_canvas") or self.combined_canvas is None:
            return

        self.combined_canvas.Children.Clear()
        self.plans_canvas.Children.Clear()
        self.elevations_canvas.Children.Clear()
        self._mockup_canvas_meta = {}

        room_item = self._get_preview_room()
        if not room_item:
            self._mockup_plan = None
            return

        w_room, h_room = self._get_room_dimensions(room_item)
        offset = self._get_offset()
        preview_cfg = self._preview_configs.get(room_item.RoomId) if hasattr(self, '_preview_configs') else None
        if preview_cfg is not None:
            cx0, cy0, cx1, cy1 = preview_cfg.crop_rect
            crop_w = max(cx1 - cx0, 1.0)
            crop_h = max(cy1 - cy0, 1.0)
            z_min, z_max = resolve_z_bounds(
                preview_cfg.room_z[0], preview_cfg.room_z[1], offset,
                self._try_optional_offset(self.txt_top_offset),
                self._try_optional_offset(self.txt_bottom_offset),
            )
        else:
            crop_w = w_room + 2.0 * offset
            crop_h = h_room + 2.0 * offset
            z_min, z_max = resolve_z_bounds(
                0.0, 10.0, offset,
                self._try_optional_offset(self.txt_top_offset),
                self._try_optional_offset(self.txt_bottom_offset),
            )
        detail_h_ft = max(z_max - z_min, 1.0)

        do_floor = bool(self.chk_floor_plan.IsChecked)
        do_ceiling = bool(self.chk_ceiling_plan.IsChecked)
        do_elevations = bool(self.chk_elevations.IsChecked)
        do_sections = self._is_checked('chk_sections')

        plan_template = str(self.cmb_plan_template.SelectedItem) if self.cmb_plan_template.SelectedItem else "<None>"
        rcp_template = str(self.cmb_rcp_template.SelectedItem) if self.cmb_rcp_template.SelectedItem else "<None>"
        elev_template = str(self.cmb_elev_template.SelectedItem) if self.cmb_elev_template.SelectedItem else "<None>"
        sec_template = str(self.cmb_section_template.SelectedItem) if getattr(self, 'cmb_section_template', None) and self.cmb_section_template.SelectedItem else "<None>"

        plan_scale = safe_view_scale(self._get_template_scale(plan_template), 50)
        rcp_scale = safe_view_scale(self._get_template_scale(rcp_template), 50)
        elev_scale = safe_view_scale(self._get_template_scale(elev_template), 50)
        sec_scale = safe_view_scale(self._get_template_scale(sec_template), 50)

        w_sheet, h_sheet = self._get_preview_sheet_size()
        strip_side, strip_ft = self._get_strip_config()
        margin_ft = self._get_margin_ft()
        gap_ft = self._get_gap_ft()
        overflow_mode = self._get_overflow_mode()
        combined = bool(self.rdo_layout_combined.IsChecked)

        color_plan_bg = Color.FromRgb(0xEF, 0xF6, 0xFF)
        color_plan_border = Color.FromRgb(0x25, 0x63, 0xEB)
        color_rcp_bg = Color.FromRgb(0xF5, 0xF3, 0xFF)
        color_rcp_border = Color.FromRgb(0x7C, 0x3A, 0xED)
        color_elev_bg = Color.FromRgb(0xFF, 0xFB, 0xEB)
        color_elev_border = Color.FromRgb(0xD9, 0x77, 0x06)
        color_sec_bg = Color.FromRgb(0xF0, 0xFD, 0xF4)
        color_sec_border = Color.FromRgb(0x16, 0xA3, 0x4A)

        items = []
        if do_floor:
            items.append({
                'key': 'floor_plan', 'kind': 'plan', 'title': 'Floor Plan',
                'w_ft': crop_w / plan_scale, 'h_ft': crop_h / plan_scale, 'scale': plan_scale,
                'bg_color': color_plan_bg, 'border_color': color_plan_border,
            })
        if do_ceiling:
            items.append({
                'key': 'ceiling_plan', 'kind': 'plan', 'title': 'Ceiling Plan',
                'w_ft': crop_w / rcp_scale, 'h_ft': crop_h / rcp_scale, 'scale': rcp_scale,
                'bg_color': color_rcp_bg, 'border_color': color_rcp_border,
            })
        if do_elevations:
            h_elev_paper = detail_h_ft / elev_scale
            if preview_cfg is not None:
                for dcfg in preview_cfg.enabled_elevation_dirs():
                    wp = (dcfg.left_extent_ft + dcfg.right_extent_ft) / elev_scale
                    items.append({
                        'key': 'elev_{}'.format(dcfg.direction), 'kind': 'detail',
                        'title': 'Elev {}'.format(dcfg.direction),
                        'w_ft': wp, 'h_ft': h_elev_paper, 'scale': elev_scale,
                        'bg_color': color_elev_bg, 'border_color': color_elev_border,
                    })
            else:
                w_sn = (w_room + 2.0 * offset) / elev_scale
                w_we = (h_room + 2.0 * offset) / elev_scale
                for d_key, wp in (('N', w_sn), ('E', w_we), ('S', w_sn), ('W', w_we)):
                    items.append({
                        'key': 'elev_{}'.format(d_key), 'kind': 'detail',
                        'title': 'Elev {}'.format(d_key),
                        'w_ft': wp, 'h_ft': h_elev_paper, 'scale': elev_scale,
                        'bg_color': color_elev_bg, 'border_color': color_elev_border,
                    })
        if do_sections:
            if preview_cfg is not None and preview_cfg.sections:
                for idx, sec in enumerate(preview_cfg.sections, 1):
                    try:
                        sw = math.hypot(sec.p2[0] - sec.p1[0], sec.p2[1] - sec.p1[1])
                    except Exception:
                        sw = w_room
                    items.append({
                        'key': 'sec_{}'.format(idx), 'kind': 'detail',
                        'title': 'Section {}'.format(idx),
                        'w_ft': sw / sec_scale, 'h_ft': detail_h_ft / sec_scale, 'scale': sec_scale,
                        'bg_color': color_sec_bg, 'border_color': color_sec_border,
                    })
            elif preview_cfg is None:
                items.append({
                    'key': 'sec_1', 'kind': 'detail',
                    'title': 'Section 1',
                    'w_ft': (w_room + offset) / sec_scale,
                    'h_ft': detail_h_ft / sec_scale,
                    'scale': sec_scale,
                    'bg_color': color_sec_bg, 'border_color': color_sec_border,
                })

        manual_pos = self._manual_layouts.get_room_positions(room_item.RoomId)
        plan = pack_views_on_sheets(
            (w_sheet, h_sheet),
            items,
            margin_ft=margin_ft,
            strip_side=strip_side,
            strip_ft=strip_ft,
            gap_ft=gap_ft,
            combined=combined,
            overflow_mode=overflow_mode,
            manual_positions=manual_pos,
        )
        self._mockup_plan = plan
        usable = plan['usable_rect']

        # Update warning banner
        warn_msg = plan.get('warning_message') or ""
        if getattr(self, 'border_layout_warning', None) is not None:
            if warn_msg:
                self.lbl_layout_warning.Text = warn_msg
                self.border_layout_warning.Visibility = Visibility.Visible
            else:
                self.border_layout_warning.Visibility = Visibility.Collapsed

        sheets = plan['sheets']
        if combined:
            total_pages = max(len(sheets), 1)
            self._mockup_page = max(0, min(self._mockup_page, total_pages - 1))
            if sheets:
                self._render_mockup_sheet(
                    self.CombinedSheetMockup, self.combined_canvas,
                    sheets[self._mockup_page], w_sheet, h_sheet,
                    580.0, 380.0, strip_side, strip_ft, usable,
                    active_guides=active_guides, guide_canvas=guide_canvas,
                )
        else:
            plan_sheets = [s for s in sheets if s['role'] == 'plans']
            detail_sheets = [s for s in sheets if s['role'] == 'details']
            total_pages = max(len(plan_sheets), len(detail_sheets), 1)
            self._mockup_page = max(0, min(self._mockup_page, total_pages - 1))
            if plan_sheets:
                p_idx = min(self._mockup_page, len(plan_sheets) - 1)
                self._render_mockup_sheet(
                    self.PlansSheetMockup, self.plans_canvas,
                    plan_sheets[p_idx], w_sheet, h_sheet,
                    300.0, 200.0, strip_side, strip_ft, usable,
                    active_guides=active_guides, guide_canvas=guide_canvas,
                )
            if detail_sheets:
                d_idx = min(self._mockup_page, len(detail_sheets) - 1)
                self._render_mockup_sheet(
                    self.ElevationsSheetMockup, self.elevations_canvas,
                    detail_sheets[d_idx], w_sheet, h_sheet,
                    300.0, 200.0, strip_side, strip_ft, usable,
                    active_guides=active_guides, guide_canvas=guide_canvas,
                )

        # Update multi-sheet pager bar
        if getattr(self, 'pnl_sheet_pager', None) is not None:
            if total_pages > 1:
                self.pnl_sheet_pager.Visibility = Visibility.Visible
                self.lbl_sheet_page.Text = "Sheet {} / {}".format(self._mockup_page + 1, total_pages)
                self.btn_sheet_prev.IsEnabled = (self._mockup_page > 0)
                self.btn_sheet_next.IsEnabled = (self._mockup_page < total_pages - 1)
            else:
                self.pnl_sheet_pager.Visibility = Visibility.Collapsed

    # ── Interactive Sheet Mockup Handlers ─────────────
    def _mockup_hit_item(self, meta, x_px, y_px):
        scale_px = meta['scale_px']
        h_sheet = meta['h_sheet']
        x_ft = x_px / scale_px
        y_ft = h_sheet - (y_px / scale_px)
        for it in reversed(meta['items']):
            hw = it['w_ft'] * 0.5
            hh = it['h_ft'] * 0.5
            if (it['cx_ft'] - hw <= x_ft <= it['cx_ft'] + hw and
                    it['cy_ft'] - hh <= y_ft <= it['cy_ft'] + hh):
                return it
        return None

    def mockup_mouse_down(self, sender, e):
        meta = self._mockup_canvas_meta.get(sender)
        if not meta:
            return
        pos = e.GetPosition(sender)
        mx, my = float(pos.X), float(pos.Y)
        hit = self._mockup_hit_item(meta, mx, my)
        mods = Keyboard.Modifiers
        multi = bool(mods & (ModifierKeys.Control | ModifierKeys.Shift))

        if hit is None:
            if not multi:
                self._mockup_selected_keys.clear()
                self._update_mockup()
            return

        sh_idx = meta['sheet_index']
        sel_id = (sh_idx, hit['key'])
        if multi:
            if sel_id in self._mockup_selected_keys:
                self._mockup_selected_keys.remove(sel_id)
                self._update_mockup()
                e.Handled = True
                return
            self._mockup_selected_keys.add(sel_id)
        else:
            if sel_id not in self._mockup_selected_keys:
                self._mockup_selected_keys = {sel_id}

        start_ft = (mx / meta['scale_px'], meta['h_sheet'] - my / meta['scale_px'])
        drag_items = {
            it['key']: (it['cx_ft'], it['cy_ft'], it['w_ft'], it['h_ft'])
            for it in meta['items']
            if (sh_idx, it['key']) in self._mockup_selected_keys
        }
        self._mockup_drag = {
            'canvas': sender,
            'sheet_index': sh_idx,
            'anchor_key': hit['key'],
            'start_ft': start_ft,
            'start_positions': drag_items,
            'usable': meta['usable'],
            'scale_px': meta['scale_px'],
            'h_sheet': meta['h_sheet'],
            'other_rects': [
                it for it in meta['items']
                if (sh_idx, it['key']) not in self._mockup_selected_keys
            ],
        }
        try:
            sender.CaptureMouse()
        except Exception:
            pass
        self._update_mockup()
        e.Handled = True

    def mockup_mouse_move(self, sender, e):
        drag = self._mockup_drag
        if drag is None or drag['canvas'] is not sender:
            return
        room_item = self._get_preview_room()
        if room_item is None:
            return
        pos = e.GetPosition(sender)
        mx, my = float(pos.X), float(pos.Y)
        cur_ft = (mx / drag['scale_px'], drag['h_sheet'] - my / drag['scale_px'])
        dx = cur_ft[0] - drag['start_ft'][0]
        dy = cur_ft[1] - drag['start_ft'][1]

        anchor_key = drag['anchor_key']
        acx0, acy0, aw, ah = drag['start_positions'][anchor_key]
        snap_tol = 8.0 / max(drag['scale_px'], 1.0)
        sn_cx, sn_cy, guides = snap_moving_rect(
            (acx0 + dx, acy0 + dy, aw, ah),
            drag['other_rects'],
            drag['usable'],
            snap_tol_ft=snap_tol,
            gap_ft=self._get_gap_ft(),
            clamp_to_usable=True,
        )
        eff_dx = sn_cx - acx0
        eff_dy = sn_cy - acy0
        sh_idx = drag['sheet_index']
        rid = room_item.RoomId
        for vkey, (ocx, ocy, _w, _h) in drag['start_positions'].items():
            self._manual_layouts.set_position(rid, sh_idx, vkey, ocx + eff_dx, ocy + eff_dy)
        self._update_mockup(active_guides=guides, guide_canvas=sender)

    def mockup_mouse_up(self, sender, e):
        if self._mockup_drag is None:
            return
        self._mockup_drag = None
        try:
            sender.ReleaseMouseCapture()
        except Exception:
            pass
        self._update_mockup()
        e.Handled = True

    def align_layout_clicked(self, sender, e):
        """Apply align/distribute command to selected mockup views."""
        room_item = self._get_preview_room()
        if room_item is None or not self._mockup_plan or not self._mockup_selected_keys:
            return
        mode_map = {
            'btn_align_left': 'align_left',
            'btn_align_right': 'align_right',
            'btn_align_top': 'align_top',
            'btn_align_bottom': 'align_bottom',
            'btn_distribute_h': 'distribute_h',
            'btn_distribute_v': 'distribute_v',
        }
        mode = mode_map.get(getattr(sender, 'Name', ''))
        if not mode:
            return
        usable = self._mockup_plan['usable_rect']
        by_sheet = {}
        for sh_idx, vkey in self._mockup_selected_keys:
            by_sheet.setdefault(sh_idx, []).append(vkey)
        rid = room_item.RoomId
        changed = False
        for sh_idx, keys in by_sheet.items():
            if sh_idx < 0 or sh_idx >= len(self._mockup_plan['sheets']):
                continue
            items = self._mockup_plan['sheets'][sh_idx]['items']
            if mode.startswith('distribute_'):
                updated = distribute_items(items, keys, mode, usable_rect=usable)
            else:
                updated = align_items(items, keys, mode, usable_rect=usable)
            for vkey, (cx, cy) in updated.items():
                self._manual_layouts.set_position(rid, sh_idx, vkey, cx, cy)
                changed = True
        if changed:
            self._update_mockup()

    def reset_layout_clicked(self, sender, e):
        """Reset manual drag/align overrides for the previewed room."""
        room_item = self._get_preview_room()
        if room_item is not None:
            reset_manual_layout(self._manual_layouts, room_item.RoomId)
        self._mockup_selected_keys.clear()
        self._mockup_page = 0
        self._update_mockup()

    def sheet_page_prev_clicked(self, sender, e):
        if self._mockup_page > 0:
            self._mockup_page -= 1
            self._mockup_selected_keys.clear()
            self._update_mockup()

    def sheet_page_next_clicked(self, sender, e):
        self._mockup_page += 1
        self._mockup_selected_keys.clear()
        self._update_mockup()

    def _try_optional_offset(self, textbox):
        """Non-raising optional offset read for live mockup preview."""
        try:
            text = (textbox.Text or "").strip() if textbox is not None else ""
            if not text:
                return None
            return self._unit.parse(text)
        except Exception:
            return None

    def _parse_optional_offset(self, textbox, label):
        """Strict optional offset parse (empty -> None)."""
        text = (textbox.Text or "").strip() if textbox is not None else ""
        if not text:
            return None
        try:
            val = self._unit.parse(text)
        except ValueError as ex:
            raise ValueError("{}: {}".format(label, ex))
        if not math.isfinite(val):
            raise ValueError("{} must be a finite number.".format(label))
        return val

    def open_sheet_clicked(self, sender, e):
        """Activate the selected generated sheet in Revit."""
        try:
            selected_idx = self.cmb_generated_sheets.SelectedIndex
            if selected_idx >= 0 and selected_idx < len(self._generated_sheets):
                selected_sheet = self._generated_sheets[selected_idx]
                uidoc.ActiveView = selected_sheet
            else:
                TaskDialog.Show("Create Room Plan", "Please select a valid generated sheet from the list.")
        except Exception as ex:
            logger.error("Open sheet error: {}".format(ex))

    # ── Toolbar handlers ──────────────────────────────
    def select_all_clicked(self, sender, e):
        for r in self._all_rooms:
            r.IsSelected = True
        self.room_datagrid.Items.Refresh()
        self._update_status()
        # Giu checkbox select-all o header khop voi nut nay.
        self.sync_header_checkbox(
            self.FindName("chk_all_room_datagrid"), self.room_datagrid, "IsSelected")

    def select_none_clicked(self, sender, e):
        for r in self._all_rooms:
            r.IsSelected = False
        self.room_datagrid.Items.Refresh()
        self._update_status()
        # Giu checkbox select-all o header khop voi nut nay.
        self.sync_header_checkbox(
            self.FindName("chk_all_room_datagrid"), self.room_datagrid, "IsSelected")

    def _init_search_timer(self):
        """Create a 150 ms DispatcherTimer to debounce txt_search filtering."""
        try:
            timer = DispatcherTimer()
            timer.Interval = TimeSpan.FromMilliseconds(150)
            timer.Tick += self._on_search_timer_tick
            self._search_timer = timer
        except Exception as ex:
            self._search_timer = None
            self._log_sheetgen_error(ex)

    def _stop_search_timer(self):
        timer = getattr(self, '_search_timer', None)
        if timer is not None:
            try:
                timer.Stop()
            except Exception:
                pass

    def _on_window_closing(self, sender, e):
        """Stop background UI timers when closing the window."""
        self._stop_search_timer()

    def _on_search_timer_tick(self, sender, e):
        self._stop_search_timer()
        self._apply_room_filter()

    def _apply_room_filter(self):
        """Filter room list using pre-indexed lowercase _search_blob (0 Revit API calls)."""
        query = (getattr(self.txt_search, 'Text', None) or "").strip().lower()
        self._filtering_rooms = True
        try:
            if not query:
                filtered = self._all_rooms
            else:
                filtered = [
                    r for r in self._all_rooms
                    if query in getattr(r, '_search_blob', "")
                ]
            self.room_datagrid.ItemsSource = to_items_source(filtered)
        finally:
            self._filtering_rooms = False
        self._update_status()

    def search_changed(self, sender, e):
        """Debounce txt_search filtering via 150 ms DispatcherTimer."""
        if getattr(self, '_initializing', False):
            return
        timer = getattr(self, '_search_timer', None)
        if timer is not None:
            try:
                timer.Stop()
                timer.Start()
                return
            except Exception as ex:
                self._log_sheetgen_error(ex)
        self._apply_room_filter()

    # ── Main action ───────────────────────────────────
    def _log_sheetgen_error(self, ex):
        try:
            import io
            import traceback
            from datetime import datetime
            log_file = get_log_path("sheetgen_errors.log")
            with io.open(log_file, "a", encoding="utf-8") as f:
                f.write(u"[{}] {}\n{}\n\n".format(
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    ex,
                    traceback.format_exc(),
                ))
        except Exception:
            pass

    def _clear_generated_sheets_ui(self):
        self._generated_sheets = []
        self.cmb_generated_sheets.Items.Clear()
        self.cmb_generated_sheets.IsEnabled = False
        self.btn_open_sheet.IsEnabled = False

    def create_plans_clicked(self, sender, e):
        if getattr(self, '_sheetgen_running', False):
            return
        self._sheetgen_running = True
        tg = None
        pending = False
        try:
            tg = DB.TransactionGroup(doc, "2Bling: SheetGen")
            tg.Start()
            res = self._create_plans(sender, e)
            if not res:
                if tg.HasStarted() and not tg.HasEnded():
                    tg.RollBack()
                return
            created_total, msg, close_after = res
            if self.is_cancelled or not created_total:
                if tg.HasStarted() and not tg.HasEnded():
                    tg.RollBack()
                self._clear_generated_sheets_ui()
                self.status_text.Text = msg
                TaskDialog.Show("Create Room Plan", msg)
            else:
                if tg.HasStarted() and not tg.HasEnded():
                    status = tg.Assimilate()
                    if status == DB.TransactionStatus.Pending:
                        raise sg.SheetGenPending("Revit is awaiting failure resolution: 2Bling: SheetGen")
                self.status_text.Text = msg
                TaskDialog.Show("Create Room Plan", msg)
                if close_after:
                    self.Close()          # with a layout the window stays for Open Selected Sheet
        except sg.SheetGenPending as ex:
            pending = True
            self._log_sheetgen_error(ex)
            logger.error("SheetGen pending failure resolution: {}".format(ex))
            self.status_text.Text = "Pending Revit failure dialog — see sheetgen_errors.log"
        except Exception as ex:
            if tg is not None:
                try:
                    if tg.HasStarted() and not tg.HasEnded():
                        tg.RollBack()
                except Exception:
                    pass
            self._clear_generated_sheets_ui()
            logger.exception("SheetGen creation interrupted: {}".format(ex))
            self._log_sheetgen_error(ex)
            TaskDialog.Show("Create Room Plan",
                            "Creation interrupted. All changes were rolled back.\n{}".format(ex))
        finally:
            if tg is not None and not pending:
                try:
                    if tg.HasStarted() and not tg.HasEnded():
                        tg.RollBack()
                except Exception:
                    pass
                try:
                    tg.Dispose()
                except Exception:
                    pass
            self._sheetgen_running = False
            self.end_progress()

    def _generator(self, options):
        """The Revit side of a run (Snippets/sheetgen.py, shared with the MCP tool)."""
        return sg.RoomSheetGen(doc, options, logger)

    def _create_plans(self, sender, e):
        """Create plan views (and optionally lay them out on sheets) for selected rooms."""
        selected_rooms = self._get_selected_rooms()
        if not selected_rooms:
            TaskDialog.Show("Create Room Plan", "Please select at least one room.")
            return None

        do_floor      = bool(self.chk_floor_plan.IsChecked)
        do_ceiling    = bool(self.chk_ceiling_plan.IsChecked)
        do_elevations = bool(self.chk_elevations.IsChecked)
        do_sections   = bool(self.chk_sections.IsChecked)
        do_layout     = bool(self.chk_layout_on_sheet.IsChecked)

        if not do_floor and not do_ceiling and not do_elevations and not do_sections:
            TaskDialog.Show("Create Room Plan", "Please select at least one view type.")
            return None

        missing = []
        for enabled, type_id, label in (
                (do_floor, self._floor_plan_type_id, "Floor Plan"),
                (do_ceiling, self._ceiling_plan_type_id, "Ceiling Plan"),
                (do_elevations, self._elevation_type_id, "Elevation"),
                (do_sections, self._section_type_id, "Section")):
            if enabled and type_id is None:
                missing.append(label)
        tb_name = self.cmb_titleblock.SelectedItem
        tb_id = self._titleblock_map.get(tb_name) if tb_name else None
        if missing or (do_layout and tb_id is None):
            TaskDialog.Show("Create Room Plan", "Missing required types: " +
                            ", ".join(missing + (["Title Block"] if do_layout and tb_id is None else [])))
            return None
        try:
            try:
                offset_ft = self._unit.parse(self.txt_offset.Text)
            except ValueError as ex:
                raise ValueError("Crop offset: {}".format(ex))
            if not math.isfinite(offset_ft) or offset_ft < 0:
                raise ValueError("Crop offset must be zero or more.")
            top_offset_ft = self._parse_optional_offset(self.txt_top_offset, "Top offset")
            bottom_offset_ft = self._parse_optional_offset(self.txt_bottom_offset, "Bottom offset")
            if do_floor:
                for item in selected_rooms:
                    qty = int(item.GenQty)
                    if qty < 0 or float(item.GenQty) != qty:
                        raise ValueError("Floor plan quantity must be a non-negative integer.")
        except (ValueError, TypeError, OverflowError) as ex:
            TaskDialog.Show("Create Room Plan", "Invalid creation settings: {}".format(ex))
            return None

        def template_id(combo, mapping):
            name = combo.SelectedItem
            return mapping.get(name) if name != "<None>" else None

        strip_side, strip_ft = self._get_strip_config()
        margin_ft = self._get_margin_ft()
        gap_ft = self._get_gap_ft()
        overflow_mode = self._get_overflow_mode()
        sheet_size_ft = self._get_preview_sheet_size() if do_layout else None
        gen = self._gen = self._generator({
            'floor': do_floor, 'ceiling': do_ceiling,
            'elevations': do_elevations, 'sections': do_sections,
            'floor_type_id': self._floor_plan_type_id,
            'ceiling_type_id': self._ceiling_plan_type_id,
            'elevation_type_id': self._elevation_type_id,
            'section_type_id': self._section_type_id,
            'floor_template_id': template_id(self.cmb_plan_template, self._plan_template_map),
            'ceiling_template_id': template_id(self.cmb_rcp_template, self._rcp_template_map),
            'elevation_template_id': template_id(self.cmb_elev_template, self._elev_template_map),
            'section_template_id': template_id(self.cmb_section_template, self._section_template_map),
            'offset_ft': offset_ft,
            'top_offset_ft': top_offset_ft,
            'bottom_offset_ft': bottom_offset_ft,
            'preview_configs': self._preview_configs,
            'cropbox_visible': bool(self.chk_cropbox_visible.IsChecked),
            'strip_side': strip_side, 'strip_ft': strip_ft,
            'margin_ft': margin_ft, 'gap_ft': gap_ft,
            'overflow_mode': overflow_mode,
            'manual_layouts': self._manual_layouts,
            'sheet_size_ft': sheet_size_ft,
        })
        gen.seed_names()

        room_results = []
        self.begin_progress(len(selected_rooms), disable=[sender])
        for _sg_idx, room_item in enumerate(selected_rooms):
            if not self.step_progress(_sg_idx, "Processing room {}/{}...".format(_sg_idx + 1, len(selected_rooms))):
                break
            result = gen.create_room(room_item)
            if result is not None:
                room_results.append(result)
        created_count = gen.created
        error_count = gen.errors

        # ── Sheet Layout ────────────────────────────────
        sheets_created = 0
        self._clear_generated_sheets_ui()
        if do_layout and room_results and not self.is_cancelled:
            combined = bool(self.rdo_layout_combined.IsChecked)
            for layout_index, result in enumerate(room_results):
                if not self.step_progress(layout_index, "Laying out room {}/{}...".format(layout_index + 1, len(room_results))):
                    break
                try:
                    sheets = self._layout_views_on_sheets(result, tb_id, combined)
                    sheets_created += len(sheets)
                    self._generated_sheets.extend(sheets)
                except Exception as ex:
                    error_count += 1
                    logger.error("Sheet layout error for {}: {}".format(
                        result['room_item'].Name, ex))

            if self._generated_sheets and not self.is_cancelled:
                self.cmb_generated_sheets.Items.Clear()
                for sh in self._generated_sheets:
                    sheet_num = sh.get_Parameter(DB.BuiltInParameter.SHEET_NUMBER)
                    num_str = sheet_num.AsString() if sheet_num else "???"
                    self.cmb_generated_sheets.Items.Add("{} - {}".format(num_str, sh.Name))
                self.cmb_generated_sheets.SelectedIndex = 0
                self.cmb_generated_sheets.IsEnabled = True
                self.btn_open_sheet.IsEnabled = True

        # ── Result ─────────────────────────────────────
        if self.is_cancelled:
            msg = "Cancelled — all changes were rolled back."
        else:
            msg = "{} view(s) created.".format(created_count)
            if sheets_created:
                msg += "\n{} sheet(s) created.".format(sheets_created)
        if error_count > 0:
            msg += "\n{} error(s) — see output for details.".format(error_count)

        created_total = created_count + sheets_created
        return (created_total, msg, (not do_layout))

    def _layout_views_on_sheets(self, result, titleblock_id, combined):
        return self._gen.layout(result, titleblock_id, combined, use_group=False)

    # ── Select-all o header cot checkbox ────────────────────────────────
    # toggle_all_rows() nam trong T3WPFWindow: no chay tren grid.Items nen chi
    # dong dang hien thi (sau filter/sort) bi doi, dung nhu nguoi dung thay.

    def select_all_room_datagrid_clicked(self, sender, e):
        """Header checkbox: chon/bo chon moi dong dang hien thi cua room_datagrid."""
        self.toggle_all_rows(self.room_datagrid, "IsSelected", sender.IsChecked)
        self._update_status()
        self._update_mockup()


# ╔╦╗╔═╗╦╔╗╔
# ║║║╠═╣║║║║
# ╩ ╩╩ ╩╩╝╚╝ MAIN
# ==================================================
def show_sheet_gen_dialog(doc=None, uidoc=None):
    d = doc
    if d is None:
        try:
            d = revit.doc
        except Exception:
            d = None
    if d is None:
        forms.alert("No active Revit document found.", title="SheetGen")
        return
    u = uidoc
    if u is None:
        try:
            u = revit.uidoc
        except Exception:
            u = None
    try:
        window = CreateRoomPlanWindow(d, u)
        window.ShowDialog()
    except Exception as ex:
        logger.error("SheetGen error: {}".format(ex))
        import traceback
        logger.error(traceback.format_exc())

if __name__ == '__main__':
    show_sheet_gen_dialog()
