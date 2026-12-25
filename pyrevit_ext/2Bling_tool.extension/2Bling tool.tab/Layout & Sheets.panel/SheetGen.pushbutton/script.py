#! python3
# -*- coding: utf-8 -*-
"""Create Room Plan (SheetGen)
Create Plan Views and Sheets from Room List with WPF UI.

Based on T3Lab (GPLv3).
"""

__author__ = "Tran Tien Thanh & T3Lab"
__title__ = "Create Plan Views"
__version__ = "1.0.0"

import os
import sys

_cur = os.path.dirname(os.path.abspath(__file__))
while _cur and not os.path.exists(os.path.join(_cur, 'lib', 't3pro')):
    _parent = os.path.dirname(_cur)
    if _parent == _cur:
        break
    _cur = _parent
_lib_dir = os.path.join(_cur, 'lib')
if os.path.exists(_lib_dir) and not any(
    os.path.normcase(os.path.abspath(p or '.')) == os.path.normcase(os.path.abspath(_lib_dir))
    for p in sys.path
):
    sys.path.insert(0, _lib_dir)

try:
    from t3pro import _cpython_bootstrap
    _cpython_bootstrap.init_cpython_paths()
except Exception:
    pass

try:
    from importlib import reload as _reload
except Exception:
    _reload = None

if _reload:
    for _mod in (
        't3pro.Snippets._sheetgen_preview',
        't3pro.Snippets._sheetgen_layout',
        't3pro.Snippets.sheetgen',
        't3pro.GUI.SheetGenDialog',
    ):
        if _mod in sys.modules:
            _reload(sys.modules[_mod])

from pyrevit import revit
from t3pro.GUI.SheetGenDialog import show_sheet_gen_dialog

if __name__ == '__main__':
    doc = None
    uidoc = None
    try:
        doc = revit.doc
        uidoc = revit.uidoc
    except Exception:
        pass
    show_sheet_gen_dialog(doc, uidoc)
