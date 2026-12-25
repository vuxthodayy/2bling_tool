#! python3
# -*- coding: utf-8 -*-
"""Sheet Manager (ManaSheets)
Unified tool to manage sheets, sets, views on sheets, parameters, and re-number sheets.

Based on T3Lab (GPLv3).
"""

__title__ = "Sheet\nManager"
__author__ = "T3Lab"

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


def _main():
    if _reload:
        for _mod in ('t3pro.GUI.DataGridColumnFilter', 't3pro.GUI.ManaSheetsDialog'):
            if _mod in sys.modules:
                _reload(sys.modules[_mod])

    from t3pro.GUI.ManaSheetsDialog import show_sheet_manager
    show_sheet_manager()


if __name__ == '__main__':
    try:
        from t3pro.GUI.ErrorGuard import run_tool
    except Exception:
        _main()
    else:
        run_tool("Mana Sheets", _main)
