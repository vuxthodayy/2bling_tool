# -*- coding: utf-8 -*-
"""Gap Layer Picker dialog for Join Wall in CAD to Elements Pro.

Supports two modes:
- mode="select": pick gap layers ahead of creating walls (`Apply Selection`).
- mode="run": inspect live gap hits per layer on existing walls and run (`Join X Gaps`).
"""
import os

from System.Windows import RoutedEventHandler
from System.Windows.Controls import CheckBox

from t3pro.GUI.WPF_Base import T3WPFWindow
from t3pro.Snippets import _cad_geometry as geo
from t3pro.Snippets import _cad_plan as cp

_XAML_GAP_PICKER = os.path.join(os.path.dirname(__file__), "Tools", "GapLayerPicker.xaml")


class GapLayerRow(object):
    """One row in grid_gap_layers."""

    def __init__(self, name, curves, hit_info, is_auto, is_selected):
        self.name = name
        self.curves = int(curves or 0)
        self.curves_text = str(self.curves)
        ih = int((hit_info or {}).get("inline", 0))
        ch = int((hit_info or {}).get("corner", 0))
        tot = int((hit_info or {}).get("total", ih + ch))
        self.in_gaps = tot
        self.inline_hits = ih
        self.corner_hits = ch
        self.in_gaps_text = u"{} ({}+{})".format(tot, ih, ch) if tot > 0 else "0"
        self.is_auto = bool(is_auto)
        self.is_selected = bool(is_selected)
        if is_auto and tot > 0:
            self.note = u"Auto: Door/Win · Found in wall gaps"
        elif tot > 0:
            self.note = u"Found in wall gaps"
        elif is_auto:
            self.note = u"Auto: Door/Win"
        else:
            self.note = u""


class GapLayerPickerDialog(T3WPFWindow):
    """Modal picker returning (selected_layer_names, join_plan) or (None, None) if cancelled."""

    def __init__(self, layers_dict, selected_names=None, hits_info=None,
                 walls_data=None, min_gap=None, max_gap=None, extend_corners=True,
                 mode="select", summary_text="", owner=None):
        T3WPFWindow.__init__(self, _XAML_GAP_PICKER)
        if owner is not None:
            try:
                self.Owner = owner
            except Exception:
                pass

        self._layers_dict = layers_dict or {}
        self._walls_data = walls_data or []
        self._min_gap = min_gap
        self._max_gap = max_gap
        self._extend_corners = bool(extend_corners)
        self._mode = mode or "select"
        self._current_plan = None
        self.result_layers = None
        self.result_plan = None

        layer_hits = (hits_info or {}).get("layer_hits") or {}
        has_any_hits = any((h.get("total", 0) > 0) for h in layer_hits.values())
        auto_set = set(cp.auto_detect_gap_layers(list(self._layers_dict.keys())))
        if selected_names is None:
            sel_set = set(auto_set)
        else:
            sel_set = set(selected_names)

        rows = []
        for name, lg in self._layers_dict.items():
            curves = int(getattr(lg, "n_curves", 0) or 0)
            if curves <= 0 and name not in sel_set:
                continue
            rows.append(GapLayerRow(
                name=name,
                curves=curves,
                hit_info=layer_hits.get(name),
                is_auto=(name in auto_set),
                is_selected=(name in sel_set),
            ))
        rows.sort(key=lambda r: (-r.in_gaps, 0 if r.is_auto else 1, -r.curves, r.name.lower()))
        self._rows = rows

        if summary_text:
            self.txt_picker_summary.Text = summary_text

        self.chk_only_in_gaps.IsChecked = bool(has_any_hits)
        self.chk_only_in_gaps.IsEnabled = bool(hits_info is not None)

        self._row_click_handler = RoutedEventHandler(self._on_row_checkbox_click)
        self.grid_gap_layers.AddHandler(CheckBox.ClickEvent, self._row_click_handler, True)

        self._apply_filter()
        self._sync_ui()

    def _visible_rows(self):
        text = ""
        try:
            text = (self.txt_search.Text or "").strip().lower()
        except Exception:
            pass
        only_gaps = bool(getattr(self.chk_only_in_gaps, "IsChecked", False))
        out = []
        for r in self._rows:
            if text and text not in r.name.lower():
                continue
            if only_gaps and r.in_gaps <= 0 and not r.is_selected:
                continue
            out.append(r)
        return out

    def _apply_filter(self):
        shown = self._visible_rows()
        self.set_items_source(self.grid_gap_layers, shown)
        self._sync_header()

    def _refresh(self):
        try:
            self.grid_gap_layers.Items.Refresh()
        except Exception:
            pass
        self._apply_filter()
        self._sync_ui()

    def _sync_header(self):
        try:
            self.sync_header_checkbox(self.chk_all_gap_layers, self.grid_gap_layers, "is_selected")
        except Exception:
            pass

    def _on_row_checkbox_click(self, sender, e):
        self._sync_header()
        self._sync_ui()

    def search_changed(self, sender, e):
        self._apply_filter()

    def only_in_gaps_changed(self, sender, e):
        self._apply_filter()

    def header_checkbox_clicked(self, sender, e):
        checked = bool(sender.IsChecked)
        self.toggle_all_rows(self.grid_gap_layers, "is_selected", checked)
        self._refresh()

    def select_all_clicked(self, sender, e):
        for r in self._visible_rows():
            r.is_selected = True
        self._refresh()

    def clear_clicked(self, sender, e):
        for r in self._rows:
            r.is_selected = False
        self._refresh()

    def auto_detect_clicked(self, sender, e):
        for r in self._rows:
            r.is_selected = r.is_auto
        self._refresh()

    def _selected_names(self):
        return [r.name for r in self._rows if r.is_selected]

    def _sync_ui(self):
        names = self._selected_names()
        n_layers = len(names)
        if self._mode == "run":
            gap_edges = cp.collect_gap_edges(self._layers_dict, names)
            plan = geo.plan_wall_joins(
                self._walls_data,
                mode="gap_layers",
                gap_edges=gap_edges,
                min_gap=self._min_gap,
                max_gap=self._max_gap,
                extend_corners=self._extend_corners,
            )
            self._current_plan = plan
            st = plan["stats"]
            n_inline = st["collinear_gaps"]
            n_corner = st["corner_extended"]
            total_gaps = n_inline + n_corner
            self.txt_selected_summary.Text = (
                u"Selected: {} layers · {} inline + {} corner gaps"
                .format(n_layers, n_inline, n_corner)
            )
            self.btn_ok.Content = u"Join {} Gaps".format(total_gaps)
            self.btn_ok.IsEnabled = total_gaps > 0
        else:
            self.txt_selected_summary.Text = u"Selected: {} layers".format(n_layers)
            self.btn_ok.Content = "Apply Selection"
            self.btn_ok.IsEnabled = True

    def ok_clicked(self, sender, e):
        self.result_layers = self._selected_names()
        self.result_plan = self._current_plan
        try:
            self.DialogResult = True
        except Exception:
            pass
        self.Close()

    def cancel_clicked(self, sender, e):
        self.result_layers = None
        self.result_plan = None
        try:
            self.DialogResult = False
        except Exception:
            pass
        self.Close()


def pick_gap_layers(layers_dict, selected_names=None, hits_info=None,
                    walls_data=None, min_gap=None, max_gap=None, extend_corners=True,
                    mode="select", summary_text="", owner=None):
    """Show the modal Gap Layer Picker; return (selected_names, join_plan) or (None, None)."""
    dlg = GapLayerPickerDialog(
        layers_dict,
        selected_names=selected_names,
        hits_info=hits_info,
        walls_data=walls_data,
        min_gap=min_gap,
        max_gap=max_gap,
        extend_corners=extend_corners,
        mode=mode,
        summary_text=summary_text,
        owner=owner,
    )
    dlg.ShowDialog()
    return dlg.result_layers, dlg.result_plan
