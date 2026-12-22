# -*- coding: utf-8 -*-
"""Window Placement Picker dialog for CAD to Elements Pro."""
import os

from System.Windows import RoutedEventHandler
from System.Windows.Controls import CheckBox

from t3pro.GUI.WPF_Base import T3WPFWindow

_XAML_WINDOW_PICKER = os.path.join(os.path.dirname(__file__), "Tools", "WindowPlacementPicker.xaml")


class WindowGroupRow(object):
    """One row in grid_windows."""

    def __init__(self, group):
        self.group = group
        self.key = group["key"]
        self.width_mm = group["width_mm"]
        self.width_label = group["width_label"]
        self.raw_range = group["raw_range"]
        self.count = group["count"]
        self.type_name = group["type_name"]
        self.status = group["status"]
        self.type_status = u"{}  ·  {}".format(group["type_name"], group["status"])
        self.is_valid = not str(group["status"]).startswith("Skipped")
        self.is_selected = self.is_valid


class WindowPlacementPickerDialog(T3WPFWindow):
    """Modal picker returning list of selected width_mm keys or None if cancelled."""

    def __init__(self, groups, summary_text="", owner=None):
        T3WPFWindow.__init__(self, _XAML_WINDOW_PICKER)
        if owner is not None:
            try:
                self.Owner = owner
            except Exception:
                pass
        self._rows = [WindowGroupRow(g) for g in (groups or ())]
        self.selected_keys = None

        if summary_text:
            self.txt_summary.Text = summary_text

        self._row_click_handler = RoutedEventHandler(self._on_row_checkbox_click)
        self.grid_windows.AddHandler(CheckBox.ClickEvent, self._row_click_handler, True)

        self.set_items_source(self.grid_windows, self._rows)
        self._sync_ui()

    def _on_row_checkbox_click(self, sender, e):
        self._sync_ui()

    def header_checkbox_clicked(self, sender, e):
        checked = bool(sender.IsChecked)
        self.toggle_all_rows(self.grid_windows, "is_selected", checked)
        self._refresh()

    def select_all_clicked(self, sender, e):
        for r in self._rows:
            r.is_selected = True
        self._refresh()

    def clear_clicked(self, sender, e):
        for r in self._rows:
            r.is_selected = False
        self._refresh()

    def valid_only_clicked(self, sender, e):
        for r in self._rows:
            r.is_selected = r.is_valid
        self._refresh()

    def _refresh(self):
        try:
            self.grid_windows.Items.Refresh()
        except Exception:
            pass
        self._sync_ui()

    def _sync_ui(self):
        try:
            self.sync_header_checkbox(self.chk_all_windows, self.grid_windows, "is_selected")
        except Exception:
            pass
        sel = [r for r in self._rows if r.is_selected]
        n_sizes = len(sel)
        total_sizes = len(self._rows)
        n_wins = sum(r.count for r in sel)
        noun = "window" if n_wins == 1 else "windows"
        self.txt_selected_summary.Text = u"Selected: {} of {} sizes · {} {}".format(
            n_sizes, total_sizes, n_wins, noun)
        self.btn_place.Content = u"Place {} {}".format(n_wins, noun.title())
        self.btn_place.IsEnabled = n_wins > 0

    def place_clicked(self, sender, e):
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


def pick_window_groups(groups, summary_text="", owner=None):
    """Show WindowPlacementPickerDialog; return selected keys or None if cancelled."""
    dlg = WindowPlacementPickerDialog(groups, summary_text=summary_text, owner=owner)
    dlg.ShowDialog()
    return dlg.selected_keys
