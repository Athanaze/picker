#!/usr/bin/env python3
"""High-level annotated top-view component guide for fsr_usb_stm32g431 (Rev-B2).

Reads the real KiCad top render (media/top.png) and exact footprint coordinates
from hardware/fsr_usb_stm32g431.kicad_pcb, calibrates the pixel-to-millimetre
transform directly against all 6 physical mounting/tooling holes (H1-H3, TH1-TH3),
and renders a publication-grade studio diagram to media/top_annotated.png.

Usage:
    python3 hardware/scripts/make_top_annotated.py
"""

from __future__ import annotations

import math
import os
import re
from typing import Sequence

import cairo
import gi
import numpy as np
from PIL import Image, ImageFilter

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

HW_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROOT_DIR = os.path.abspath(os.path.join(HW_DIR, ".."))
PCB_PATH = os.path.join(HW_DIR, "fsr_usb_stm32g431.kicad_pcb")
TOP_PNG = os.path.join(ROOT_DIR, "media", "top.png")
OUT_PNG = os.path.join(ROOT_DIR, "media", "top_annotated.png")

BW, BH = 28.0, 34.0
CORNER_R = 0.8

# Canvas layout (3200 x 2160 ultra-sharp studio poster)
CANVAS_W = 3200
CANVAS_H = 2160
PCB_SCALE = 0.88
Y_PCB_TOP = 315.0  # pixel y of board top edge (y_mm = 34.0)

CARD_W = 834.0
LEFT_CARD_X = 44.0
RIGHT_CARD_X = CANVAS_W - 44.0 - CARD_W
CARDS_Y_MIN = 196.0
CARDS_Y_MAX = 1982.0
CARD_GAP = 20.0

# Subsystem colour palette (high-contrast jewel tones on dark slate)
COL_MCU = "#38BDF8"      # Sky Cyan: STM32G431 MCU & USB-DFU Boot
COL_FSR = "#34D399"      # Emerald: Tier 1 4x FSR400B fingertip connectors
COL_IMU = "#FBBF24"      # Amber Gold: Tier 2 6-axis IMU
COL_MIC = "#C084FC"      # Violet: Tier 3 top-port analog mic + AA filter
COL_USB = "#FB923C"      # Orange: USB-C & ESD protection
COL_PWR = "#FB7185"      # Rose: 3.3V LDO & Status/Fault LEDs
COL_EXP = "#2DD4BF"      # Teal: Populated Qwiic / I2C1 expansion
COL_MECH = "#94A3B8"     # Cool Slate: M2 mounting holes
COL_RED = "#F87171"      # Red FAULT LED accent
COL_GRN = "#4ADE80"      # Green STAT LED accent

NB = "\u00A0"  # non-breaking space for units & pairs


def hex_rgba(hex_str: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    s = hex_str.lstrip("#")
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0, alpha)


def load_pcb_coords(pcb_path: str) -> dict[str, tuple[float, float]]:
    """Parse exact board-frame (x, y) mm coordinates from the .kicad_pcb file."""
    txt = open(pcb_path, "r", encoding="utf-8").read()
    m = re.search(r"\(aux_axis_origin\s+([-\d.]+)\s+([-\d.]+)\)", txt)
    if not m:
        raise RuntimeError(f"aux_axis_origin not found in {pcb_path}")
    ox, oy = float(m.group(1)), float(m.group(2))
    coords: dict[str, tuple[float, float]] = {}
    for chunk in txt.split("\n\t(footprint ")[1:]:
        am = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)", chunk)
        rm = re.search(r'\(property\s+"Reference"\s+"([^"]+)"', chunk)
        if am and rm:
            coords[rm.group(1)] = (float(am.group(1)) - ox, oy - float(am.group(2)))
    return coords


def calibrate_top_png(
    img_rgb: np.ndarray, fps: dict[str, tuple[float, float]]
) -> tuple[float, float, float, float, float]:
    """Fit exact affine map px = ax*x_mm + bx, py = ay*y_mm + by from the 6 holes."""
    h, w, _ = img_rgb.shape
    holes = ["H1", "H2", "H3", "TH1", "TH2", "TH3"]
    xms, yms, cxs, cys = [], [], [], []
    for name in holes:
        xm, ym = fps[name]
        x0_est = 30.0 + (xm / BW) * (w - 60.0)
        y0_est = 17.0 + ((BH - ym) / BH) * (h - 35.0)
        r_srch = 80 if name.startswith("H") else 48
        r_keep = 66 if name.startswith("H") else 36
        ix0, iy0 = int(round(x0_est)), int(round(y0_est))
        x_lo, x_hi = max(0, ix0 - r_srch), min(w, ix0 + r_srch)
        y_lo, y_hi = max(0, iy0 - r_srch), min(h, iy0 + r_srch)
        patch = img_rgb[y_lo:y_hi, x_lo:x_hi].astype(np.float32)
        mask = (patch[:, :, 2] - patch[:, :, 0] > 14.0) & (patch[:, :, 2] - patch[:, :, 1] > 14.0)
        ys, xs = np.where(mask)
        pxs, pys = xs + x_lo, ys + y_lo
        keep = np.hypot(pxs - x0_est, pys - y0_est) < r_keep
        xms.append(xm)
        yms.append(ym)
        cxs.append(float(pxs[keep].mean()))
        cys.append(float(pys[keep].mean()))

    ax, bx = np.polyfit(xms, cxs, 1)
    ay, by = np.polyfit(yms, cys, 1)
    max_err = max(
        math.hypot(ax * xm + bx - cx, ay * ym + by - cy)
        for xm, ym, cx, cy in zip(xms, yms, cxs, cys)
    )
    if max_err > 1.0:
        raise RuntimeError(f"Hole calibration residual too large: {max_err:.2f} px")
    return float(ax), float(bx), float(ay), float(by), float(max_err)


def make_clean_pcb_cutout(
    top_pil: Image.Image,
    ax: float,
    bx: float,
    ay: float,
    by: float,
    fps: dict[str, tuple[float, float]],
) -> Image.Image:
    """Apply an exact sub-pixel anti-aliased mask removing KiCad's opaque background
    outside the PCB outline (+ USB-C overhang) and inside all 6 mounting/tooling holes."""
    w, h = top_pil.size
    src = top_pil.convert("RGBA")

    mask_surf = cairo.ImageSurface(cairo.FORMAT_A8, w, h)
    mctx = cairo.Context(mask_surf)
    mctx.set_antialias(cairo.ANTIALIAS_BEST)

    def mpx(xm: float, ym: float) -> tuple[float, float]:
        return ax * xm + bx, ay * ym + by

    inset = 0.45 / abs(ax)
    x0, y0 = mpx(inset, BH - inset)
    x1, y1 = mpx(BW - inset, inset)
    r_px = (CORNER_R - inset) * abs(ax)

    # Rounded PCB body
    mctx.set_source_rgba(1, 1, 1, 1)
    mctx.new_sub_path()
    mctx.arc(x1 - r_px, y0 + r_px, r_px, -math.pi / 2, 0)
    mctx.arc(x1 - r_px, y1 - r_px, r_px, 0, math.pi / 2)
    mctx.arc(x0 + r_px, y1 - r_px, r_px, math.pi / 2, math.pi)
    mctx.arc(x0 + r_px, y0 + r_px, r_px, math.pi, 3 * math.pi / 2)
    mctx.close_path()
    mctx.fill()

    # Preserve USB-C metal shell overhang below y = 0 (exact 8.94 mm shell width)
    ux0, uy0 = mpx(14.0 - 4.46, 0.25)
    ux1, uy1 = mpx(14.0 + 4.46, -0.305)
    ur = 2.0
    mctx.new_sub_path()
    mctx.move_to(ux0, uy0)
    mctx.line_to(ux1, uy0)
    mctx.line_to(ux1, uy1 - ur)
    mctx.arc(ux1 - ur, uy1 - ur, ur, 0, math.pi / 2)
    mctx.line_to(ux0 + ur, uy1)
    mctx.arc(ux0 + ur, uy1 - ur, ur, math.pi / 2, math.pi)
    mctx.close_path()
    mctx.fill()

    # Punch out the 6 physical holes cleanly so the studio backdrop shows through
    mctx.set_operator(cairo.OPERATOR_CLEAR)
    for name, r_mm in [("H1", 1.11), ("H2", 1.11), ("H3", 1.11), ("TH1", 0.585), ("TH2", 0.585), ("TH3", 0.585)]:
        hx, hy = mpx(*fps[name])
        mctx.arc(hx, hy, r_mm * abs(ax), 0, 2 * math.pi)
        mctx.fill()

    stride = mask_surf.get_stride()
    buf = np.frombuffer(mask_surf.get_data(), dtype=np.uint8).reshape((h, stride))[:, :w]
    arr = np.array(src)
    arr[:, :, 3] = buf
    return Image.fromarray(arr, mode="RGBA")


def pil_to_cairo_surface(im: Image.Image) -> cairo.ImageSurface:
    """Convert RGBA PIL Image to premultiplied Cairo ARGB32 ImageSurface."""
    rgba = np.array(im.convert("RGBA"), dtype=np.uint8)
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    bgra = np.empty_like(rgba)
    bgra[:, :, 0] = np.round(rgba[:, :, 2] * a[:, :, 0]).astype(np.uint8)
    bgra[:, :, 1] = np.round(rgba[:, :, 1] * a[:, :, 0]).astype(np.uint8)
    bgra[:, :, 2] = np.round(rgba[:, :, 0] * a[:, :, 0]).astype(np.uint8)
    bgra[:, :, 3] = rgba[:, :, 3]
    h, w, _ = bgra.shape
    return cairo.ImageSurface.create_for_data(memoryview(bgra), cairo.FORMAT_ARGB32, w, h, w * 4)


def draw_rounded_rect(ctx: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    ctx.new_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def make_pango_layout(
    ctx: cairo.Context,
    markup: str,
    font_desc: str,
    width_px: float | None = None,
    align: Pango.Alignment = Pango.Alignment.LEFT,
    line_spacing: float = 1.26,
) -> tuple[Pango.Layout, float, float]:
    layout = PangoCairo.create_layout(ctx)
    layout.set_font_description(Pango.FontDescription(font_desc))
    layout.set_alignment(align)
    if width_px is not None:
        layout.set_width(int(round(width_px * Pango.SCALE)))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_line_spacing(line_spacing)
    layout.set_markup(markup, -1)
    _, logical = layout.get_pixel_extents()
    return layout, float(logical.width), float(logical.height)


def trace_rounded_polyline(ctx: cairo.Context, pts: Sequence[tuple[float, float]], radius: float = 16.0) -> None:
    """Build a smooth polyline path with rounded corners at every interior vertex."""
    if len(pts) < 2:
        return
    ctx.new_path()
    ctx.move_to(*pts[0])
    if len(pts) == 2:
        ctx.line_to(*pts[1])
        return
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1x, v1y = p0[0] - p1[0], p0[1] - p1[1]
        v2x, v2y = p2[0] - p1[0], p2[1] - p1[1]
        d1, d2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
        if d1 < 1e-3 or d2 < 1e-3:
            ctx.line_to(*p1)
            continue
        r = min(radius, d1 * 0.42, d2 * 0.42)
        ax, ay = p1[0] + v1x / d1 * r, p1[1] + v1y / d1 * r
        bx, by = p1[0] + v2x / d2 * r, p1[1] + v2y / d2 * r
        ctx.line_to(ax, ay)
        ctx.curve_to(p1[0], p1[1], p1[0], p1[1], bx, by)
    ctx.line_to(*pts[-1])


def draw_leader_arrow(
    ctx: cairo.Context,
    pts: Sequence[tuple[float, float]],
    color: str,
    dashed: bool = False,
    arrow_len: float = 17.5,
    arrow_half_w: float = 7.4,
    corner_r: float = 16.0,
    target_dot: bool = True,
) -> None:
    """Draw a high-contrast leader polyline with dark under-halo, sharp arrowhead,
    anchor dot at card exit, and subtle target bullseye at component center."""
    if len(pts) < 2:
        return
    p_prev, p_tip = pts[-2], pts[-1]
    dx, dy = p_tip[0] - p_prev[0], p_tip[1] - p_prev[1]
    seg_len = math.hypot(dx, dy)
    ux, uy = dx / max(seg_len, 1e-6), dy / max(seg_len, 1e-6)

    stop_back = arrow_len * 0.68
    line_pts = list(pts[:-1]) + [(p_tip[0] - ux * stop_back, p_tip[1] - uy * stop_back)]

    # 1. Dark halo behind line (keeps coloured line crisp over bright white housings)
    ctx.save()
    trace_rounded_polyline(ctx, line_pts, radius=corner_r)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.set_line_width(8.2)
    ctx.set_source_rgba(8 / 255, 13 / 255, 22 / 255, 0.86)
    ctx.stroke()

    # 2. Main coloured stroke
    trace_rounded_polyline(ctx, line_pts, radius=corner_r)
    if dashed:
        ctx.set_dash([10.0, 6.0])
    ctx.set_line_width(3.5)
    ctx.set_source_rgba(*hex_rgba(color, 0.98))
    ctx.stroke()
    ctx.restore()

    # 3. Subtle target pin halo centered right on the exact component point
    if target_dot:
        ctx.save()
        ctx.new_path()
        ctx.arc(p_tip[0], p_tip[1], 11.0, 0, 2 * math.pi)
        ctx.set_source_rgba(*hex_rgba(color, 0.24))
        ctx.fill()
        ctx.new_path()
        ctx.arc(p_tip[0], p_tip[1], 6.4, 0, 2 * math.pi)
        ctx.set_source_rgba(8 / 255, 13 / 255, 22 / 255, 0.90)
        ctx.fill()
        ctx.new_path()
        ctx.arc(p_tip[0], p_tip[1], 4.3, 0, 2 * math.pi)
        ctx.set_source_rgba(*hex_rgba(color, 1.0))
        ctx.fill()
        ctx.restore()

    # 4. Crisp vector arrowhead whose tip meets the exact target dot rim (or exact tip)
    tip_pull = 5.6 if target_dot else 0.0
    tx, ty = p_tip[0] - ux * tip_pull, p_tip[1] - uy * tip_pull
    bx, by = tx - ux * arrow_len, ty - uy * arrow_len
    px, py = -uy * arrow_half_w, ux * arrow_half_w
    nx, ny = tx - ux * (arrow_len * 0.78), ty - uy * (arrow_len * 0.78)

    ctx.save()
    ctx.new_path()
    ctx.move_to(tx, ty)
    ctx.line_to(bx + px, by + py)
    ctx.line_to(nx, ny)
    ctx.line_to(bx - px, by - py)
    ctx.close_path()
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.set_line_width(4.4)
    ctx.set_source_rgba(8 / 255, 13 / 255, 22 / 255, 0.88)
    ctx.stroke_preserve()
    ctx.set_source_rgba(*hex_rgba(color, 1.0))
    ctx.fill()
    ctx.restore()

    # 5. Card-side anchor node
    ctx.save()
    ctx.new_path()
    ctx.arc(pts[0][0], pts[0][1], 6.0, 0, 2 * math.pi)
    ctx.set_source_rgba(12 / 255, 18 / 255, 28 / 255, 1.0)
    ctx.fill()
    ctx.new_path()
    ctx.arc(pts[0][0], pts[0][1], 4.3, 0, 2 * math.pi)
    ctx.set_source_rgba(*hex_rgba(color, 1.0))
    ctx.fill()
    ctx.restore()


def measure_card(ctx: cairo.Context, card: dict) -> tuple[float, Pango.Layout, Pango.Layout, Pango.Layout, float, float]:
    """Measure exact card height from Pango layouts so zero text ever clips."""
    pad_x = 22.0
    pad_top = 14.0
    pad_bot = 15.0
    accent_inset = 7.0
    inner_w = CARD_W - pad_x * 2 - accent_inset

    badge_markup = f'<span foreground="{card.get("badge_fg", card["color"])}"><b>{card["badge"]}</b></span>'
    badge_lay, bw, bh = make_pango_layout(ctx, badge_markup, "Adwaita Mono 14.2", None, Pango.Alignment.LEFT, 1.0)
    badge_pill_w = bw + 22.0
    badge_pill_h = bh + 10.0

    title_w = inner_w - badge_pill_w - 14.0
    title_markup = f'<span foreground="#F8FAFC"><b>{card["title"]}</b></span>'
    title_lay, _, th = make_pango_layout(ctx, title_markup, "Adwaita Sans Bold 19.6", title_w, Pango.Alignment.LEFT, 1.15)
    header_h = max(th, badge_pill_h)

    body_lay, _, body_h = make_pango_layout(
        ctx, card["body_markup"], "Adwaita Sans 15.8", inner_w, Pango.Alignment.LEFT, 1.25
    )
    total_h = pad_top + header_h + 8.0 + body_h + pad_bot
    return total_h, title_lay, badge_lay, body_lay, badge_pill_w, badge_pill_h


def layout_column_cards(cards: list[dict], heights: list[float], y_min: float, y_max: float, gap: float) -> list[float]:
    """Place cards cleanly near their preferred vertical centres with guaranteed
    minimum spacing and strictly non-overlapping bounds inside [y_min, y_max]."""
    n = len(cards)
    tops = [c["pref_y"] - h / 2.0 for c, h in zip(cards, heights)]
    for _ in range(14):
        tops[0] = max(y_min, tops[0])
        for i in range(1, n):
            min_top = tops[i - 1] + heights[i - 1] + gap
            if tops[i] < min_top:
                tops[i] = min_top
        if tops[-1] + heights[-1] > y_max:
            tops[-1] = y_max - heights[-1]
        for i in range(n - 2, -1, -1):
            max_top = tops[i + 1] - gap - heights[i]
            if tops[i] > max_top:
                tops[i] = max_top
        for i in range(n):
            lo = y_min if i == 0 else tops[i - 1] + heights[i - 1] + gap
            hi = (y_max - heights[i]) if i == n - 1 else tops[i + 1] - gap - heights[i]
            if lo <= hi:
                target = max(lo, min(hi, cards[i]["pref_y"] - heights[i] / 2.0))
                tops[i] = 0.60 * target + 0.40 * tops[i]
    return tops


def draw_card(
    ctx: cairo.Context,
    x: float,
    y: float,
    w: float,
    h: float,
    side: str,
    card: dict,
    title_lay: Pango.Layout,
    badge_lay: Pango.Layout,
    body_lay: Pango.Layout,
    badge_pill_w: float,
    badge_pill_h: float,
) -> None:
    color = card["color"]
    is_dnp = card.get("dashed", False)
    r = 14.0

    # Soft card drop shadow
    ctx.save()
    draw_rounded_rect(ctx, x, y + 4, w, h, r)
    ctx.set_source_rgba(0, 0, 0, 0.30)
    ctx.fill()
    ctx.restore()

    # Card body background
    ctx.save()
    draw_rounded_rect(ctx, x, y, w, h, r)
    if is_dnp:
        ctx.set_source_rgba(21 / 255, 29 / 255, 42 / 255, 0.80)
    else:
        ctx.set_source_rgba(20 / 255, 29 / 255, 43 / 255, 0.96)
    ctx.fill_preserve()

    # Subtle tinted top sheen gradient
    grad = cairo.LinearGradient(x, y, x, y + 60)
    grad.add_color_stop_rgba(0, *hex_rgba(color, 0.08 if not is_dnp else 0.04))
    grad.add_color_stop_rgba(1, *hex_rgba(color, 0.0))
    ctx.set_source(grad)
    ctx.fill_preserve()

    # Card border
    if is_dnp:
        ctx.set_dash([8.0, 5.0])
        ctx.set_source_rgba(*hex_rgba(color, 0.52))
        ctx.set_line_width(1.6)
    else:
        ctx.set_source_rgba(51 / 255, 65 / 255, 85 / 255, 0.86)
        ctx.set_line_width(1.4)
    ctx.stroke()
    ctx.restore()

    # Inner-edge coloured accent bar
    ctx.save()
    draw_rounded_rect(ctx, x, y, w, h, r)
    ctx.clip()
    bar_w = 6.0
    bx = (x + w - bar_w) if side == "left" else x
    ctx.rectangle(bx, y, bar_w, h)
    ctx.set_source_rgba(*hex_rgba(color, 0.94 if not is_dnp else 0.65))
    ctx.fill()
    ctx.restore()

    pad_x = 22.0
    pad_top = 14.0
    content_x = x + pad_x + (0.0 if side == "left" else 7.0)
    content_w = w - pad_x * 2 - 7.0

    _, title_log = title_lay.get_pixel_extents()
    header_h = max(float(title_log.height), badge_pill_h)

    # Title
    ctx.save()
    ctx.move_to(content_x, y + pad_top + (header_h - title_log.height) / 2.0)
    PangoCairo.show_layout(ctx, title_lay)
    ctx.restore()

    # Badge pill (top-right inside card)
    badge_bg_col = card.get("badge_bg", color)
    px = content_x + content_w - badge_pill_w
    py = y + pad_top + (header_h - badge_pill_h) / 2.0
    ctx.save()
    draw_rounded_rect(ctx, px, py, badge_pill_w, badge_pill_h, 8.0)
    ctx.set_source_rgba(*hex_rgba(badge_bg_col, 0.16))
    ctx.fill_preserve()
    ctx.set_source_rgba(*hex_rgba(badge_bg_col, 0.54))
    ctx.set_line_width(1.2)
    ctx.stroke()
    _, bl = badge_lay.get_pixel_extents()
    ctx.move_to(px + (badge_pill_w - bl.width) / 2.0, py + (badge_pill_h - bl.height) / 2.0 - 0.5)
    PangoCairo.show_layout(ctx, badge_lay)
    ctx.restore()

    # Body copy
    ctx.save()
    ctx.move_to(content_x, y + pad_top + header_h + 8.0)
    PangoCairo.show_layout(ctx, body_lay)
    ctx.restore()


def mono(text: str, color: str = "#F1F5F9") -> str:
    return f'<span font_family="Adwaita Mono" weight="semibold" foreground="{color}">{text}</span>'


def hi(text: str, color: str = "#F8FAFC") -> str:
    return f'<span foreground="{color}"><b>{text}</b></span>'


def main() -> None:
    fps = load_pcb_coords(PCB_PATH)
    top_pil = Image.open(TOP_PNG).convert("RGBA")
    ax, bx, ay, by, max_err = calibrate_top_png(np.array(top_pil.convert("RGB")), fps)
    print(f"Calibrated top.png ({top_pil.size[0]}x{top_pil.size[1]}): scale={ax:.4f} px/mm, max hole err={max_err:.3f} px")

    # Clean vector-antialiased PCB silhouette (transparent mounting holes & corners)
    clean_pcb = make_clean_pcb_cutout(top_pil, ax, bx, ay, by, fps)

    scaled_w = int(round(clean_pcb.size[0] * PCB_SCALE))
    scaled_h = int(round(clean_pcb.size[1] * PCB_SCALE))
    pcb_scaled = clean_pcb.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)

    s_mm = ax * PCB_SCALE
    pcb_left_x = (CANVAS_W - BW * s_mm) / 2.0
    img_x0 = pcb_left_x - bx * PCB_SCALE
    img_y0 = Y_PCB_TOP - (ay * BH + by) * PCB_SCALE

    def b2c(xm: float, ym: float) -> tuple[float, float]:
        """Map PCB board-frame mm (x in [0,28], y in [0,34] up) to canvas px."""
        return img_x0 + (ax * xm + bx) * PCB_SCALE, img_y0 + (ay * ym + by) * PCB_SCALE

    c_tl = b2c(0.0, BH)
    c_br = b2c(BW, 0.0)
    print(f"Board on canvas: x=[{c_tl[0]:.1f}, {c_br[0]:.1f}], y=[{c_tl[1]:.1f}, {c_br[1]:.1f}] ({s_mm:.2f} px/mm)")

    # Soft two-stage ambient drop shadow
    shadow_pad = 70
    sh_alpha = Image.new("L", (scaled_w + shadow_pad * 2, scaled_h + shadow_pad * 2), 0)
    sh_alpha.paste(pcb_scaled.split()[3], (shadow_pad, shadow_pad))
    sh_blur_far = sh_alpha.filter(ImageFilter.GaussianBlur(radius=30))
    sh_blur_near = sh_alpha.filter(ImageFilter.GaussianBlur(radius=10))
    sh_far_arr = np.zeros((sh_alpha.size[1], sh_alpha.size[0], 4), dtype=np.uint8)
    sh_far_arr[:, :, 3] = np.clip(np.array(sh_blur_far, dtype=np.float32) * 0.62, 0, 255).astype(np.uint8)
    sh_near_arr = np.zeros((sh_alpha.size[1], sh_alpha.size[0], 4), dtype=np.uint8)
    sh_near_arr[:, :, 3] = np.clip(np.array(sh_blur_near, dtype=np.float32) * 0.45, 0, 255).astype(np.uint8)
    shadow_far_surf = pil_to_cairo_surface(Image.fromarray(sh_far_arr, "RGBA"))
    shadow_near_surf = pil_to_cairo_surface(Image.fromarray(sh_near_arr, "RGBA"))
    pcb_surf = pil_to_cairo_surface(pcb_scaled)

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, CANVAS_W, CANVAS_H)
    ctx = cairo.Context(surface)
    ctx.set_antialias(cairo.ANTIALIAS_BEST)

    # =========================================================================
    # 1. Dark-Slate Studio Background + Subtle Radial Spotlight
    # =========================================================================
    bg_grad = cairo.LinearGradient(0, 0, 0, CANVAS_H)
    bg_grad.add_color_stop_rgb(0.0, 12 / 255, 18 / 255, 29 / 255)
    bg_grad.add_color_stop_rgb(0.5, 15 / 255, 23 / 255, 36 / 255)
    bg_grad.add_color_stop_rgb(1.0, 10 / 255, 15 / 255, 25 / 255)
    ctx.set_source(bg_grad)
    ctx.paint()

    cx_pcb, cy_pcb = b2c(BW / 2.0, BH / 2.0)
    spot = cairo.RadialGradient(cx_pcb, cy_pcb - 40, 120, cx_pcb, cy_pcb, 1180)
    spot.add_color_stop_rgba(0.0, 56 / 255, 189 / 255, 248 / 255, 0.08)
    spot.add_color_stop_rgba(0.45, 30 / 255, 41 / 255, 59 / 255, 0.22)
    spot.add_color_stop_rgba(1.0, 15 / 255, 23 / 255, 36 / 255, 0.0)
    ctx.set_source(spot)
    ctx.paint()

    ctx.save()
    ctx.set_source_rgba(148 / 255, 163 / 255, 184 / 255, 0.07)
    for gx in range(880, 2321, 32):
        for gy in range(210, 1960, 32):
            ctx.arc(gx, gy, 1.1, 0, 2 * math.pi)
            ctx.fill()
    ctx.restore()

    # =========================================================================
    # 2. Title Bar & Subsystem Color Legend
    # =========================================================================
    title_text = (
        '<span foreground="#F8FAFC"><b>fsr_usb_stm32g431 (Rev-B2)</b></span>'
        '<span foreground="#64748B"> — </span>'
        '<span foreground="#E2E8F0"><b>High-Level Component Guide</b></span>'
        '<span foreground="#94A3B8">  (28 × 34 mm, 100% JLCPCB Economic PCBA)</span>'
    )
    t_lay, tw, _ = make_pango_layout(ctx, title_text, "Adwaita Sans 28", None, Pango.Alignment.CENTER, 1.0)
    ctx.save()
    ctx.move_to((CANVAS_W - tw) / 2.0, 30.0)
    PangoCairo.show_layout(ctx, t_lay)
    ctx.restore()

    legend_items = [
        ("MCU &amp; DFU Boot", COL_MCU, False),
        ("Tier 1 · 4× FSR Fingers", COL_FSR, False),
        ("Tier 2 · 6-Axis IMU", COL_IMU, False),
        ("Tier 3 · Acoustic Mic", COL_MIC, False),
        ("USB-C &amp; ESD", COL_USB, False),
        ("Power &amp; Status LEDs", COL_PWR, False),
        ("Qwiic I²C Expansion", COL_EXP, False),
        ("M2 Mounts", COL_MECH, False),
    ]
    pill_specs = []
    total_leg_w = 0.0
    pill_gap = 18.0
    for lbl, col, is_dash in legend_items:
        lm = f'<span foreground="#CBD5E1"><b>{lbl}</b></span>'
        lay, lw, lh = make_pango_layout(ctx, lm, "Adwaita Sans 14.2", None, Pango.Alignment.LEFT, 1.0)
        pw = lw + 44.0
        ph = lh + 14.0
        pill_specs.append((lay, lw, lh, pw, ph, col, is_dash))
        total_leg_w += pw
    total_leg_w += pill_gap * (len(pill_specs) - 1)

    lx = (CANVAS_W - total_leg_w) / 2.0
    ly = 98.0
    for lay, lw, lh, pw, ph, col, is_dash in pill_specs:
        ctx.save()
        draw_rounded_rect(ctx, lx, ly, pw, ph, ph / 2.0)
        ctx.set_source_rgba(*hex_rgba(col, 0.11))
        ctx.fill_preserve()
        if is_dash:
            ctx.set_dash([5.0, 4.0])
        ctx.set_source_rgba(*hex_rgba(col, 0.45))
        ctx.set_line_width(1.2)
        ctx.stroke()
        ctx.restore()

        ctx.save()
        ctx.new_path()
        ctx.arc(lx + 17.0, ly + ph / 2.0, 5.5, 0, 2 * math.pi)
        if is_dash:
            ctx.set_source_rgba(*hex_rgba(col, 0.88))
            ctx.set_line_width(1.9)
            ctx.stroke()
        else:
            ctx.set_source_rgba(*hex_rgba(col, 1.0))
            ctx.fill()
        ctx.restore()

        ctx.save()
        ctx.move_to(lx + 30.0, ly + (ph - lh) / 2.0 - 0.5)
        PangoCairo.show_layout(ctx, lay)
        ctx.restore()
        lx += pw + pill_gap

    # Subtle header divider
    ctx.save()
    div_grad = cairo.LinearGradient(80, 0, CANVAS_W - 80, 0)
    div_grad.add_color_stop_rgba(0.0, 148 / 255, 163 / 255, 184 / 255, 0.0)
    div_grad.add_color_stop_rgba(0.15, 148 / 255, 163 / 255, 184 / 255, 0.22)
    div_grad.add_color_stop_rgba(0.85, 148 / 255, 163 / 255, 184 / 255, 0.22)
    div_grad.add_color_stop_rgba(1.0, 148 / 255, 163 / 255, 184 / 255, 0.0)
    ctx.set_source(div_grad)
    ctx.set_line_width(1.2)
    ctx.move_to(80, 164)
    ctx.line_to(CANVAS_W - 80, 164)
    ctx.stroke()
    ctx.restore()

    # =========================================================================
    # 3. Orientation Labels & Hero PCB with Ambient Studio Shadow
    # =========================================================================
    top_orient = '<span foreground="#94A3B8" letter_spacing="1100"><b>▲  FRONT EDGE · TOWARD FINGERS &amp; CAMERA  (28.0 × 34.0 mm)</b></span>'
    ol1, ow1, _ = make_pango_layout(ctx, top_orient, "Adwaita Sans 12.6", None, Pango.Alignment.CENTER, 1.0)
    ctx.save()
    ctx.move_to(cx_pcb - ow1 / 2.0, 198.0)
    PangoCairo.show_layout(ctx, ol1)
    ctx.restore()

    bot_orient = '<span foreground="#94A3B8" letter_spacing="1100"><b>▼  REAR EDGE · USB-C TOWARD WRIST / ARM</b></span>'
    ol2, ow2, _ = make_pango_layout(ctx, bot_orient, "Adwaita Sans 12.6", None, Pango.Alignment.CENTER, 1.0)
    ctx.save()
    ctx.move_to(cx_pcb - ow2 / 2.0, 1942.0)
    PangoCairo.show_layout(ctx, ol2)
    ctx.restore()

    ctx.save()
    ctx.set_source_surface(shadow_far_surf, img_x0 - shadow_pad, img_y0 - shadow_pad + 18)
    ctx.paint()
    ctx.set_source_surface(shadow_near_surf, img_x0 - shadow_pad, img_y0 - shadow_pad + 6)
    ctx.paint()
    ctx.restore()

    ctx.save()
    ctx.set_source_surface(pcb_surf, img_x0, img_y0)
    ctx.paint()
    ctx.restore()

    ctx.save()
    draw_rounded_rect(ctx, c_tl[0], c_tl[1], c_br[0] - c_tl[0], c_br[1] - c_tl[1], CORNER_R * s_mm)
    ctx.set_source_rgba(148 / 255, 163 / 255, 184 / 255, 0.24)
    ctx.set_line_width(1.5)
    ctx.stroke()
    ctx.restore()

    # =========================================================================
    # 4. Subtle On-Board Architectural Overlays (H1-H3 rings, R23/C21 AA box)
    # =========================================================================
    for h_ref in ("H1", "H2", "H3"):
        hx, hy = b2c(*fps[h_ref])
        ctx.save()
        ctx.new_path()
        ctx.arc(hx, hy, 1.24 * s_mm, 0, 2 * math.pi)
        ctx.set_dash([7.0, 5.0])
        ctx.set_line_width(2.0)
        ctx.set_source_rgba(*hex_rgba(COL_MECH, 0.72))
        ctx.stroke()
        ctx.restore()

        h_lay, hw, hh = make_pango_layout(
            ctx, f'<span foreground="#CBD5E1"><b>{h_ref}</b></span>', "Adwaita Mono 14", None, Pango.Alignment.CENTER, 1.0
        )
        ctx.save()
        ctx.new_path()
        ctx.move_to(hx - hw / 2.0, hy - hh / 2.0 - 0.5)
        PangoCairo.show_layout(ctx, h_lay)
        ctx.new_path()
        ctx.restore()

    # Delicate violet highlight box framing R23 (1k) + C21 (10n) mic AA filter
    aa_x0, aa_y0 = b2c(5.68, 18.85)
    aa_x1, aa_y1 = b2c(7.72, 16.95)
    ctx.save()
    draw_rounded_rect(ctx, aa_x0, aa_y0, aa_x1 - aa_x0, aa_y1 - aa_y0, 6.0)
    ctx.set_source_rgba(8 / 255, 13 / 255, 22 / 255, 0.65)
    ctx.set_line_width(4.8)
    ctx.stroke_preserve()
    ctx.set_dash([6.0, 4.0])
    ctx.set_source_rgba(*hex_rgba(COL_MIC, 0.94))
    ctx.set_line_width(2.2)
    ctx.stroke()
    ctx.restore()

    # Micro dotted link between MK1 right edge and R23/C21 AA box
    mk_r = b2c(3.62, 17.55)
    aa_l = b2c(5.65, 17.90)
    ctx.save()
    ctx.move_to(*mk_r)
    ctx.line_to(*aa_l)
    ctx.set_source_rgba(8 / 255, 13 / 255, 22 / 255, 0.75)
    ctx.set_line_width(4.4)
    ctx.stroke_preserve()
    ctx.set_dash([4.0, 4.0])
    ctx.set_source_rgba(*hex_rgba(COL_MIC, 0.92))
    ctx.set_line_width(2.0)
    ctx.stroke()
    ctx.restore()

    # Crisp mini pill tag "R23/C21" cleanly centered in open green pocket above R23/C21 (clear of C10 & R12)
    aa_lbl_cx, aa_lbl_cy = b2c(6.05, 19.65)
    aa_lay, alw, alh = make_pango_layout(
        ctx, '<span foreground="#E9D5FF"><b>R23/C21</b></span>', "Adwaita Mono 9.8", None, Pango.Alignment.CENTER, 1.0
    )
    apw, aph = alw + 13.0, alh + 6.0
    ctx.save()
    draw_rounded_rect(ctx, aa_lbl_cx - apw / 2.0, aa_lbl_cy - aph / 2.0, apw, aph, 5.0)
    ctx.set_source_rgba(17 / 255, 12 / 255, 30 / 255, 0.90)
    ctx.fill_preserve()
    ctx.set_source_rgba(*hex_rgba(COL_MIC, 0.80))
    ctx.set_line_width(1.3)
    ctx.stroke()
    ctx.move_to(aa_lbl_cx - alw / 2.0, aa_lbl_cy - alh / 2.0 - 0.5)
    PangoCairo.show_layout(ctx, aa_lay)
    ctx.restore()

    # =========================================================================
    # 5. Callout Card Definitions (7 Left + 7 Right — Strictly Monotonic, Zero Crossings)
    # =========================================================================
    y_over_top = b2c(0.0, 35.15)[1]
    y_under_bot = b2c(0.0, -1.25)[1]

    left_cards = [
        {
            "id": "U3",
            "title": "6-Axis IMU",
            "badge": "U3 · LSM6DSVETR",
            "color": COL_IMU,
            "pref_y": y_over_top + 18.0,
            "body_markup": (
                f'<span foreground="#CBD5E1">{hi(f"±16{NB}g accel + ±4000{NB}dps gyro")} · '
                f'{hi(f"&lt;{NB}1{NB}ms hardware crash stop", "#FDE68A")} ({mono("INT1", "#FDE68A")})\n'
                f'&amp; structural vibration FFT over {mono("SPI1", "#FDE68A")}.</span>'
            ),
        },
        {
            "id": "H1",
            "title": "3× M2 Mounting Holes",
            "badge": "H1 · H2 · H3",
            "color": COL_MECH,
            "pref_y": b2c(*fps["H1"])[1],
            "body_markup": (
                f'<span foreground="#CBD5E1">Top-left {mono("H1")} plus {mono("H2, H3")} '
                f'({hi(f"18{NB}×{NB}26{NB}mm")} pattern) bolt the PCB\n'
                f'securely onto the {hi("dorsal PETG hand saddle")}.</span>'
            ),
        },
        {
            "id": "J2",
            "title": "Finger 2 (Index) FSR400B",
            "badge": "J2 · F2",
            "color": COL_FSR,
            "pref_y": b2c(*fps["J2"])[1],
            "body_markup": (
                f'<span foreground="#CBD5E1">{hi(f"1.25{NB}mm JST-GH")} + '
                f'{mono(f"220{NB}Ω", "#A7F3D0")} short limiter ({mono("R12")})\n'
                f'+ {mono(f"22{NB}kΩ / 100{NB}nF", "#A7F3D0")} RC filter ({mono("R8, C6")}) → {mono("ADC1")}.</span>'
            ),
        },
        {
            "id": "MK1",
            "title": "Top-Port Analog Mic + AA Filter",
            "badge": "MK1 · ZTS6216",
            "color": COL_MIC,
            "pref_y": b2c(*fps["MK1"])[1],
            "body_markup": (
                f'<span foreground="#CBD5E1">Listens for {hi("gear/bearing whine &amp; cable scrape")} '
                f'({hi("zero PCB hole", "#E9D5FF")}).\n'
                f'{mono(f"R23{NB}1{NB}kΩ / C21{NB}10{NB}nF", "#E9D5FF")} AA filter feeds internal '
                f'{mono("OPAMP3")} PGA → {mono("ADC2")}.</span>'
            ),
        },
        {
            "id": "J1",
            "title": "Finger 1 (Thumb) FSR400B",
            "badge": "J1 · F1",
            "color": COL_FSR,
            "pref_y": b2c(*fps["J1"])[1],
            "body_markup": (
                f'<span foreground="#CBD5E1">{hi(f"1.25{NB}mm JST-GH")} + '
                f'{mono(f"220{NB}Ω", "#A7F3D0")} short limiter ({mono("R11")})\n'
                f'+ {mono(f"22{NB}kΩ / 100{NB}nF", "#A7F3D0")} RC filter ({mono("R7, C5")}) → {mono("ADC1")}.</span>'
            ),
        },
        {
            "id": "U2",
            "title": "3.3 V Voltage Regulator",
            "badge": "U2 · XC6206",
            "color": COL_PWR,
            "pref_y": b2c(*fps["U2"])[1] - 46.0,
            "body_markup": (
                f'<span foreground="#CBD5E1">Converts USB {mono(f"5{NB}V", "#FECDD3")} → '
                f'clean regulated {hi(f"3.3{NB}V rail", "#FECDD3")}\n'
                f'({mono(f"200{NB}mA")} SOT-23 LDO with {mono(f"C1/C2 10{NB}µF")} bulk caps).</span>'
            ),
        },
        {
            "id": "LEDS",
            "title": "Status &amp; Fault LEDs",
            "badge": "D3 Red · D2 Green",
            "color": COL_PWR,
            "pref_y": (b2c(*fps["D3"])[1] + b2c(*fps["D2"])[1]) / 2.0 + 4.0,
            "body_markup": (
                f'<span foreground="#CBD5E1">'
                f'<span foreground="{COL_RED}"><b>●</b></span> {mono("D3", COL_RED)} {hi("Red FAULT", "#FECACA")}: crash latch or finger-short alert\n'
                f'<span foreground="{COL_GRN}"><b>●</b></span> {mono("D2", COL_GRN)} {hi("Green STAT", "#BBF7D0")}: live heartbeat &amp; USB telemetry.</span>'
            ),
        },
    ]

    right_cards = [
        {
            "id": "J6",
            "title": "Qwiic I²C Expansion",
            "badge": "J6 · SH1.0mm-4P-WT",
            "color": COL_EXP,
            "pref_y": y_over_top + 18.0,
            "body_markup": (
                f'<span foreground="#CBD5E1">{hi("Populated by JLCPCB", "#99F6E4")}; '
                f'{mono("I2C1", "#99F6E4")} + {mono(f"4.7{NB}kΩ", "#99F6E4")} pull-ups ({mono("R21/R22")})\n'
                f'for {hi("plug-and-play ToF / gripper expansion")}.</span>'
            ),
        },
        {
            "id": "U1",
            "title": "Main MCU · 170 MHz M4F",
            "badge": "U1 · STM32G431CBT6",
            "color": COL_MCU,
            "pref_y": b2c(14.0, 27.6)[1],
            "body_markup": (
                f'<span foreground="#CBD5E1">Runs 12-bit {mono("ADC1")} (4×{NB}FSR), {mono("OPAMP3 + ADC2")} (mic), '
                f'{mono("SPI1")} (IMU), &amp; {hi(f"crystal-less USB{NB}2.0", "#BAE6FD")} '
                f'(internal {mono("HSI48 + CRS", "#BAE6FD")} — no quartz crystal needed!).</span>'
            ),
        },
        {
            "id": "J3",
            "title": "Finger 3 (Middle) FSR400B",
            "badge": "J3 · F3",
            "color": COL_FSR,
            "pref_y": b2c(*fps["J3"])[1],
            "body_markup": (
                f'<span foreground="#CBD5E1">{hi(f"1.25{NB}mm JST-GH")} + '
                f'{mono(f"220{NB}Ω", "#A7F3D0")} short limiter ({mono("R13")})\n'
                f'+ {mono(f"22{NB}kΩ / 100{NB}nF", "#A7F3D0")} RC filter ({mono("R9, C7")}) → {mono("ADC1")}.</span>'
            ),
        },
        {
            "id": "SW1",
            "title": "USB-DFU Boot Button",
            "badge": "SW1 · BOOT",
            "color": COL_MCU,
            "pref_y": b2c(25.0, 17.0)[1],
            "body_markup": (
                f'<span foreground="#CBD5E1">{hi("Hold while plugging USB-C")} to flash firmware over USB\n'
                f'({mono("dfu-util", "#BAE6FD")}) — {hi("no external programmer needed!")}</span>'
            ),
        },
        {
            "id": "J4",
            "title": "Finger 4 (Ring) FSR400B",
            "badge": "J4 · F4",
            "color": COL_FSR,
            "pref_y": b2c(*fps["J4"])[1],
            "body_markup": (
                f'<span foreground="#CBD5E1">{hi(f"1.25{NB}mm JST-GH")} + '
                f'{mono(f"220{NB}Ω", "#A7F3D0")} short limiter ({mono("R14")})\n'
                f'+ {mono(f"22{NB}kΩ / 100{NB}nF", "#A7F3D0")} RC filter ({mono("R10, C8")}) → {mono("ADC1")}.</span>'
            ),
        },
        {
            "id": "D1",
            "title": "USB ESD Protection",
            "badge": "D1 · SRV05-4",
            "color": COL_USB,
            "pref_y": b2c(14.5, 7.92)[1] + 22.0,
            "body_markup": (
                f'<span foreground="#CBD5E1">6-pin TVS diode array protects USB '
                f'{mono("D+/D−", "#FED7AA")} &amp; {mono("VBUS", "#FED7AA")}\n'
                f'lines from electrostatic discharge.</span>'
            ),
        },
        {
            "id": "J5",
            "title": "USB-C Connector",
            "badge": "J5 · USB-C 16P",
            "color": COL_USB,
            "pref_y": y_under_bot - 14.0,
            "body_markup": (
                f'<span foreground="#CBD5E1">{hi(f"5{NB}V power + 12{NB}Mbps USB telemetry")}\n'
                f'+ onboard {mono("VBUS/2", "#FED7AA")} voltage monitor ({mono("R15/R16")}).</span>'
            ),
        },
    ]

    left_measured = [measure_card(ctx, c) for c in left_cards]
    right_measured = [measure_card(ctx, c) for c in right_cards]
    left_heights = [m[0] for m in left_measured]
    right_heights = [m[0] for m in right_measured]

    left_tops = layout_column_cards(left_cards, left_heights, CARDS_Y_MIN, CARDS_Y_MAX, CARD_GAP)
    right_tops = layout_column_cards(right_cards, right_heights, CARDS_Y_MIN, CARDS_Y_MAX, CARD_GAP)

    left_box: dict[str, tuple[float, float, float, float]] = {}
    for card, top, meas in zip(left_cards, left_tops, left_measured):
        h, t_lay, b_lay, bd_lay, bpw, bph = meas
        draw_card(ctx, LEFT_CARD_X, top, CARD_W, h, "left", card, t_lay, b_lay, bd_lay, bpw, bph)
        left_box[card["id"]] = (LEFT_CARD_X, top, CARD_W, h)

    right_box: dict[str, tuple[float, float, float, float]] = {}
    for card, top, meas in zip(right_cards, right_tops, right_measured):
        h, t_lay, b_lay, bd_lay, bpw, bph = meas
        draw_card(ctx, RIGHT_CARD_X, top, CARD_W, h, "right", card, t_lay, b_lay, bd_lay, bpw, bph)
        right_box[card["id"]] = (RIGHT_CARD_X, top, CARD_W, h)

    def clamp_anchor(box: tuple[float, float, float, float], pref_y: float, pad: float = 24.0) -> float:
        _, y, _, h = box
        return max(y + pad, min(y + h - pad, pref_y))

    # =========================================================================
    # 6. Precision Non-Crossing Leader Arrows (Left 7 + Right 7)
    # =========================================================================
    lx_edge = LEFT_CARD_X + CARD_W
    rx_edge = RIGHT_CARD_X

    # --- LEFT LEADERS ---
    # L1: U3 (6-Axis IMU) -> cleanly over the board top edge, straight down at x=10.00 (exact center, clear of C15!)
    u3_tgt = b2c(fps["U3"][0], fps["U3"][1])
    u3_lane_y = y_over_top
    l1_ay = clamp_anchor(left_box["U3"], u3_lane_y)
    l1_pts = [(lx_edge, l1_ay)]
    if abs(l1_ay - u3_lane_y) > 4.0:
        l1_pts += [(lx_edge + 36.0, l1_ay), (lx_edge + 36.0, u3_lane_y)]
    l1_pts += [(u3_tgt[0], u3_lane_y), u3_tgt]
    draw_leader_arrow(ctx, l1_pts, COL_IMU)

    # L2: H1 (M2 Mount) -> straight horizontally onto H1 left rim
    h1_tgt = b2c(fps["H1"][0] - 1.24, fps["H1"][1])
    l2_ay = clamp_anchor(left_box["H1"], h1_tgt[1])
    l2_pts = [(lx_edge, l2_ay)]
    if abs(l2_ay - h1_tgt[1]) > 4.0:
        l2_pts += [(lx_edge + 44.0, l2_ay), (lx_edge + 44.0, h1_tgt[1])]
    l2_pts.append(h1_tgt)
    draw_leader_arrow(ctx, l2_pts, COL_MECH, target_dot=False)

    # L3: J2 (Finger 2 Index) -> dead-straight into white JST-GH body
    j2_tgt = b2c(2.65, fps["J2"][1])
    l3_ay = clamp_anchor(left_box["J2"], j2_tgt[1])
    l3_pts = [(lx_edge, l3_ay)]
    if abs(l3_ay - j2_tgt[1]) > 4.0:
        l3_pts += [(lx_edge + 44.0, l3_ay), (lx_edge + 44.0, j2_tgt[1])]
    l3_pts.append(j2_tgt)
    draw_leader_arrow(ctx, l3_pts, COL_FSR)

    # L4: MK1 (Top-Port Analog Mic) -> lands cleanly on left-center of MK1 (leaving acoustic port clearly visible!)
    mk_tgt = b2c(1.85, fps["MK1"][1])
    l4_ay = clamp_anchor(left_box["MK1"], mk_tgt[1])
    l4_pts = [(lx_edge, l4_ay)]
    if abs(l4_ay - mk_tgt[1]) > 4.0:
        l4_pts += [(lx_edge + 44.0, l4_ay), (lx_edge + 44.0, mk_tgt[1])]
    l4_pts.append(mk_tgt)
    draw_leader_arrow(ctx, l4_pts, COL_MIC)

    # L5: J1 (Finger 1 Thumb) -> dead-straight into white JST-GH body
    j1_tgt = b2c(2.65, fps["J1"][1])
    l5_ay = clamp_anchor(left_box["J1"], j1_tgt[1])
    l5_pts = [(lx_edge, l5_ay)]
    if abs(l5_ay - j1_tgt[1]) > 4.0:
        l5_pts += [(lx_edge + 44.0, l5_ay), (lx_edge + 44.0, j1_tgt[1])]
    l5_pts.append(j1_tgt)
    draw_leader_arrow(ctx, l5_pts, COL_FSR)

    # L6: U2 (3.3V Voltage Regulator) -> dead-straight into black 3-pin SOT-23 IC
    u2_tgt = b2c(fps["U2"][0], fps["U2"][1])
    l6_ay = clamp_anchor(left_box["U2"], u2_tgt[1], pad=16.0)
    l6_pts = [(lx_edge, l6_ay)]
    if abs(l6_ay - u2_tgt[1]) > 4.0:
        l6_pts += [(lx_edge + 44.0, l6_ay), (lx_edge + 44.0, u2_tgt[1])]
    l6_pts.append(u2_tgt)
    draw_leader_arrow(ctx, l6_pts, COL_PWR)

    # L7: Dual LEDs — Red arrow to D3 (FAULT, upper), Green arrow to D2 (STAT, lower)!
    d3_tgt = b2c(fps["D3"][0], fps["D3"][1])
    d2_tgt = b2c(fps["D2"][0], fps["D2"][1])
    _, led_y, _, led_h = left_box["LEDS"]
    l7_red_ay = clamp_anchor(left_box["LEDS"], d3_tgt[1], pad=18.0)
    l7_grn_ay = clamp_anchor(left_box["LEDS"], d2_tgt[1], pad=18.0)
    if l7_grn_ay - l7_red_ay < 28.0:
        l7_red_ay = led_y + led_h * 0.34
        l7_grn_ay = led_y + led_h * 0.68

    red_pts = [(lx_edge, l7_red_ay)]
    if abs(l7_red_ay - d3_tgt[1]) > 4.0:
        red_pts += [(lx_edge + 38.0, l7_red_ay), (lx_edge + 38.0, d3_tgt[1])]
    red_pts.append(d3_tgt)
    draw_leader_arrow(ctx, red_pts, COL_RED)

    grn_pts = [(lx_edge, l7_grn_ay)]
    if abs(l7_grn_ay - d2_tgt[1]) > 4.0:
        grn_pts += [(lx_edge + 56.0, l7_grn_ay), (lx_edge + 56.0, d2_tgt[1])]
    grn_pts.append(d2_tgt)
    draw_leader_arrow(ctx, grn_pts, COL_GRN)

    # --- RIGHT LEADERS ---
    # R1: J6 (Qwiic I2C, populated SH1.0mm-4P-WT) -> cleanly over board top edge onto solid white housing center!
    j6_tgt = b2c(fps["J6"][0], 30.75)
    j6_lane_y = y_over_top
    r1_ay = clamp_anchor(right_box["J6"], j6_lane_y)
    r1_pts = [(rx_edge, r1_ay)]
    if abs(r1_ay - j6_lane_y) > 4.0:
        r1_pts += [(rx_edge - 36.0, r1_ay), (rx_edge - 36.0, j6_lane_y)]
    r1_pts += [(j6_tgt[0], j6_lane_y), j6_tgt]
    draw_leader_arrow(ctx, r1_pts, COL_EXP)

    # R2: U1 (Main MCU) -> enters clean green lane at y=27.58 (below J6 frame & H2, above C3/C7), then 45° onto U1 center!
    u1_lane_y = b2c(25.0, 27.58)[1]
    u1_knee = b2c(18.95, 27.58)
    u1_tgt = b2c(fps["U1"][0], fps["U1"][1])
    r2_ay = clamp_anchor(right_box["U1"], u1_lane_y)
    r2_pts = [(rx_edge, r2_ay)]
    if abs(r2_ay - u1_lane_y) > 4.0:
        r2_pts += [(rx_edge - 42.0, r2_ay), (rx_edge - 42.0, u1_lane_y)]
    r2_pts += [u1_knee, u1_tgt]
    draw_leader_arrow(ctx, r2_pts, COL_MCU)

    # R3: J3 (Finger 3 Middle) -> dead-straight into white JST-GH body
    j3_tgt = b2c(25.35, fps["J3"][1])
    r3_ay = clamp_anchor(right_box["J3"], j3_tgt[1])
    r3_pts = [(rx_edge, r3_ay)]
    if abs(r3_ay - j3_tgt[1]) > 4.0:
        r3_pts += [(rx_edge - 44.0, r3_ay), (rx_edge - 44.0, j3_tgt[1])]
    r3_pts.append(j3_tgt)
    draw_leader_arrow(ctx, r3_pts, COL_FSR)

    # R4: SW1 (USB-DFU Boot Button) -> glides dead-center between F3 & F4 silk (y=17.0),
    #     angles smoothly below C11 to y=14.55, and lands dead-center on the dark round tactile plunger!
    sw_lane_y = b2c(25.0, 17.00)[1]
    sw_knee1 = b2c(20.65, 17.00)
    sw_knee2 = b2c(18.20, fps["SW1"][1])
    sw_tgt = b2c(fps["SW1"][0], fps["SW1"][1])
    r4_ay = clamp_anchor(right_box["SW1"], sw_lane_y)
    r4_pts = [(rx_edge, r4_ay)]
    if abs(r4_ay - sw_lane_y) > 4.0:
        r4_pts += [(rx_edge - 44.0, r4_ay), (rx_edge - 44.0, sw_lane_y)]
    r4_pts += [sw_knee1, sw_knee2, sw_tgt]
    draw_leader_arrow(ctx, r4_pts, COL_MCU)

    # R5: J4 (Finger 4 Ring) -> dead-straight into white JST-GH body
    j4_tgt = b2c(25.35, fps["J4"][1])
    r5_ay = clamp_anchor(right_box["J4"], j4_tgt[1])
    r5_pts = [(rx_edge, r5_ay)]
    if abs(r5_ay - j4_tgt[1]) > 4.0:
        r5_pts += [(rx_edge - 44.0, r5_ay), (rx_edge - 44.0, j4_tgt[1])]
    r5_pts.append(j4_tgt)
    draw_leader_arrow(ctx, r5_pts, COL_FSR)

    # R6: D1 (USB ESD SRV05-4) -> exits horizontally at y=7.92 (below J4 & R2, above J5 top pads),
    #     then angles cleanly up-left dead-center onto the black 6-pin SOT-23-6 IC!
    d1_lane_y = b2c(25.0, 7.92)[1]
    d1_knee = b2c(16.65, 7.92)
    d1_tgt = b2c(fps["D1"][0], fps["D1"][1])
    r6_ay = clamp_anchor(right_box["D1"], d1_lane_y)
    r6_pts = [(rx_edge, r6_ay)]
    if abs(r6_ay - d1_lane_y) > 4.0:
        r6_pts += [(rx_edge - 42.0, r6_ay), (rx_edge - 42.0, d1_lane_y)]
    r6_pts += [d1_knee, d1_tgt]
    draw_leader_arrow(ctx, r6_pts, COL_USB)

    # R7: J5 (USB-C Connector) -> cleanly below bottom edge (clear of H3 & TH3), then 90° up onto J5 centerline!
    j5_tgt = b2c(14.00, 2.35)
    j5_lane_y = y_under_bot
    r7_ay = clamp_anchor(right_box["J5"], j5_lane_y)
    r7_pts = [(rx_edge, r7_ay)]
    if abs(r7_ay - j5_lane_y) > 4.0:
        r7_pts += [(rx_edge - 36.0, r7_ay), (rx_edge - 36.0, j5_lane_y)]
    r7_pts += [(j5_tgt[0], j5_lane_y), j5_tgt]
    draw_leader_arrow(ctx, r7_pts, COL_USB)

    # =========================================================================
    # 7. Footer Callout Banner (Crystal-Less Highlight)
    # =========================================================================
    foot_x, foot_y, foot_w, foot_h = 44.0, 2022.0, CANVAS_W - 88.0, 92.0
    ctx.save()
    draw_rounded_rect(ctx, foot_x, foot_y, foot_w, foot_h, 14.0)
    f_grad = cairo.LinearGradient(foot_x, foot_y, foot_x + foot_w, foot_y)
    f_grad.add_color_stop_rgba(0.0, 17 / 255, 29 / 255, 46 / 255, 0.96)
    f_grad.add_color_stop_rgba(0.5, 20 / 255, 36 / 255, 56 / 255, 0.96)
    f_grad.add_color_stop_rgba(1.0, 17 / 255, 29 / 255, 46 / 255, 0.96)
    ctx.set_source(f_grad)
    ctx.fill_preserve()
    ctx.set_source_rgba(*hex_rgba(COL_MCU, 0.38))
    ctx.set_line_width(1.5)
    ctx.stroke()
    ctx.restore()

    foot_markup = (
        f'<span foreground="{COL_MCU}"><b>✦  </b></span>'
        f'<span foreground="#F8FAFC"><b>No external crystal!</b></span>'
        f'<span foreground="#CBD5E1">  Internal </span>'
        f'{mono("48 MHz HSI48 + USB CRS", "#7DD3FC")}'
        f'<span foreground="#475569">   │   </span>'
        f'<span foreground="#E2E8F0"><b>58 placed top-side SMD parts</b></span>'
        f'<span foreground="#94A3B8"> · 100% JLCPCB Economic PCBA (zero hand soldering) · Bottom </span>'
        f'{mono("TP1–TP6", "#CBD5E1")}'
    )
    f_lay, fw, fh = make_pango_layout(ctx, foot_markup, "Adwaita Sans 17.4", None, Pango.Alignment.CENTER, 1.0)
    ctx.save()
    ctx.move_to((CANVAS_W - fw) / 2.0, foot_y + (foot_h - fh) / 2.0 - 1.0)
    PangoCairo.show_layout(ctx, f_lay)
    ctx.restore()

    os.makedirs(os.path.dirname(OUT_PNG), exist_ok=True)
    surface.write_to_png(OUT_PNG)
    print(f"Wrote {OUT_PNG} ({CANVAS_W}x{CANVAS_H})")


if __name__ == "__main__":
    main()
