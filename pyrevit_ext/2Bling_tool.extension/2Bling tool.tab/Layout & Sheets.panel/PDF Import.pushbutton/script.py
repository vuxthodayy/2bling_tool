#! python3
# -*- coding: utf-8 -*-
"""PDF Import
Import PDF pages into Revit views sequentially.

Based on T3Lab (GPLv3).
"""

__title__ = "PDF\nImport"
__author__ = "Tran Tien Thanh"
__version__ = "2.1.0"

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

if _reload and 't3pro.GUI.PDFImportDialog' in sys.modules:
    _reload(sys.modules['t3pro.GUI.PDFImportDialog'])

if __name__ == '__main__':
    from t3pro.GUI.PDFImportDialog import show_pdf_import
    show_pdf_import()
