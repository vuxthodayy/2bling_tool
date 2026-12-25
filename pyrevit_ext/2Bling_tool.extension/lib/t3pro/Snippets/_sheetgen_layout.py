# -*- coding: utf-8 -*-
"""Pure-Python anti-overlap sheet packing, alignment, distribution, snapping,
and manual layout storage for SheetGen's interactive Layout tab.

NO Revit API, clr, pyrevit, or System imports allowed in this module.
"""
from __future__ import unicode_literals

import math

MM_PER_FT = 304.8
DEFAULT_MARGIN_MM = 20.0
DEFAULT_MARGIN_FT = DEFAULT_MARGIN_MM / MM_PER_FT
DEFAULT_GAP_MM = 15.0
DEFAULT_GAP_FT = DEFAULT_GAP_MM / MM_PER_FT

STANDARD_SCALES = (10, 20, 25, 50, 75, 100, 150, 200)

OVERFLOW_AUTO_SPLIT = 'auto_split'
OVERFLOW_WARN_SCALE = 'warn_scale'

_EPS = 1e-6


def safe_view_scale(raw_scale, default=50):
    """Return a positive finite view scale denominator, or ``default``."""
    try:
        val = float(raw_scale)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(val) or val <= 0.0:
        return default
    if abs(val - round(val)) < 1e-6:
        return int(round(val))
    return val


def usable_rect(x0, y0, w, h, margin_ft, strip_side='right', strip_ft=0.0):
    """Printable rect (ux0, uy0, uw, uh) inside a sheet after margin and strip."""
    m = max(float(margin_ft), 0.0)
    s = max(float(strip_ft), 0.0)
    ux0 = float(x0) + m
    uy0 = float(y0) + m
    uw = float(w) - 2.0 * m
    uh = float(h) - 2.0 * m
    if strip_side == 'right':
        uw -= s
    elif strip_side == 'bottom':
        uy0 += s
        uh -= s
    return ux0, uy0, max(uw, 0.1), max(uh, 0.1)


def clamp_center(cx, cy, w_ft, h_ft, usable):
    """Clamp a box center inside ``usable``. Returns (cx, cy, fits)."""
    ux0, uy0, uw, uh = usable
    cx = float(cx)
    cy = float(cy)
    w_ft = float(w_ft)
    h_ft = float(h_ft)
    fits = True
    if w_ft >= uw:
        cx = ux0 + uw * 0.5
        fits = False
    else:
        cx = min(max(cx, ux0 + w_ft * 0.5), ux0 + uw - w_ft * 0.5)
    if h_ft >= uh:
        cy = uy0 + uh * 0.5
        fits = False
    else:
        cy = min(max(cy, uy0 + h_ft * 0.5), uy0 + uh - h_ft * 0.5)
    return cx, cy, fits


def item_bounds(item):
    """Return (x0, y0, x1, y1) for a placed item dict."""
    cx = float(item['cx_ft'])
    cy = float(item['cy_ft'])
    hw = float(item['w_ft']) * 0.5
    hh = float(item['h_ft']) * 0.5
    return (cx - hw, cy - hh, cx + hw, cy + hh)


def _normalize_sheet_rect(sheet_size_ft):
    if len(sheet_size_ft) == 4:
        return tuple(float(v) for v in sheet_size_ft)
    w, h = float(sheet_size_ft[0]), float(sheet_size_ft[1])
    return (0.0, 0.0, w, h)


def _make_placed(spec, cx, cy, sheet_index, manual=False):
    w = max(float(spec.get('w_ft', 0.0)), 0.01)
    h = max(float(spec.get('h_ft', 0.0)), 0.01)
    cx = float(cx)
    cy = float(cy)
    out = dict(spec)
    out['w_ft'] = w
    out['h_ft'] = h
    out['cx_ft'] = cx
    out['cy_ft'] = cy
    out['x0'] = cx - w * 0.5
    out['y0'] = cy - h * 0.5
    out['x1'] = cx + w * 0.5
    out['y1'] = cy + h * 0.5
    out['sheet_index'] = int(sheet_index)
    out['manual'] = bool(manual)
    out['fits'] = True
    out['overlaps'] = False
    return out


def detect_overlaps(placed_rects, gap_ft=0.0):
    """Return list of (key_a, key_b) pairs closer than ``gap_ft``."""
    gap = max(float(gap_ft), 0.0)
    overlaps = []
    n = len(placed_rects)
    for i in range(n):
        a = placed_rects[i]
        acx, acy = float(a['cx_ft']), float(a['cy_ft'])
        aw, ah = float(a['w_ft']), float(a['h_ft'])
        for j in range(i + 1, n):
            b = placed_rects[j]
            bcx, bcy = float(b['cx_ft']), float(b['cy_ft'])
            bw, bh = float(b['w_ft']), float(b['h_ft'])
            dx = abs(acx - bcx)
            dy = abs(acy - bcy)
            if dx < (aw + bw) * 0.5 + gap - _EPS and dy < (ah + bh) * 0.5 + gap - _EPS:
                overlaps.append((a['key'], b['key']))
    return overlaps


def detect_out_of_bounds(placed_rects, usable):
    """Return list of keys whose bounds extend outside ``usable``."""
    ux0, uy0, uw, uh = usable
    ux1 = ux0 + uw
    uy1 = uy0 + uh
    oob = []
    for item in placed_rects:
        x0, y0, x1, y1 = item_bounds(item)
        if x0 < ux0 - _EPS or y0 < uy0 - _EPS or x1 > ux1 + _EPS or y1 > uy1 + _EPS:
            oob.append(item['key'])
    return oob


def _try_grid_layout(zone, batch, gap, cols):
    """Try placing all items in ``batch`` into a grid with ``cols`` columns.
    Returns placed coordinate tuples [(spec, cx, cy)] if it fits in ``zone``, else None.
    """
    zx0, zy0, zw, zh = zone
    n = len(batch)
    if n == 0:
        return []
    rows = int(math.ceil(float(n) / float(cols)))
    col_w = [0.0] * cols
    row_h = [0.0] * rows
    for idx, spec in enumerate(batch):
        r, c = divmod(idx, cols)
        w = max(float(spec.get('w_ft', 0.0)), 0.01)
        h = max(float(spec.get('h_ft', 0.0)), 0.01)
        if w > col_w[c]:
            col_w[c] = w
        if h > row_h[r]:
            row_h[r] = h
    total_w = sum(col_w) + gap * max(cols - 1, 0)
    total_h = sum(row_h) + gap * max(rows - 1, 0)
    if total_w > zw + _EPS or total_h > zh + _EPS:
        return None

    start_x = zx0 + (zw - total_w) * 0.5
    top_y = zy0 + zh - (zh - total_h) * 0.5

    col_cx = []
    cur_x = start_x
    for w in col_w:
        col_cx.append(cur_x + w * 0.5)
        cur_x += w + gap

    row_cy = []
    cur_y = top_y
    for h in row_h:
        row_cy.append(cur_y - h * 0.5)
        cur_y -= h + gap

    placed = []
    for idx, spec in enumerate(batch):
        r, c = divmod(idx, cols)
        placed.append((spec, col_cx[c], row_cy[r]))
    return placed


def _pack_zone(zone, batch, gap_ft, allow_oversized_first=False):
    """Pack as many items from ``batch`` as fit cleanly inside ``zone``.

    Returns (placed_tuples, remaining_specs) where placed_tuples is
    [(spec, cx, cy), ...].
    """
    if not batch:
        return [], []
    zx0, zy0, zw, zh = zone
    gap = max(float(gap_ft), 0.0)
    n = len(batch)

    # 1. Try balanced grid that fits all items cleanly
    ideal_cols = max(1, int(math.ceil(math.sqrt(n))))
    col_order = [ideal_cols]
    for c in range(1, n + 1):
        if c != ideal_cols:
            col_order.append(c)
    best_grid = None
    best_score = None
    for cols in col_order:
        cand = _try_grid_layout(zone, batch, gap, cols)
        if cand is not None:
            rows = int(math.ceil(float(n) / float(cols)))
            # Prefer balanced aspect ratio close to zone aspect ratio
            score = abs(float(cols) / float(rows) - (zw / max(zh, 0.1)))
            if best_score is None or score < best_score:
                best_score = score
                best_grid = cand
    if best_grid is not None:
        return best_grid, []

    # 2. Shelf packing (left-to-right, top-to-bottom)
    placed_rows = []
    remaining = []
    cur_row = []
    cur_x = zx0
    cur_y_top = zy0 + zh
    row_h = 0.0

    for idx, spec in enumerate(batch):
        w = max(float(spec.get('w_ft', 0.0)), 0.01)
        h = max(float(spec.get('h_ft', 0.0)), 0.01)

        if w > zw + _EPS or h > zh + _EPS:
            if allow_oversized_first and not placed_rows and not cur_row:
                placed_rows.append([(spec, w, h)])
                remaining.extend(batch[idx + 1:])
                return [(spec, zx0 + zw * 0.5, zy0 + zh * 0.5)], remaining
            remaining.append(spec)
            continue

        if not cur_row:
            if cur_y_top - h < zy0 - _EPS:
                remaining.extend(batch[idx:])
                break
            cur_row.append((spec, w, h))
            cur_x = zx0 + w
            row_h = h
        else:
            next_x = cur_x + gap + w
            if next_x <= zx0 + zw + _EPS:
                new_row_h = max(row_h, h)
                if cur_y_top - new_row_h >= zy0 - _EPS:
                    cur_row.append((spec, w, h))
                    cur_x = next_x
                    row_h = new_row_h
                    continue
            # Commit current row and start a new row
            placed_rows.append(cur_row)
            cur_y_top -= row_h + gap
            if cur_y_top - h < zy0 - _EPS:
                remaining.extend(batch[idx:])
                cur_row = []
                break
            cur_row = [(spec, w, h)]
            cur_x = zx0 + w
            row_h = h

    if cur_row:
        placed_rows.append(cur_row)

    if not placed_rows:
        if allow_oversized_first:
            first = batch[0]
            return [(first, zx0 + zw * 0.5, zy0 + zh * 0.5)], list(batch[1:])
        return [], list(batch)

    # Center packed block vertically inside zone
    row_heights = [max(item[2] for item in row) for row in placed_rows]
    total_h = sum(row_heights) + gap * max(len(row_heights) - 1, 0)
    y_top = zy0 + zh - max((zh - total_h) * 0.5, 0.0)

    placed = []
    for row, rh in zip(placed_rows, row_heights):
        row_w = sum(item[1] for item in row) + gap * max(len(row) - 1, 0)
        x_cur = zx0 + max((zw - row_w) * 0.5, 0.0)
        cy = y_top - rh * 0.5
        for spec, w, _h in row:
            placed.append((spec, x_cur + w * 0.5, cy))
            x_cur += w + gap
        y_top -= rh + gap
    return placed, remaining


def _fallback_grid_place(zone, batch, gap):
    """Place remaining overflowing items in a grid clamped inside ``zone`` so
    warn_scale visibly displays overlaps/overflow on a single sheet."""
    if not batch:
        return []
    zx0, zy0, zw, zh = zone
    n = len(batch)
    cols = max(1, int(math.ceil(math.sqrt(n))))
    rows = int(math.ceil(float(n) / float(cols)))
    out = []
    for idx, spec in enumerate(batch):
        r, c = divmod(idx, cols)
        cx = zx0 + zw * (c + 0.5) / float(cols)
        cy = zy0 + zh * (1.0 - (r + 0.5) / float(rows))
        w = max(float(spec.get('w_ft', 0.0)), 0.01)
        h = max(float(spec.get('h_ft', 0.0)), 0.01)
        cx, cy, _fits = clamp_center(cx, cy, w, h, zone)
        out.append((spec, cx, cy))
    return out


def _pack_combined_sheet0(usable, plans, details, gap_ft):
    """Pack sheet 0 in Combined mode: plans on left, details on right."""
    ux0, uy0, uw, uh = usable
    if plans and not details:
        return _pack_zone(usable, plans, gap_ft, allow_oversized_first=True)
    if details and not plans:
        return _pack_zone(usable, details, gap_ft, allow_oversized_first=True)
    if not plans and not details:
        return [], []

    max_plan_w = max(max(float(p.get('w_ft', 0.0)), 0.01) for p in plans)
    left_w = min(max_plan_w, max(uw - gap_ft - 0.1, 0.1))
    left_zone = (ux0, uy0, left_w, uh)
    placed_p, rem_p = _pack_zone(left_zone, plans, gap_ft, allow_oversized_first=True)

    if placed_p:
        actual_left_x1 = max(cx + float(s.get('w_ft', 0.0)) * 0.5 for s, cx, _cy in placed_p)
        right_x0 = actual_left_x1 + gap_ft
    else:
        right_x0 = ux0
    right_w = (ux0 + uw) - right_x0
    if right_w > 0.1:
        right_zone = (right_x0, uy0, right_w, uh)
        placed_d, rem_d = _pack_zone(right_zone, details, gap_ft, allow_oversized_first=False)
    else:
        placed_d, rem_d = [], list(details)

    combined_placed = placed_p + placed_d
    # Horizontally balance the whole group inside usable_rect without changing spacing
    if combined_placed:
        min_x = min(cx - float(s.get('w_ft', 0.0)) * 0.5 for s, cx, _cy in combined_placed)
        max_x = max(cx + float(s.get('w_ft', 0.0)) * 0.5 for s, cx, _cy in combined_placed)
        used_w = max_x - min_x
        if used_w < uw:
            shift_x = (ux0 + (uw - used_w) * 0.5) - min_x
            # Clamp shift so nothing leaves usable_rect
            shift_x = max(ux0 - min_x, min(shift_x, (ux0 + uw) - max_x))
            combined_placed = [(s, cx + shift_x, cy) for s, cx, cy in combined_placed]
    return combined_placed, rem_p + rem_d


def _rescale_items(items, target_scale):
    """Return a copy of ``items`` rescaled to ``target_scale``."""
    t_scale = float(safe_view_scale(target_scale, 50))
    out = []
    for item in items:
        cur_scale = float(safe_view_scale(item.get('scale', 50), 50))
        ratio = cur_scale / t_scale
        copy = dict(item)
        copy['w_ft'] = max(float(item.get('w_ft', 0.0)) * ratio, 0.01)
        copy['h_ft'] = max(float(item.get('h_ft', 0.0)) * ratio, 0.01)
        copy['scale'] = t_scale
        out.append(copy)
    return out


def suggest_scale(sheet_size_ft, items, margin_ft=DEFAULT_MARGIN_FT,
                  strip_side='right', strip_ft=0.0, gap_ft=DEFAULT_GAP_FT,
                  combined=True):
    """Find the smallest standard scale denominator larger than current scales
    that fits all items on 1 sheet (combined) or <=1 plan + <=1 detail (separate)."""
    if not items:
        return None
    cur_max = max(float(safe_view_scale(it.get('scale', 50), 50)) for it in items)
    max_sheets = 1 if combined else (
        (1 if any(it.get('kind') == 'plan' for it in items) else 0) +
        (1 if any(it.get('kind') != 'plan' for it in items) else 0)
    )
    for cand in STANDARD_SCALES:
        if float(cand) <= cur_max + _EPS:
            continue
        scaled = _rescale_items(items, cand)
        trial = _pack_core(
            sheet_size_ft, scaled, margin_ft, strip_side, strip_ft, gap_ft,
            combined, OVERFLOW_AUTO_SPLIT, manual_positions=None,
        )
        if len(trial) <= max_sheets and not any(
            sh['overlaps'] or sh['out_of_bounds'] for sh in trial
        ):
            return cand
    return None


def _pack_core(sheet_size_ft, items, margin_ft, strip_side, strip_ft, gap_ft,
               combined, overflow_mode, manual_positions):
    x0, y0, w_sh, h_sh = _normalize_sheet_rect(sheet_size_ft)
    usable = usable_rect(x0, y0, w_sh, h_sh, margin_ft, strip_side, strip_ft)
    plans = [it for it in items if it.get('kind') == 'plan']
    details = [it for it in items if it.get('kind') != 'plan']

    raw_sheets = []  # list of dict {'role', 'num_suffix', 'name_suffix', 'tuples'}
    if combined:
        if items:
            placed0, rem = _pack_combined_sheet0(usable, plans, details, gap_ft)
            if overflow_mode == OVERFLOW_WARN_SCALE:
                if rem:
                    placed0.extend(_fallback_grid_place(usable, rem, gap_ft))
                raw_sheets.append({
                    'role': 'combined',
                    'num_suffix': '',
                    'name_suffix': '',
                    'tuples': placed0,
                })
            else:
                raw_sheets.append({
                    'role': 'combined',
                    'num_suffix': '',
                    'name_suffix': '',
                    'tuples': placed0,
                })
                extra_idx = 2
                while rem:
                    placed_k, rem = _pack_zone(usable, rem, gap_ft, allow_oversized_first=True)
                    raw_sheets.append({
                        'role': 'combined',
                        'num_suffix': str(extra_idx),
                        'name_suffix': 'Sheet {}'.format(extra_idx),
                        'tuples': placed_k,
                    })
                    extra_idx += 1
    else:
        plan_sheets = []
        rem_p = list(plans)
        if rem_p:
            if overflow_mode == OVERFLOW_WARN_SCALE:
                pp, rp = _pack_zone(usable, rem_p, gap_ft, allow_oversized_first=True)
                if rp:
                    pp.extend(_fallback_grid_place(usable, rp, gap_ft))
                plan_sheets.append(pp)
            else:
                while rem_p:
                    pp, rem_p = _pack_zone(usable, rem_p, gap_ft, allow_oversized_first=True)
                    plan_sheets.append(pp)
        for i, pp in enumerate(plan_sheets):
            if len(plan_sheets) == 1:
                num_suf, name_suf = 'P', 'Plans'
            else:
                num_suf, name_suf = 'P{}'.format(i + 1), 'Plans {}'.format(i + 1)
            raw_sheets.append({
                'role': 'plans',
                'num_suffix': num_suf,
                'name_suffix': name_suf,
                'tuples': pp,
            })

        det_sheets = []
        rem_d = list(details)
        if rem_d:
            if overflow_mode == OVERFLOW_WARN_SCALE:
                pd, rd = _pack_zone(usable, rem_d, gap_ft, allow_oversized_first=True)
                if rd:
                    pd.extend(_fallback_grid_place(usable, rd, gap_ft))
                det_sheets.append(pd)
            else:
                while rem_d:
                    pd, rem_d = _pack_zone(usable, rem_d, gap_ft, allow_oversized_first=True)
                    det_sheets.append(pd)
        for i, pd in enumerate(det_sheets):
            if len(det_sheets) == 1:
                num_suf, name_suf = 'E', 'Elevations'
            else:
                num_suf, name_suf = 'E{}'.format(i + 1), 'Elevations {}'.format(i + 1)
            raw_sheets.append({
                'role': 'details',
                'num_suffix': num_suf,
                'name_suffix': name_suf,
                'tuples': pd,
            })

    manual_positions = manual_positions or {}
    sheets = []
    for sh_idx, rsh in enumerate(raw_sheets):
        placed_items = []
        for spec, cx, cy in rsh['tuples']:
            mkey = (sh_idx, spec['key'])
            is_manual = False
            if mkey in manual_positions:
                mx, my = manual_positions[mkey]
                cx = x0 + float(mx)
                cy = y0 + float(my)
                is_manual = True
            placed_items.append(_make_placed(spec, cx, cy, sh_idx, manual=is_manual))

        ov_pairs = detect_overlaps(placed_items, gap_ft)
        oob_keys = detect_out_of_bounds(placed_items, usable)
        ov_key_set = set()
        for ka, kb in ov_pairs:
            ov_key_set.add(ka)
            ov_key_set.add(kb)
        oob_set = set(oob_keys)
        for it in placed_items:
            it['fits'] = it['key'] not in oob_set
            it['overlaps'] = it['key'] in ov_key_set

        sheets.append({
            'sheet_index': sh_idx,
            'role': rsh['role'],
            'num_suffix': rsh['num_suffix'],
            'name_suffix': rsh['name_suffix'],
            'items': placed_items,
            'overlaps': ov_pairs,
            'out_of_bounds': oob_keys,
        })
    return sheets


def pack_views_on_sheets(
    sheet_size_ft,
    items,
    margin_ft=DEFAULT_MARGIN_FT,
    strip_side='right',
    strip_ft=0.0,
    gap_ft=DEFAULT_GAP_FT,
    combined=True,
    overflow_mode=OVERFLOW_AUTO_SPLIT,
    manual_positions=None,
):
    """Pack view items onto one or more sheets with anti-overlap spacing."""
    x0, y0, w_sh, h_sh = _normalize_sheet_rect(sheet_size_ft)
    usable = usable_rect(x0, y0, w_sh, h_sh, margin_ft, strip_side, strip_ft)
    sheets = _pack_core(
        sheet_size_ft, items or [], margin_ft, strip_side, strip_ft, gap_ft,
        combined, overflow_mode, manual_positions,
    )

    has_overflow = any(sh['overlaps'] or sh['out_of_bounds'] for sh in sheets)
    if combined:
        was_split = len(sheets) > 1
    else:
        n_p = sum(1 for sh in sheets if sh['role'] == 'plans')
        n_d = sum(1 for sh in sheets if sh['role'] == 'details')
        was_split = n_p > 1 or n_d > 1

    suggested = None
    warning_parts = []
    if has_overflow:
        ov_count = sum(len(sh['overlaps']) for sh in sheets)
        oob_count = sum(len(sh['out_of_bounds']) for sh in sheets)
        if ov_count:
            warning_parts.append("{} overlap(s) / gap violation(s)".format(ov_count))
        if oob_count:
            warning_parts.append("{} view(s) outside margin".format(oob_count))
        suggested = suggest_scale(
            sheet_size_ft, items or [], margin_ft, strip_side, strip_ft, gap_ft, combined
        )
        if suggested is not None:
            warning_parts.append("suggested scale: 1:{}".format(suggested))
    elif was_split:
        warning_parts.append("Auto-split into {} sheets to prevent overlap.".format(len(sheets)))

    return {
        'sheets': sheets,
        'usable_rect': usable,
        'has_overflow': has_overflow,
        'was_split': was_split,
        'suggested_scale': suggested,
        'warning_message': " — ".join(warning_parts) if warning_parts else "",
    }


def align_items(items, selected_keys, mode, usable_rect=None):
    """Align selected items and return updated {key: (cx_ft, cy_ft)}."""
    sel_set = set(selected_keys or ())
    selected = [it for it in items if it['key'] in sel_set]
    if not selected:
        return {}

    if len(selected) == 1 and usable_rect is not None:
        ref_x0, ref_y0, uw, uh = usable_rect
        ref_x1 = ref_x0 + uw
        ref_y1 = ref_y0 + uh
    else:
        bounds = [item_bounds(it) for it in selected]
        ref_x0 = min(b[0] for b in bounds)
        ref_y0 = min(b[1] for b in bounds)
        ref_x1 = max(b[2] for b in bounds)
        ref_y1 = max(b[3] for b in bounds)

    ref_cx = (ref_x0 + ref_x1) * 0.5
    ref_cy = (ref_y0 + ref_y1) * 0.5
    updated = {}
    for it in selected:
        cx, cy = float(it['cx_ft']), float(it['cy_ft'])
        w, h = float(it['w_ft']), float(it['h_ft'])
        if mode == 'align_left':
            cx = ref_x0 + w * 0.5
        elif mode == 'align_right':
            cx = ref_x1 - w * 0.5
        elif mode == 'align_bottom':
            cy = ref_y0 + h * 0.5
        elif mode == 'align_top':
            cy = ref_y1 - h * 0.5
        elif mode == 'align_center_h':
            cx = ref_cx
        elif mode == 'align_center_v':
            cy = ref_cy
        else:
            raise ValueError("Unknown align mode: {!r}".format(mode))
        if usable_rect is not None:
            cx, cy, _fits = clamp_center(cx, cy, w, h, usable_rect)
        updated[it['key']] = (cx, cy)
    return updated


def distribute_items(items, selected_keys, mode, usable_rect=None):
    """Equalize edge-to-edge gaps among >= 3 selected items."""
    sel_set = set(selected_keys or ())
    selected = [it for it in items if it['key'] in sel_set]
    if len(selected) < 3:
        return {}

    updated = {}
    if mode == 'distribute_h':
        ordered = sorted(selected, key=lambda it: float(it['cx_ft']))
        first = ordered[0]
        last = ordered[-1]
        span_start = float(first['cx_ft']) - float(first['w_ft']) * 0.5
        span_end = float(last['cx_ft']) + float(last['w_ft']) * 0.5
        total_w = sum(float(it['w_ft']) for it in ordered)
        gap = ((span_end - span_start) - total_w) / float(len(ordered) - 1)
        cur_x = span_start
        for it in ordered:
            w, h = float(it['w_ft']), float(it['h_ft'])
            cx = cur_x + w * 0.5
            cy = float(it['cy_ft'])
            if usable_rect is not None:
                cx, cy, _fits = clamp_center(cx, cy, w, h, usable_rect)
            updated[it['key']] = (cx, cy)
            cur_x += w + gap
    elif mode == 'distribute_v':
        ordered = sorted(selected, key=lambda it: float(it['cy_ft']))
        first = ordered[0]
        last = ordered[-1]
        span_start = float(first['cy_ft']) - float(first['h_ft']) * 0.5
        span_end = float(last['cy_ft']) + float(last['h_ft']) * 0.5
        total_h = sum(float(it['h_ft']) for it in ordered)
        gap = ((span_end - span_start) - total_h) / float(len(ordered) - 1)
        cur_y = span_start
        for it in ordered:
            w, h = float(it['w_ft']), float(it['h_ft'])
            cx = float(it['cx_ft'])
            cy = cur_y + h * 0.5
            if usable_rect is not None:
                cx, cy, _fits = clamp_center(cx, cy, w, h, usable_rect)
            updated[it['key']] = (cx, cy)
            cur_y += h + gap
    else:
        raise ValueError("Unknown distribute mode: {!r}".format(mode))
    return updated


def snap_moving_rect(moving_rect, other_rects, usable_rect,
                     snap_tol_ft=0.04, gap_ft=0.0, clamp_to_usable=True):
    """Snap a moving rect (cx, cy, w, h) to neighbors and usable edges/center.

    Returns (snapped_cx, snapped_cy, guides) where guides is a list of
    ('v', x_ft) or ('h', y_ft).
    """
    cx, cy, w, h = (float(v) for v in moving_rect)
    hw, hh = w * 0.5, h * 0.5
    tol = max(float(snap_tol_ft), 0.0)
    gap = max(float(gap_ft), 0.0)

    x_targets = []
    y_targets = []
    if usable_rect is not None:
        ux0, uy0, uw, uh = usable_rect
        x_targets.extend([ux0, ux0 + uw * 0.5, ux0 + uw])
        y_targets.extend([uy0, uy0 + uh * 0.5, uy0 + uh])

    for other in (other_rects or ()):
        if isinstance(other, dict):
            ocx, ocy = float(other['cx_ft']), float(other['cy_ft'])
            ow, oh = float(other['w_ft']), float(other['h_ft'])
        else:
            ocx, ocy, ow, oh = (float(v) for v in other)
        ox0, ox1 = ocx - ow * 0.5, ocx + ow * 0.5
        oy0, oy1 = ocy - oh * 0.5, ocy + oh * 0.5
        x_targets.extend([ox0, ocx, ox1])
        y_targets.extend([oy0, ocy, oy1])
        if gap > 0.0:
            x_targets.extend([ox0 - gap, ox1 + gap])
            y_targets.extend([oy0 - gap, oy1 + gap])

    best_dx = None
    best_x_guide = None
    for anchor_off in (-hw, 0.0, hw):
        anchor_x = cx + anchor_off
        for tx in x_targets:
            diff = tx - anchor_x
            if abs(diff) <= tol and (best_dx is None or abs(diff) < abs(best_dx)):
                best_dx = diff
                best_x_guide = tx

    best_dy = None
    best_y_guide = None
    for anchor_off in (-hh, 0.0, hh):
        anchor_y = cy + anchor_off
        for ty in y_targets:
            diff = ty - anchor_y
            if abs(diff) <= tol and (best_dy is None or abs(diff) < abs(best_dy)):
                best_dy = diff
                best_y_guide = ty

    guides = []
    if best_dx is not None:
        cx += best_dx
        guides.append(('v', best_x_guide))
    if best_dy is not None:
        cy += best_dy
        guides.append(('h', best_y_guide))

    if clamp_to_usable and usable_rect is not None:
        cx, cy, _fits = clamp_center(cx, cy, w, h, usable_rect)
    return cx, cy, guides


class ManualLayoutStore(object):
    """Stores manual viewport center overrides per (room_id, sheet_index, view_key)."""

    def __init__(self):
        self._positions = {}

    def set_position(self, room_id, sheet_index, view_key, cx_ft, cy_ft):
        self._positions[(int(room_id), int(sheet_index), str(view_key))] = (float(cx_ft), float(cy_ft))

    def get_room_positions(self, room_id):
        rid = int(room_id)
        return {
            (sh_idx, vkey): pos
            for (r_id, sh_idx, vkey), pos in self._positions.items()
            if r_id == rid
        }

    def has_manual_positions(self, room_id):
        rid = int(room_id)
        return any(r_id == rid for (r_id, _sh_idx, _vkey) in self._positions)

    def reset_manual_layout(self, room_id=None):
        if room_id is None:
            self._positions.clear()
        else:
            rid = int(room_id)
            keys = [k for k in self._positions if k[0] == rid]
            for k in keys:
                del self._positions[k]


def reset_manual_layout(store, room_id=None):
    """Clear manual positions in ``store`` for one room (or all rooms)."""
    if store is None:
        return
    if hasattr(store, 'reset_manual_layout'):
        store.reset_manual_layout(room_id)
    elif isinstance(store, dict):
        if room_id is None:
            store.clear()
        else:
            rid = int(room_id)
            for k in [k for k in store if k[0] == rid]:
                del store[k]
