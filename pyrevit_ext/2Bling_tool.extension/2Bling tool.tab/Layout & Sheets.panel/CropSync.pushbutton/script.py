#! python3
# -*- coding: utf-8 -*-
"""Crop Sync
Synchronize View Crop Region shape, dimensions, and annotation crop.

Based on T3Lab (GPLv3).
"""

__title__ = "Crop\nSync"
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

if _reload:
    for _mod in ('t3pro.Snippets.crop_sync', 't3pro.GUI.CropSyncDialog'):
        if _mod in sys.modules:
            _reload(sys.modules[_mod])

from t3pro.GUI.CropSyncDialog import show_crop_sync

if __name__ == '__main__':
    show_crop_sync()
