# -*- coding: utf-8 -*-
"""
CAD to Elements — convert CAD linework into Revit elements.

One window, nine modes (rail tiles), ONE fixed layout:

    A  CAD SOURCE | LEVEL          shared by every mode, selection persists
    B  mode title + description
    C  options card                same row skeleton in every mode
    D  CAD layers                  same toolbar / list / tally in every mode

Switching mode only swaps which `opt_<mode>` grid is visible inside the fixed
options card and re-ticks that mode's own layer selection — nothing moves.

Modes: Walls · Floors · Ceilings · Rooms · Columns · Beams · Grids · Lines ·
MEP Runs (ducts, pipes, cable trays, conduits).

Rules deciding WHAT gets created live in `Snippets/_cad_geometry.py` (pure,
unit-tested); Revit calls in `Snippets/_cad_revit.py` (one transaction per
run). Every run shows the count first (P5 confirm), then a result with counts.

Units: every length the user types or reads is in the project's length unit
(Manage > Project Units > Length), read each time the window opens through
`Snippets/_units.py`. Labels get the unit ("HEIGHT (MM)", "HEIGHT (FT-IN)"),
defaults are written in it, and typed text is parsed by it (a bare number is
in the project unit; "1200 mm", "1.2 m" or 3'-6" always work). Column size
rounding and the per-size column type names use mm / inches (`paper_unit`).

Copyright (c) 2026 T3Lab
"""
import os

from System.Windows import Visibility, RoutedEventHandler
from System.Windows.Controls import CheckBox, ComboBoxItem
from System.Windows.Input import Key

import Autodesk.Revit.DB as DB
from pyrevit import revit

from t3pro.GUI.WPF_Base import T3WPFWindow
from t3pro.GUI.T3Dialog import show_info, show_warning, show_error, confirm
from t3pro.GUI.WallThicknessPickerDialog import pick_wall_thicknesses
from t3pro.GUI.GapLayerPickerDialog import pick_gap_layers
from t3pro.GUI.DoorPlacementPickerDialog import pick_door_groups
from t3pro.GUI.WindowPlacementPickerDialog import pick_window_groups
from t3pro.Snippets import _cad_geometry as geo
from t3pro.Snippets import _cad_revit as cr
from t3pro.Snippets import _cad_plan as cp
from t3pro.Snippets._compat import disposing, eid_value
from t3pro.Snippets._units import project_length_unit, paper_unit

_XAML_HUB = os.path.join(os.path.dirname(__file__), "Tools", "CADToElements.xaml")
TITLE = "CAD to Elements Pro"

ROUND_SKIP = {"element": None, "name": "(Skip circles)"}
DOUBLE_DOOR_SKIP = {"element": None, "name": "(Skip double doors)"}
SLIDING_DOOR_SKIP = {"element": None, "name": "(Skip sliding doors)"}
UNCONNECTED = {"element": None, "name": "Unconnected (use height)"}
WALL_SNAP_CHOICES = [
    {"name": "Standard (100/110/150/200/220/250/300)", "mode": "standard", "step": 10},
    {"name": "Round 10 mm", "mode": "step", "step": 10},
    {"name": "Round 5 mm", "mode": "step", "step": 5},
    {"name": "Exact 1 mm", "mode": "exact", "step": 1},
]
DOOR_SNAP_CHOICES = [
    {"name": "Round 50 mm", "mode": "step50"},
    {"name": "Round 10 mm", "mode": "step10"},
    {"name": "Exact 1 mm", "mode": "exact"},
]
WALL_JOIN_MODE_CHOICES = [
    {"name": "By selected gap layers (Smart)", "mode": "gap_layers"},
    {"name": "Any gap <= Max", "mode": "any_gap"},
]

# Every model length of the options card except the MEP ones (those follow
# geo.MEP_CATEGORIES): TextBox, label without the unit, default kept in mm.
# When the window opens the label `lbl_<same suffix>` gets the project unit and
# the TextBox the default written in that unit.
LENGTH_FIELDS = (
    ("txt_wall_height", "HEIGHT", 3000),
    ("txt_wall_offset", "BASE OFFSET", 0),
    ("txt_wall_min_thk", "MIN THICKNESS", 60),
    ("txt_wall_max_thk", "MAX THICKNESS", 450),
    ("txt_wall_thickness", "UNPAIRED THICKNESS", 200),
    ("txt_wall_join_max_gap", "MAX GAP", 2500),
    ("txt_door_height", "DOOR HEIGHT", 2200),
    ("txt_door_sill", "SILL HEIGHT", 0),
    ("txt_door_min_leaf", "MIN LEAF", 450),
    ("txt_door_max_leaf", "MAX LEAF", 1450),
    ("txt_window_height", "HEIGHT", 1400),
    ("txt_window_sill", "SILL HEIGHT", 900),
    ("txt_floor_offset", "HEIGHT OFFSET", 0),
    ("txt_part_thickness", "PART THICKNESS", 200),
    ("txt_ceiling_offset", "HEIGHT OFFSET", 2700),
    ("txt_ceiling_part_thickness", "PART THICKNESS", 25),
    ("txt_column_height", "HEIGHT", 3000),
    ("txt_beam_offset", "TOP OFFSET", -50),
    ("txt_beam_min_width", "MIN WIDTH", 50),
    ("txt_beam_max_width", "MAX WIDTH", 1500),
    ("txt_grid_extend", "EXTEND ENDS", 0),
    ("txt_grid_min_length", "MIN LENGTH", 1000),
    ("txt_lines_offset", "OFFSET FROM LEVEL", 0),
)

# Column SIZE ROUNDING is a step for type sizes, which are written in mm or
# inches (`paper_unit`), never in m / ft: 10 mm in decimal feet reads "0.03"
# (9.1 mm) and would turn a 400 mm column into 402 mm. Default per unit tag.
COLUMN_ROUNDING_DEFAULT = {"mm": 10, "in": 0.5}


def label_name(field):
    """txt_wall_height -> lbl_wall_height (the label above the TextBox)."""
    return "lbl_" + field[len("txt_"):]


def with_unit(unit, feet):
    """A length for a sentence: '2800 mm', '2.8 m', 9' - 2 1/4" (ft-in and
    fractional inches already carry their ' and " marks)."""
    text = unit.text(feet)
    return text if unit.style != "decimal" else u"{} {}".format(text, unit.tag)


class _InputError(Exception):
    """A field the user has to fix; the message is shown as-is."""


class LayerRow(object):
    """One CAD layer in the shared list. `count` is text for the grid."""

    def __init__(self, geom):
        self.geom = geom
        self.name = geom.name
        self.is_selected = False
        self.count = "0"


def _counted(n, noun):
    """'1 wall' / '3 walls' — nouns are given in the plural."""
    if n == 1 and noun.endswith("s"):
        noun = noun[:-1]
    return u"{} {}".format(n, noun)


class CADToElementsWindow(T3WPFWindow):
    AI_TOOL = "CADToElements"

    # ------------------------------------------------------------------
    # Construction — everything is loaded here (rule S7), not on Loaded
    # ------------------------------------------------------------------

    def __init__(self):
        T3WPFWindow.__init__(self, _XAML_HUB)
        self._doc = revit.doc
        self._uidoc = revit.uidoc
        # Read on every open, never at import: the module outlives the project.
        self._unit = project_length_unit(self._doc)
        self._size_unit = paper_unit(self._unit)     # column type sizes: mm / inches
        self._mode = "wall"
        self._mep_key = "duct"
        self._mep_values = {}
        self._mep_types = {}
        self._mep_systems = {}
        self._column_structural = None
        self._cad_list = []
        self._levels = []
        self._rows = []
        self._layers_dict = {}
        self._gap_layers_by_cad = {}
        self._selected = dict((k, set()) for k in geo.MODE_KEYS)
        self._lists = {}
        self._busy = True

        self._tiles = dict((k, getattr(self, "btn_mode_" + k)) for k in geo.MODE_KEYS)
        self._panels = dict((k, getattr(self, "opt_" + k)) for k in geo.MODE_KEYS)

        # Row checkbox clicks bubble to the grid; the bridge has already
        # written the row by then, so the tally reads the new state.
        self._row_click_handler = RoutedEventHandler(self._on_row_checkbox_click)
        self.grid_layers.AddHandler(CheckBox.ClickEvent, self._row_click_handler, True)
        self.PreviewKeyDown += self._on_key_down

        self._apply_units()
        self._load_all(scan=False)
        self._busy = False
        self._apply_mode("wall")
        self.init_ai_badge()
        # The DWG scan grows with the drawing (4.6 s before the window showed,
        # 2026-11-17 open_times.log): show the window first, then read layers.
        self._first_scan_handler = self._on_first_render
        self.ContentRendered += self._first_scan_handler

    def _on_first_render(self, sender, e):
        try:
            self.ContentRendered -= self._first_scan_handler
        except Exception:
            pass
        self._busy = True
        try:
            self._scan_current_cad()
        finally:
            self._busy = False
        self._apply_mode(self._mode)

    # ------------------------------------------------------------------
    # Units — labels, defaults and hints in the project's length unit
    # ------------------------------------------------------------------

    def _apply_units(self):
        unit, size_unit = self._unit, self._size_unit
        for field, label, default_mm in LENGTH_FIELDS:
            getattr(self, label_name(field)).Text = unit.label(label)
            getattr(self, field).Text = unit.default_text(default_mm)
        self.lbl_column_rounding.Text = size_unit.label("SIZE ROUNDING")
        self.txt_column_rounding.Text = size_unit.text(
            size_unit.to_feet(COLUMN_ROUNDING_DEFAULT.get(size_unit.tag, 10)))
        self.lbl_mep_height.Text = unit.label("HEIGHT")
        self.lbl_mep_offset.Text = unit.label("OFFSET FROM LEVEL")
        self.txt_wall_hint.Text = (u"Two parallel lines up to {} apart make one wall on their "
                                   u"centerline.".format(self._len(geo.MAX_WALL_THICKNESS)))
        self.txt_column_hint.Text = (u"Shapes from {} to {} across are read; a column drawn "
                                     u"twice is placed once.".format(
                                         self._len(geo.mm(geo.FOOTPRINT_MIN_MM)),
                                         self._len(geo.mm(geo.FOOTPRINT_MAX_MM))))

    def _len(self, feet, unit=None):
        """A length (feet) as the user reads it: '2800 mm' / 9' - 2 1/4"."""
        return with_unit(unit or self._unit, feet)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def _load_all(self, scan=True):
        keep_cad = self._current_cad_id()
        keep_level = self._current_level_id()
        self._cad_list = cr.get_cad_instances(self._doc)
        self._fill("cmb_cad_files", self._cad_list, "No CAD file in this model",
                   default=self._index_of(self._cad_list, keep_cad))
        self._levels = cr.get_levels(self._doc)
        for lv in self._levels:
            lv["label"] = u"{} ({})".format(lv["name"], self._len(lv["elevation"]))
        self._fill("cmb_levels", self._levels, "No level in this model", label="label",
                   default=self._default_level_index(keep_level))
        self._fill_types()
        self._fill_level_dependent()
        if scan:
            self._scan_current_cad()

    def _fill_types(self):
        doc = self._doc
        self._fill("cmb_wall_type", cr.get_basic_wall_types(doc), "No basic wall type loaded",
                   prefer=("generic",))
        self._fill("cmb_wall_snap", WALL_SNAP_CHOICES, "Standard", default=0)
        self._fill("cmb_wall_join_mode", WALL_JOIN_MODE_CHOICES, "Smart", default=0)
        door_syms = cr.get_door_types(doc)
        self._fill("cmb_door_single_type", door_syms, "No door family loaded",
                   prefer=("single", "m_single", "1", "flush"))
        double_default = 0
        for i, s in enumerate(door_syms):
            low = s["name"].lower()
            if "double" in low or "2 " in low or "2_" in low or "hai" in low:
                double_default = i + 1
                break
        self._fill("cmb_door_double_type", [DOUBLE_DOOR_SKIP] + door_syms,
                   "No door family loaded", default=double_default)
        sliding_default = 0
        for i, s in enumerate(door_syms):
            low = s["name"].lower()
            if any(k in low for k in ("sliding", "slide", "pocket", "lua")):
                sliding_default = i + 1
                break
        self._fill("cmb_door_sliding_type", [SLIDING_DOOR_SKIP] + door_syms,
                   "No door family loaded", default=sliding_default)
        self._fill("cmb_door_snap", DOOR_SNAP_CHOICES, "Round 50 mm", default=0)
        window_syms = cr.get_window_types(doc)
        self._fill("cmb_window_type", window_syms, "No window family loaded",
                   prefer=("fixed", "casement", "window", "m_"))
        self._fill("cmb_window_width_snap", DOOR_SNAP_CHOICES, "Round 50 mm", default=0)
        self._fill("cmb_floor_type", cr.get_floor_types(doc), "No floor type loaded")
        self._fill("cmb_ceiling_type", cr.get_ceiling_types(doc), "No ceiling type loaded")
        cats = cr.get_ds_categories()
        for name, prefer in (("cmb_wall_part_category", "walls"),
                             ("cmb_part_category", "floors"),
                             ("cmb_ceiling_part_category", "ceilings"),
                             ("cmb_beam_part_category", "structural framing")):
            self._fill(name, cats, "No category", prefer=(prefer,), exact=True)
        self._fill("cb_beam_types",
                   cr.get_symbols(doc, DB.BuiltInCategory.OST_StructuralFraming),
                   "No structural framing family loaded")
        self._fill("cmb_grid_type", cr.get_grid_types(doc), "No grid type loaded")
        self._fill("cmb_line_style", cr.get_line_styles(doc), "No line style found",
                   prefer=("thin",))
        for c in geo.MEP_CATEGORIES:
            self._mep_types[c["key"]] = cr.get_mep_types(doc, c["key"])
            self._mep_systems[c["key"]] = cr.get_mep_systems(doc, c["key"])
        self._column_structural = None
        self._fill_column_types()
        self._fill_mep(self._mep_key, restore=True)

    def _fill_column_types(self):
        structural = self._checked(self.rb_column_structural)
        if structural == self._column_structural:
            return
        self._column_structural = structural
        bic = (DB.BuiltInCategory.OST_StructuralColumns if structural
               else DB.BuiltInCategory.OST_Columns)
        syms = cr.get_symbols(self._doc, bic)
        self._fill("cmb_column_type", syms,
                   "No {} column family loaded".format("structural" if structural else "architectural"),
                   prefer=("rectangular", "concrete", "square"))
        round_default = 0
        for i, s in enumerate(syms):
            low = s["name"].lower()
            if "round" in low or "circular" in low or "pipe" in low:
                round_default = i + 1
                break
        self._fill("cmb_column_round_type", [ROUND_SKIP] + syms, "No column family loaded",
                   default=round_default)

    def _fill_level_dependent(self):
        level = self._pick("cmb_levels")
        views = cr.get_plan_views(self._doc, level["id"]) if level else []
        active = 0
        try:
            av_id = eid_value(self._doc.ActiveView.Id)
            for i, v in enumerate(views):
                if eid_value(v["id"]) == av_id:
                    active = i
        except Exception:
            pass
        self._fill("cmb_room_view", views, "No floor plan of this level", default=active)
        above = []
        if level is not None:
            above = [lv for lv in self._levels if lv["elevation"] > level["elevation"] + 1e-6]
        self._fill("cmb_wall_top_level", [UNCONNECTED] + above, "No level", default=0)
        self._fill("cmb_column_top_level", [UNCONNECTED] + above, "No level",
                   default=1 if above else 0)
        self._sync_wall_top_label()
        self._update_enabling()

    def _scan_current_cad(self):
        cad = self._pick("cmb_cad_files")
        layers = {}
        if cad is not None:
            self._set_status(u"Reading layers of {}…".format(cad["name"]))
            self._do_events()
            try:
                layers = cr.scan_cad(self._doc, cad["element"])
            except Exception as ex:
                self._set_status(u"Could not read {}: {}".format(cad["name"], ex), "danger")
                layers = {}
        self._layers_dict = layers
        self._rows = [LayerRow(layers[n]) for n in sorted(layers, key=lambda s: s.lower())]
        self._restore_selection()
        self._update_counts()
        self._apply_filter()
        if cad is not None:
            cid = cad["id"]
            if cid not in self._gap_layers_by_cad:
                self._gap_layers_by_cad[cid] = cp.auto_detect_gap_layers(list(layers.keys()))
        self._update_gap_layers_summary()
        if cad is None:
            self._set_status("No CAD file in this model — import or link a DWG first.", "warning")
        elif cad is not None and self._rows:
            self._set_status(u"Read {} layers from {}.".format(len(self._rows), cad["name"]))

    # ------------------------------------------------------------------
    # Combo helpers
    # ------------------------------------------------------------------

    def _fill(self, name, items, empty_text, label="name", default=0, prefer=None, exact=False):
        combo = getattr(self, name)
        combo.Items.Clear()
        self._lists[name] = list(items)
        if not items:
            hint = ComboBoxItem()
            hint.Content = empty_text
            hint.IsEnabled = False
            combo.Items.Add(hint)
            combo.SelectedIndex = 0
            return
        for it in items:
            combo.Items.Add(it[label])
        if prefer:
            for i, it in enumerate(items):
                low = it[label].lower()
                if any((low == p) if exact else (p in low) for p in prefer):
                    default = i
                    break
        combo.SelectedIndex = default if 0 <= default < len(items) else 0

    def _pick(self, name):
        items = self._lists.get(name) or []
        idx = getattr(self, name).SelectedIndex
        return items[idx] if 0 <= idx < len(items) else None

    @staticmethod
    def _index_of(items, item_id):
        for i, it in enumerate(items):
            if item_id is not None and it.get("id") == item_id:
                return i
        return 0

    def _current_cad_id(self):
        cad = self._pick("cmb_cad_files") if "cmb_cad_files" in self._lists else None
        return cad["id"] if cad else None

    def _current_level_id(self):
        lv = self._pick("cmb_levels") if "cmb_levels" in self._lists else None
        return eid_value(lv["id"]) if lv else None

    def _default_level_index(self, keep_id):
        wanted = keep_id
        if wanted is None:
            try:
                gen = self._doc.ActiveView.GenLevel
                wanted = eid_value(gen.Id) if gen is not None else None
            except Exception:
                wanted = None
        for i, lv in enumerate(self._levels):
            if wanted is not None and eid_value(lv["id"]) == wanted:
                return i
        return 0

    @staticmethod
    def _checked(ctrl):
        try:
            return bool(ctrl.IsChecked)
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Status line
    # ------------------------------------------------------------------

    def _set_status(self, msg, state="ok"):
        try:
            self.txt_status.Text = msg
        except Exception:
            pass
        key = {"ok": "T3.Success.Accent", "warning": "T3.Warning.Accent",
               "danger": "T3.Danger.Accent"}.get(state, "T3.Success.Accent")
        try:
            brush = self.TryFindResource(key)
            if brush is not None:
                self.dot_status.Fill = brush
        except Exception:
            pass

    def _update_status(self, text):
        """Progress messages from T3WPFWindow.step_progress land here."""
        self._set_status(text)

    # ------------------------------------------------------------------
    # Modes
    # ------------------------------------------------------------------

    def mode_tile_clicked(self, sender, e):
        self._apply_mode(str(sender.Tag))

    def _apply_mode(self, key):
        if key not in self._panels:
            return
        self._store_selection()
        self._mode = key
        for k, tile in self._tiles.items():
            tile.IsChecked = (k == key)
        for k, panel in self._panels.items():
            panel.Visibility = Visibility.Visible if k == key else Visibility.Collapsed
        m = geo.mode(key)
        self.txt_mode_title.Text = m["title"]
        self.txt_mode_desc.Text = m["desc"]
        try:
            self.grid_layers.Columns[2].Header = geo.COUNT_HEADERS[m["count_kind"]]
        except Exception:
            pass
        self._restore_selection()
        self._update_counts()
        self._apply_filter()
        self._update_run_label()
        self._update_enabling()

    def _update_run_label(self):
        verb = geo.mode(self._mode)["verb"]
        if self._mode == "mep":
            verb = geo.mep_category(self._mep_key)["verb"]
        self.btn_run.Content = verb

    def create_as_changed(self, sender, e):
        if self._busy:
            return
        if self._mode == "column":
            self._fill_column_types()
        self._update_enabling()

    def column_top_level_changed(self, sender, e):
        self._update_enabling()

    def door_auto_flip_changed(self, sender, e):
        if not self._busy:
            self._update_enabling()

    def door_detect_sliding_changed(self, sender, e):
        if not self._busy:
            self._update_enabling()

    def wall_top_level_changed(self, sender, e):
        if not self._busy:
            self._sync_wall_top_label(swap_default=True)

    def _sync_wall_top_label(self, swap_default=False):
        top = self._pick("cmb_wall_top_level")
        constrained = top is not None and top.get("element") is not None
        self.lbl_wall_height.Text = self._unit.label("TOP OFFSET" if constrained else "HEIGHT")
        if swap_default:
            cur = (self.txt_wall_height.Text or "").strip()
            default_h = self._unit.default_text(3000)
            default_zero = self._unit.default_text(0)
            if constrained and cur == default_h:
                self.txt_wall_height.Text = default_zero
            elif not constrained and cur == default_zero:
                self.txt_wall_height.Text = default_h

    def _update_enabling(self):
        """Inside a mode, fields that do not apply are disabled — never hidden."""
        c = self._checked
        wall_part = c(self.rb_wall_part_mode)
        for ctrl in (self.cmb_wall_type, self.chk_wall_match_thickness, self.chk_structural,
                     self.chk_wall_auto_join):
            ctrl.IsEnabled = not wall_part
        self.cmb_wall_part_category.IsEnabled = wall_part
        join_mode_item = self._pick("cmb_wall_join_mode")
        smart_join = (join_mode_item or {}).get("mode", "gap_layers") == "gap_layers"
        self.chk_wall_join_corners.IsEnabled = smart_join
        self.btn_pick_gap_layers.IsEnabled = smart_join and bool(self._layers_dict)
        self.chk_door_invert_hand.IsEnabled = c(self.chk_door_auto_flip)
        self.cmb_door_sliding_type.IsEnabled = c(self.chk_door_detect_sliding)

        floor_part = c(self.rb_part_mode)
        self.cmb_floor_type.IsEnabled = not floor_part
        self.chk_floor_structural.IsEnabled = not floor_part
        self.txt_part_thickness.IsEnabled = floor_part
        self.cmb_part_category.IsEnabled = floor_part

        ceil_part = c(self.rb_ceiling_part_mode)
        self.cmb_ceiling_type.IsEnabled = not ceil_part
        self.txt_ceiling_part_thickness.IsEnabled = ceil_part
        self.cmb_ceiling_part_category.IsEnabled = ceil_part

        lines_only = c(self.rb_room_lines)
        self.cmb_room_view.IsEnabled = not c(self.rb_room_only)
        self.txt_room_name.IsEnabled = not lines_only
        self.chk_room_skip_existing.IsEnabled = not lines_only

        top = self._pick("cmb_column_top_level")
        self.txt_column_height.IsEnabled = top is None or top.get("element") is None

        beam_part = c(self.rb_beam_part_mode)
        self.cb_beam_types.IsEnabled = not beam_part
        self.chk_beam_match_size.IsEnabled = not beam_part
        self.cmb_beam_part_category.IsEnabled = beam_part

        auto = c(self.rb_grid_autoname)
        self.txt_grid_start_number.IsEnabled = auto
        self.txt_grid_start_letter.IsEnabled = auto

        self.txt_lines_offset.IsEnabled = not c(self.rb_lines_detail)

        cat = geo.mep_category(self._mep_key)
        double = cat["double"] and self.cmb_mep_line_mode.SelectedIndex == 1
        self.cmb_mep_system.IsEnabled = cat["system"]
        self.cmb_mep_line_mode.IsEnabled = cat["double"]
        self.txt_mep_width.IsEnabled = not double
        self.txt_mep_height.IsEnabled = cat["height"]

    # ── MEP category (ducts / pipes / cable trays / conduits) ──

    def mep_category_changed(self, sender, e):
        if self._busy:
            return
        key = str(sender.Tag)
        if key != self._mep_key:
            self._save_mep(self._mep_key)
            self._fill_mep(key, restore=True)
            self._update_run_label()
            self._update_counts()
            self._update_tally()

    def mep_line_mode_changed(self, sender, e):
        if not self._busy:
            self._update_enabling()

    def _save_mep(self, key):
        self._mep_values[key] = dict(
            type=self.cmb_mep_type.SelectedIndex, system=self.cmb_mep_system.SelectedIndex,
            line=self.cmb_mep_line_mode.SelectedIndex, width=self.txt_mep_width.Text,
            height=self.txt_mep_height.Text, offset=self.txt_mep_offset.Text)

    def _fill_mep(self, key, restore):
        self._mep_key = key
        cat = geo.mep_category(key)
        busy, self._busy = self._busy, True
        try:
            self.lbl_mep_type.Text = cat["type_label"].upper()
            self.lbl_mep_width.Text = self._unit.label(cat["width_label"])
            self._fill("cmb_mep_type", self._mep_types.get(key, []),
                       "No {} loaded — load an MEP template".format(cat["type_label"]))
            if cat["system"]:
                self._fill("cmb_mep_system", self._mep_systems.get(key, []),
                           "No system type loaded")
            else:
                self._fill("cmb_mep_system", [], "Not used for {}".format(cat["noun"]))
            saved = self._mep_values.get(key) if restore else None
            if saved:
                for name, idx in (("cmb_mep_type", saved["type"]), ("cmb_mep_system", saved["system"])):
                    combo = getattr(self, name)
                    if 0 <= idx < combo.Items.Count:
                        combo.SelectedIndex = idx
                self.cmb_mep_line_mode.SelectedIndex = saved["line"] if cat["double"] else 0
                self.txt_mep_width.Text = saved["width"]
                self.txt_mep_height.Text = saved["height"]
                self.txt_mep_offset.Text = saved["offset"]
            else:
                self.cmb_mep_line_mode.SelectedIndex = 0
                unit = self._unit
                self.txt_mep_width.Text = unit.default_text(cat["width"])
                self.txt_mep_height.Text = unit.default_text(cat["height_mm"]) if cat["height_mm"] else ""
                self.txt_mep_offset.Text = unit.default_text(cat["offset"])
        finally:
            self._busy = busy
        self._update_enabling()

    # ------------------------------------------------------------------
    # Source / level
    # ------------------------------------------------------------------

    def cad_file_changed(self, sender, e):
        if not self._busy:
            self._scan_current_cad()

    def level_changed(self, sender, e):
        if not self._busy:
            self._fill_level_dependent()

    def refresh_clicked(self, sender, e):
        self._rescan()

    def _rescan(self):
        self._store_selection()
        self._busy = True
        try:
            self._load_all()
        finally:
            self._busy = False
        self._apply_mode(self._mode)

    def _on_key_down(self, sender, e):
        if e.Key == Key.F5:
            self._rescan()
            e.Handled = True

    # ------------------------------------------------------------------
    # Layer list (shared by every mode)
    # ------------------------------------------------------------------

    def _store_selection(self):
        if self._rows:
            self._selected[self._mode] = set(r.name for r in self._rows if r.is_selected)

    def _restore_selection(self):
        chosen = self._selected.get(self._mode, set())
        for r in self._rows:
            r.is_selected = r.name in chosen

    def _count_kind(self):
        return geo.mode(self._mode)["count_kind"]

    def _update_counts(self):
        kind = self._count_kind()
        for r in self._rows:
            try:
                r.count = str(r.geom.count(kind))
            except Exception:
                r.count = "0"

    def _visible_rows(self):
        try:
            text = (self.txt_layer_search.Text or "").strip().lower()
        except Exception:
            text = ""
        hide_empty = self._checked(self.chk_hide_empty_layers)
        out = []
        for r in self._rows:
            if text and text not in r.name.lower():
                continue
            if hide_empty and not r.is_selected:
                try:
                    if int(r.count) <= 0:
                        continue
                except ValueError:
                    pass
            out.append(r)
        return out

    def hide_empty_layers_changed(self, sender, e):
        self._apply_filter()

    def _apply_filter(self):
        shown = self._visible_rows()
        self.set_items_source(self.grid_layers, shown)
        self.txt_layers_empty.Visibility = Visibility.Collapsed if shown else Visibility.Visible
        self._sync_header()
        self._update_tally()

    def _refresh_rows(self):
        try:
            self.grid_layers.Items.Refresh()
        except Exception:
            pass
        self._sync_header()
        self._update_tally()

    def _sync_header(self):
        try:
            self.sync_header_checkbox(self.chk_all_grid_layers, self.grid_layers, "is_selected")
        except Exception:
            pass

    def _update_tally(self):
        kind = self._count_kind()
        unit = geo.COUNT_HEADERS[kind].lower()
        selected = [r for r in self._rows if r.is_selected]
        total = 0
        for r in selected:
            try:
                total += int(r.count)
            except ValueError:
                pass
        text = u"{} of {} layers selected · {} {}".format(len(selected), len(self._rows), total, unit)
        shown = len(self._visible_rows())
        if shown != len(self._rows):
            text += u" · showing {}".format(shown)
        self.txt_layer_tally.Text = text

    def layer_search_changed(self, sender, e):
        self._apply_filter()

    def select_all_grid_layers_clicked(self, sender, e):
        self.toggle_all_rows(self.grid_layers, "is_selected", sender.IsChecked)
        self._store_selection()
        self._refresh_rows()

    def _on_row_checkbox_click(self, sender, e):
        self._store_selection()
        self._sync_header()
        self._update_tally()

    # ------------------------------------------------------------------
    # AI Select — semantic match of layer names (T3 AI Mode)
    # ------------------------------------------------------------------

    def ai_select_clicked(self, sender, e):
        if not self.ai_require():
            return
        names = [r.name for r in self._rows]
        if not names:
            show_info("There are no CAD layers to choose from.", title="AI Select",
                      details="Pick a CAD file under CAD SOURCE first.", owner=self)
            return
        mode_key = self._mode
        label = geo.mode(mode_key)["ai_label"]
        if mode_key == "mep":
            label = geo.mep_category(self._mep_key)["ai_label"]
        system_prompt = (
            "You are an expert BIM manager and CAD/Revit specialist. You read AutoCAD/DWG "
            "layer names and decide which layers hold a given building element category. "
            "Return JSON: {\"matched_layers\": [\"LAYER1\"], \"confidence\": 0.0-1.0, "
            "\"reasoning\": \"<one short English sentence>\"}.")
        prompt = ("Element category: {}\nCAD layer names in the drawing:\n{}\n\n"
                  "List every layer name that holds {}. Return only names from the list."
                  ).format(label, "\n".join("- " + n for n in names[:200]), label)
        self.ai_busy(self.btn_ai_select, True)
        self._set_status(u"AI is reading {} layer names for {}…".format(len(names), label))

        def worker():
            return self.ai_bridge.ask_json(prompt, system_prompt=system_prompt)

        def on_success(result):
            try:
                matched = set()
                if isinstance(result, dict):
                    matched = set(str(m).strip().lower() for m in result.get("matched_layers") or [])
                hits = [n for n in names if n.strip().lower() in matched]
                if self._mode == mode_key:
                    for r in self._rows:
                        if r.name in hits:
                            r.is_selected = True
                    self._store_selection()
                    self._refresh_rows()
                else:
                    self._selected[mode_key].update(hits)
                reason = result.get("reasoning", "") if isinstance(result, dict) else ""
                if hits:
                    self._set_status(u"AI ticked {} layer(s) for {}. {}".format(len(hits), label, reason))
                else:
                    self._set_status(u"AI found no layer that looks like {}. Tick the layers by hand."
                                     .format(label), "warning")
            finally:
                self.ai_busy(self.btn_ai_select, False)

        def on_error(err):
            self.ai_busy(self.btn_ai_select, False)
            self._set_status(u"AI Select failed: {}. Tick the layers by hand.".format(err), "danger")

        self.run_ai_async(worker, on_success=on_success, on_error=on_error)

    # ------------------------------------------------------------------
    # Run — plan, confirm (P5), create, report
    # ------------------------------------------------------------------

    def run_clicked(self, sender, e):
        self._store_selection()
        try:
            ctx = self._context()
            planners = {"wall": self._plan_wall, "door": self._plan_door,
                        "window": self._plan_window,
                        "floor": self._plan_floor,
                        "ceiling": self._plan_ceiling, "room": self._plan_room,
                        "column": self._plan_column, "beam": self._plan_beam,
                        "grid": self._plan_grid, "lines": self._plan_lines,
                        "mep": self._plan_mep}
            plan = planners[self._mode](ctx)
        except (_InputError, cp.PlanError) as ex:
            show_warning(str(ex), title=TITLE, owner=self)
            self._set_status(str(ex).splitlines()[0], "warning")
            return
        if plan.count <= 0:
            show_warning(u"Nothing to create: no {} found in the ticked layers.".format(plan.noun),
                         title=TITLE, details=plan.empty_msg, owner=self)
            self._set_status(u"No {} found in the ticked layers.".format(plan.noun), "warning")
            return
        if self._mode == "wall" and getattr(plan, "wall_groups", None):
            part = self._checked(self.rb_wall_part_mode)
            target_label = (self._pick("cmb_wall_part_category")["name"]
                            if part and self._pick("cmb_wall_part_category")
                            else (self._pick("cmb_wall_type")["name"]
                                  if self._pick("cmb_wall_type") else "Wall"))
            top_item = self._pick("cmb_wall_top_level")
            top_text = (u"Top: {} ({})".format(top_item["name"], self.txt_wall_height.Text or "0")
                        if top_item and top_item.get("element") is not None
                        else u"Unconnected height: {}".format(self.txt_wall_height.Text or ""))
            summary_parts = [
                u"Level: {}".format(ctx["level_name"]),
                u"{}: {}".format("Category" if part else "Base Type", target_label),
                top_text,
            ]
            if getattr(plan, "unpaired_ignored", 0):
                summary_parts.append(u"Single lines ignored: {}".format(plan.unpaired_ignored))
            selected_keys = pick_wall_thicknesses(
                plan.wall_groups,
                summary_text=u"  ·  ".join(summary_parts),
                noun=plan.noun,
                owner=self,
            )
            if not selected_keys:
                self._set_status("Cancelled — nothing was created.", "warning")
                return
            selected_items = cp.filter_wall_items(plan.wall_groups, selected_keys)
            if not selected_items:
                self._set_status("Cancelled — nothing was created.", "warning")
                return
            execute_fn = plan.make_executor(selected_items)
            run_count = len(selected_items)
            do_auto_join = (not part) and self._checked(self.chk_wall_auto_join)
        elif self._mode == "door" and getattr(plan, "door_groups", None):
            summary_parts = [
                u"Level: {}".format(ctx["level_name"]),
                u"Arcs scanned: {}".format(plan.door_stats.get("arcs_scanned", 0)),
                u"Single: {} · Double: {} · Sliding: {}".format(
                    plan.door_stats.get("single", 0),
                    plan.door_stats.get("double", 0),
                    plan.door_stats.get("sliding", 0),
                ),
            ]
            if plan.door_stats.get("skipped_windows", 0):
                summary_parts.append(
                    u"Windows filtered out: {}".format(plan.door_stats.get("skipped_windows", 0))
                )
            selected_keys = pick_door_groups(
                plan.door_groups,
                summary_text=u"  ·  ".join(summary_parts),
                owner=self,
            )
            if not selected_keys:
                self._set_status("Cancelled — nothing was placed.", "warning")
                return
            selected_items = cp.filter_door_items(plan.door_groups, selected_keys)
            if not selected_items:
                self._set_status("Cancelled — nothing was placed.", "warning")
                return
            execute_fn = plan.make_executor(selected_items)
            run_count = len(selected_items)
            do_auto_join = False
        elif self._mode == "window" and getattr(plan, "window_groups", None):
            summary_parts = [
                u"Level: {}".format(ctx["level_name"]),
                u"Windows detected: {}".format(plan.window_stats.get("windows", 0)),
            ]
            if plan.window_stats.get("skipped_doors_or_sliding", 0):
                summary_parts.append(
                    u"Doors / sliding skipped: {}".format(plan.window_stats.get("skipped_doors_or_sliding", 0))
                )
            selected_keys = pick_window_groups(
                plan.window_groups,
                summary_text=u"  ·  ".join(summary_parts),
                owner=self,
            )
            if not selected_keys:
                self._set_status("Cancelled — nothing was placed.", "warning")
                return
            selected_items = cp.filter_window_items(plan.window_groups, selected_keys)
            if not selected_items:
                self._set_status("Cancelled — nothing was placed.", "warning")
                return
            execute_fn = plan.make_executor(selected_items)
            run_count = len(selected_items)
            do_auto_join = False
        else:
            if not confirm(plan.question, title=TITLE, ok_text=plan.ok_text,
                           details=plan.details, owner=self):
                self._set_status("Cancelled — nothing was created.", "warning")
                return
            execute_fn = plan.execute
            run_count = plan.count
            do_auto_join = False
        self.begin_progress(max(run_count, 1), disable=[self.btn_run, self.btn_refresh])
        try:
            if do_auto_join:
                max_gap = self._length(self.txt_wall_join_max_gap, "Max gap", positive=True,
                                       maximum=geo.mm(10000))
                join_mode_item = self._pick("cmb_wall_join_mode") or WALL_JOIN_MODE_CHOICES[0]
                join_mode = join_mode_item["mode"]
                extend_corners = self._checked(self.chk_wall_join_corners)
                gap_edges = cp.collect_gap_edges(self._layers_dict, self._current_gap_layers()) if join_mode == "gap_layers" else []
                with disposing(DB.TransactionGroup(self._doc, "T3Lab Pro: CAD to Walls + Join")) as grp:
                    grp.Start()
                    result = execute_fn(self._progress)
                    if result.created_ids:
                        walls = [self._doc.GetElement(wid) for wid in result.created_ids]
                        walls_data = cr.extract_wall_records(self._doc, walls)
                        jplan = geo.plan_wall_joins(
                            walls_data, mode=join_mode, gap_edges=gap_edges,
                            max_gap=max_gap, extend_corners=extend_corners,
                        )
                        if jplan["merges"] or jplan["extensions"]:
                            jres = cr.execute_wall_joins(self._doc, jplan)
                            result.warnings += jres.warnings
                            result.notes.extend(jres.notes)
                    if result.created > 0:
                        grp.Assimilate()
                    else:
                        grp.RollBack()
            else:
                result = execute_fn(self._progress)
        except Exception as ex:
            self.end_progress()
            self._set_status(u"Failed — nothing was created: {}".format(ex), "danger")
            show_error(u"Creating {} failed and the change was rolled back.".format(plan.noun),
                       title=TITLE, owner=self,
                       details=u"{}\n\nCheck the chosen type and level, then run again. If it "
                               u"keeps failing, read the latest Revit journal for the stack trace."
                               .format(ex))
            return
        self.end_progress()
        self._report(result)

    def _progress(self, i, total):
        step = max(1, total // 100)
        if i % step == 0 or i == total - 1:
            self.step_progress(i, u"Creating {} of {}…".format(i + 1, total))

    def _report(self, result):
        lines = [u"Created: {}".format(_counted(result.created, result.noun))]
        if result.failed:
            lines.append(u"Failed: {}".format(result.failed))
        if result.skipped:
            lines.append(u"Skipped: {}".format(result.skipped))
        if result.warnings:
            lines.append(u"Revit warnings dismissed: {}".format(result.warnings))
        lines.extend(result.notes)
        if result.errors:
            lines.append(u"First error: {}".format(result.errors[0]))
        details = u"\n".join(lines)
        level = self._pick("cmb_levels")
        where = u" on {}".format(level["name"]) if level and self._mode not in ("grid", "lines") else u""
        if result.created <= 0:
            self._set_status(u"No {} were created{} — nothing changed.".format(result.noun, where), "danger")
            show_warning(u"No {} were created; the model is unchanged.".format(result.noun),
                         title=TITLE, owner=self,
                         details=details + u"\n\nCheck the chosen type and the ticked layers, then run again.")
        elif result.failed:
            self._set_status(u"Created {}{} · {} failed.".format(
                _counted(result.created, result.noun), where, result.failed), "warning")
            show_warning(u"Created {}{}; {} could not be created.".format(
                _counted(result.created, result.noun), where, result.failed),
                title=TITLE, details=details, owner=self)
        else:
            self._set_status(u"Created {}{}. Ctrl+Z undoes the whole run.".format(
                _counted(result.created, result.noun), where))
            show_info(u"Created {}{}.".format(_counted(result.created, result.noun), where),
                      title=TITLE, details=details, owner=self)

    # ── shared inputs ──

    def _context(self):
        cad = self._pick("cmb_cad_files")
        if cad is None:
            raise _InputError(
                "No CAD file is selected.\nImport or link a DWG into this model, then pick it "
                "under CAD SOURCE.")
        layers = [r.geom for r in self._rows if r.is_selected]
        title = geo.mode(self._mode)["title"]
        if not layers:
            raise _InputError(
                u"No CAD layer is ticked for {}.\nTick the layers that hold the {} in the list "
                u"on the right, or use AI Select.".format(title, title.lower()))
        level = self._pick("cmb_levels")
        if level is None:
            raise _InputError("The model has no level.\nCreate a level, then run again.")
        return dict(cad=cad, layers=layers, level=level["element"], level_name=level["name"])

    def _length(self, box, label, positive=False, minimum=None, maximum=None, unit=None):
        """A length typed in the options card -> feet.

        A bare number is in the project unit (or `unit`); "1200 mm", "1.2 m"
        or 3'-6" work in any project. `minimum` / `maximum` are in feet.
        """
        unit = unit or self._unit
        text = box.Text or ""
        try:
            feet = unit.parse(text)
        except ValueError as ex:
            raise _InputError(u"{}: {}\nFix it in the options card, then run again."
                              .format(label, ex))
        # _units.parse drops the sign when the feet part is zero (-0' - 2"
        # comes back as +2"); the sign the user typed wins.
        if text.strip().startswith("-") and feet > 0:
            feet = -feet
        rule = None
        if positive and feet <= 0:
            rule = u"more than zero"
        elif minimum is not None and feet < minimum - 1e-9:
            rule = u"at least {}".format(self._len(minimum, unit))
        elif maximum is not None and feet > maximum + 1e-9:
            rule = u"at most {}".format(self._len(maximum, unit))
        if rule:
            raise _InputError(u"{} is {}, but it must be {}.\nChange it in the options card, "
                              u"then run again.".format(label, self._len(feet, unit), rule))
        return feet

    def _num(self, box, label, default, minimum=None, maximum=None):
        """A plain number that is not a length (the first grid number)."""
        value, ok = geo.parse_number(box.Text, default, minimum, maximum)
        if not ok:
            rng = ""
            if minimum is not None and maximum is not None:
                rng = " between {:g} and {:g}".format(minimum, maximum)
            elif minimum is not None:
                rng = " of at least {:g}".format(minimum)
            raise _InputError(u"{} is \"{}\", which is not a usable number.\nEnter a number{} "
                              u"in the options card, then run again.".format(label, box.Text, rng))
        return value

    def _need(self, name, what):
        item = self._pick(name)
        if item is None or item.get("element") is None:
            raise _InputError(u"No {} is available.\nLoad one into the model (or pick one in the "
                              u"options card), then run again.".format(what))
        return item

    def _category(self, combo_name):
        cat = self._pick(combo_name)
        if cat is None:
            raise _InputError("Pick a part category in the options card, then run again.")
        return cat

    # ── Join Wall helpers & standalone runner ──

    def _current_gap_layers(self):
        cid = self._current_cad_id()
        if cid is None:
            return []
        return list(self._gap_layers_by_cad.get(cid) or [])

    def _set_current_gap_layers(self, names):
        cid = self._current_cad_id()
        if cid is not None:
            self._gap_layers_by_cad[cid] = list(names or [])
        self._update_gap_layers_summary()

    def _update_gap_layers_summary(self):
        try:
            names = self._current_gap_layers()
            if not names:
                self.txt_wall_join_layers_summary.Text = "(None selected)"
            elif len(names) <= 2:
                self.txt_wall_join_layers_summary.Text = u"{} ({})".format(u", ".join(names), len(names))
            else:
                self.txt_wall_join_layers_summary.Text = u"{}, {} +{} ({})".format(
                    names[0], names[1], len(names) - 2, len(names))
        except Exception:
            pass

    def wall_join_mode_changed(self, sender, e):
        if not self._busy:
            self._update_enabling()

    def pick_gap_layers_clicked(self, sender, e):
        if not self._layers_dict:
            show_info("No scanned CAD layers available. Pick a CAD file first.", title=TITLE, owner=self)
            return
        try:
            max_gap = self._length(self.txt_wall_join_max_gap, "Max gap", positive=True,
                                   maximum=geo.mm(10000))
        except _InputError as ex:
            show_warning(str(ex), title=TITLE, owner=self)
            return
        extend_corners = self._checked(self.chk_wall_join_corners)
        level_item = self._pick("cmb_levels")
        level = level_item["element"] if level_item else None
        walls, _scope = cr.collect_walls_for_join(self._doc, self._uidoc, level)
        walls_data = cr.extract_wall_records(self._doc, walls)
        hits_info = None
        if walls_data:
            layers_map = cp.build_layers_edges_map(self._layers_dict)
            hits_info = geo.analyze_layers_in_gaps(
                walls_data, layers_map, max_gap=max_gap, extend_corners=extend_corners,
            )
        chosen, _plan = pick_gap_layers(
            self._layers_dict,
            selected_names=self._current_gap_layers(),
            hits_info=hits_info,
            walls_data=walls_data,
            max_gap=max_gap,
            extend_corners=extend_corners,
            mode="select",
            summary_text=u"Pick CAD layers sitting between walls (doors, windows, frames, columns).",
            owner=self,
        )
        if chosen is not None:
            self._set_current_gap_layers(chosen)

    def join_existing_walls_clicked(self, sender, e):
        try:
            max_gap = self._length(self.txt_wall_join_max_gap, "Max gap", positive=True,
                                   maximum=geo.mm(10000))
        except _InputError as ex:
            show_warning(str(ex), title=TITLE, owner=self)
            return
        level_item = self._pick("cmb_levels")
        level = level_item["element"] if level_item else None
        walls, scope_label = cr.collect_walls_for_join(self._doc, self._uidoc, level)
        walls_data = cr.extract_wall_records(self._doc, walls)
        if len(walls_data) < 2:
            show_warning(
                u"Need at least 2 straight basic walls to check for gaps (found {} in {})."
                .format(len(walls_data), scope_label),
                title=TITLE, owner=self,
            )
            return

        join_mode_item = self._pick("cmb_wall_join_mode") or WALL_JOIN_MODE_CHOICES[0]
        join_mode = join_mode_item["mode"]
        extend_corners = self._checked(self.chk_wall_join_corners)

        if join_mode == "gap_layers":
            if not self._layers_dict:
                show_warning(
                    "Smart Join mode needs a scanned CAD file under CAD SOURCE.\n"
                    "Import/link a DWG or switch Join Mode to 'Any gap <= Max'.",
                    title=TITLE, owner=self,
                )
                return
            layers_map = cp.build_layers_edges_map(self._layers_dict)
            hits_info = geo.analyze_layers_in_gaps(
                walls_data, layers_map, max_gap=max_gap, extend_corners=extend_corners,
            )
            summary = (
                u"Scope: {}  ·  Max Gap: {}  ·  Candidates: {} inline + {} corner"
                .format(scope_label, self._len(max_gap),
                        hits_info["total_inline_candidates"],
                        hits_info["total_corner_candidates"])
            )
            chosen_layers, jplan = pick_gap_layers(
                self._layers_dict,
                selected_names=self._current_gap_layers(),
                hits_info=hits_info,
                walls_data=walls_data,
                max_gap=max_gap,
                extend_corners=extend_corners,
                mode="run",
                summary_text=summary,
                owner=self,
            )
            if chosen_layers is None or jplan is None:
                self._set_status("Join Existing Walls cancelled.", "warning")
                return
            self._set_current_gap_layers(chosen_layers)
        else:
            jplan = geo.plan_wall_joins(
                walls_data, mode="any_gap", max_gap=max_gap, extend_corners=False,
            )
            st = jplan["stats"]
            if not (jplan["merges"] or jplan["extensions"]):
                show_info(
                    u"No collinear wall gaps <= {} found in {}."
                    .format(self._len(max_gap), scope_label),
                    title=TITLE, owner=self,
                )
                return
            details = (
                u"Scope: {}\nCollinear gaps to join: {}\nRedundant walls removed: {}\n"
                u"Skipped (both have inserts): {}"
                .format(scope_label, st["collinear_gaps"], st["walls_removed"],
                        st["skipped_has_inserts"])
            )
            if not confirm(
                u"Join {} collinear wall gaps in {}?".format(st["collinear_gaps"], scope_label),
                title=TITLE, ok_text=u"Join {} Gaps".format(st["collinear_gaps"]),
                details=details, owner=self,
            ):
                self._set_status("Join Existing Walls cancelled.", "warning")
                return

        total_ops = len(jplan["merges"]) + len(jplan["extensions"])
        if total_ops <= 0:
            show_info("No eligible wall gaps matched your selection.", title=TITLE, owner=self)
            return

        self.begin_progress(max(total_ops, 1), disable=[self.btn_run, self.btn_refresh, self.btn_join_existing_walls])
        try:
            jres = cr.execute_wall_joins(self._doc, jplan, progress=self._progress)
        except Exception as ex:
            self.end_progress()
            self._set_status(u"Join Walls failed: {}".format(ex), "danger")
            show_error(u"Join Existing Walls failed and was rolled back.", title=TITLE,
                       details=str(ex), owner=self)
            return
        self.end_progress()
        self._report(jres)

    # ── Plans: the window reads its controls, Snippets/_cad_plan plans ──

    def _plan_wall(self, ctx):
        top_item = self._pick("cmb_wall_top_level")
        top_level = top_item["element"] if (top_item and top_item.get("element") is not None) else None
        if top_level is not None:
            top_offset = self._length(self.txt_wall_height, "Top offset")
            height = max(top_level.Elevation - ctx["level"].Elevation + top_offset, geo.mm(1000))
        else:
            top_offset = 0.0
            height = self._length(self.txt_wall_height, "Height", positive=True)
        offset = self._length(self.txt_wall_offset, "Base offset")
        min_thk = self._length(self.txt_wall_min_thk, "Min thickness", positive=True,
                               maximum=geo.mm(2000))
        max_thk = self._length(self.txt_wall_max_thk, "Max thickness", positive=True,
                               maximum=geo.mm(3000))
        if min_thk > max_thk:
            raise _InputError(u"Min thickness ({}) must be <= Max thickness ({})."
                              .format(self._len(min_thk), self._len(max_thk)))
        default_thk = self._length(self.txt_wall_thickness, "Unpaired thickness", positive=True,
                                   maximum=geo.mm(3000))
        snap_item = self._pick("cmb_wall_snap") or WALL_SNAP_CHOICES[0]
        part = self._checked(self.rb_wall_part_mode)
        return cp.plan_wall(
            self._doc, ctx["layers"], ctx["level"], ctx["level_name"], height, offset,
            default_thk, self._checked(self.chk_include_unpaired),
            self._checked(self.chk_merge_collinear),
            part_category=self._category("cmb_wall_part_category") if part else None,
            wall_type=None if part else self._need("cmb_wall_type", "basic wall type"),
            match=self._checked(self.chk_wall_match_thickness),
            structural=self._checked(self.chk_structural), fmt=self._len,
            min_thk=min_thk, max_thk=max_thk,
            same_layer=self._checked(self.chk_wall_same_layer),
            snap_mode=snap_item["mode"], step_mm=snap_item["step"],
            top_level=top_level, top_offset=top_offset)

    def _plan_door(self, ctx):
        height = self._length(self.txt_door_height, "Door height", positive=True,
                              maximum=geo.mm(5000))
        sill = self._length(self.txt_door_sill, "Sill height", minimum=geo.mm(-2000),
                            maximum=geo.mm(5000))
        min_leaf = self._length(self.txt_door_min_leaf, "Min leaf", positive=True,
                                maximum=geo.mm(2500))
        max_leaf = self._length(self.txt_door_max_leaf, "Max leaf", positive=True,
                                maximum=geo.mm(3000))
        if min_leaf > max_leaf:
            raise _InputError(u"Min leaf ({}) must be <= Max leaf ({})."
                              .format(self._len(min_leaf), self._len(max_leaf)))
        snap_item = self._pick("cmb_door_snap") or DOOR_SNAP_CHOICES[0]
        single_item = self._need("cmb_door_single_type", "single door family type")
        double_item = self._pick("cmb_door_double_type")
        double_sym = double_item["element"] if (double_item and double_item.get("element") is not None) else None
        sliding_item = self._pick("cmb_door_sliding_type")
        sliding_sym = sliding_item["element"] if (sliding_item and sliding_item.get("element") is not None) else None

        walls, scope_label = cr.collect_walls_for_join(self._doc, self._uidoc, ctx["level"])
        walls_data = cr.extract_wall_records(self._doc, walls)
        if not walls_data:
            raise cp.PlanError(
                u"No straight basic walls found on {} to host doors.\nCreate walls first, then retry."
                .format(ctx["level_name"])
            )

        door_arcs = [e for lg in ctx["layers"] for e in lg.arc_edges]
        detect_sliding = self._checked(self.chk_door_detect_sliding)
        door_segs = [s for lg in ctx["layers"] for s in lg.segments] if detect_sliding else None

        candidates, stats = geo.detect_doors_from_cad(
            walls_data,
            door_arcs,
            door_segments=door_segs,
            min_leaf_mm=geo.to_mm(min_leaf),
            max_leaf_mm=geo.to_mm(max_leaf),
            snap_mode=snap_item["mode"],
            detect_sliding=detect_sliding,
        )
        groups = cp.group_door_items(
            self._doc,
            candidates,
            single_item,
            double_item if double_sym is not None else None,
            sliding_sym=sliding_item if sliding_sym is not None else None,
            height_mm=geo.to_mm(height),
            match_width=self._checked(self.chk_door_match_width),
            fmt=self._len,
        )
        empty_msg = (
            u"No door swing arcs ({}–{} leaf, 55°–120° sweep) matched walls in {}.\n"
            u"Check that the ticked CAD layers contain ARC door swings near existing walls."
            .format(self._len(min_leaf), self._len(max_leaf), scope_label)
        )
        match_width = self._checked(self.chk_door_match_width)
        auto_flip = self._checked(self.chk_door_auto_flip)
        invert_hand = self._checked(self.chk_door_invert_hand)
        skip_existing = self._checked(self.chk_door_skip_existing)
        debug_context = {
            "cad_name": ctx["cad"]["name"] if ctx.get("cad") else "",
            "level_name": ctx["level_name"],
            "selected_layers": [lg.name for lg in ctx["layers"]],
            "options": {
                "height_mm": round(geo.to_mm(height), 1),
                "sill_mm": round(geo.to_mm(sill), 1),
                "snap_mode": snap_item["mode"],
                "match_width": match_width,
                "auto_flip": auto_flip,
                "invert_hand": invert_hand,
                "skip_existing": skip_existing,
                "detect_sliding": detect_sliding,
            },
            "rejected_arcs": stats.get("rejected_arcs") or [],
            "skipped_windows": stats.get("skipped_windows", 0),
            "skipped_windows_list": stats.get("skipped_windows_list") or [],
        }

        def _exec_doors(chosen_items, progress):
            return cr.create_doors(
                self._doc, chosen_items, ctx["level"],
                single_item["element"], double_sym, sliding_sym=sliding_sym,
                height_ft=height, sill_ft=sill, match_width=match_width,
                auto_flip=auto_flip, invert_hand=invert_hand,
                skip_existing=skip_existing, progress=progress,
                debug_context=debug_context,
            )

        n = len(candidates)
        plan = cp.Plan(
            n, "doors",
            u"Place {} doors on {}?".format(n, ctx["level_name"]),
            u"Place {} Doors".format(n),
            u"Scope: {}\nSingle: {} · Double: {} · Sliding: {}".format(
                scope_label, stats["single"], stats["double"], stats["sliding"]),
            lambda p: _exec_doors(candidates, p),
            empty_msg,
        )
        plan.door_groups = groups
        plan.door_stats = stats
        plan.make_executor = lambda chosen: (lambda p: _exec_doors(chosen, p))
        return plan

    def _plan_window(self, ctx):
        height = self._length(self.txt_window_height, "Window height", positive=True,
                              maximum=geo.mm(5000))
        sill = self._length(self.txt_window_sill, "Sill height", minimum=geo.mm(-2000),
                            maximum=geo.mm(5000))
        snap_item = self._pick("cmb_window_width_snap") or DOOR_SNAP_CHOICES[0]
        win_item = self._need("cmb_window_type", "window family type")

        walls, scope_label = cr.collect_walls_for_join(self._doc, self._uidoc, ctx["level"])
        walls_data = cr.extract_wall_records(self._doc, walls)
        if not walls_data:
            raise cp.PlanError(
                u"No straight basic walls found on {} to host windows.\nCreate walls first, then retry."
                .format(ctx["level_name"])
            )

        win_segs = [s for lg in ctx["layers"] for s in lg.segments]
        door_arcs = [e for lg in ctx["layers"] for e in lg.arc_edges]

        candidates, stats = geo.detect_windows_from_cad(
            walls_data,
            win_segs,
            door_arcs=door_arcs,
            snap_mode=snap_item["mode"],
        )
        match_width = self._checked(self.chk_window_match_width)
        skip_existing = self._checked(self.chk_window_skip_existing)
        groups = cp.group_window_items(
            self._doc,
            candidates,
            win_item,
            height_mm=geo.to_mm(height),
            match_width=match_width,
            fmt=self._len,
        )
        empty_msg = (
            u"No window line clusters (400–4000 mm, full-span parallel lines) matched walls in {}.\n"
            u"Check that the ticked CAD layers contain window lines near existing walls."
            .format(scope_label)
        )
        debug_context = {
            "cad_name": ctx["cad"]["name"] if ctx.get("cad") else "",
            "level_name": ctx["level_name"],
            "selected_layers": [lg.name for lg in ctx["layers"]],
            "options": {
                "height_mm": round(geo.to_mm(height), 1),
                "sill_mm": round(geo.to_mm(sill), 1),
                "snap_mode": snap_item["mode"],
                "match_width": match_width,
                "skip_existing": skip_existing,
            },
            "skipped_doors_or_sliding": stats.get("skipped_doors_or_sliding", 0),
            "debug_skipped_doors_or_sliding": stats.get("debug_skipped_doors_or_sliding") or [],
        }

        def _exec_windows(chosen_items, progress):
            return cr.create_windows(
                self._doc, chosen_items, ctx["level"],
                win_item["element"], height_ft=height, sill_ft=sill,
                match_width=match_width, skip_existing=skip_existing,
                progress=progress, debug_context=debug_context,
            )

        n = len(candidates)
        plan = cp.Plan(
            n, "windows",
            u"Place {} windows on {}?".format(n, ctx["level_name"]),
            u"Place {} Windows".format(n),
            u"Scope: {}\nWindows: {} · Doors/sliding skipped: {}".format(
                scope_label, stats["windows"], stats["skipped_doors_or_sliding"]),
            lambda p: _exec_windows(candidates, p),
            empty_msg,
        )
        plan.window_groups = groups
        plan.window_stats = stats
        plan.make_executor = lambda chosen: (lambda p: _exec_windows(chosen, p))
        return plan

    def _plan_floor(self, ctx):
        offset = self._length(self.txt_floor_offset, "Height offset")
        holes = self._checked(self.chk_floor_holes)
        if self._checked(self.rb_part_mode):
            thk = self._length(self.txt_part_thickness, "Part thickness", positive=True)
            return cp.plan_floor(self._doc, ctx["layers"], ctx["level"], ctx["level_name"],
                                 offset, holes, part_category=self._category("cmb_part_category"),
                                 part_thickness=thk, fmt=self._len)
        return cp.plan_floor(self._doc, ctx["layers"], ctx["level"], ctx["level_name"], offset,
                             holes, floor_type=self._need("cmb_floor_type", "floor type"),
                             structural=self._checked(self.chk_floor_structural), fmt=self._len)

    def _plan_ceiling(self, ctx):
        offset = self._length(self.txt_ceiling_offset, "Height offset")
        holes = self._checked(self.chk_ceiling_holes)
        if self._checked(self.rb_ceiling_part_mode):
            thk = self._length(self.txt_ceiling_part_thickness, "Part thickness", positive=True)
            return cp.plan_ceiling(self._doc, ctx["layers"], ctx["level"], ctx["level_name"],
                                   offset, holes,
                                   part_category=self._category("cmb_ceiling_part_category"),
                                   part_thickness=thk, fmt=self._len)
        return cp.plan_ceiling(self._doc, ctx["layers"], ctx["level"], ctx["level_name"], offset,
                               holes, ceiling_type=self._need("cmb_ceiling_type", "ceiling type"),
                               fmt=self._len)

    def _plan_room(self, ctx):
        make_lines = not self._checked(self.rb_room_only)
        return cp.plan_room(self._doc, ctx["layers"], ctx["level"], ctx["level_name"],
                            make_lines, not self._checked(self.rb_room_lines),
                            self._pick("cmb_room_view") if make_lines else None,
                            (self.txt_room_name.Text or "").strip(),
                            self._checked(self.chk_room_skip_existing))

    def _plan_column(self, ctx):
        size_unit = self._size_unit
        step = self._length(self.txt_column_rounding, "Size rounding", positive=True,
                            maximum=geo.mm(500), unit=size_unit)
        height = self._length(self.txt_column_height, "Height", positive=True)
        return cp.plan_column(self._doc, ctx["layers"], ctx["level"], ctx["level_name"], step,
                              height, self._pick("cmb_column_type"),
                              self._pick("cmb_column_round_type"),
                              self._pick("cmb_column_top_level"),
                              self._checked(self.rb_column_structural),
                              self._checked(self.chk_column_match_size),
                              self._checked(self.chk_column_rotate),
                              size_unit=size_unit, fmt=self._len,
                              keep_mode="smallest" if self._checked(self.chk_column_keep_inner) else "largest")

    def _plan_beam(self, ctx):
        offset = self._length(self.txt_beam_offset, "Top offset")
        w_min = self._length(self.txt_beam_min_width, "Min width", positive=True)
        w_max = self._length(self.txt_beam_max_width, "Max width", minimum=w_min)
        part = self._checked(self.rb_beam_part_mode)
        return cp.plan_beam(
            self._doc, ctx["layers"], ctx["level"], ctx["level_name"], offset, w_min, w_max,
            self._checked(self.chk_beam_merge),
            part_category=self._category("cmb_beam_part_category") if part else None,
            beam_type=None if part else self._need("cb_beam_types", "structural framing type"),
            match=self._checked(self.chk_beam_match_size), fmt=self._len)

    def _plan_grid(self, ctx):
        extend = self._length(self.txt_grid_extend, "Extend ends", minimum=0.0,
                              maximum=geo.mm(100000))
        min_len = self._length(self.txt_grid_min_length, "Min length", minimum=0.0)
        auto = self._checked(self.rb_grid_autoname)
        start_number = int(self._num(self.txt_grid_start_number, "First number", 1, 0, 100000)) if auto else 1
        start_letter = (self.txt_grid_start_letter.Text or "A").strip() or "A"
        return cp.plan_grid(self._doc, ctx["layers"], extend, min_len, auto, start_number,
                            start_letter, self._checked(self.chk_grid_skip_existing),
                            self._pick("cmb_grid_type"), fmt=self._len)

    def _plan_lines(self, ctx):
        doc, level = self._doc, ctx["level"]
        detail = self._checked(self.rb_lines_detail)
        view, z = None, level.Elevation
        if detail:
            view = doc.ActiveView
            allowed = (DB.ViewType.FloorPlan, DB.ViewType.CeilingPlan,
                       DB.ViewType.EngineeringPlan, DB.ViewType.AreaPlan,
                       DB.ViewType.DraftingView)
            if view is None or view.ViewType not in allowed:
                raise _InputError(u"Detail lines need a plan or drafting view, but the active view "
                                  u"\"{}\" is not one.\nClose this window, open a floor plan or "
                                  u"drafting view, and run again — or choose Model lines."
                                  .format(view.Name if view is not None else "?"))
            z = 0.0
            try:
                if view.GenLevel is not None:
                    z = view.GenLevel.Elevation
            except Exception:
                pass
        else:
            z = level.Elevation + self._length(self.txt_lines_offset, "Offset from level")
        return cp.plan_lines(doc, ctx["layers"], ctx["level_name"], view, z,
                             self._checked(self.chk_lines_merge), self._pick("cmb_line_style"))

    def _plan_mep(self, ctx):
        key = self._mep_key
        cat = geo.mep_category(key)
        tp = self._need("cmb_mep_type", cat["type_label"])
        system_id = None
        if cat["system"]:
            system_id = self._need("cmb_mep_system", "{} system type".format(cat["label"].lower()))["id"]
        double = cat["double"] and self.cmb_mep_line_mode.SelectedIndex == 1
        width = None                    # double lines: the width comes from the pair spacing
        if not double:
            width = self._length(self.txt_mep_width, cat["width_label"].capitalize(), positive=True)
        height = None
        if cat["height"]:
            height = self._length(self.txt_mep_height, "Height", positive=True)
        offset = self._length(self.txt_mep_offset, "Offset from level")
        return cp.plan_mep(self._doc, ctx["layers"], ctx["level"], ctx["level_name"], key, tp,
                           system_id, double, width, height, offset,
                           self._checked(self.chk_mep_merge), self._checked(self.chk_mep_elbows),
                           fmt=self._len)


# ===========================================================================
# PUBLIC ENTRY POINT
# ===========================================================================

def show_cad_to_elements(script_dir=None, revit_app=None):
    """Called by the pushbutton script.py (arguments kept for compatibility)."""
    try:
        CADToElementsWindow().ShowDialog()
    except Exception as ex:
        import traceback
        show_error(u"CAD to Elements could not open.", title=TITLE,
                   details=u"{}\n\n{}".format(ex, traceback.format_exc()))
