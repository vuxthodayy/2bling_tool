# -*- coding: utf-8 -*-
"""RoomToFloor — Dialog and logic for generating floors from room boundaries."""

import os
import sys
import json

from pyrevit import revit, forms, script
from bh_GUI.WPF_Base import T3WPFWindow, to_items_source
from bh_Snippets._compat import make_eid, eid_value, net_list
from bh_Snippets._units import project_length_unit


import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
clr.AddReference('System')

from System.Windows import WindowState
from Autodesk.Revit.DB import (
    FilteredElementCollector,
    BuiltInCategory,
    FloorType,
    Level,
    ElementId,
)
from Autodesk.Revit.UI import TaskDialog
# Revit side shared with the room_to_floor tool (core/tools/model.py).
from bh_Snippets.finish_floors import FloorGenerator
from bh_Snippets.finish_walls import FinishWallGenerator, basic_wall_types
from bh_Snippets.room_model_text import RoomModelTextGenerator

XAML_FILE = os.path.join(os.path.dirname(__file__), 'Tools', 'RoomToFloor.xaml')
logger = script.get_logger()
import bh_Snippets.finish_floors as _finish_floors       # noqa: E402
_finish_floors._log = logger      # per-room / per-door errors to the pyRevit output


class RoomItem(object):
    """Represents a room item in the DataGrid."""
    def __init__(self, room_element, document=None):
        self.Element = room_element
        self.IsSelected = False
        p_num = room_element.LookupParameter("Number")
        self.Number = p_num.AsString() if p_num else ""
        p_name = room_element.LookupParameter("Name")
        self.Name = p_name.AsString() if p_name else ""
        try:
            doc = document or room_element.Document
            level = doc.GetElement(room_element.LevelId)
            self.Level = level.Name if level else ""
        except Exception:
            self.Level = ""


class RoomToFloorWindow(T3WPFWindow):
    """WPF window for creating floors from rooms."""

    PP_PANEL      = "r2f_progress_panel"
    PP_BAR        = "r2f_pb"
    PP_PAUSE      = "r2f_btn_pause"
    PP_STOP       = "r2f_btn_stop"
    PP_PAUSE_ICON = "r2f_btn_pause_icon"
    PP_PAUSE_TEXT = "r2f_btn_pause_label"
    PP_STATUS     = "status_text"
    PP_STOP_MSG   = u"Stopping… finishing current room"

    def __init__(self, doc=None, uidoc=None):
        T3WPFWindow.__init__(self, XAML_FILE)
        self._doc = doc or revit.doc
        self._uidoc = uidoc
        if self._uidoc is None:
            try:
                self._uidoc = revit.uidoc
            except Exception:
                self._uidoc = None

        self.generator = FloorGenerator(self._doc)
        self.wall_generator = FinishWallGenerator(self._doc)
        self._all_rooms = []
        self._floor_type_map = {}
        self._wall_type_map = {}
        self._top_level_map = {}
        # Read per window: the module stays loaded while the user switches
        # between a metric and an imperial project.
        self._unit = project_length_unit(self._doc)

        self._apply_units()
        self._load_rooms()
        self._load_floor_types()
        self._load_wall_types()
        self._load_top_constraints()
        self._load_join_priorities()
        self._update_status()

    def _apply_units(self):
        """Offset label and default in the length unit the project displays."""
        self.lbl_offset.Text = self._unit.label("Height Offset") + ":"
        self.txt_offset.Text = self._unit.text(0.0)

    def _load_rooms(self):
        try:
            room_elements = FilteredElementCollector(self._doc) \
                .OfCategory(BuiltInCategory.OST_Rooms) \
                .ToElements()
        except Exception:
            room_elements = []

        self._all_rooms = []
        for r in room_elements:
            if r.Location is None:
                continue
            self._all_rooms.append(RoomItem(r, self._doc))

        self._all_rooms.sort(key=lambda x: (x.Level, x.Number))
        self.room_datagrid.ItemsSource = to_items_source(self._all_rooms)

    def _load_floor_types(self):
        try:
            floor_types = FilteredElementCollector(self._doc) \
                .OfClass(FloorType) \
                .ToElements()
        except Exception:
            floor_types = []

        self._floor_type_map = {}
        for t in floor_types:
            try:
                type_name = t.LookupParameter("Type Name").AsString() if t.LookupParameter("Type Name") else t.Name
            except Exception:
                type_name = t.Name
            if not type_name:
                type_name = ""
            fam_name = t.FamilyName if t.FamilyName else ""
            self._floor_type_map["{}: {}".format(fam_name, type_name)] = t

        sorted_names = sorted(self._floor_type_map.keys())
        for name in sorted_names:
            self.cmb_floor_type.Items.Add(name)

        if self.cmb_floor_type.Items.Count > 0:
            self.cmb_floor_type.SelectedIndex = 0

    def _load_wall_types(self):
        self._wall_type_map = basic_wall_types(self._doc)
        for name in sorted(self._wall_type_map.keys()):
            self.cmb_wall_type.Items.Add(name)
        if self.cmb_wall_type.Items.Count > 0:
            self.cmb_wall_type.SelectedIndex = 0

    def _load_top_constraints(self):
        self._top_level_map = {}
        self.cmb_wall_top_constraint.Items.Add("Unconnected")
        try:
            levels = list(
                FilteredElementCollector(self._doc)
                .OfClass(Level)
                .ToElements()
            )
            levels.sort(key=lambda lv: lv.Elevation)
        except Exception:
            levels = []
        for lv in levels:
            label = u"Up to level: {}".format(lv.Name)
            self._top_level_map[label] = lv
            self.cmb_wall_top_constraint.Items.Add(label)
        self.cmb_wall_top_constraint.SelectedIndex = 0
        self._sync_wall_height_fields()

    def _load_join_priorities(self):
        self._join_priority_map = {
            "Floor cuts Wall": "floor",
            "Wall cuts Floor": "wall",
            "None (No join)": "none",
        }
        for lbl in (
            "Floor cuts Wall",
            "Wall cuts Floor",
            "None (No join)",
        ):
            self.cmb_join_priority.Items.Add(lbl)
        self.cmb_join_priority.SelectedIndex = 0

    def _sync_wall_height_fields(self):
        sel = self.cmb_wall_top_constraint.SelectedItem
        is_unconn = (sel is None or str(sel) == "Unconnected")
        self.txt_wall_height.IsEnabled = is_unconn
        self.txt_wall_top_offset.IsEnabled = not is_unconn

    def wall_top_constraint_changed(self, sender, e):
        self._sync_wall_height_fields()

    def _get_selected_rooms(self):
        return [r for r in self._all_rooms if r.IsSelected]

    def _update_status(self):
        selected = len(self._get_selected_rooms())
        total = len(self._all_rooms)
        self.status_count.Text = "{} rooms".format(total)
        self.status_text.Text = "{} room(s) selected".format(selected) if selected > 0 else "Ready"

    def minimize_button_clicked(self, sender, e):
        self.WindowState = WindowState.Minimized

    def maximize_button_clicked(self, sender, e):
        self.WindowState = WindowState.Normal if self.WindowState == WindowState.Maximized else WindowState.Maximized

    def close_button_clicked(self, sender, e):
        self.Close()

    def select_all_clicked(self, sender, e):
        for r in self._all_rooms:
            r.IsSelected = True
        self.room_datagrid.Items.Refresh()
        self._update_status()
        self.sync_header_checkbox(
            self.FindName("chk_all_room_datagrid"), self.room_datagrid, "IsSelected")

    def select_none_clicked(self, sender, e):
        for r in self._all_rooms:
            r.IsSelected = False
        self.room_datagrid.Items.Refresh()
        self._update_status()
        self.sync_header_checkbox(
            self.FindName("chk_all_room_datagrid"), self.room_datagrid, "IsSelected")

    def search_changed(self, sender, e):
        query = self.txt_search.Text.strip().upper()
        if not query:
            self.room_datagrid.ItemsSource = to_items_source(self._all_rooms)
        else:
            self.room_datagrid.ItemsSource = to_items_source([
                r for r in self._all_rooms
                if query in r.Name.upper() or query in r.Number.upper() or query in r.Level.upper()
            ])
        self._update_status()

    def create_floors_clicked(self, sender, e):
        selected_rooms = self._get_selected_rooms()
        if not selected_rooms:
            TaskDialog.Show("Room to Object", "Please select at least one room.")
            return

        do_floor = bool(getattr(self, "chk_enable_floor", None) and self.chk_enable_floor.IsChecked)
        do_text = bool(getattr(self, "chk_room_text_3d", None) and self.chk_room_text_3d.IsChecked)
        do_wall = bool(getattr(self, "chk_enable_wall", None) and self.chk_enable_wall.IsChecked)
        if not (do_floor or do_text or do_wall):
            TaskDialog.Show("Room to Object", "Please enable at least one option (Floor, 3D Model Text, or Finish Wall).")
            return

        # --- Validate Floor params ---
        floor_type = None
        floor_offset_mm = 0.0
        is_structural = False
        use_finish = True
        if do_floor:
            floor_type_name = self.cmb_floor_type.SelectedItem
            if not floor_type_name:
                TaskDialog.Show("Room to Object", "Please select a floor type.")
                return
            floor_type = self._floor_type_map[floor_type_name]
            try:
                floor_offset_mm = self._unit.parse_mm(self.txt_offset.Text)
            except ValueError as ex:
                msg = "Floor Height Offset: {}".format(ex)
                self.status_text.Text = msg
                TaskDialog.Show("Room to Object", msg)
                return
            is_structural = bool(self.chk_structural.IsChecked)
            use_finish = bool(self.chk_room_finish.IsChecked)

        # --- Validate 3D Model Text params ---
        text_offset_mm = 0.0
        text_size_mm = 300.0
        text_depth_mm = 30.0
        if do_text:
            text_offset_mm, text_size_mm, text_depth_mm = self._parse_3d_text_params()
            if text_size_mm is None:
                return

        # --- Validate Finish Wall params ---
        wall_type = None
        wall_base_off_mm = 0.0
        wall_top_level = None
        wall_height_mm = 3000.0
        wall_top_off_mm = 0.0
        join_priority = "none"
        if do_wall:
            wtype_name = self.cmb_wall_type.SelectedItem
            if not wtype_name:
                TaskDialog.Show("Room to Object", "Please select a wall type.")
                return
            wall_type = self._wall_type_map[wtype_name]
            try:
                wall_base_off_mm = float(str(self.txt_wall_base_offset.Text).strip())
            except Exception:
                TaskDialog.Show("Room to Object", "Invalid Wall Base Offset (mm).")
                return
            top_sel = str(self.cmb_wall_top_constraint.SelectedItem or "Unconnected")
            if top_sel == "Unconnected":
                wall_top_level = None
                try:
                    wall_height_mm = float(str(self.txt_wall_height.Text).strip())
                    if wall_height_mm <= 0:
                        raise ValueError("must be > 0")
                except Exception:
                    TaskDialog.Show("Room to Object", "Unconnected Height (mm) must be a positive number.")
                    return
            else:
                wall_top_level = self._top_level_map.get(top_sel)
                try:
                    wall_top_off_mm = float(str(self.txt_wall_top_offset.Text).strip())
                except Exception:
                    TaskDialog.Show("Room to Object", "Invalid Top Offset (mm).")
                    return
            jp_lbl = str(self.cmb_join_priority.SelectedItem or "")
            join_priority = self._join_priority_map.get(jp_lbl, "none")

        room_elems = [r.Element for r in selected_rooms]
        total_steps = (len(room_elems) if do_floor else 0) + (len(room_elems) if do_wall else 0)
        if total_steps < 1:
            total_steps = 1
        self.begin_progress(total_steps, disable=[sender])
        step_base = 0

        new_floors, floor_created, floor_errors = [], 0, 0
        if do_floor:
            def floor_cb(current, total):
                self.step_progress(step_base + current, "Creating floor {}/{}...".format(current + 1, total))
            new_floors, floor_created, floor_errors = self.generator.generate_floors(
                room_elems,
                floor_type,
                floor_offset_mm,
                is_structural,
                use_finish,
                progress_callback=floor_cb,
                cancel_check=lambda: self.is_cancelled,
            )
            step_base += len(room_elems)

        new_walls, wall_created, wall_errors = [], 0, []
        if do_wall and not self.is_cancelled:
            def wall_cb(current, total):
                self.step_progress(step_base + current, "Creating finish walls {}/{}...".format(current + 1, total))
            new_walls, wall_created, wall_errors = self.wall_generator.generate_walls(
                room_elems,
                wall_type,
                base_offset_mm=wall_base_off_mm,
                top_level=wall_top_level,
                unconnected_height_mm=wall_height_mm,
                top_offset_mm=wall_top_off_mm,
                use_finish_boundary=bool(self.chk_room_finish.IsChecked),
                progress_callback=wall_cb,
                cancel_check=lambda: self.is_cancelled,
            )

        cancelled = self.is_cancelled
        self.end_progress()

        # --- Join Wall / Floor if requested ---
        joined_cnt, join_errs = 0, 0
        if do_wall and not cancelled and join_priority in ("floor", "wall") and new_walls:
            try:
                joined_cnt, join_errs = self.wall_generator.resolve_wall_floor_joins(
                    new_walls, new_floors, priority=join_priority
                )
            except Exception as ex:
                wall_errors.append("Join error: {}".format(ex))

        # --- Auto 3D Model Text ---
        new_texts, text_created, text_skipped, text_err = [], 0, 0, ""
        if do_text and not cancelled:
            try:
                tgen = RoomModelTextGenerator(self._doc)
                new_texts, text_created, text_skipped, t_errs = tgen.create_room_texts(
                    room_elems,
                    text_size_mm=text_size_mm,
                    depth_mm=text_depth_mm,
                    offset_mm=text_offset_mm,
                )
                if t_errs:
                    text_err = " ({} errors: {})".format(len(t_errs), t_errs[0])
            except Exception as ex:
                text_err = " (Error: {})".format(ex)

        # Select created elements
        all_ids = []
        for elem in list(new_floors) + list(new_walls) + list(new_texts):
            try:
                if elem is not None and elem.IsValidObject:
                    all_ids.append(elem.Id)
            except Exception:
                pass
        if all_ids and self._uidoc:
            try:
                self._uidoc.Selection.SetElementIds(net_list(ElementId, all_ids))
            except Exception as e:
                logger.debug("Failed to select created objects: {}".format(e))

        lines = []
        if cancelled:
            lines.append("Cancelled by user.")
        if do_floor:
            line = "- Floor: {} created".format(floor_created)
            if floor_errors > 0:
                line += " ({} errors)".format(floor_errors)
            lines.append(line)
        if do_text and not cancelled:
            line = "- 3D Model Text: {} created".format(text_created)
            if text_skipped > 0:
                line += " ({} skipped)".format(text_skipped)
            if text_err:
                line += text_err
            lines.append(line)
        if do_wall and not cancelled:
            line = "- Finish Wall: {} created".format(wall_created)
            if wall_errors:
                line += " ({} errors)".format(len(wall_errors))
            lines.append(line)
            if join_priority in ("floor", "wall"):
                prio_txt = "Floor cuts Wall" if join_priority == "floor" else "Wall cuts Floor"
                lines.append("  + Join ({}): {} pairs joined".format(prio_txt, joined_cnt))

        TaskDialog.Show("Room to Object", "\n".join(lines))
        self.Close()

    def _parse_3d_text_params(self):
        try:
            off = float(str(self.txt_text_offset.Text).strip())
            sz = float(str(self.txt_text_size.Text).strip())
            dp = float(str(self.txt_text_depth.Text).strip())
            if sz <= 0 or dp <= 0:
                raise ValueError("must be > 0")
            return off, sz, dp
        except Exception:
            TaskDialog.Show("Room to Object", "3D Model Text: Host Offset must be a number; Text Size and Depth (mm) must be > 0.")
            return None, None, None

    def select_all_room_datagrid_clicked(self, sender, e):
        """Header checkbox: select/deselect all rows currently shown in room_datagrid."""
        self.toggle_all_rows(self.room_datagrid, "IsSelected", sender.IsChecked)


def run_headless(args_json, doc=None):
    d = doc or revit.doc
    try:
        data = json.loads(args_json)
        gen = FloorGenerator(d)

        room_ids = data.get("room_ids", [])
        type_id = data.get("type_id")
        offset = data.get("offset_mm", 0)
        structural = data.get("structural", False)
        use_finish = data.get("use_finish", True)

        rooms = [d.GetElement(make_eid(int(rid))) for rid in room_ids if rid]
        floor_type = d.GetElement(make_eid(int(type_id))) if type_id else None

        new_floors, created, errors = gen.generate_floors(rooms, floor_type, offset, structural, use_finish)
        print(json.dumps({"status": "success", "created": created, "errors": errors}))
    except Exception as ex:
        print(json.dumps({"status": "error", "message": str(ex)}))


def show_room_to_floor_dialog(doc=None, uidoc=None):
    d = doc or revit.doc
    if not d:
        forms.alert("No active Revit document found.", title="Room to Floor")
        return
    u = uidoc
    if u is None:
        try:
            u = revit.uidoc
        except Exception:
            u = None
    win = RoomToFloorWindow(d, u)
    win.ShowDialog()
