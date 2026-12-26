# -*- coding: utf-8 -*-
"""Pure-Python 2D/3D geometry, viewport transforms, hit-testing, and state for
SheetGen's interactive Room Preview panel.

No Revit API, clr, or System imports allowed in this module so it stays fully
testable outside Revit (and safe on CPython 3 / IronPython 2.7).
"""
from __future__ import unicode_literals

import math

MM_PER_FT = 304.8
DEFAULT_OFFSET_FT = 1000.0 / MM_PER_FT
DEFAULT_ROOM_HEIGHT_FT = 10.0
MIN_EXTENT_FT = 0.25

ELEV_DIRS = ('N', 'E', 'S', 'W')
DIR_FULL_NAMES = {'N': 'North', 'E': 'East', 'S': 'South', 'W': 'West'}
DIR_LOOK = {
    'N': (0.0, 1.0),
    'E': (1.0, 0.0),
    'S': (0.0, -1.0),
    'W': (-1.0, 0.0),
}
# right = (ly, -lx) so right x up = -look, matching Revit ViewDirection convention
DIR_RIGHT = {
    'N': (1.0, 0.0),
    'E': (0.0, -1.0),
    'S': (-1.0, 0.0),
    'W': (0.0, 1.0),
}

_EDGE_ALIASES = {
    'left': 'min_x',
    'min_x': 'min_x',
    'right': 'max_x',
    'max_x': 'max_x',
    'bottom': 'min_y',
    'min_y': 'min_y',
    'top': 'max_y',
    'max_y': 'max_y',
}


def resolve_z_bounds(room_min_z, room_max_z, offset_ft,
                     top_override_ft=None, bottom_override_ft=None):
    """Return (bottom_z_ft, top_z_ft) for Elevation & Section views.

    - Auto (None): room_max_z + offset_ft / room_min_z - offset_ft.
    - Override provided: room_max_z + top_override_ft / room_min_z - bottom_override_ft.
    - Fallback when room height <= 0.1 ft: DEFAULT_ROOM_HEIGHT_FT (10.0 ft).
    """
    min_z = float(room_min_z)
    max_z = float(room_max_z)
    off = float(offset_ft)
    base_max_z = max_z if (max_z > min_z + 0.1) else (min_z + DEFAULT_ROOM_HEIGHT_FT)
    top_z = base_max_z + (off if top_override_ft is None else float(top_override_ft))
    bottom_z = min_z - (off if bottom_override_ft is None else float(bottom_override_ft))
    if top_z <= bottom_z + 0.1:
        top_z = bottom_z + DEFAULT_ROOM_HEIGHT_FT
    return (bottom_z, top_z)


class ElevationDirectionConfig(object):
    """Per-direction configuration for an interior elevation marker."""

    def __init__(self, direction, left_extent_ft, right_extent_ft, far_clip_ft,
                 enabled=True, custom=False):
        if direction not in DIR_LOOK:
            raise ValueError("Invalid elevation direction: {!r}".format(direction))
        self.direction = direction
        self.enabled = bool(enabled)
        self.left_extent_ft = max(float(left_extent_ft), MIN_EXTENT_FT)
        self.right_extent_ft = max(float(right_extent_ft), MIN_EXTENT_FT)
        self.far_clip_ft = max(float(far_clip_ft), MIN_EXTENT_FT)
        self.custom = bool(custom)


def compute_elevation_2d_geometry(center, dir_cfg):
    """Compute 2D cut line and dashed far-clip line for one elevation direction."""
    cx, cy = float(center[0]), float(center[1])
    lx, ly = DIR_LOOK[dir_cfg.direction]
    rx, ry = DIR_RIGHT[dir_cfg.direction]
    left = float(dir_cfg.left_extent_ft)
    right = float(dir_cfg.right_extent_ft)
    far = float(dir_cfg.far_clip_ft)

    cut_p1 = (cx - rx * left, cy - ry * left)
    cut_p2 = (cx + rx * right, cy + ry * right)
    far_p1 = (cut_p1[0] + lx * far, cut_p1[1] + ly * far)
    far_p2 = (cut_p2[0] + lx * far, cut_p2[1] + ly * far)
    far_mid = (cx + lx * far, cy + ly * far)
    return {
        'cut_p1': cut_p1,
        'cut_p2': cut_p2,
        'far_p1': far_p1,
        'far_p2': far_p2,
        'far_mid': far_mid,
        'look': (lx, ly),
        'right': (rx, ry),
        'width_ft': left + right,
        'far_clip_ft': far,
    }


def compute_elevation_revit_params(center, dir_cfg, room_min_z, room_max_z, offset_ft,
                                   top_override_ft=None, bottom_override_ft=None):
    """Map an ElevationDirectionConfig to Revit CropBox + far-clip parameters."""
    geom = compute_elevation_2d_geometry(center, dir_cfg)
    bottom_z, top_z = resolve_z_bounds(
        room_min_z, room_max_z, offset_ft,
        top_override_ft=top_override_ft,
        bottom_override_ft=bottom_override_ft,
    )
    return {
        'direction': dir_cfg.direction,
        'full_name': DIR_FULL_NAMES[dir_cfg.direction],
        'world_left_pt': geom['cut_p1'],
        'world_right_pt': geom['cut_p2'],
        'min_x': -float(dir_cfg.left_extent_ft),
        'max_x': float(dir_cfg.right_extent_ft),
        'min_z_world': bottom_z,
        'max_z_world': top_z,
        'far_clip_ft': float(dir_cfg.far_clip_ft),
    }


class SectionConfig(object):
    """One user-drawn or default section line on the room plan."""

    def __init__(self, sec_id, p1, p2, far_clip_ft, flipped=False, custom=True):
        self.id = int(sec_id)
        self.p1 = (float(p1[0]), float(p1[1]))
        self.p2 = (float(p2[0]), float(p2[1]))
        self.far_clip_ft = max(float(far_clip_ft), MIN_EXTENT_FT)
        self.flipped = bool(flipped)
        self.custom = bool(custom)


def flip_section(sec):
    """Flip a section's viewing direction by 180 degrees and return it."""
    sec.flipped = not bool(sec.flipped)
    return sec


def section_2d_geometry(sec):
    """Compute 2D cut line, look normal, and dashed far-clip line for a section."""
    x1, y1 = float(sec.p1[0]), float(sec.p1[1])
    x2, y2 = float(sec.p2[0]), float(sec.p2[1])
    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-6:
        raise ValueError("Section line length must be positive")
    tx, ty = dx / length, dy / length
    lx, ly = (ty, -tx) if sec.flipped else (-ty, tx)
    far = float(sec.far_clip_ft)
    mid = ((x1 + x2) * 0.5, (y1 + y2) * 0.5)
    return {
        'p1': (x1, y1),
        'p2': (x2, y2),
        'mid': mid,
        'length': length,
        'tangent': (tx, ty),
        'look': (lx, ly),
        'far_p1': (x1 + lx * far, y1 + ly * far),
        'far_p2': (x2 + lx * far, y2 + ly * far),
        'far_mid': (mid[0] + lx * far, mid[1] + ly * far),
        'far_clip_ft': far,
    }


def compute_section_box_3d(sec, bottom_z_ft, top_z_ft):
    """Build a right-handed (det == +1) 3D BoundingBoxXYZ descriptor for Revit
    ``ViewSection.CreateSection``.

    Basis vectors:
      - basis_z = (lx, ly, 0)  (looking direction into the section)
      - basis_y = (0, 0, 1)    (vertical up)
      - basis_x = basis_y x basis_z = (-ly, lx, 0)
    So basis_x x basis_y = (lx, ly, 0) = basis_z and det == +1 always.
    """
    far = float(sec.far_clip_ft)
    if far <= 0.0:
        raise ValueError("Section far_clip_ft must be positive")
    bz_min = float(bottom_z_ft)
    bz_max = float(top_z_ft)
    if bz_max <= bz_min + 1e-6:
        raise ValueError("top_z_ft must be greater than bottom_z_ft")

    geom = section_2d_geometry(sec)
    mx, my = geom['mid']
    lx, ly = geom['look']
    length = geom['length']

    basis_z = (lx, ly, 0.0)
    basis_y = (0.0, 0.0, 1.0)
    basis_x = (
        basis_y[1] * basis_z[2] - basis_y[2] * basis_z[1],
        basis_y[2] * basis_z[0] - basis_y[0] * basis_z[2],
        basis_y[0] * basis_z[1] - basis_y[1] * basis_z[0],
    )
    origin = (mx, my, bz_min)
    half_w = length * 0.5
    height = bz_max - bz_min
    return {
        'origin': origin,
        'basis_x': basis_x,
        'basis_y': basis_y,
        'basis_z': basis_z,
        'min_pt': (-half_w, 0.0, 0.0),
        'max_pt': (half_w, height, far),
        'width_ft': length,
        'height_ft': height,
        'far_clip_ft': far,
    }


class RoomPreviewConfig(object):
    """Per-room Crop View, Interior Elevation, and Section preview state."""

    def __init__(self, room_id, room_bbox, offset_ft=DEFAULT_OFFSET_FT,
                 room_z=(0.0, DEFAULT_ROOM_HEIGHT_FT), marker_center=None):
        self.room_id = int(room_id)
        rx0, ry0, rx1, ry1 = (float(v) for v in room_bbox)
        if rx1 < rx0:
            rx0, rx1 = rx1, rx0
        if ry1 < ry0:
            ry0, ry1 = ry1, ry0
        self.room_bbox = (rx0, ry0, rx1, ry1)
        self.room_z = (float(room_z[0]), float(room_z[1]))
        self.offset_ft = max(float(offset_ft), 0.0)
        if marker_center is not None:
            self.marker_center = (float(marker_center[0]), float(marker_center[1]))
        else:
            self.marker_center = ((rx0 + rx1) * 0.5, (ry0 + ry1) * 0.5)
        self.custom_marker_center = False

        self.crop_rect = self._default_crop_rect(self.offset_ft)
        self.custom_crop = False
        self.elevations_enabled = True
        self.elevations = self._build_default_elevations(self.offset_ft)
        self.active_elevation = 'N'
        self.sections = []
        self.active_section_id = None
        self._next_section_id = 1

    def _default_crop_rect(self, offset_ft):
        rx0, ry0, rx1, ry1 = self.room_bbox
        off = max(float(offset_ft), 0.0)
        return (rx0 - off, ry0 - off, rx1 + off, ry1 + off)

    def _default_dir_extents(self, direction, offset_ft):
        rx0, ry0, rx1, ry1 = self.room_bbox
        cx, cy = self.marker_center
        off = max(float(offset_ft), 0.0)
        if direction == 'N':
            left, right, far = (cx - rx0) + off, (rx1 - cx) + off, (ry1 - cy) + off
        elif direction == 'S':
            left, right, far = (rx1 - cx) + off, (cx - rx0) + off, (cy - ry0) + off
        elif direction == 'E':
            left, right, far = (ry1 - cy) + off, (cy - ry0) + off, (rx1 - cx) + off
        else:  # 'W'
            left, right, far = (cy - ry0) + off, (ry1 - cy) + off, (cx - rx0) + off
        return (
            max(left, MIN_EXTENT_FT),
            max(right, MIN_EXTENT_FT),
            max(far, MIN_EXTENT_FT),
        )

    def _build_default_elevations(self, offset_ft):
        out = {}
        for d in ELEV_DIRS:
            left, right, far = self._default_dir_extents(d, offset_ft)
            out[d] = ElevationDirectionConfig(d, left, right, far, enabled=True, custom=False)
        return out

    @property
    def elev_center_x(self):
        return float(self.marker_center[0])

    @elev_center_x.setter
    def elev_center_x(self, value):
        self.marker_center = (float(value), float(self.marker_center[1]))

    @property
    def elev_center_y(self):
        return float(self.marker_center[1])

    @elev_center_y.setter
    def elev_center_y(self, value):
        self.marker_center = (float(self.marker_center[0]), float(value))

    def move_elevation_center(self, new_x, new_y, min_margin_ft=MIN_EXTENT_FT):
        """Move the elevation marker center while keeping the world-space Far Clip
        and left/right width boundaries of ALL 4 directions (N, E, S, W) fixed.

        Clamps (new_x, new_y) into the valid intersection of all 4 directions so
        every direction retains left_extent_ft, right_extent_ft, and far_clip_ft
        >= min_margin_ft.
        """
        m = max(float(min_margin_ft), 0.0)
        cx, cy = float(self.marker_center[0]), float(self.marker_center[1])
        req_dx = float(new_x) - cx
        req_dy = float(new_y) - cy

        min_dx = -1e18
        max_dx = 1e18
        min_dy = -1e18
        max_dy = 1e18

        def _apply_bound(lo, hi, coeff, bound):
            # coeff * delta <= bound (coeff is +1.0 or -1.0)
            if coeff > 0.0:
                return lo, min(hi, bound)
            if coeff < 0.0:
                return max(lo, -bound), hi
            return lo, hi

        for d in ELEV_DIRS:
            cfg = self.elevations[d]
            lx, ly = DIR_LOOK[d]
            ux, uy = DIR_RIGHT[d]
            # left + d_u >= m   =>  -d_u <= left - m
            # right - d_u >= m  =>  +d_u <= right - m
            # far - d_l >= m    =>  +d_l <= far - m
            if abs(ux) > 0.5:
                min_dx, max_dx = _apply_bound(min_dx, max_dx, -ux, cfg.left_extent_ft - m)
                min_dx, max_dx = _apply_bound(min_dx, max_dx, ux, cfg.right_extent_ft - m)
            if abs(uy) > 0.5:
                min_dy, max_dy = _apply_bound(min_dy, max_dy, -uy, cfg.left_extent_ft - m)
                min_dy, max_dy = _apply_bound(min_dy, max_dy, uy, cfg.right_extent_ft - m)
            if abs(lx) > 0.5:
                min_dx, max_dx = _apply_bound(min_dx, max_dx, lx, cfg.far_clip_ft - m)
            if abs(ly) > 0.5:
                min_dy, max_dy = _apply_bound(min_dy, max_dy, ly, cfg.far_clip_ft - m)

        dx = 0.0 if min_dx > max_dx else max(min_dx, min(max_dx, req_dx))
        dy = 0.0 if min_dy > max_dy else max(min_dy, min(max_dy, req_dy))

        cx_new = cx + dx
        cy_new = cy + dy
        self.marker_center = (cx_new, cy_new)
        self.custom_marker_center = True

        for d in ELEV_DIRS:
            cfg = self.elevations[d]
            lx, ly = DIR_LOOK[d]
            ux, uy = DIR_RIGHT[d]
            d_u = dx * ux + dy * uy
            d_l = dx * lx + dy * ly
            cfg.left_extent_ft = max(cfg.left_extent_ft + d_u, m)
            cfg.right_extent_ft = max(cfg.right_extent_ft - d_u, m)
            cfg.far_clip_ft = max(cfg.far_clip_ft - d_l, m)
            cfg.custom = True

        return self.marker_center

    # ── Crop View ──────────────────────────────────────────────────────────
    def update_crop_edge(self, edge, new_val):
        """Move one edge of crop_rect while keeping width/height >= MIN_EXTENT_FT."""
        key = _EDGE_ALIASES.get(edge)
        if key is None:
            raise ValueError("Unknown crop edge: {!r}".format(edge))
        x0, y0, x1, y1 = self.crop_rect
        val = float(new_val)
        if key == 'min_x':
            x0 = min(val, x1 - MIN_EXTENT_FT)
        elif key == 'max_x':
            x1 = max(val, x0 + MIN_EXTENT_FT)
        elif key == 'min_y':
            y0 = min(val, y1 - MIN_EXTENT_FT)
        elif key == 'max_y':
            y1 = max(val, y0 + MIN_EXTENT_FT)
        self.crop_rect = (x0, y0, x1, y1)
        self.custom_crop = True
        return self.crop_rect

    def reset_crop(self, offset_ft=None):
        if offset_ft is not None:
            self.offset_ft = max(float(offset_ft), 0.0)
        self.crop_rect = self._default_crop_rect(self.offset_ft)
        self.custom_crop = False
        return self.crop_rect

    def reset_all(self, offset_ft=None):
        if offset_ft is not None:
            self.offset_ft = max(float(offset_ft), 0.0)
        rx0, ry0, rx1, ry1 = self.room_bbox
        self.marker_center = ((rx0 + rx1) * 0.5, (ry0 + ry1) * 0.5)
        self.custom_marker_center = False
        self.crop_rect = self._default_crop_rect(self.offset_ft)
        self.custom_crop = False
        self.elevations_enabled = True
        self.elevations = self._build_default_elevations(self.offset_ft)
        self.active_elevation = 'N'
        self.sections = []
        self.active_section_id = None

    def sync_default_offset(self, offset_ft):
        """Update non-customized crop, elevation, and default section extents when Offset changes."""
        self.offset_ft = max(float(offset_ft), 0.0)
        if not self.custom_crop:
            self.crop_rect = self._default_crop_rect(self.offset_ft)
        if not self.custom_marker_center:
            for d in ELEV_DIRS:
                cfg = self.elevations[d]
                if not cfg.custom:
                    left, right, far = self._default_dir_extents(d, self.offset_ft)
                    cfg.left_extent_ft = left
                    cfg.right_extent_ft = right
                    cfg.far_clip_ft = far
        rx0, ry0, rx1, ry1 = self.room_bbox
        cy = (ry0 + ry1) * 0.5
        half_ext = self.offset_ft * 0.5
        default_far = max((ry1 - ry0) * 0.5 + self.offset_ft, MIN_EXTENT_FT)
        for sec in self.sections:
            if not getattr(sec, 'custom', True):
                sec.p1 = (rx0 - half_ext, cy)
                sec.p2 = (rx1 + half_ext, cy)
                sec.far_clip_ft = default_far

    # ── Interior Elevations ────────────────────────────────────────────────
    def toggle_elevation_marker(self):
        """Toggle the entire room elevation marker on/off."""
        self.elevations_enabled = not self.elevations_enabled
        if self.elevations_enabled and not any(self.elevations[d].enabled for d in ELEV_DIRS):
            for d in ELEV_DIRS:
                self.elevations[d].enabled = True
        return self.elevations_enabled

    def toggle_elevation_direction(self, direction):
        cfg = self.elevations[direction]
        cfg.enabled = not cfg.enabled
        if cfg.enabled:
            self.elevations_enabled = True
            self.active_elevation = direction
        return cfg.enabled

    def update_elevation_handle(self, direction, handle, world_pt):
        """Move one handle ('cut_p1', 'cut_p2', or 'far_clip') of an elevation."""
        cfg = self.elevations[direction]
        cx, cy = self.marker_center
        dx = float(world_pt[0]) - cx
        dy = float(world_pt[1]) - cy
        lx, ly = DIR_LOOK[direction]
        rx, ry = DIR_RIGHT[direction]
        if handle == 'cut_p1':
            proj = dx * rx + dy * ry
            cfg.left_extent_ft = max(-proj, MIN_EXTENT_FT)
        elif handle == 'cut_p2':
            proj = dx * rx + dy * ry
            cfg.right_extent_ft = max(proj, MIN_EXTENT_FT)
        elif handle == 'far_clip':
            proj = dx * lx + dy * ly
            cfg.far_clip_ft = max(proj, MIN_EXTENT_FT)
        else:
            raise ValueError("Unknown elevation handle: {!r}".format(handle))
        cfg.custom = True
        return cfg

    def enabled_elevation_dirs(self):
        if not self.elevations_enabled:
            return []
        return [self.elevations[d] for d in ELEV_DIRS if self.elevations[d].enabled]

    # ── Sections ───────────────────────────────────────────────────────────
    def default_section_far_clip(self):
        rx0, ry0, rx1, ry1 = self.room_bbox
        return max(max(rx1 - rx0, ry1 - ry0) + self.offset_ft, MIN_EXTENT_FT)

    def ensure_default_section(self):
        """Ensure at least one horizontal section crosses the room center.

        Width = room width + offset_ft (centered on room X),
        Far clip = half room depth + offset_ft.
        """
        if self.sections:
            return self.get_section(self.active_section_id) or self.sections[0]
        rx0, ry0, rx1, ry1 = self.room_bbox
        off = max(float(self.offset_ft), 0.0)
        cy = (ry0 + ry1) * 0.5
        half_ext = off * 0.5
        p1 = (rx0 - half_ext, cy)
        p2 = (rx1 + half_ext, cy)
        far = max((ry1 - ry0) * 0.5 + off, MIN_EXTENT_FT)
        return self.add_section(p1, p2, far_clip_ft=far, custom=False)

    def add_section(self, p1, p2, far_clip_ft=None, custom=True):
        dx = float(p2[0]) - float(p1[0])
        dy = float(p2[1]) - float(p1[1])
        if math.hypot(dx, dy) < MIN_EXTENT_FT:
            return None
        far = self.default_section_far_clip() if far_clip_ft is None else far_clip_ft
        sec = SectionConfig(self._next_section_id, p1, p2, far, flipped=False, custom=custom)
        self._next_section_id += 1
        self.sections.append(sec)
        self.active_section_id = sec.id
        return sec

    def get_section(self, sec_id):
        if sec_id is None:
            return None
        for sec in self.sections:
            if sec.id == sec_id:
                return sec
        return None

    def remove_section(self, sec_id):
        for idx, sec in enumerate(self.sections):
            if sec.id == sec_id:
                self.sections.pop(idx)
                if self.active_section_id == sec_id:
                    self.active_section_id = self.sections[-1].id if self.sections else None
                return True
        return False

    def update_section_handle(self, sec_id, handle, world_pt=None, delta=None):
        sec = self.get_section(sec_id)
        if sec is None:
            return None
        if handle == 'p1' and world_pt is not None:
            cand = (float(world_pt[0]), float(world_pt[1]))
            if math.hypot(sec.p2[0] - cand[0], sec.p2[1] - cand[1]) >= MIN_EXTENT_FT:
                sec.p1 = cand
        elif handle == 'p2' and world_pt is not None:
            cand = (float(world_pt[0]), float(world_pt[1]))
            if math.hypot(cand[0] - sec.p1[0], cand[1] - sec.p1[1]) >= MIN_EXTENT_FT:
                sec.p2 = cand
        elif handle == 'far_clip' and world_pt is not None:
            geom = section_2d_geometry(sec)
            mx, my = geom['mid']
            lx, ly = geom['look']
            proj = (float(world_pt[0]) - mx) * lx + (float(world_pt[1]) - my) * ly
            sec.far_clip_ft = max(proj, MIN_EXTENT_FT)
        elif handle == 'body' and delta is not None:
            dx, dy = float(delta[0]), float(delta[1])
            sec.p1 = (sec.p1[0] + dx, sec.p1[1] + dy)
            sec.p2 = (sec.p2[0] + dx, sec.p2[1] + dy)
        sec.custom = True
        return sec

    # ── Summary ────────────────────────────────────────────────────────────
    def cuts_summary(self, show_elevations=True, show_sections=True):
        """Compact label for the DataGrid CUTS column (e.g. '4E', '2E + 1S', '—')."""
        parts = []
        n_elev = len(self.enabled_elevation_dirs()) if show_elevations else 0
        n_sec = len(self.sections) if show_sections else 0
        if n_elev:
            parts.append("{}E".format(n_elev))
        if n_sec:
            parts.append("{}S".format(n_sec))
        return " + ".join(parts) if parts else "\u2014"


# ── 2D World <-> Canvas Transform ────────────────────────────────────────────
class CanvasViewport(object):
    """Maps world XY (feet, +Y up) to WPF Canvas pixels (+Y down)."""

    def __init__(self, canvas_w=400.0, canvas_h=300.0):
        self.canvas_w = max(float(canvas_w), 1.0)
        self.canvas_h = max(float(canvas_h), 1.0)
        self.scale = 10.0  # px per foot
        self.center_x = 0.0
        self.center_y = 0.0

    def world_to_canvas(self, wx, wy):
        cx = (float(wx) - self.center_x) * self.scale + self.canvas_w * 0.5
        cy = self.canvas_h * 0.5 - (float(wy) - self.center_y) * self.scale
        return (cx, cy)

    def canvas_to_world(self, cx, cy):
        wx = (float(cx) - self.canvas_w * 0.5) / self.scale + self.center_x
        wy = (self.canvas_h * 0.5 - float(cy)) / self.scale + self.center_y
        return (wx, wy)

    def fit_to_rect(self, min_x, min_y, max_x, max_y, padding_px=36.0):
        w = max(float(max_x) - float(min_x), 1.0)
        h = max(float(max_y) - float(min_y), 1.0)
        avail_w = max(self.canvas_w - 2.0 * float(padding_px), 20.0)
        avail_h = max(self.canvas_h - 2.0 * float(padding_px), 20.0)
        self.scale = max(min(avail_w / w, avail_h / h), 0.5)
        self.center_x = (float(min_x) + float(max_x)) * 0.5
        self.center_y = (float(min_y) + float(max_y)) * 0.5

    def zoom_at(self, cx, cy, factor, min_scale=0.5, max_scale=200.0):
        wx, wy = self.canvas_to_world(cx, cy)
        new_scale = max(min(self.scale * float(factor), max_scale), min_scale)
        self.scale = new_scale
        self.center_x = wx - (float(cx) - self.canvas_w * 0.5) / self.scale
        self.center_y = wy - (self.canvas_h * 0.5 - float(cy)) / self.scale

    def pan_by_pixels(self, dx, dy):
        self.center_x -= float(dx) / self.scale
        self.center_y += float(dy) / self.scale


# ── Snapping & Hit-Testing ───────────────────────────────────────────────────
def snap_orthogonal(p1, p2, angle_tol_deg=5.0, free=False):
    """Snap p2 horizontally or vertically when angle from axis < angle_tol_deg."""
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    if free:
        return (x2, y2)
    dx = x2 - x1
    dy = y2 - y1
    if math.hypot(dx, dy) < 1e-9:
        return (x2, y2)
    ang = abs(math.degrees(math.atan2(dy, dx)))
    if ang <= angle_tol_deg or abs(ang - 180.0) <= angle_tol_deg:
        return (x2, y1)
    if abs(ang - 90.0) <= angle_tol_deg:
        return (x1, y2)
    return (x2, y2)


def point_to_segment_dist(px, py, x1, y1, x2, y2):
    """Shortest Euclidean distance from point (px, py) to segment (x1,y1)-(x2,y2)."""
    dx = x2 - x1
    dy = y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def elevation_marker_ui_positions(center_cx, center_cy, arrow_dist=18.0, check_dist=34.0):
    """Canvas positions (North is -Y) for the 4 marker arrows and checkboxes."""
    offsets = {
        'N': (0.0, -1.0),
        'E': (1.0, 0.0),
        'S': (0.0, 1.0),
        'W': (-1.0, 0.0),
    }
    out = {}
    for d in ELEV_DIRS:
        ux, uy = offsets[d]
        out[d] = {
            'arrow': (center_cx + ux * arrow_dist, center_cy + uy * arrow_dist),
            'checkbox': (center_cx + ux * check_dist, center_cy + uy * check_dist),
        }
    return out


def hit_test_preview(cfg, viewport, mouse_cx, mouse_cy, tol_px=10.0,
                     show_crop=True, show_elevations=True, show_sections=True):
    """Return the highest-priority interactive target under (mouse_cx, mouse_cy), or None.

    Result dicts contain 'kind' plus target metadata:
      - {'kind': 'section_handle', 'sec_id', 'handle': 'p1'|'p2'|'far_clip'}
      - {'kind': 'elev_handle', 'dir', 'handle': 'cut_p1'|'cut_p2'|'far_clip'}
      - {'kind': 'elev_checkbox', 'dir'}
      - {'kind': 'elev_center'}
      - {'kind': 'elev_arrow', 'dir'}
      - {'kind': 'crop_edge', 'edge': 'min_x'|'max_x'|'min_y'|'max_y'}
      - {'kind': 'section_body', 'sec_id'}
      - {'kind': 'elev_line', 'dir'}
    """
    mx, my = float(mouse_cx), float(mouse_cy)
    tol = float(tol_px)

    # 1. Active section handles
    if show_sections:
        active_sec = cfg.get_section(cfg.active_section_id)
        if active_sec is not None:
            try:
                geom = section_2d_geometry(active_sec)
                for hname, pt in (('p1', geom['p1']), ('p2', geom['p2']), ('far_clip', geom['far_mid'])):
                    hx, hy = viewport.world_to_canvas(pt[0], pt[1])
                    if math.hypot(mx - hx, my - hy) <= tol:
                        return {'kind': 'section_handle', 'sec_id': active_sec.id, 'handle': hname}
            except ValueError:
                pass

    # 2. Active elevation handles
    if show_elevations and cfg.elevations_enabled and cfg.active_elevation in cfg.elevations:
        acfg = cfg.elevations[cfg.active_elevation]
        if acfg.enabled:
            geom = compute_elevation_2d_geometry(cfg.marker_center, acfg)
            for hname, pt in (('cut_p1', geom['cut_p1']),
                              ('cut_p2', geom['cut_p2']),
                              ('far_clip', geom['far_mid'])):
                hx, hy = viewport.world_to_canvas(pt[0], pt[1])
                if math.hypot(mx - hx, my - hy) <= tol:
                    return {'kind': 'elev_handle', 'dir': acfg.direction, 'handle': hname}

    # 3, 4 & 5. Elevation marker checkboxes, center circle, and arrows
    if show_elevations and cfg.elevations_enabled:
        mcx, mcy = viewport.world_to_canvas(cfg.marker_center[0], cfg.marker_center[1])
        ui_pos = elevation_marker_ui_positions(mcx, mcy)
        for d in ELEV_DIRS:
            bx, by = ui_pos[d]['checkbox']
            if abs(mx - bx) <= max(tol * 0.9, 8.5) and abs(my - by) <= max(tol * 0.9, 8.5):
                return {'kind': 'elev_checkbox', 'dir': d}
        if math.hypot(mx - mcx, my - mcy) <= 10.0:
            return {'kind': 'elev_center'}
        for d in ELEV_DIRS:
            ax, ay = ui_pos[d]['arrow']
            if math.hypot(mx - ax, my - ay) <= max(tol, 10.0):
                return {'kind': 'elev_arrow', 'dir': d}

    # 5. Crop rectangle edge midpoint handles, then edge lines
    x0, y0, x1, y1 = cfg.crop_rect
    c_bl = viewport.world_to_canvas(x0, y0)
    c_tr = viewport.world_to_canvas(x1, y1)
    left_px, right_px = c_bl[0], c_tr[0]
    bottom_px, top_px = c_bl[1], c_tr[1]
    mid_x_px = (left_px + right_px) * 0.5
    mid_y_px = (top_px + bottom_px) * 0.5
    if show_crop:
        for edge, hx, hy in (
            ('min_x', left_px, mid_y_px),
            ('max_x', right_px, mid_y_px),
            ('max_y', mid_x_px, top_px),
            ('min_y', mid_x_px, bottom_px),
        ):
            if math.hypot(mx - hx, my - hy) <= tol:
                return {'kind': 'crop_edge', 'edge': edge}

    # 6. Section body lines (prefer over crop edges if inside room)
    if show_sections:
        for sec in reversed(cfg.sections):
            try:
                geom = section_2d_geometry(sec)
            except ValueError:
                continue
            p1c = viewport.world_to_canvas(geom['p1'][0], geom['p1'][1])
            p2c = viewport.world_to_canvas(geom['p2'][0], geom['p2'][1])
            if point_to_segment_dist(mx, my, p1c[0], p1c[1], p2c[0], p2c[1]) <= max(tol * 0.8, 7.0):
                return {'kind': 'section_body', 'sec_id': sec.id}

    # 7. Enabled elevation cut lines
    if show_elevations:
        for dcfg in cfg.enabled_elevation_dirs():
            geom = compute_elevation_2d_geometry(cfg.marker_center, dcfg)
            p1c = viewport.world_to_canvas(geom['cut_p1'][0], geom['cut_p1'][1])
            p2c = viewport.world_to_canvas(geom['cut_p2'][0], geom['cut_p2'][1])
            if point_to_segment_dist(mx, my, p1c[0], p1c[1], p2c[0], p2c[1]) <= max(tol * 0.7, 6.0):
                return {'kind': 'elev_line', 'dir': dcfg.direction}

    # 8. Crop rectangle edge lines
    if show_crop:
        for edge, a, b in (
            ('min_x', (left_px, top_px), (left_px, bottom_px)),
            ('max_x', (right_px, top_px), (right_px, bottom_px)),
            ('max_y', (left_px, top_px), (right_px, top_px)),
            ('min_y', (left_px, bottom_px), (right_px, bottom_px)),
        ):
            if point_to_segment_dist(mx, my, a[0], a[1], b[0], b[1]) <= max(tol * 0.6, 5.0):
                return {'kind': 'crop_edge', 'edge': edge}

    return None
