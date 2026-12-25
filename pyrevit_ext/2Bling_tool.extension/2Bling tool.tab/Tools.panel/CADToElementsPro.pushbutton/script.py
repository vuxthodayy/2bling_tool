#! python3
# -*- coding: utf-8 -*-
__title__ = "CAD to\nElements Pro"
__author__ = "T3Lab Pro"
__doc__ = "CAD to Elements Pro — Independent fork with upgraded geometry engine and Wall Thickness Picker."

import os
import sys

# Ensure 2Bling_tool.extension/lib (parent of t3pro) is on sys.path without colliding with other extensions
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

from t3pro.GUI.CADToElementsDialog import show_cad_to_elements

if __name__ == '__main__':
    show_cad_to_elements(os.path.dirname(__file__), __revit__)
