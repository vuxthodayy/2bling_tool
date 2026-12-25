#! python3
# -*- coding: utf-8 -*-
"""Auto Dimension — automatically create dimension chains for selected elements.

Based on T3Lab (GPLv3).
"""

__title__ = "Auto\nDimension"
__author__ = "T3Lab"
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

from t3pro.GUI import AutoDimensionDialog

if __name__ == '__main__':
    AutoDimensionDialog.show_dialog()
