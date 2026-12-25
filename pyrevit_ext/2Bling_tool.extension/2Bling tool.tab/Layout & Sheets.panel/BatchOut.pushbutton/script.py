#! python3
# -*- coding: utf-8 -*-
"""Batch Out
Batch export sheets and views to PDF, DWG, DWF, NWD, IFC and image formats.

Based on T3Lab (GPLv3).
"""

__author__  = "Tran Tien Thanh"
__title__   = "Batch Out"
__version__ = "1.0.0"
__persistentengine__ = True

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


def _main():
    # Imported inside the guard so load errors are reported cleanly.
    from t3pro.GUI.BatchOutDialog import show_batchout_dialog
    show_batchout_dialog()


if __name__ == '__main__':
    try:
        from t3pro.GUI.ErrorGuard import run_tool
    except Exception:
        _main()
    else:
        run_tool("BatchOut", _main)
