# -*- coding: utf-8 -*-
"""Pure-Python 2D room boundary geometry helpers (no Revit API imports)."""

import math

MM_PER_FT = 304.8
FT_PER_MM = 1.0 / MM_PER_FT
MIN_SEGMENT_FT = 30.0 * FT_PER_MM


def mm(val_mm):
    return float(val_mm) * FT_PER_MM


def to_mm(val_ft):
    return float(val_ft) * MM_PER_FT


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def loop_signed_area(points):
    """Return 2D shoelace signed area for a polygon vertex list."""
    n = len(points)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        x0, y0 = points[i][0], points[i][1]
        x1, y1 = points[(i + 1) % n][0], points[(i + 1) % n][1]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def loop_is_ccw(points):
    """Return True if 2D polygon loop is counter-clockwise (or degenerate)."""
    return loop_signed_area(points) >= 0.0


def project_opening_to_segment(p0, p1, center_xy, width_ft, max_perp_ft=2.0):
    """Project a 2D opening (center, width) onto directed segment p0 -> p1.

    Returns (t_start, t_end) clamped to [0, L] if it overlaps the segment, else None.
    """
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 1e-9 or width_ft <= 0.0:
        return None
    ux, uy = dx / length, dy / length
    vx = center_xy[0] - p0[0]
    vy = center_xy[1] - p0[1]
    perp = abs(vx * (-uy) + vy * ux)
    if perp > max_perp_ft:
        return None
    t_center = vx * ux + vy * uy
    half_w = 0.5 * float(width_ft)
    t0 = t_center - half_w
    t1 = t_center + half_w
    if t1 <= 0.0 or t0 >= length:
        return None
    return (max(0.0, t0), min(length, t1))


def _merge_intervals(intervals, length, tol_ft):
    """Sort, clamp, snap near-ends, and merge overlapping/close intervals."""
    cleaned = []
    for a, b in intervals:
        lo = min(float(a), float(b))
        hi = max(float(a), float(b))
        lo = max(0.0, lo)
        hi = min(length, hi)
        if hi <= lo:
            continue
        if lo <= tol_ft:
            lo = 0.0
        if hi >= length - tol_ft:
            hi = length
        cleaned.append((lo, hi))
    if not cleaned:
        return []
    cleaned.sort(key=lambda iv: (iv[0], iv[1]))
    merged = [cleaned[0]]
    for lo, hi in cleaned[1:]:
        prev_lo, prev_hi = merged[-1]
        if lo <= prev_hi + tol_ft:
            merged[-1] = (prev_lo, max(prev_hi, hi))
        else:
            merged.append((lo, hi))
    return merged


def subtract_openings_from_segments(segments, door_intervals, tol_ft=0.05):
    """Split boundary segments by subtracting door intervals along each segment.

    Args:
        segments: iterable of (p0, p1, wall_id, *extra)
        door_intervals: dict {wall_id: [(t_start, t_end), ...]}
        tol_ft: tolerance for snapping/merging intervals and ignoring tiny gaps

    Returns:
        list of (q0, q1, wall_id, *extra) with pieces shorter than MIN_SEGMENT_FT dropped.
    """
    out = []
    intervals_map = door_intervals or {}
    for seg in segments:
        p0, p1, wall_id = seg[0], seg[1], seg[2]
        extra = seg[3:]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        length = math.hypot(dx, dy)
        if length < MIN_SEGMENT_FT:
            continue

        raw_ivs = intervals_map.get(wall_id) or []
        merged = _merge_intervals(raw_ivs, length, tol_ft)
        if not merged:
            out.append((p0, p1, wall_id) + extra)
            continue

        cursor = 0.0
        ux, uy = dx / length, dy / length
        for iv_lo, iv_hi in merged:
            if iv_lo - cursor >= MIN_SEGMENT_FT:
                q0 = (p0[0] + ux * cursor, p0[1] + uy * cursor)
                q1 = (p0[0] + ux * iv_lo, p0[1] + uy * iv_lo)
                out.append((q0, q1, wall_id) + extra)
            if iv_hi > cursor:
                cursor = iv_hi
        if length - cursor >= MIN_SEGMENT_FT:
            q0 = (p0[0] + ux * cursor, p0[1] + uy * cursor)
            q1 = (p1[0], p1[1])
            out.append((q0, q1, wall_id) + extra)
    return out


def offset_segment_inward(p0, p1, offset_ft, is_ccw=True):
    """Offset segment p0 -> p1 inward into the room by offset_ft."""
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 1e-9 or abs(offset_ft) < 1e-12:
        return (p0, p1)
    ux, uy = dx / length, dy / length
    if is_ccw:
        nx, ny = -uy, ux
    else:
        nx, ny = uy, -ux
    sx = nx * float(offset_ft)
    sy = ny * float(offset_ft)
    return ((p0[0] + sx, p0[1] + sy), (p1[0] + sx, p1[1] + sy))


def chain_segments_to_polylines(segments, tol_ft=0.01):
    """Chain connected 2D segments into continuous polylines [[p0, p1, ...], ...]."""
    pool = []
    for seg in segments:
        a, b = (float(seg[0][0]), float(seg[0][1])), (float(seg[1][0]), float(seg[1][1]))
        if _dist(a, b) >= 1e-9:
            pool.append((a, b))

    polylines = []
    while pool:
        a, b = pool.pop(0)
        chain = [a, b]
        extended = True
        while extended and pool:
            extended = False
            head = chain[0]
            tail = chain[-1]
            for idx, (sa, sb) in enumerate(pool):
                if _dist(tail, sa) <= tol_ft:
                    chain.append(sb)
                    pool.pop(idx)
                    extended = True
                    break
                if _dist(tail, sb) <= tol_ft:
                    chain.append(sa)
                    pool.pop(idx)
                    extended = True
                    break
                if _dist(head, sb) <= tol_ft:
                    chain.insert(0, sa)
                    pool.pop(idx)
                    extended = True
                    break
                if _dist(head, sa) <= tol_ft:
                    chain.insert(0, sb)
                    pool.pop(idx)
                    extended = True
                    break
        if len(chain) >= 3 and _dist(chain[0], chain[-1]) <= tol_ft:
            chain[-1] = chain[0]
        polylines.append(chain)
    return polylines
