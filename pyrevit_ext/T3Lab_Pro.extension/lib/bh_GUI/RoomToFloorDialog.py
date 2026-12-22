# -*- coding: utf-8 -*-
"""RoomToFloor — Dialog and logic for generating floors from room boundaries."""

import os
import sys
import json

from pyrevit import revit, forms, script
from bh_GUI.WPF_Base import T3WPFWindow, to_items_source
from bh_Snippets._compat import disposing, make_eid, eid_value, net_list
from bh_Snippets._units import project_length_unit


import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
clr.AddReference('System')

from System.Windows import Visibility, WindowState
from Autodesk.Revit.DB import (
    FilteredElementCollector,
    BuiltInCategory,
    FloorType,
    Level,
    ElementId,
    TransactionGroup,
)
from Autodesk.Revit.UI import TaskDialog
# Revit side shared with the room_to_floor tool (core/tools/model.py).
from bh_Snippets.finish_floors import FloorGenerator
from bh_Snippets.finish_walls import FinishWallGenerator, basic_wall_types
from bh_Snippets.room_model_text import RoomModelTextGenerator
from t3pro.Snippets import _room_geometry as room_geo, _room_revit as room_revit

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
        self._ceiling_type_map = {}
        self._railing_type_map = {}
        self._top_level_map = {}
        # Read per window: the module stays loaded while the user switches
        # between a metric and an imperial project.
        self._unit = project_length_unit(self._doc)

        self._apply_units()
        self._load_rooms()
        self._load_floor_types()
        self._load_wall_types()
        self._load_ceiling_types()
        self._load_railing_types()
        self._load_top_constraints()
        self._load_join_priorities()
        self._sync_ceiling_thickness_field()
        self._sync_skirting_mode_panels()
        self._update_status()

    def _apply_units(self):
        """Apply project length unit labels and defaults across all 5 Room blocks."""
        fields = (
            ("lbl_offset", "txt_offset", "HEIGHT OFFSET", 0.0),
            ("lbl_text_offset", "txt_text_offset", "HOST OFFSET", 0.0),
            ("lbl_text_size", "txt_text_size", "TEXT SIZE", 300.0),
            ("lbl_text_depth", "txt_text_depth", "DEPTH", 30.0),
            ("lbl_wall_base_offset", "txt_wall_base_offset", "BASE OFFSET", 0.0),
            ("lbl_wall_height", "txt_wall_height", "UNCONNECTED HEIGHT", 3000.0),
            ("lbl_wall_top_offset", "txt_wall_top_offset", "TOP OFFSET", 0.0),
            ("lbl_ceiling_offset", "txt_ceiling_offset", "CEILING OFFSET", 2700.0),
            ("lbl_ceiling_thickness", "txt_ceiling_thickness", "CEILING HEIGHT / THICKNESS", 100.0),
            ("lbl_skirting_height", "txt_skirting_height", "HEIGHT", 100.0),
            ("lbl_skirting_base_offset", "txt_skirting_base_offset", "BASE OFFSET", 0.0),
            ("lbl_skirting_railing_offset", "txt_skirting_railing_offset", "BASE OFFSET", 0.0),
        )
        for lbl_name, txt_name, title, default_mm in fields:
            lbl = getattr(self, lbl_name, None)
            if lbl is not None:
                lbl.Text = self._unit.label(title)
            txt = getattr(self, txt_name, None)
            if txt is not None:
                txt.Text = self._unit.default_text(default_mm)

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
            if getattr(self, "cmb_skirting_wall_type", None) is not None:
                self.cmb_skirting_wall_type.Items.Add(name)
        if self.cmb_wall_type.Items.Count > 0:
            self.cmb_wall_type.SelectedIndex = 0
        if getattr(self, "cmb_skirting_wall_type", None) is not None and self.cmb_skirting_wall_type.Items.Count > 0:
            self.cmb_skirting_wall_type.SelectedIndex = 0

    def _load_ceiling_types(self):
        self._ceiling_type_map = room_revit.get_ceiling_types(self._doc)
        cmb = getattr(self, "cmb_ceiling_type", None)
        if cmb is None:
            return
        for name in sorted(self._ceiling_type_map.keys()):
            cmb.Items.Add(name)
        if cmb.Items.Count > 0:
            cmb.SelectedIndex = 0

    def _load_railing_types(self):
        self._railing_type_map = room_revit.get_railing_types(self._doc)
        cmb = getattr(self, "cmb_skirting_railing_type", None)
        if cmb is None:
            return
        for name in sorted(self._railing_type_map.keys()):
            cmb.Items.Add(name)
        if cmb.Items.Count > 0:
            cmb.SelectedIndex = 0

    def _sync_ceiling_thickness_field(self):
        chk = getattr(self, "chk_ceiling_apply_thickness", None)
        txt = getattr(self, "txt_ceiling_thickness", None)
        if chk is not None and txt is not None:
            txt.IsEnabled = bool(chk.IsChecked)

    def ceiling_thickness_toggled(self, sender, e):
        self._sync_ceiling_thickness_field()

    def _sync_skirting_mode_panels(self):
        rb_wall = getattr(self, "rb_skirting_wall", None)
        rb_rail = getattr(self, "rb_skirting_railing", None)
        pnl_wall = getattr(self, "pnl_skirting_wall", None)
        pnl_rail = getattr(self, "pnl_skirting_railing", None)
        if pnl_wall is None or pnl_rail is None or rb_wall is None:
            return
        is_wall = bool(rb_wall.IsChecked) and not bool(rb_rail is not None and rb_rail.IsChecked)
        pnl_wall.Visibility = Visibility.Visible if is_wall else Visibility.Collapsed
        pnl_rail.Visibility = Visibility.Collapsed if is_wall else Visibility.Visible

    def skirting_mode_changed(self, sender, e):
        self._sync_skirting_mode_panels()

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
        do_ceiling = bool(getattr(self, "chk_create_ceiling", None) and self.chk_create_ceiling.IsChecked)
        do_skirting = bool(getattr(self, "chk_create_skirting", None) and self.chk_create_skirting.IsChecked)
        if not (do_floor or do_text or do_wall or do_ceiling or do_skirting):
            TaskDialog.Show("Room to Object", "Please enable at least one option (Floor, 3D Model Text, Finish Wall, Ceiling, or Skirting).")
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
                wall_base_off_mm = self._unit.parse_mm(self.txt_wall_base_offset.Text)
            except ValueError as ex:
                TaskDialog.Show("Room to Object", "Wall Base Offset: {}".format(ex))
                return
            top_sel = str(self.cmb_wall_top_constraint.SelectedItem or "Unconnected")
            if top_sel == "Unconnected":
                wall_top_level = None
                try:
                    wall_height_mm = self._unit.parse_mm(self.txt_wall_height.Text)
                    if wall_height_mm <= 0:
                        raise ValueError("must be > 0")
                except Exception as ex:
                    TaskDialog.Show("Room to Object", "Unconnected Height ({}): {}".format(self._unit.tag, ex))
                    return
            else:
                wall_top_level = self._top_level_map.get(top_sel)
                try:
                    wall_top_off_mm = self._unit.parse_mm(self.txt_wall_top_offset.Text)
                except ValueError as ex:
                    TaskDialog.Show("Room to Object", "Top Offset: {}".format(ex))
                    return
            jp_lbl = str(self.cmb_join_priority.SelectedItem or "")
            join_priority = self._join_priority_map.get(jp_lbl, "none")

        # --- Validate Ceiling params ---
        ceiling_opts = None
        if do_ceiling:
            ctype_name = self.cmb_ceiling_type.SelectedItem
            if not ctype_name or ctype_name not in self._ceiling_type_map:
                TaskDialog.Show("Room to Object", "Please select a ceiling type.")
                return
            try:
                ceil_off_ft = self._unit.parse(self.txt_ceiling_offset.Text)
            except ValueError as ex:
                TaskDialog.Show("Room to Object", "Ceiling Offset: {}".format(ex))
                return
            apply_thk = bool(self.chk_ceiling_apply_thickness.IsChecked)
            ceil_thk_ft = None
            if apply_thk:
                try:
                    ceil_thk_ft = self._unit.parse(self.txt_ceiling_thickness.Text)
                    if ceil_thk_ft <= 0:
                        raise ValueError("must be > 0")
                except Exception as ex:
                    TaskDialog.Show("Room to Object", "Ceiling Thickness ({}): {}".format(self._unit.tag, ex))
                    return
            ceiling_opts = {
                "ceiling_type": self._ceiling_type_map[ctype_name],
                "height_offset_ft": ceil_off_ft,
                "apply_thickness": apply_thk,
                "thickness_ft": ceil_thk_ft,
            }

        # --- Validate Skirting params ---
        skirting_opts = None
        if do_skirting:
            skip_doors = bool(self.chk_skirting_skip_doors.IsChecked)
            use_finish_sk = bool(self.chk_room_finish.IsChecked)
            if bool(self.rb_skirting_wall.IsChecked):
                sk_wname = self.cmb_skirting_wall_type.SelectedItem
                if not sk_wname or sk_wname not in self._wall_type_map:
                    TaskDialog.Show("Room to Object", "Please select a skirting wall type.")
                    return
                try:
                    sk_h_ft = self._unit.parse(self.txt_skirting_height.Text)
                    if sk_h_ft <= 0:
                        raise ValueError("must be > 0")
                except Exception as ex:
                    TaskDialog.Show("Room to Object", "Skirting Height ({}): {}".format(self._unit.tag, ex))
                    return
                try:
                    sk_base_ft = self._unit.parse(self.txt_skirting_base_offset.Text)
                except ValueError as ex:
                    TaskDialog.Show("Room to Object", "Skirting Base Offset: {}".format(ex))
                    return
                skirting_opts = {
                    "mode": "wall",
                    "wall_type": self._wall_type_map[sk_wname],
                    "height_ft": sk_h_ft,
                    "base_offset_ft": sk_base_ft,
                    "skip_doors": skip_doors,
                    "join_host": bool(self.chk_skirting_join_host.IsChecked),
                    "use_finish": use_finish_sk,
                }
            else:
                sk_rname = self.cmb_skirting_railing_type.SelectedItem
                if not sk_rname or sk_rname not in self._railing_type_map:
                    TaskDialog.Show("Room to Object", "Please select a skirting railing type.")
                    return
                try:
                    sk_rail_off_ft = self._unit.parse(self.txt_skirting_railing_offset.Text)
                except ValueError as ex:
                    TaskDialog.Show("Room to Object", "Skirting Railing Base Offset: {}".format(ex))
                    return
                skirting_opts = {
                    "mode": "railing",
                    "railing_type": self._railing_type_map[sk_rname],
                    "base_offset_ft": sk_rail_off_ft,
                    "skip_doors": skip_doors,
                    "use_finish": use_finish_sk,
                }

        room_elems = [r.Element for r in selected_rooms]
        total_steps = (len(room_elems) if do_floor else 0) + (len(room_elems) if do_wall else 0)
        if total_steps < 1:
            total_steps = 1
        self.begin_progress(total_steps, disable=[sender])
        step_base = 0

        new_floors, floor_created, floor_errors = [], 0, 0
        new_walls, wall_created, wall_errors = [], 0, []
        joined_cnt, join_errs = 0, 0
        new_texts, text_created, text_skipped, text_err = [], 0, 0, ""
        cs_res = None
        cancelled = False

        try:
            with disposing(TransactionGroup(self._doc, "2Bling: Room to Object")) as tg:
                tg.Start()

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

                # --- Join Wall / Floor if requested ---
                if do_wall and not cancelled and join_priority in ("floor", "wall") and new_walls:
                    try:
                        joined_cnt, join_errs = self.wall_generator.resolve_wall_floor_joins(
                            new_walls, new_floors, priority=join_priority
                        )
                    except Exception as ex:
                        wall_errors.append("Join error: {}".format(ex))

                # --- Auto 3D Model Text ---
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

                # --- Auto Ceiling & Skirting (inside the same outer TransactionGroup) ---
                if (do_ceiling or do_skirting) and not cancelled:
                    try:
                        cs_res = room_revit.run_room_ceiling_and_skirting(
                            self._doc,
                            room_elems,
                            ceiling_opts=ceiling_opts,
                            skirting_opts=skirting_opts,
                            use_transaction_group=False,
                        )
                    except Exception as ex:
                        cs_res = {
                            "ceilings": [], "skirting": [],
                            "skirting_mode": skirting_opts["mode"] if skirting_opts else None,
                            "ceiling_errors": [str(ex)] if do_ceiling else [],
                            "skirting_errors": [str(ex)] if do_skirting else [],
                            "notes": [],
                        }

                extra_count = (len(cs_res["ceilings"]) + len(cs_res["skirting"])) if cs_res else 0
                if (floor_created + wall_created + text_created + extra_count) > 0:
                    tg.Assimilate()
                else:
                    tg.RollBack()
        finally:
            self.end_progress()

        # Select created elements
        all_ids = []
        extra_elems = (cs_res["ceilings"] + cs_res["skirting"]) if cs_res else []
        for elem in list(new_floors) + list(new_walls) + list(new_texts) + list(extra_elems):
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
        if cs_res and not cancelled:
            if do_ceiling:
                c_cnt = len(cs_res["ceilings"])
                c_errs = cs_res["ceiling_errors"]
                line = "- Ceiling: {} created".format(c_cnt)
                if c_errs:
                    line += " ({} errors)".format(len(c_errs))
                lines.append(line)
            if do_skirting:
                s_cnt = len(cs_res["skirting"])
                s_errs = cs_res["skirting_errors"]
                s_lbl = "Railing" if cs_res.get("skirting_mode") == "railing" else "Wall"
                line = "- Skirting ({}): {} created".format(s_lbl, s_cnt)
                if s_errs:
                    line += " ({} errors)".format(len(s_errs))
                lines.append(line)
            for note in cs_res.get("notes", []):
                lines.append("  * {}".format(note))

        TaskDialog.Show("Room to Object", "\n".join(lines))
        self.Close()

    def _parse_3d_text_params(self):
        try:
            off = self._unit.parse_mm(self.txt_text_offset.Text)
            sz = self._unit.parse_mm(self.txt_text_size.Text)
            dp = self._unit.parse_mm(self.txt_text_depth.Text)
            if sz <= 0 or dp <= 0:
                raise ValueError("must be > 0")
            return off, sz, dp
        except Exception:
            TaskDialog.Show(
                "Room to Object",
                "3D Model Text: Host Offset must be a valid length ({}); Text Size and Depth must be > 0.".format(self._unit.tag),
            )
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
