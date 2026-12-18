# -*- coding: utf-8 -*-
"""
Forms
=====
Utility functions and form helpers for GUI dialogs.
Universal compatibility for CPython 3 and IronPython.

Author: Tran Tien Thanh
Mail: trantienthanh909@gmail.com
Linkedin: linkedin.com/in/sunarch7899/
"""

__author__  = "Tran Tien Thanh"
__title__   = "Forms"

from t3pro.GUI.WPF_Base import my_WPF, T3WPFWindow, WPFWindow, to_items_source, set_items_source, setup_window_logo
from t3pro.GUI.FindReplace import FindReplace
from t3pro.GUI.SelectFromDict import select_from_dict
from t3pro.GUI.T3Dialog import T3Dialog, show_info, show_warning, show_error, confirm


class ListItem(object):
    """Helper Class for displaying selected sheets in my custom GUI."""
    def __init__(self, Name='Unnamed', element=None, checked=False):
        self.Name       = Name
        self.IsChecked  = checked
        self.element    = element