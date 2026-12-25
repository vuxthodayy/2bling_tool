# -*- coding: utf-8 -*-
"""Wall Thickness Picker dialog for CAD to Elements Pro.

Lets the user review every detected wall thickness group (snapped size, raw CAD
range, count, target Revit WallType and status) and tick which sizes to create
before the Revit transaction runs.
"""
import os

from System.Windows import RoutedEventHandler
from System.Windows.Controls import CheckBox

from t3pro.GUI.WPF_Base import T3WPFWindow

_XAML_PICKER = os.path.join(os.path.dirname(__file__), "Tools", "WallThicknessPicker.xaml")


class WallThicknessRow(object):
    """One row in grid_thicknesses."""

    def __init__(self, group):
        self.group = group
        self.key = group["key"]
        self.thickness_mm = group["thickness_mm"]
        self.thickness_label = group["thickness_label"]
        self.raw_range = group["raw_range"]
        self.count = group["count"]
        self.type_name = group["type_name"]
        self.status = group["status"]
        self.type_status = u"{}  ·  {}".format(group["type_name"], group["status"])
        self.is_standard = bool(group.get("is_standard", False))
        self.is_selected = True


class WallThicknessPickerDialog(T3WPFWindow):
    """Modal picker returning list of selected group keys, or None if cancelled."""

    def __init__(self, groups, summary_text="", noun="walls", owner=None):
        T3WPFWindow.__init__(self, _XAML_PICKER)
        if owner is not None:
            try:
                self.Owner = owner
            except Exception:
                pass
        self._noun = noun or "walls"
        self._rows = [WallThicknessRow(g) for g in groups]
        self.selected_keys = None

        if summary_text:
            self.txt_summary.Text = summary_text

        self._row_click_handler = RoutedEventHandler(self._on_row_checkbox_click)
        self.grid_thicknesses.AddHandler(CheckBox.ClickEvent, self._row_click_handler, True)

        self.set_items_source(self.grid_thicknesses, self._rows)
        self._sync_ui()

    def _on_row_checkbox_click(self, sender, e):
        self._sync_ui()

    def header_checkbox_clicked(self, sender, e):
        checked = bool(sender.IsChecked)
        self.toggle_all_rows(self.grid_thicknesses, "is_selected", checked)
        self._refresh()

    def select_all_clicked(self, sender, e):
        for r in self._rows:
            r.is_selected = True
        self._refresh()

    def clear_clicked(self, sender, e):
        for r in self._rows:
            r.is_selected = False
        self._refresh()

    def standard_only_clicked(self, sender, e):
        for r in self._rows:
            r.is_selected = r.is_standard
        self._refresh()

    def _refresh(self):
        try:
            self.grid_thicknesses.Items.Refresh()
        except Exception:
            pass
        self._sync_ui()

    def _sync_ui(self):
        try:
            self.sync_header_checkbox(self.chk_all_thicknesses, self.grid_thicknesses, "is_selected")
        except Exception:
            pass
        sel_rows = [r for r in self._rows if r.is_selected]
        n_sizes = len(sel_rows)
        total_sizes = len(self._rows)
        n_walls = sum(r.count for r in sel_rows)
        noun = self._noun[:-1] if (n_walls == 1 and self._noun.endswith("s")) else self._noun
        self.txt_selected_summary.Text = u"Selected: {} of {} sizes · {} {}".format(
            n_sizes, total_sizes, n_walls, noun)
        label_noun = noun.title()
        self.btn_create.Content = u"Create {} {}".format(n_walls, label_noun)
        self.btn_create.IsEnabled = n_walls > 0

    def create_clicked(self, sender, e):
        self.selected_keys = [r.key for r in self._rows if r.is_selected]
        try:
            self.DialogResult = True
        except Exception:
            pass
        self.Close()

    def cancel_clicked(self, sender, e):
        self.selected_keys = None
        try:
            self.DialogResult = False
        except Exception:
            pass
        self.Close()


def pick_wall_thicknesses(groups, summary_text="", noun="walls", owner=None):
    """Show the modal picker; return list of chosen group keys or None if cancelled."""
    dlg = WallThicknessPickerDialog(groups, summary_text=summary_text, noun=noun, owner=owner)
    dlg.ShowDialog()
    return dlg.selected_keys
