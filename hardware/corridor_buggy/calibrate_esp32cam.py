#!/usr/bin/env python3
"""Turnkey Front & Rear ESP32-CAM (OV2640) Calibration & AprilTag Verification Tool.

Calibrates AI-Thinker ESP32-CAM modules for the workbench corridor buggy WITHOUT
needing the OV2640 datasheet focal length beforehand, and verifies distance Z (mm),
lateral offset X (mm), yaw theta (deg), and bumper clearance against the printable
AprilTag end-stops in ../apriltags/apriltag_sheet_a4.pdf.

Five modes:
  1. --make-checkerboard   Generate a pure-vector true-scale A4 9x6 (10x7 x 25.0 mm)
                           checkerboard PDF with a 100.0 mm ruler verification bar.
  2. --calibrate           Full OpenCV checkerboard calibration (fx, fy, cx, cy,
                           distortion, HFOV, RMS error) from live ESP32-CAM MJPEG
                           stream, webcam index, or a folder/glob of JPEGs.
  3. --calibrate-from-2x2  Zero-reprint full OpenCV calibration using the ALREADY-
                           PRINTED Page 3 (FRONT IDs 21-24) or Page 5 (REAR IDs
                           31-34) rigid 2x2 x 56.0 mm AprilTag board (16 exact
                           coplanar corners, 72.00 mm pitch).
  4. --quick-focal         30-second starter calibration from a single tape-measured
                           AprilTag photo or live stream (zero distortion).
  5. --verify-tag          Measure live/offline solvePnP Z, X, yaw, bumper clearance,
                           and optional tape-measure error (mm & %) against the
                           136.0 mm single tags (FRONT 20 / REAR 30) and rigid
                           2x2 x 56.0 mm boards (FRONT 21-24 / REAR 31-34).

Examples:
  # 1) Already printed apriltag_sheet_a4.pdf? Calibrate directly from Page 3 or 5 (zero reprinting!):
  python3 calibrate_esp32cam.py --calibrate-from-2x2 --board front \\
      --source http://192.168.1.50:81/stream --out cam_front.json --bumper-offset-mm 45

  # 2) Full checkerboard calibration using Page 6 of apriltag_sheet_a4.pdf or checkerboard_a4_25mm.pdf:
  python3 calibrate_esp32cam.py --calibrate \\
      --source http://192.168.1.50:81/stream --out cam_front.json --bumper-offset-mm 45

  # 3) Headless calibration from a folder of saved JPEGs:
  python3 calibrate_esp32cam.py --calibrate \\
      --source ./front_frames/ --out cam_front.json --bumper-offset-mm 45

  # 4) 30-second quick-focal starter calibration (single tape-measured AprilTag):
  python3 calibrate_esp32cam.py --quick-focal \\
      --source http://192.168.1.50/capture --known-distance-mm 1000 \\
      --tag-size-mm 136.0 --tag-id 20 --out cam_front.json

  # 5) Verify distance accuracy against a tape measure:
  python3 calibrate_esp32cam.py --verify-tag \\
      --calib cam_front.json --source http://192.168.1.50:81/stream \\
      --known-distance-mm 1000
"""

from __future__ import annotations

import argparse
import datetime as _dt
import glob
import json
import math
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

# Default physical geometry matching hardware/apriltags/apriltag_sheet_a4.pdf
A4_SHORT_MM = 210.0
A4_LONG_MM = 297.0
MM_PER_INCH = 25.4
PT_PER_MM = 72.0 / MM_PER_INCH

DEFAULT_SINGLE_SIZE_MM = 136.0
DEFAULT_BOARD_TAG_MM = 56.0
DEFAULT_BOARD_PITCH_MM = 72.0

FRONT_SINGLE_ID = 20
REAR_SINGLE_ID = 30
# Row-major TL, TR, BL, BR matching apriltag_sheet_a4.pdf Pages 3 & 5
FRONT_BOARD_IDS = (21, 22, 23, 24)
REAR_BOARD_IDS = (31, 32, 33, 34)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".mjpeg", ".mjpg"}


# ---------------------------------------------------------------------------
# Lazy imports (so --make-checkerboard works even if cv2 is not installed)
# ---------------------------------------------------------------------------

def _import_numpy():
    try:
        import numpy as np
        return np
    except ImportError as exc:
        sys.exit(
            "Error: numpy is required. Install with:\n"
            "  pip install opencv-contrib-python numpy matplotlib\n"
            f"({exc})"
        )


def _import_cv2():
    try:
        import cv2
        return cv2
    except ImportError as exc:
        sys.exit(
            "Error: OpenCV (cv2) with aruco support is required. Install with:\n"
            "  pip install opencv-contrib-python numpy\n"
            f"({exc})"
        )


# ---------------------------------------------------------------------------
# Mode 1: Pure-vector true-scale A4 checkerboard PDF generator
# ---------------------------------------------------------------------------

def _checkerboard_layout_mm(
    cols: int,
    rows: int,
    square_mm: float,
    orientation: str,
) -> Dict[str, float]:
    """Compute exact physical mm placement of the checkerboard on an A4 sheet."""
    n_sq_x = cols + 1
    n_sq_y = rows + 1

    if orientation == "auto":
        orientation = "landscape" if n_sq_x >= n_sq_y else "portrait"

    if orientation == "landscape":
        page_w, page_h = A4_LONG_MM, A4_SHORT_MM
    elif orientation == "portrait":
        page_w, page_h = A4_SHORT_MM, A4_LONG_MM
    else:
        raise ValueError(f"Unsupported orientation: {orientation}")

    board_w = n_sq_x * square_mm
    board_h = n_sq_y * square_mm

    if board_w > page_w - 16.0 or board_h > page_h - 24.0:
        raise ValueError(
            f"Checkerboard ({n_sq_x}x{n_sq_y} squares = {board_w:.1f}x{board_h:.1f} mm) "
            f"does not fit safely on {orientation} A4 ({page_w:.1f}x{page_h:.1f} mm) "
            f"with header + quiet zones."
        )

    x0 = (page_w - board_w) / 2.0
    # Keep >= 10 mm pure white bottom quiet zone and room at top for header + 100 mm ruler
    y0 = 10.0 if orientation == "landscape" else 15.0
    top_margin = page_h - (y0 + board_h)
    return {
        "page_w": page_w,
        "page_h": page_h,
        "board_w": board_w,
        "board_h": board_h,
        "n_sq_x": float(n_sq_x),
        "n_sq_y": float(n_sq_y),
        "x0": x0,
        "y0": y0,
        "top_margin": top_margin,
    }


def _generate_checkerboard_pdf_matplotlib(
    out_path: Path,
    cols: int,
    rows: int,
    square_mm: float,
    orientation: str,
) -> Dict[str, float]:
    """Generate a pure-vector, true-scale A4 checkerboard PDF using matplotlib."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    lay = _checkerboard_layout_mm(cols, rows, square_mm, orientation)
    page_w = lay["page_w"]
    page_h = lay["page_h"]
    board_w = lay["board_w"]
    board_h = lay["board_h"]
    n_sq_x = int(lay["n_sq_x"])
    n_sq_y = int(lay["n_sq_y"])
    x0 = lay["x0"]
    y0 = lay["y0"]

    fig = plt.figure(figsize=(page_w / MM_PER_INCH, page_h / MM_PER_INCH))
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0.0, page_w)
    ax.set_ylim(0.0, page_h)
    ax.set_aspect("equal")
    ax.axis("off")

    ax.add_patch(
        Rectangle((0.0, 0.0), page_w, page_h, facecolor="#FFFFFF", edgecolor="none", linewidth=0.0)
    )

    # Pure-vector checkerboard squares (zero stroke so square widths are exact to < 0.01 mm).
    # Top-left square is black: 10x7 squares (9x6 inner corners) is 180-deg asymmetric.
    for row in range(n_sq_y):
        for col in range(n_sq_x):
            if (row + col) % 2 == 0:
                sx = x0 + col * square_mm
                sy = y0 + (n_sq_y - 1 - row) * square_mm
                ax.add_patch(
                    Rectangle(
                        (sx, sy),
                        square_mm,
                        square_mm,
                        facecolor="#000000",
                        edgecolor="none",
                        linewidth=0.0,
                        antialiased=False,
                    )
                )

    # Header sits >= 7.5 mm above the top of the checkerboard (clean white quiet zone)
    header_base_y = y0 + board_h + 7.5
    header_top_y = page_h - 4.5

    if page_w > page_h:
        title_x = x0
        ax.text(
            title_x,
            header_top_y - 0.8,
            f"ESP32-CAM Calibration Checkerboard — {cols}×{rows} Inner Corners "
            f"({n_sq_x}×{n_sq_y} × {square_mm:.1f} mm)",
            fontsize=9.5,
            fontweight="bold",
            color="#0F172A",
            va="top",
            ha="left",
            family="DejaVu Sans",
        )
        ax.text(
            title_x,
            header_top_y - 5.2,
            "PRINT AT 100% / ACTUAL SIZE (DO NOT FIT TO PAGE)  ·  Matte paper  ·  Mount flat on rigid cardboard",
            fontsize=7.0,
            fontweight="bold",
            color="#B91C1C",
            va="top",
            ha="left",
            family="DejaVu Sans",
        )
        ax.text(
            title_x,
            header_base_y + 0.5,
            f"Ruler check before calibrating: 1 square = {square_mm:.1f} mm  ·  "
            f"4 squares = {4.0 * square_mm:.1f} mm  ·  Board = {board_w:.1f} × {board_h:.1f} mm",
            fontsize=6.5,
            color="#334155",
            va="bottom",
            ha="left",
            family="DejaVu Sans",
        )
        ruler_x0 = x0 + board_w - 100.0
        ruler_bar_y = header_base_y + 4.4
        ruler_bar_h = 2.0
    else:
        ax.text(
            page_w / 2.0,
            header_top_y - 0.5,
            f"ESP32-CAM Calibration Checkerboard — {cols}×{rows} Inner Corners ({square_mm:.1f} mm)",
            fontsize=10.0,
            fontweight="bold",
            color="#0F172A",
            va="top",
            ha="center",
            family="DejaVu Sans",
        )
        ax.text(
            page_w / 2.0,
            header_top_y - 5.5,
            "PRINT AT 100% / ACTUAL SIZE (DO NOT FIT TO PAGE) · Matte paper · Mount flat",
            fontsize=7.3,
            fontweight="bold",
            color="#B91C1C",
            va="top",
            ha="center",
            family="DejaVu Sans",
        )
        ruler_x0 = (page_w - 100.0) / 2.0
        ruler_bar_y = header_base_y + 4.0
        ruler_bar_h = 2.0

    # Solid exact 100.00 mm black verification bar (zero stroke so width is exact)
    ax.add_patch(
        Rectangle(
            (ruler_x0, ruler_bar_y),
            100.0,
            ruler_bar_h,
            facecolor="#000000",
            edgecolor="none",
            linewidth=0.0,
            antialiased=False,
        )
    )
    for mm in range(0, 101, 5):
        tx = ruler_x0 + float(mm)
        if mm % 25 == 0:
            tick_len, lw = 2.6, 0.7
        elif mm % 10 == 0:
            tick_len, lw = 1.9, 0.55
        else:
            tick_len, lw = 1.1, 0.4
        ax.plot(
            [tx, tx],
            [ruler_bar_y, ruler_bar_y - tick_len],
            color="#000000",
            linewidth=lw,
            solid_capstyle="butt",
        )
        if mm in (0, 25, 50, 75, 100):
            label = f"{mm} mm" if mm == 100 else str(mm)
            ax.text(
                tx,
                ruler_bar_y - tick_len - 0.5,
                label,
                fontsize=5.8,
                color="#0F172A",
                va="top",
                ha="center",
                family="DejaVu Sans",
            )

    ax.text(
        ruler_x0 + 50.0,
        ruler_bar_y + ruler_bar_h + 0.7,
        "100.0 mm SCALE VERIFICATION BAR (must measure 100.0 ± 0.3 mm)",
        fontsize=5.8,
        fontweight="bold",
        color="#0F172A",
        va="bottom",
        ha="center",
        family="DejaVu Sans",
    )

    # 10.00 mm vertical aspect-parity check bar
    vbar_x = ruler_x0 + 104.5
    vbar_y0 = ruler_bar_y - 2.6
    if vbar_x + 8.0 < page_w:
        ax.add_patch(
            Rectangle(
                (vbar_x, vbar_y0),
                1.6,
                10.0,
                facecolor="#000000",
                edgecolor="none",
                linewidth=0.0,
                antialiased=False,
            )
        )
        ax.text(
            vbar_x + 2.4,
            vbar_y0 + 5.0,
            "10.0 mm\nY-check",
            fontsize=5.2,
            color="#334155",
            va="center",
            ha="left",
            family="DejaVu Sans",
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        str(out_path),
        format="pdf",
        metadata={
            "Title": f"ESP32-CAM {cols}x{rows} Calibration Checkerboard ({square_mm:.1f} mm, A4)",
            "Creator": "calibrate_esp32cam.py",
        },
    )
    plt.close(fig)
    return lay


def _generate_checkerboard_pdf_pure_python(
    out_path: Path,
    cols: int,
    rows: int,
    square_mm: float,
    orientation: str,
) -> Dict[str, float]:
    """Zero-dependency pure-vector PDF 1.4 fallback when matplotlib is unavailable."""
    lay = _checkerboard_layout_mm(cols, rows, square_mm, orientation)
    page_w = lay["page_w"]
    page_h = lay["page_h"]
    board_w = lay["board_w"]
    board_h = lay["board_h"]
    n_sq_x = int(lay["n_sq_x"])
    n_sq_y = int(lay["n_sq_y"])
    x0 = lay["x0"]
    y0 = lay["y0"]

    def mm(val: float) -> float:
        return val * PT_PER_MM

    def pdf_esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    cmds: List[str] = ["0 0 0 rg", "0 0 0 RG"]
    for row in range(n_sq_y):
        for col in range(n_sq_x):
            if (row + col) % 2 == 0:
                sx = mm(x0 + col * square_mm)
                sy = mm(y0 + (n_sq_y - 1 - row) * square_mm)
                sw = mm(square_mm)
                cmds.append(f"{sx:.4f} {sy:.4f} {sw:.4f} {sw:.4f} re f")

    header_base_y = y0 + board_h + 7.5
    header_top_y = page_h - 4.5
    ruler_x0 = (x0 + board_w - 100.0) if page_w > page_h else ((page_w - 100.0) / 2.0)
    ruler_bar_y = header_base_y + 4.4

    cmds.append(
        f"{mm(ruler_x0):.4f} {mm(ruler_bar_y):.4f} {mm(100.0):.4f} {mm(2.0):.4f} re f"
    )
    for t_mm in range(0, 101, 5):
        tx = mm(ruler_x0 + t_mm)
        tlen = mm(2.6 if t_mm % 25 == 0 else (1.9 if t_mm % 10 == 0 else 1.1))
        lw = 0.7 if t_mm % 25 == 0 else 0.45
        cmds.append(f"{lw:.2f} w {tx:.4f} {mm(ruler_bar_y):.4f} m {tx:.4f} {mm(ruler_bar_y) - tlen:.4f} l S")

    vbar_x = ruler_x0 + 104.5
    if vbar_x + 8.0 < page_w:
        cmds.append(
            f"{mm(vbar_x):.4f} {mm(ruler_bar_y - 2.6):.4f} {mm(1.6):.4f} {mm(10.0):.4f} re f"
        )

    def text(x_mm: float, y_mm: float, size_pt: float, s: str, bold: bool = False, red: bool = False):
        font = "/F2" if bold else "/F1"
        color = "0.72 0.11 0.11 rg" if red else "0.06 0.09 0.16 rg"
        cmds.append(
            f"BT {color} {font} {size_pt:.1f} Tf {mm(x_mm):.4f} {mm(y_mm):.4f} Td ({pdf_esc(s)}) Tj ET"
        )

    text(
        x0,
        header_top_y - 3.6,
        9.5,
        f"ESP32-CAM Calibration Checkerboard - {cols}x{rows} Inner Corners ({n_sq_x}x{n_sq_y} x {square_mm:.1f} mm)",
        bold=True,
    )
    text(
        x0,
        header_top_y - 7.8,
        7.0,
        "PRINT AT 100% / ACTUAL SIZE (DO NOT FIT TO PAGE)  |  Matte paper  |  Mount flat on rigid board",
        bold=True,
        red=True,
    )
    text(
        x0,
        header_base_y + 0.6,
        6.5,
        f"Ruler check: 1 square = {square_mm:.1f} mm | 4 squares = {4 * square_mm:.1f} mm | "
        f"Board = {board_w:.1f} x {board_h:.1f} mm",
    )
    text(ruler_x0 + 5.0, ruler_bar_y + 2.8, 5.8, "100.0 mm SCALE VERIFICATION BAR (must measure 100.0 +/- 0.3 mm)", bold=True)
    for m_val in (0, 25, 50, 75, 100):
        lbl = f"{m_val} mm" if m_val == 100 else str(m_val)
        text(ruler_x0 + m_val - 2.0, ruler_bar_y - 4.8, 5.8, lbl)

    stream = ("\n".join(cmds) + "\n").encode("latin-1")
    pw_pt = mm(page_w)
    ph_pt = mm(page_h)

    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            f"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw_pt:.4f} {ph_pt:.4f}] "
            f"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n"
        ).encode("ascii"),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        b"6 0 obj\n<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream\nendobj\n",
    ]

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(out))
    return lay


def make_checkerboard_pdf(
    out_path: str | Path,
    cols: int = 9,
    rows: int = 6,
    square_mm: float = 25.0,
    orientation: str = "landscape",
) -> Path:
    """Create the true-scale vector A4 checkerboard PDF and print verification info."""
    out = Path(out_path)
    try:
        lay = _generate_checkerboard_pdf_matplotlib(out, cols, rows, square_mm, orientation)
        backend = "matplotlib (pure-vector PDF)"
    except ImportError:
        lay = _generate_checkerboard_pdf_pure_python(out, cols, rows, square_mm, orientation)
        backend = "pure-Python PDF 1.4 fallback"

    print(f"[OK] Generated A4 checkerboard PDF: {out}")
    print(f"     Backend      : {backend}")
    print(f"     Page size    : {lay['page_w']:.1f} x {lay['page_h']:.1f} mm (A4)")
    print(f"     Inner corners: {cols} x {rows}  ({int(lay['n_sq_x'])} x {int(lay['n_sq_y'])} squares)")
    print(f"     Square size  : {square_mm:.2f} mm  (board = {lay['board_w']:.1f} x {lay['board_h']:.1f} mm)")
    print("     Printing rule: Print at 100% / Actual Size on matte paper; verify the 100.0 mm bar with a ruler!")
    return out


# ---------------------------------------------------------------------------
# Frame sources (directory, glob, image file, ESP32-CAM HTTP MJPEG, webcam)
# ---------------------------------------------------------------------------

def _is_url(source: str) -> bool:
    return source.startswith(("http://", "https://", "rtsp://"))


def _resolve_static_images(source: str) -> Optional[List[Path]]:
    """Return sorted list of image paths if source is an image, directory, or glob."""
    p = Path(source)
    if p.is_dir():
        return sorted(
            f for f in p.iterdir()
            if f.is_file() and f.suffix.lower() in IMAGE_EXTS
        )
    if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
        return [p]
    if any(ch in source for ch in ("*", "?", "[")):
        return sorted(
            Path(m) for m in glob.glob(source, recursive=True)
            if Path(m).is_file() and Path(m).suffix.lower() in IMAGE_EXTS
        )
    return None


def _iter_http_mjpeg_frames(url: str, timeout: float = 10.0) -> Iterator[Tuple[str, object]]:
    """Robust pure-Python JPEG/MJPEG frame iterator for ESP32-CAM (:81/stream or /capture)."""
    cv2 = _import_cv2()
    np = _import_numpy()

    req = urllib.request.Request(url, headers={"User-Agent": "calibrate_esp32cam/1.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "image/jpeg" in ctype and "multipart" not in ctype:
            raw = resp.read()
            arr = np.frombuffer(raw, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame is not None:
                yield (url, frame)
            return

        buf = bytearray()
        frame_idx = 0
        while True:
            chunk = resp.read(8192)
            if not chunk:
                break
            buf.extend(chunk)
            while True:
                soi = buf.find(b"\xff\xd8")
                if soi == -1:
                    if len(buf) > 1_000_000:
                        buf.clear()
                    break
                if soi > 0:
                    del buf[:soi]
                eoi = buf.find(b"\xff\xd9", 2)
                if eoi == -1:
                    break
                jpg_bytes = bytes(buf[: eoi + 2])
                del buf[: eoi + 2]
                arr = np.frombuffer(jpg_bytes, dtype=np.uint8)
                frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if frame is not None:
                    frame_idx += 1
                    yield (f"stream#{frame_idx}", frame)


def iter_frames(source: str, timeout: float = 10.0) -> Tuple[bool, Iterator[Tuple[str, object]]]:
    """Return (is_live_stream, iterator_of_(label, bgr_image))."""
    cv2 = _import_cv2()

    static_imgs = _resolve_static_images(source)
    if static_imgs is not None:
        if not static_imgs:
            sys.exit(f"Error: No images found matching source '{source}'.")

        def _gen_static():
            for path in static_imgs:
                img = cv2.imread(str(path), cv2.IMREAD_COLOR)
                if img is None:
                    print(f"[WARN] Could not decode image: {path}")
                    continue
                yield (str(path), img)

        return (False, _gen_static())

    if _is_url(source):
        if source.startswith(("http://", "https://")):
            def _gen_http():
                try:
                    yield from _iter_http_mjpeg_frames(source, timeout=timeout)
                except Exception as http_err:
                    print(f"[INFO] Direct HTTP MJPEG reader stopped ({http_err}); trying cv2.VideoCapture...")
                    cap = cv2.VideoCapture(source)
                    if not cap.isOpened():
                        raise RuntimeError(f"Unable to open stream URL: {source}") from http_err
                    idx = 0
                    try:
                        while True:
                            ok, frame = cap.read()
                            if not ok or frame is None:
                                break
                            idx += 1
                            yield (f"cap#{idx}", frame)
                    finally:
                        cap.release()

            return (True, _gen_http())

    is_cam_idx = source.isdigit()
    src_val: object = int(source) if is_cam_idx else source
    p = Path(source)
    if not is_cam_idx and not _is_url(source) and not p.exists():
        sys.exit(f"Error: Source not found: '{source}'")

    is_live = is_cam_idx or _is_url(source)

    def _gen_cap():
        cap = cv2.VideoCapture(src_val)
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video/camera source: {source}")
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        idx = 0
        try:
            while True:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                idx += 1
                yield (f"frame#{idx}", frame)
        finally:
            cap.release()

    return (is_live, _gen_cap())


def _gui_available(no_gui: bool) -> bool:
    if no_gui:
        return False
    if sys.platform.startswith("linux") and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    ):
        return False
    return True


# ---------------------------------------------------------------------------
# Calibration I/O (JSON primary + optional OpenCV YAML)
# ---------------------------------------------------------------------------

def compute_fov_deg(width: int, height: int, fx: float, fy: float) -> Tuple[float, float, float]:
    hfov = 2.0 * math.degrees(math.atan2(width, 2.0 * fx))
    vfov = 2.0 * math.degrees(math.atan2(height, 2.0 * fy))
    dfov = 2.0 * math.degrees(math.atan(math.hypot(width / fx, height / fy) / 2.0))
    return hfov, vfov, dfov


def save_calibration_json(out_path: str | Path, payload: Dict[str, object]) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return p


def save_calibration_yaml(yaml_path: str | Path, payload: Dict[str, object]) -> Path:
    """Save calibration in standard OpenCV FileStorage YAML format."""
    cv2 = _import_cv2()
    np = _import_numpy()
    p = Path(yaml_path)
    p.parent.mkdir(parents=True, exist_ok=True)

    K = np.asarray(payload["camera_matrix"], dtype=np.float64).reshape(3, 3)
    dist = np.asarray(payload["dist_coeffs"], dtype=np.float64).reshape(1, -1)
    res = payload["resolution"]

    fs = cv2.FileStorage(str(p), cv2.FILE_STORAGE_WRITE)
    fs.write("image_width", int(res[0]))
    fs.write("image_height", int(res[1]))
    fs.write("camera_matrix", K)
    fs.write("dist_coeffs", dist)
    fs.write("bumper_offset_mm", float(payload.get("bumper_offset_mm", 0.0)))
    if payload.get("rms_px") is not None:
        fs.write("rms_px", float(payload["rms_px"]))
    fs.write("method", str(payload.get("method", "unknown")))
    fs.write("calibrated_at", str(payload.get("calibrated_at", "")))
    fs.release()
    return p


def load_calibration(calib_path: str | Path) -> Dict[str, object]:
    """Load calibration from JSON or OpenCV FileStorage YAML."""
    np = _import_numpy()
    p = Path(calib_path)
    if not p.exists():
        sys.exit(f"Error: Calibration file not found: {p}")

    if p.suffix.lower() in (".yaml", ".yml", ".xml"):
        cv2 = _import_cv2()
        fs = cv2.FileStorage(str(p), cv2.FILE_STORAGE_READ)
        if not fs.isOpened():
            sys.exit(f"Error: Could not open OpenCV YAML file: {p}")
        K = fs.getNode("camera_matrix").mat()
        dist = fs.getNode("dist_coeffs").mat()
        w = int(fs.getNode("image_width").real())
        h = int(fs.getNode("image_height").real())
        bumper = float(fs.getNode("bumper_offset_mm").real()) if not fs.getNode("bumper_offset_mm").empty() else 0.0
        method = fs.getNode("method").string() if not fs.getNode("method").empty() else "yaml"
        fs.release()
        if K is None or dist is None:
            sys.exit(f"Error: YAML file {p} is missing 'camera_matrix' or 'dist_coeffs'.")
        K = np.asarray(K, dtype=np.float64).reshape(3, 3)
        dist = np.asarray(dist, dtype=np.float64).ravel()
        return {
            "resolution": [w, h],
            "camera_matrix": K,
            "dist_coeffs": dist,
            "bumper_offset_mm": bumper,
            "method": method,
        }

    data = json.loads(p.read_text(encoding="utf-8"))
    K = np.asarray(data["camera_matrix"], dtype=np.float64).reshape(3, 3)
    dist = np.asarray(data["dist_coeffs"], dtype=np.float64).ravel()
    res = data.get("resolution") or [data.get("image_width", 0), data.get("image_height", 0)]
    return {
        "resolution": [int(res[0]), int(res[1])],
        "camera_matrix": K,
        "dist_coeffs": dist,
        "bumper_offset_mm": float(data.get("bumper_offset_mm", 0.0)),
        "method": str(data.get("method", "unknown")),
        "raw": data,
    }


def _finalize_and_save_calibration(
    args: argparse.Namespace,
    method: str,
    image_size: Tuple[int, int],
    objpoints: List[object],
    imgpoints: List[object],
    total_seen: int,
    extra_meta: Dict[str, object],
) -> Dict[str, object]:
    """Run cv2.calibrateCamera(), summarize diagnostics, and write JSON (+ optional YAML)."""
    cv2 = _import_cv2()
    np = _import_numpy()

    w, h = image_size
    rms, K, dist, rvecs, tvecs = cv2.calibrateCamera(
        objpoints, imgpoints, image_size, None, None
    )

    per_view_rms: List[float] = []
    for obj_i, img_i, rv, tv in zip(objpoints, imgpoints, rvecs, tvecs):
        proj, _ = cv2.projectPoints(obj_i, rv, tv, K, dist)
        err = float(np.sqrt(np.mean(np.sum((img_i.reshape(-1, 2) - proj.reshape(-1, 2)) ** 2, axis=1))))
        per_view_rms.append(err)

    fx = float(K[0, 0])
    fy = float(K[1, 1])
    cx = float(K[0, 2])
    cy = float(K[1, 2])
    hfov, vfov, dfov = compute_fov_deg(w, h, fx, fy)
    dist_list = [float(x) for x in dist.ravel().tolist()]
    cam_name = args.camera_name or Path(args.out).stem
    now_iso = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    payload: Dict[str, object] = {
        "schema_version": 1,
        "method": method,
        "camera_name": cam_name,
        "resolution": [w, h],
        "image_width": w,
        "image_height": h,
        "camera_matrix": [[float(K[r, c]) for c in range(3)] for r in range(3)],
        "fx": round(fx, 4),
        "fy": round(fy, 4),
        "cx": round(cx, 4),
        "cy": round(cy, 4),
        "hfov_deg": round(hfov, 2),
        "vfov_deg": round(vfov, 2),
        "dfov_deg": round(dfov, 2),
        "dist_coeffs": [round(x, 6) for x in dist_list],
        "bumper_offset_mm": float(args.bumper_offset_mm),
        "rms_px": round(float(rms), 5),
        "per_view_rms_px": {
            "min": round(min(per_view_rms), 5),
            "median": round(float(np.median(per_view_rms)), 5),
            "max": round(max(per_view_rms), 5),
        },
        "num_frames_used": len(imgpoints),
        **extra_meta,
        "calibrated_at": now_iso,
    }

    out_json = save_calibration_json(args.out, payload)
    out_yaml = save_calibration_yaml(args.yaml, payload) if args.yaml else None

    if rms < 0.5:
        verdict = "PASS (EXCELLENT, < 0.5 px target)"
    elif rms < 1.0:
        verdict = "WARN (ACCEPTABLE, 0.5-1.0 px — recapture sharper views if possible)"
    else:
        verdict = "FAIL (POOR, > 1.0 px — check focus, flat rigid backing, blur, or target dimensions)"

    print("\n=== ESP32-CAM Calibration Result ===")
    print(f"  Method       : {method}")
    print(f"  Camera name  : {cam_name}")
    print(f"  Resolution   : {w} x {h} px  ({len(imgpoints)}/{total_seen} frames used)")
    print(f"  Focal length : fx = {fx:.2f} px,  fy = {fy:.2f} px")
    print(f"  Principal pt : cx = {cx:.2f} px,  cy = {cy:.2f} px  (center = {w / 2:.1f}, {h / 2:.1f})")
    print(f"  Field of view: HFOV = {hfov:.1f} deg,  VFOV = {vfov:.1f} deg,  DFOV = {dfov:.1f} deg")
    print(f"  Distortion   : k1={dist_list[0]:+.5f}, k2={dist_list[1]:+.5f}, "
          f"p1={dist_list[2]:+.5f}, p2={dist_list[3]:+.5f}, k3={dist_list[4]:+.5f}")
    print(f"  RMS error    : {rms:.4f} px  (min={min(per_view_rms):.4f}, max={max(per_view_rms):.4f}) -> {verdict}")
    print(f"  Bumper offset: {float(args.bumper_offset_mm):.1f} mm")
    print(f"  Saved JSON   : {out_json}")
    if out_yaml is not None:
        print(f"  Saved YAML   : {out_yaml}")

    if dfov > 95.0 or (dist_list and abs(dist_list[0]) > 0.35):
        print(
            "\n[WARNING] Wide-angle / fisheye lens detected "
            f"(DFOV={dfov:.1f} deg, k1={dist_list[0]:+.3f})!\n"
            "          The corridor buggy requires the standard ~66 deg OV2640 lens "
            "(~55 deg HFOV). Fisheye lenses shrink tags 2.5-3x at 2-3 m."
        )

    return payload


# ---------------------------------------------------------------------------
# OpenCV 4 / OpenCV 5 Compatible AprilTag (tag36h11) Detector + Unbiased Refiner
# ---------------------------------------------------------------------------

def _refine_quad_outer_edges_pass(gx, gy, corners_4x2):
    """Single pass of signed white->black outer-border edge-line intersection."""
    cv2 = _import_cv2()
    np = _import_numpy()

    pts = np.asarray(corners_4x2, dtype=np.float64).reshape(4, 2)
    h, w = gx.shape[:2]
    center = pts.mean(axis=0)

    lines = []
    for i in range(4):
        p0 = pts[i]
        p1 = pts[(i + 1) % 4]
        vec = p1 - p0
        length = float(np.linalg.norm(vec))
        if length < 10.0:
            return pts
        t_hat = vec / length
        n_in = np.array([-t_hat[1], t_hat[0]])
        if np.dot(center - 0.5 * (p0 + p1), n_in) < 0.0:
            n_in = -n_in

        cell_px = length / 8.0
        half = float(np.clip(0.45 * cell_px, 0.9, 1.6))
        offsets = np.linspace(-half, half, 25)
        n_samples = max(14, int(round(length * 1.5)))
        ts = np.linspace(0.16, 0.84, n_samples)

        bases = p0[None, :] + ts[:, None] * vec[None, :]
        xs = (bases[:, 0:1] + offsets[None, :] * n_in[0]).astype(np.float32)
        ys = (bases[:, 1:2] + offsets[None, :] * n_in[1]).astype(np.float32)
        ok_rows = (
            (xs.min(axis=1) >= 1)
            & (xs.max(axis=1) <= w - 2)
            & (ys.min(axis=1) >= 1)
            & (ys.max(axis=1) <= h - 2)
        )
        if int(ok_rows.sum()) < 4:
            return pts

        xs, ys, bases = xs[ok_rows], ys[ok_rows], bases[ok_rows]
        dgx = cv2.remap(gx, xs, ys, cv2.INTER_LINEAR)
        dgy = cv2.remap(gy, xs, ys, cv2.INTER_LINEAR)
        # Strictly white-outside -> black-inside gradient rejects interior white bits!
        g_wb = np.maximum(0.0, -(dgx * n_in[0] + dgy * n_in[1]))

        edge_pts = []
        weights = []
        for row_idx in range(g_wb.shape[0]):
            gw = g_wb[row_idx]
            peak = float(gw.max())
            if peak < 20.0:
                continue
            mask = gw >= 0.5 * peak
            w_sub = gw[mask]
            off_best = float(np.sum(offsets[mask] * w_sub) / np.sum(w_sub))
            edge_pts.append(bases[row_idx] + off_best * n_in)
            weights.append(peak)
        if len(edge_pts) < 4:
            return pts

        ep = np.asarray(edge_pts, dtype=np.float64)
        ww = np.asarray(weights, dtype=np.float64)
        mean_p = np.sum(ep * ww[:, None], axis=0) / np.sum(ww)
        centered = ep - mean_p
        cov = (centered.T * ww) @ centered
        _, eigvecs = np.linalg.eigh(cov)
        normal = eigvecs[:, 0]
        c = -float(np.dot(normal, mean_p))
        lines.append((normal[0], normal[1], c))

    refined = np.zeros((4, 2), dtype=np.float64)
    for i in range(4):
        a1, b1, c1 = lines[(i - 1) % 4]
        a2, b2, c2 = lines[i]
        det = a1 * b2 - a2 * b1
        if abs(det) < 1e-9:
            return pts
        x = (b1 * c2 - b2 * c1) / det
        y = (c1 * a2 - c2 * a1) / det
        if np.linalg.norm([x - pts[i, 0], y - pts[i, 1]]) > 2.0:
            return pts
        refined[i] = [x, y]
    return refined


def _refine_quad_outer_edges(gx, gy, corners_4x2):
    """Two-pass re-centered sub-pixel quad refinement via signed white->black outer borders.

    Pass 1 centers the edge line on the true white->black transition; pass 2 integrates
    symmetrically around the centered edge to eliminate window-offset bias.
    """
    p1 = _refine_quad_outer_edges_pass(gx, gy, corners_4x2)
    return _refine_quad_outer_edges_pass(gx, gy, p1)


def _make_apriltag_detector():
    """Return detect(gray) -> (refined_corners_list, ids_list) compatible with OpenCV 4 & 5."""
    cv2 = _import_cv2()
    np = _import_numpy()
    if not hasattr(cv2, "aruco"):
        sys.exit(
            "Error: cv2.aruco is missing. Install opencv-contrib-python:\n"
            "  pip install opencv-contrib-python"
        )

    dict_id = getattr(cv2.aruco, "DICT_APRILTAG_36h11", None)
    if dict_id is None:
        sys.exit("Error: This OpenCV build lacks DICT_APRILTAG_36h11.")

    aruco_dict = cv2.aruco.getPredefinedDictionary(dict_id)
    params = (
        cv2.aruco.DetectorParameters()
        if hasattr(cv2.aruco, "DetectorParameters")
        else cv2.aruco.DetectorParameters_create()
    )

    used_apriltag_refiner = False
    if hasattr(cv2.aruco, "CORNER_REFINE_APRILTAG"):
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_APRILTAG
        used_apriltag_refiner = True
    elif hasattr(cv2.aruco, "CORNER_REFINE_SUBPIX"):
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX

    for attr, val in (
        ("aprilTagQuadDecimate", 1.0),
        ("perspectiveRemovePixelPerCell", 8),
        ("perspectiveRemoveIgnoredMarginPerCell", 0.25),
        ("minMarkerDistanceRate", 0.02),
    ):
        if hasattr(params, attr):
            setattr(params, attr, val)

    if hasattr(cv2.aruco, "ArucoDetector"):
        detector = cv2.aruco.ArucoDetector(aruco_dict, params)
        raw_detect = lambda gray: detector.detectMarkers(gray)
    else:
        raw_detect = lambda gray: cv2.aruco.detectMarkers(gray, aruco_dict, parameters=params)

    def _detect(gray):
        corners, ids, _ = raw_detect(gray)
        if ids is None or len(ids) == 0:
            return [], []
        g = gray.astype(np.float64)
        gx = cv2.Sobel(g, cv2.CV_64F, 1, 0, ksize=3)
        gy = cv2.Sobel(g, cv2.CV_64F, 0, 1, ksize=3)
        out_corners = []
        out_ids = [int(i) for i in ids.ravel().tolist()]
        for c in corners:
            pts = c.reshape(4, 2).astype(np.float64)
            # OpenCV's AprilTag2 C port uses pixel-corner coords (+0.5 vs OpenCV pixel centers)
            if used_apriltag_refiner:
                pts = pts - 0.5
            pts_ref = _refine_quad_outer_edges(gx, gy, pts)
            out_corners.append(pts_ref.reshape(1, 4, 2))
        return out_corners, out_ids

    return _detect


def _square_obj_points_mm(cx_mm: float, cy_mm: float, size_mm: float):
    """Return 4x3 float64 corners (TL, TR, BR, BL) in wall frame (+X right, +Y up, +Z out)."""
    np = _import_numpy()
    h = size_mm / 2.0
    return np.array(
        [
            [cx_mm - h, cy_mm + h, 0.0],  # Corner 0: Top-Left
            [cx_mm + h, cy_mm + h, 0.0],  # Corner 1: Top-Right
            [cx_mm + h, cy_mm - h, 0.0],  # Corner 2: Bottom-Right
            [cx_mm - h, cy_mm - h, 0.0],  # Corner 3: Bottom-Left
        ],
        dtype=np.float64,
    )


# ---------------------------------------------------------------------------
# Mode 2: Full OpenCV Checkerboard Calibration
# ---------------------------------------------------------------------------

def _detect_checkerboard(gray, pattern_size: Tuple[int, int]):
    """Detect checkerboard inner corners with sub-pixel refinement (OpenCV 4 & 5)."""
    cv2 = _import_cv2()
    np = _import_numpy()

    flags = (
        cv2.CALIB_CB_ADAPTIVE_THRESH
        | cv2.CALIB_CB_NORMALIZE_IMAGE
        | cv2.CALIB_CB_FAST_CHECK
    )
    ok, corners = cv2.findChessboardCorners(gray, pattern_size, flags)
    if ok and corners is not None:
        criteria = (
            cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
            40,
            1e-4,
        )
        corners = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)
        return True, corners.astype(np.float32)

    if hasattr(cv2, "findChessboardCornersSB"):
        sb_flags = getattr(cv2, "CALIB_CB_NORMALIZE_IMAGE", 0) | getattr(cv2, "CALIB_CB_EXHAUSTIVE", 0)
        ok_sb, corners_sb = cv2.findChessboardCornersSB(gray, pattern_size, sb_flags)
        if ok_sb and corners_sb is not None:
            criteria = (
                cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
                40,
                1e-4,
            )
            corners_sb = cv2.cornerSubPix(
                gray, corners_sb.astype(np.float32), (7, 7), (-1, -1), criteria
            )
            return True, corners_sb.astype(np.float32)

    return False, None


def run_calibrate(args: argparse.Namespace) -> Dict[str, object]:
    cv2 = _import_cv2()
    np = _import_numpy()

    cols = int(args.cols)
    rows = int(args.rows)
    square_mm = float(args.square_mm)
    pattern_size = (cols, rows)

    objp = np.zeros((cols * rows, 3), dtype=np.float32)
    grid = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2)
    objp[:, :2] = grid * square_mm

    is_live, frame_iter = iter_frames(args.source)
    use_gui = is_live and _gui_available(args.no_gui)
    auto_capture = bool(args.auto_capture) or (is_live and not use_gui)

    save_dir = Path(args.save_frames) if args.save_frames else None
    if save_dir is not None:
        save_dir.mkdir(parents=True, exist_ok=True)

    objpoints: List[object] = []
    imgpoints: List[object] = []
    image_size: Optional[Tuple[int, int]] = None
    last_corners = None
    last_capture_t = 0.0
    total_seen = 0

    print(
        f"[CAL] Starting {cols}x{rows} checkerboard calibration "
        f"(square = {square_mm:.2f} mm, source = {args.source})"
    )
    if is_live:
        if use_gui and not auto_capture:
            print("      Controls: SPACE = capture view | a = toggle auto-capture | c = calibrate now | q = quit")
        else:
            print(
                f"      Auto-capture active (target = {args.target_frames} diverse views; "
                f"move/tilt board between shots; Ctrl-C to calibrate early)"
            )

    win_name = "ESP32-CAM Checkerboard Calibration"
    try:
        for label, frame in frame_iter:
            total_seen += 1
            h, w = frame.shape[:2]
            if image_size is None:
                image_size = (w, h)
            elif (w, h) != image_size:
                print(
                    f"[WARN] Skipping {label}: resolution {w}x{h} != locked {image_size[0]}x{image_size[1]}"
                )
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            ok, corners = _detect_checkerboard(gray, pattern_size)

            if not is_live:
                print(f"      [{total_seen:02d}] {Path(label).name}: {'FOUND' if ok else 'no board'}")
                if ok:
                    objpoints.append(objp.copy())
                    imgpoints.append(corners)
                continue

            now = time.monotonic()
            moved_enough = True
            if ok and last_corners is not None:
                shift_px = float(np.mean(np.linalg.norm(corners - last_corners, axis=2)))
                moved_enough = shift_px >= float(args.min_shift_px)

            capture_now = False
            if use_gui:
                vis = frame.copy()
                if ok:
                    cv2.drawChessboardCorners(vis, pattern_size, corners, True)
                hud = (
                    f"Views: {len(imgpoints)}/{args.target_frames}  |  "
                    f"Res: {w}x{h}  |  {'AUTO' if auto_capture else 'SPACE=snap'}  c=done  q=quit"
                )
                cv2.rectangle(vis, (0, 0), (w, 28), (15, 23, 42), -1)
                cv2.putText(
                    vis, hud, (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (240, 253, 244), 1, cv2.LINE_AA
                )
                try:
                    cv2.imshow(win_name, vis)
                    key = cv2.waitKey(1) & 0xFF
                except cv2.error:
                    use_gui = False
                    auto_capture = True
                    key = 255
                    print("[INFO] OpenCV GUI unavailable; switching to headless auto-capture.")

                if key == ord("q"):
                    break
                if key == ord("c") and len(imgpoints) >= args.min_frames:
                    break
                if key == ord("a"):
                    auto_capture = not auto_capture
                    print(f"[INFO] Auto-capture: {'ON' if auto_capture else 'OFF'}")
                if key == ord(" ") and ok:
                    capture_now = True

            if auto_capture and ok and moved_enough and (now - last_capture_t) >= float(args.cooldown_sec):
                capture_now = True

            if capture_now and ok:
                objpoints.append(objp.copy())
                imgpoints.append(corners)
                last_corners = corners.copy()
                last_capture_t = now
                if save_dir is not None:
                    cv2.imwrite(str(save_dir / f"calib_{len(imgpoints):03d}.jpg"), frame)
                print(
                    f"      Captured view {len(imgpoints):2d}/{args.target_frames} ({label}) "
                    "— tilt & move board to another corner/distance"
                )
                if len(imgpoints) >= int(args.target_frames):
                    break
    except KeyboardInterrupt:
        print("\n[INFO] Capture interrupted by user — attempting calibration with collected views...")
    finally:
        if use_gui:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass

    if image_size is None or len(imgpoints) < int(args.min_frames):
        sys.exit(
            f"Error: Only {len(imgpoints)} valid checkerboard views collected "
            f"(minimum required: {args.min_frames}).\n"
            f"Tip: Ensure the full {cols}x{rows} ({cols + 1}x{rows + 1} squares) board is sharp, "
            f"well-lit, and completely inside the frame."
        )

    return _finalize_and_save_calibration(
        args=args,
        method="checkerboard",
        image_size=image_size,
        objpoints=objpoints,
        imgpoints=imgpoints,
        total_seen=total_seen,
        extra_meta={"checkerboard": {"cols": cols, "rows": rows, "square_mm": square_mm}},
    )


# ---------------------------------------------------------------------------
# Mode 3: Zero-Reprint Calibration from Page 3 / Page 5 Rigid 2x2 Board
# ---------------------------------------------------------------------------

def run_calibrate_from_2x2(args: argparse.Namespace) -> Dict[str, object]:
    """Calibrate full intrinsics + lens distortion directly from Page 3 (FRONT 21-24) or Page 5 (REAR 31-34)."""
    cv2 = _import_cv2()
    np = _import_numpy()

    tag_size_mm = float(args.board_tag_mm)
    pitch_mm = float(args.board_pitch_mm)
    min_tags = max(2, min(4, int(args.min_tags)))
    board_choice = args.board.lower()

    half_pitch = pitch_mm / 2.0
    centers = (
        (-half_pitch, +half_pitch),  # TL
        (+half_pitch, +half_pitch),  # TR
        (-half_pitch, -half_pitch),  # BL
        (+half_pitch, -half_pitch),  # BR
    )

    board_defs: Dict[str, Tuple[int, int, int, int]] = {
        "front": FRONT_BOARD_IDS,
        "rear": REAR_BOARD_IDS,
    }
    locked_board: Optional[str] = None if board_choice == "auto" else board_choice

    detect = _make_apriltag_detector()
    is_live, frame_iter = iter_frames(args.source)
    use_gui = is_live and _gui_available(args.no_gui)
    auto_capture = bool(args.auto_capture) or (is_live and not use_gui)

    save_dir = Path(args.save_frames) if args.save_frames else None
    if save_dir is not None:
        save_dir.mkdir(parents=True, exist_ok=True)

    objpoints: List[object] = []
    imgpoints: List[object] = []
    image_size: Optional[Tuple[int, int]] = None
    last_centroid = None
    last_capture_t = 0.0
    total_seen = 0

    print(
        f"[CAL-2x2] Starting zero-reprint calibration from rigid 2x2 AprilTag board "
        f"(board={board_choice}, tag={tag_size_mm:.2f} mm, pitch={pitch_mm:.2f} mm, "
        f"min_tags={min_tags}/4, source={args.source})"
    )
    if is_live:
        if use_gui and not auto_capture:
            print("          Controls: SPACE = capture view | a = toggle auto-capture | c = calibrate now | q = quit")
        else:
            print(
                f"          Auto-capture active (target = {args.target_frames} diverse views; "
                f"hold Page 3 or Page 5 flat on cardboard, tilt & move to all 4 corners)"
            )

    win_name = "ESP32-CAM 2x2 AprilTag Board Calibration"
    try:
        for label, frame in frame_iter:
            total_seen += 1
            h, w = frame.shape[:2]
            if image_size is None:
                image_size = (w, h)
            elif (w, h) != image_size:
                print(
                    f"[WARN] Skipping {label}: resolution {w}x{h} != locked {image_size[0]}x{image_size[1]}"
                )
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            corners_list, ids = detect(gray)
            by_id: Dict[int, object] = {}
            for cid, c in zip(ids, corners_list):
                pts = c.reshape(4, 2).astype(np.float64)
                if cid not in by_id or cv2.contourArea(pts.astype(np.float32)) > cv2.contourArea(
                    by_id[cid].astype(np.float32)
                ):
                    by_id[cid] = pts

            # Pick board (lock to first board that meets min_tags if board == "auto")
            candidates = [locked_board] if locked_board else ["front", "rear"]
            best_b = None
            best_count = 0
            for bname in candidates:
                cnt = sum(1 for tid in board_defs[bname] if tid in by_id)
                if cnt > best_count:
                    best_count = cnt
                    best_b = bname

            ok = best_b is not None and best_count >= min_tags
            obj_view = None
            img_view = None
            centroid = None

            if ok:
                if locked_board is None:
                    locked_board = best_b
                    print(
                        f"          Locked to {locked_board.upper()} 2x2 board "
                        f"(IDs {board_defs[locked_board]})"
                    )
                o_parts = []
                i_parts = []
                for tid, (cx_mm, cy_mm) in zip(board_defs[locked_board], centers):
                    if tid in by_id:
                        o_parts.append(_square_obj_points_mm(cx_mm, cy_mm, tag_size_mm))
                        i_parts.append(by_id[tid])
                obj_view = np.vstack(o_parts).astype(np.float32)
                img_view = np.vstack(i_parts).reshape(-1, 1, 2).astype(np.float32)
                centroid = img_view.reshape(-1, 2).mean(axis=0)

            if not is_live:
                status = f"FOUND ({best_count}/4 tags = {best_count * 4} corners)" if ok else f"only {best_count}/4 tags"
                print(f"      [{total_seen:02d}] {Path(label).name}: {status}")
                if ok:
                    objpoints.append(obj_view)
                    imgpoints.append(img_view)
                continue

            now = time.monotonic()
            moved_enough = True
            if ok and last_centroid is not None and centroid is not None:
                shift_px = float(np.linalg.norm(centroid - last_centroid))
                moved_enough = shift_px >= float(args.min_shift_px)

            capture_now = False
            if use_gui:
                vis = frame.copy()
                if ok and locked_board is not None:
                    for tid in board_defs[locked_board]:
                        if tid in by_id:
                            poly = by_id[tid].astype(np.int32).reshape(-1, 1, 2)
                            cv2.polylines(vis, [poly], True, (34, 197, 94), 2)
                hud = (
                    f"2x2 Views: {len(imgpoints)}/{args.target_frames}  |  "
                    f"Tags: {best_count}/4  |  {'AUTO' if auto_capture else 'SPACE=snap'}  c=done  q=quit"
                )
                cv2.rectangle(vis, (0, 0), (w, 28), (15, 23, 42), -1)
                cv2.putText(
                    vis, hud, (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (240, 253, 244), 1, cv2.LINE_AA
                )
                try:
                    cv2.imshow(win_name, vis)
                    key = cv2.waitKey(1) & 0xFF
                except cv2.error:
                    use_gui = False
                    auto_capture = True
                    key = 255
                    print("[INFO] OpenCV GUI unavailable; switching to headless auto-capture.")

                if key == ord("q"):
                    break
                if key == ord("c") and len(imgpoints) >= args.min_frames:
                    break
                if key == ord("a"):
                    auto_capture = not auto_capture
                    print(f"[INFO] Auto-capture: {'ON' if auto_capture else 'OFF'}")
                if key == ord(" ") and ok:
                    capture_now = True

            if auto_capture and ok and moved_enough and (now - last_capture_t) >= float(args.cooldown_sec):
                capture_now = True

            if capture_now and ok:
                objpoints.append(obj_view)
                imgpoints.append(img_view)
                last_centroid = centroid.copy()
                last_capture_t = now
                if save_dir is not None:
                    cv2.imwrite(str(save_dir / f"calib2x2_{len(imgpoints):03d}.jpg"), frame)
                print(
                    f"      Captured 2x2 view {len(imgpoints):2d}/{args.target_frames} ({best_count}/4 tags, {label}) "
                    "— tilt & move Page 3/5 to another corner/distance"
                )
                if len(imgpoints) >= int(args.target_frames):
                    break
    except KeyboardInterrupt:
        print("\n[INFO] Capture interrupted by user — attempting calibration with collected views...")
    finally:
        if use_gui:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass

    if image_size is None or len(imgpoints) < int(args.min_frames):
        sys.exit(
            f"Error: Only {len(imgpoints)} valid 2x2 board views collected "
            f"(minimum required: {args.min_frames}).\n"
            "Tip: Hold Page 3 (FRONT IDs 21-24) or Page 5 (REAR IDs 31-34) flat on rigid backing, "
            "0.25-0.80 m from the lens so all 4 tags are sharp and inside the frame."
        )

    b_end = (locked_board or "front").upper()
    b_ids = list(board_defs[locked_board or "front"])
    return _finalize_and_save_calibration(
        args=args,
        method="apriltag_2x2_board",
        image_size=image_size,
        objpoints=objpoints,
        imgpoints=imgpoints,
        total_seen=total_seen,
        extra_meta={
            "apriltag_2x2_board": {
                "end": b_end,
                "ids": b_ids,
                "tag_size_mm": tag_size_mm,
                "pitch_mm": pitch_mm,
            }
        },
    )


# ---------------------------------------------------------------------------
# Mode 4: 30-Second Quick-Focal Starter Calibration (Zero Checkerboard)
# ---------------------------------------------------------------------------

def run_quick_focal(args: argparse.Namespace) -> Dict[str, object]:
    cv2 = _import_cv2()
    np = _import_numpy()

    known_z_mm = float(args.known_distance_mm)
    tag_size_mm = float(args.tag_size_mm)
    want_id = args.tag_id
    max_samples = max(1, int(args.frames))

    if known_z_mm <= 0 or tag_size_mm <= 0:
        sys.exit("Error: --known-distance-mm and --tag-size-mm must be positive.")

    detect = _make_apriltag_detector()
    is_live, frame_iter = iter_frames(args.source)

    measured_widths: List[float] = []
    skews: List[float] = []
    used_id: Optional[int] = want_id
    image_size: Optional[Tuple[int, int]] = None

    print(
        f"[QUICK-FOCAL] Measuring AprilTag (target ID={want_id if want_id is not None else 'auto'}, "
        f"S={tag_size_mm:.2f} mm) at known Z={known_z_mm:.1f} mm from {args.source}..."
    )

    for idx, (label, frame) in enumerate(frame_iter, start=1):
        h, w = frame.shape[:2]
        image_size = (w, h)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        corners_list, ids = detect(gray)
        if not ids:
            if not is_live or idx >= max_samples * 10:
                break
            continue

        chosen_idx = None
        if want_id is not None:
            for i, tid in enumerate(ids):
                if tid == want_id:
                    chosen_idx = i
                    break
        else:
            for pref in (FRONT_SINGLE_ID, REAR_SINGLE_ID):
                if pref in ids:
                    chosen_idx = ids.index(pref)
                    break
            if chosen_idx is None:
                areas = [float(cv2.contourArea(c.reshape(4, 2).astype(np.float32))) for c in corners_list]
                chosen_idx = int(np.argmax(areas))

        if chosen_idx is None:
            if not is_live or idx >= max_samples * 10:
                break
            continue

        pts = corners_list[chosen_idx].reshape(4, 2).astype(np.float64)
        edges = [float(np.linalg.norm(pts[(k + 1) % 4] - pts[k])) for k in range(4)]
        mean_side = float(np.mean(edges))
        skew = max(edges) / max(min(edges), 1e-6)
        measured_widths.append(mean_side)
        skews.append(skew)
        used_id = ids[chosen_idx]
        print(
            f"      Sample {len(measured_widths)}/{max_samples} ({label}): "
            f"ID {used_id}, width = {mean_side:.2f} px (edge ratio {skew:.3f})"
        )
        if len(measured_widths) >= max_samples or not is_live:
            break

    if not measured_widths or image_size is None:
        sys.exit(
            f"Error: Could not detect tag36h11 "
            f"{f'ID {want_id} ' if want_id is not None else ''}in '{args.source}'.\n"
            "Tip: Check lighting, focus, and that the tag's white quiet zone is visible."
        )

    w, h = image_size
    w_px = float(np.median(measured_widths))
    f_px = w_px * known_z_mm / tag_size_mm
    cx = w / 2.0
    cy = h / 2.0
    hfov, vfov, dfov = compute_fov_deg(w, h, f_px, f_px)
    cam_name = args.camera_name or Path(args.out).stem
    now_iso = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    payload: Dict[str, object] = {
        "schema_version": 1,
        "method": "quick_focal_zero_distortion",
        "warning": (
            "Zero-distortion starter calibration (~1-2 cm accuracy near center). "
            "Run --calibrate-from-2x2 (Page 3/5) or --calibrate (checkerboard) for ~1-2 mm full-frame accuracy."
        ),
        "camera_name": cam_name,
        "resolution": [w, h],
        "image_width": w,
        "image_height": h,
        "camera_matrix": [
            [round(f_px, 4), 0.0, round(cx, 4)],
            [0.0, round(f_px, 4), round(cy, 4)],
            [0.0, 0.0, 1.0],
        ],
        "fx": round(f_px, 4),
        "fy": round(f_px, 4),
        "cx": round(cx, 4),
        "cy": round(cy, 4),
        "hfov_deg": round(hfov, 2),
        "vfov_deg": round(vfov, 2),
        "dfov_deg": round(dfov, 2),
        "dist_coeffs": [0.0, 0.0, 0.0, 0.0, 0.0],
        "bumper_offset_mm": float(args.bumper_offset_mm),
        "rms_px": None,
        "quick_focal_meta": {
            "tag_id": used_id,
            "tag_size_mm": tag_size_mm,
            "known_distance_mm": known_z_mm,
            "measured_tag_width_px": round(w_px, 3),
            "samples": len(measured_widths),
            "median_edge_ratio": round(float(np.median(skews)), 4),
        },
        "calibrated_at": now_iso,
    }

    out_json = save_calibration_json(args.out, payload)
    out_yaml = save_calibration_yaml(args.yaml, payload) if args.yaml else None

    print("\n=== Quick-Focal Starter Calibration (Zero-Distortion) ===")
    print(f"  Camera name    : {cam_name}")
    print(f"  Resolution     : {w} x {h} px")
    print(f"  Formula        : f_px = w_px * Z_mm / S_mm = {w_px:.2f} * {known_z_mm:.1f} / {tag_size_mm:.2f} = {f_px:.2f} px")
    print(f"  Estimated FOV  : HFOV = {hfov:.1f} deg,  VFOV = {vfov:.1f} deg,  DFOV = {dfov:.1f} deg")
    print("  Distortion     : [0, 0, 0, 0, 0]  (STARTER ONLY — upgrade via --calibrate-from-2x2 or --calibrate for ~1-2 mm)")
    print(f"  Bumper offset  : {float(args.bumper_offset_mm):.1f} mm")
    print(f"  Saved JSON     : {out_json}")
    if out_yaml is not None:
        print(f"  Saved YAML     : {out_yaml}")
    if float(np.median(skews)) > 1.06:
        print(
            f"\n[WARN] Tag edge ratio was {float(np.median(skews)):.3f} (> 1.06) — "
            "tag looked tilted relative to the camera. Hold it flat & square for best accuracy."
        )
    if dfov > 95.0:
        print(
            f"\n[WARNING] Estimated DFOV = {dfov:.1f} deg looks like a wide-angle / fisheye lens!\n"
            "          Corridor tracking requires the standard ~66 deg OV2640 lens."
        )
    return payload


# ---------------------------------------------------------------------------
# Mode 5: Corridor AprilTag Pose & Distance Verification (--verify-tag)
# ---------------------------------------------------------------------------

def _solve_planar_pose(obj_pts_mm, img_pts_px, K, dist, is_single_square: bool):
    """Solve 6-DOF wall-to-camera pose (rvec, tvec_mm, reproj_rmse_px) robustly."""
    cv2 = _import_cv2()
    np = _import_numpy()

    obj = np.asarray(obj_pts_mm, dtype=np.float64).reshape(-1, 3)
    img = np.asarray(img_pts_px, dtype=np.float64).reshape(-1, 2)

    if is_single_square and len(obj) == 4 and hasattr(cv2, "SOLVEPNP_IPPE_SQUARE"):
        ok, rvec, tvec = cv2.solvePnP(obj, img, K, dist, flags=cv2.SOLVEPNP_IPPE_SQUARE)
    elif hasattr(cv2, "SOLVEPNP_IPPE"):
        ok, rvec, tvec = cv2.solvePnP(obj, img, K, dist, flags=cv2.SOLVEPNP_IPPE)
    else:
        ok, rvec, tvec = cv2.solvePnP(obj, img, K, dist, flags=cv2.SOLVEPNP_ITERATIVE)

    if not ok or float(tvec[2]) <= 0.0:
        ok, rvec, tvec = cv2.solvePnP(obj, img, K, dist, flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok or float(tvec[2]) <= 0.0:
            return None

    if hasattr(cv2, "solvePnPRefineLM"):
        try:
            rvec, tvec = cv2.solvePnPRefineLM(obj, img, K, dist, rvec, tvec)
        except cv2.error:
            pass

    proj, _ = cv2.projectPoints(obj, rvec, tvec, K, dist)
    reproj_err = float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - img) ** 2, axis=1))))

    if not is_single_square and len(obj) >= 12 and reproj_err > 2.5:
        ok_r, rv_r, tv_r, inliers = cv2.solvePnPRansac(
            obj, img, K, dist, reprojectionError=3.0, flags=cv2.SOLVEPNP_ITERATIVE
        )
        if ok_r and inliers is not None and len(inliers) >= 8 and float(tv_r[2]) > 0.0:
            in_idx = inliers.ravel()
            if hasattr(cv2, "solvePnPRefineLM"):
                try:
                    rv_r, tv_r = cv2.solvePnPRefineLM(obj[in_idx], img[in_idx], K, dist, rv_r, tv_r)
                except cv2.error:
                    pass
            proj_r, _ = cv2.projectPoints(obj[in_idx], rv_r, tv_r, K, dist)
            err_r = float(np.sqrt(np.mean(np.sum((proj_r.reshape(-1, 2) - img[in_idx]) ** 2, axis=1))))
            if err_r < reproj_err:
                rvec, tvec, reproj_err = rv_r, tv_r, err_r

    return rvec, tvec, reproj_err


def _pose_to_corridor_metrics(rvec, tvec, bumper_offset_mm: float) -> Dict[str, float]:
    """Convert solvePnP (rvec, tvec_mm) into corridor wall distance Z, lateral X, yaw theta.

    Wall frame: +X right (when facing wall), +Y up, +Z out of wall toward camera.
    Corridor convention (matches hardware/corridor_buggy/README.md):
      - Z_mm       : perpendicular distance from camera lens to wall plane (mm)
      - Z_axis_mm  : distance along camera optical axis to target center (mm)
      - X_mm       : lateral offset (+X = buggy sits right of centerline)
      - yaw_deg    : heading yaw (+theta = camera nose pointed right relative to wall normal)
      - Z_bumper_mm: Z_mm - bumper_offset_mm
    """
    cv2 = _import_cv2()
    R, _ = cv2.Rodrigues(rvec)
    p_cam_wall = (-R.T @ tvec).ravel()
    fwd_wall = R[2, :]

    z_wall = float(p_cam_wall[2])
    z_axis = float(tvec[2])
    x_lat = float(p_cam_wall[0])
    yaw_deg = math.degrees(math.atan2(float(fwd_wall[0]), float(-fwd_wall[2])))
    return {
        "Z_mm": z_wall,
        "Z_axis_mm": z_axis,
        "X_mm": x_lat,
        "yaw_deg": yaw_deg,
        "Z_bumper_mm": z_wall - bumper_offset_mm,
    }


def analyze_corridor_frame(
    frame,
    K,
    dist,
    detect_fn,
    bumper_offset_mm: float = 0.0,
    single_size_mm: float = DEFAULT_SINGLE_SIZE_MM,
    board_tag_mm: float = DEFAULT_BOARD_TAG_MM,
    board_pitch_mm: float = DEFAULT_BOARD_PITCH_MM,
) -> List[Dict[str, object]]:
    """Detect all corridor AprilTag targets in one BGR frame and solve their 6-DOF poses."""
    cv2 = _import_cv2()
    np = _import_numpy()

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    corners_list, ids = detect_fn(gray)
    by_id: Dict[int, object] = {}
    for cid, c in zip(ids, corners_list):
        pts = c.reshape(4, 2).astype(np.float64)
        if cid not in by_id or cv2.contourArea(pts.astype(np.float32)) > cv2.contourArea(
            by_id[cid].astype(np.float32)
        ):
            by_id[cid] = pts

    results: List[Dict[str, object]] = []
    half_pitch = board_pitch_mm / 2.0
    board_centers = (
        (-half_pitch, +half_pitch),
        (+half_pitch, +half_pitch),
        (-half_pitch, -half_pitch),
        (+half_pitch, -half_pitch),
    )

    for end_name, board_ids in (("FRONT", FRONT_BOARD_IDS), ("REAR", REAR_BOARD_IDS)):
        present_obj = []
        present_img = []
        present_ids = []
        tag_widths_px = []
        for tid, (cx_mm, cy_mm) in zip(board_ids, board_centers):
            if tid in by_id:
                present_ids.append(tid)
                present_obj.append(_square_obj_points_mm(cx_mm, cy_mm, board_tag_mm))
                pts = by_id[tid]
                present_img.append(pts)
                edges = [float(np.linalg.norm(pts[(k + 1) % 4] - pts[k])) for k in range(4)]
                tag_widths_px.append(float(np.mean(edges)))
        if present_ids:
            obj_all = np.vstack(present_obj)
            img_all = np.vstack(present_img)
            solved = _solve_planar_pose(
                obj_all, img_all, K, dist, is_single_square=(len(present_ids) == 1)
            )
            if solved is not None:
                rvec, tvec, reproj = solved
                metrics = _pose_to_corridor_metrics(rvec, tvec, bumper_offset_mm)
                results.append(
                    {
                        "end": end_name,
                        "target": f"{end_name}_2x2_board",
                        "ids": present_ids,
                        "tags_locked": len(present_ids),
                        "tag_width_px": float(np.mean(tag_widths_px)),
                        "reproj_rmse_px": reproj,
                        "rvec": rvec,
                        "tvec": tvec,
                        **metrics,
                    }
                )

    for end_name, single_id in (("FRONT", FRONT_SINGLE_ID), ("REAR", REAR_SINGLE_ID)):
        if single_id in by_id:
            pts = by_id[single_id]
            obj = _square_obj_points_mm(0.0, 0.0, single_size_mm)
            solved = _solve_planar_pose(obj, pts, K, dist, is_single_square=True)
            if solved is not None:
                rvec, tvec, reproj = solved
                metrics = _pose_to_corridor_metrics(rvec, tvec, bumper_offset_mm)
                edges = [float(np.linalg.norm(pts[(k + 1) % 4] - pts[k])) for k in range(4)]
                results.append(
                    {
                        "end": end_name,
                        "target": f"{end_name}_136mm_single",
                        "ids": [single_id],
                        "tags_locked": 1,
                        "tag_width_px": float(np.mean(edges)),
                        "reproj_rmse_px": reproj,
                        "rvec": rvec,
                        "tvec": tvec,
                        **metrics,
                    }
                )

    corridor_ids = {FRONT_SINGLE_ID, REAR_SINGLE_ID, *FRONT_BOARD_IDS, *REAR_BOARD_IDS}
    other_ids = sorted(tid for tid in by_id if tid not in corridor_ids)
    if other_ids and not results:
        print(f"      [INFO] Detected non-corridor tag36h11 IDs: {other_ids} (expected FRONT 20/21-24 or REAR 30/31-34)")

    return results


def run_verify_tag(args: argparse.Namespace) -> List[Dict[str, object]]:
    cv2 = _import_cv2()
    calib = load_calibration(args.calib)
    K = calib["camera_matrix"]
    dist = calib["dist_coeffs"]
    calib_res = calib["resolution"]
    bumper_offset_mm = (
        float(args.bumper_offset_mm)
        if args.bumper_offset_mm is not None
        else float(calib.get("bumper_offset_mm", 0.0))
    )
    known_z = float(args.known_distance_mm) if args.known_distance_mm is not None else None

    detect = _make_apriltag_detector()
    is_live, frame_iter = iter_frames(args.source)
    use_gui = is_live and _gui_available(args.no_gui)
    max_frames = int(args.max_frames) if args.max_frames else (0 if is_live else 10_000)

    print(
        f"[VERIFY] Loaded {args.calib} (method={calib['method']}, "
        f"res={calib_res[0]}x{calib_res[1]}, fx={K[0, 0]:.2f}, fy={K[1, 1]:.2f}, "
        f"bumper_offset={bumper_offset_mm:.1f} mm)"
    )
    if calib.get("method") == "quick_focal_zero_distortion":
        print("         Note: Using zero-distortion quick-focal calibration (expect ~1-2 cm accuracy).")

    all_records: List[Dict[str, object]] = []
    warned_res = False
    win_name = "ESP32-CAM AprilTag Distance Verification"
    frame_count = 0

    try:
        for label, frame in frame_iter:
            frame_count += 1
            h, w = frame.shape[:2]
            if not warned_res and calib_res[0] > 0 and (w != calib_res[0] or h != calib_res[1]):
                print(
                    f"[WARNING] RESOLUTION MISMATCH! Frame is {w}x{h} px, "
                    f"but calibration {args.calib} is {calib_res[0]}x{calib_res[1]} px!\n"
                    "          Lock your ESP32-CAM stream resolution to match calibration, "
                    "or recalibrate at this resolution."
                )
                warned_res = True

            dets = analyze_corridor_frame(
                frame=frame,
                K=K,
                dist=dist,
                detect_fn=detect,
                bumper_offset_mm=bumper_offset_mm,
                single_size_mm=float(args.single_size_mm),
                board_tag_mm=float(args.board_tag_mm),
                board_pitch_mm=float(args.board_pitch_mm),
            )

            if not dets:
                if not is_live:
                    print(f"[{Path(label).name}] No corridor AprilTags detected (FRONT 20/21-24 or REAR 30/31-34).")
            else:
                for d in dets:
                    err_str = ""
                    err_mm = None
                    err_pct = None
                    if known_z is not None and known_z > 0:
                        err_mm = d["Z_mm"] - known_z
                        err_pct = 100.0 * err_mm / known_z
                        tag_ok = "PASS" if abs(err_mm) <= 10.0 else "CHECK"
                        err_str = f" | err = {err_mm:+.1f} mm ({err_pct:+.2f}%) [{tag_ok}]"

                    ids_txt = ",".join(str(x) for x in d["ids"])
                    print(
                        f"[{Path(label).name}] {d['target']:17s} (IDs={ids_txt:11s}, {d['tag_width_px']:5.1f} px): "
                        f"Z = {d['Z_mm']:7.1f} mm | Z_bumper = {d['Z_bumper_mm']:7.1f} mm | "
                        f"X = {d['X_mm']:+6.1f} mm | yaw = {d['yaw_deg']:+5.1f} deg | "
                        f"reproj = {d['reproj_rmse_px']:.2f} px{err_str}"
                    )
                    rec = {
                        "source": label,
                        "end": d["end"],
                        "target": d["target"],
                        "ids": d["ids"],
                        "tags_locked": d["tags_locked"],
                        "tag_width_px": round(float(d["tag_width_px"]), 2),
                        "Z_mm": round(float(d["Z_mm"]), 3),
                        "Z_axis_mm": round(float(d["Z_axis_mm"]), 3),
                        "Z_bumper_mm": round(float(d["Z_bumper_mm"]), 3),
                        "X_mm": round(float(d["X_mm"]), 3),
                        "yaw_deg": round(float(d["yaw_deg"]), 3),
                        "reproj_rmse_px": round(float(d["reproj_rmse_px"]), 4),
                    }
                    if err_mm is not None and err_pct is not None:
                        rec["known_distance_mm"] = known_z
                        rec["error_mm"] = round(float(err_mm), 3)
                        rec["error_pct"] = round(float(err_pct), 4)
                    all_records.append(rec)

            if use_gui:
                vis = frame.copy()
                for d in dets:
                    try:
                        cv2.drawFrameAxes(vis, K, dist, d["rvec"], d["tvec"], 60.0, 2)
                    except Exception:
                        pass
                cv2.rectangle(vis, (0, 0), (w, 28 + 20 * max(1, len(dets))), (15, 23, 42), -1)
                cv2.putText(
                    vis,
                    f"Verify ({w}x{h})  bumper={bumper_offset_mm:.0f}mm  q=quit",
                    (8, 18),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.48,
                    (226, 232, 240),
                    1,
                    cv2.LINE_AA,
                )
                for row_i, d in enumerate(dets):
                    line = (
                        f"{d['target']}: Z={d['Z_mm']:.0f}mm  Z_bmp={d['Z_bumper_mm']:.0f}mm  "
                        f"X={d['X_mm']:+.0f}mm  yaw={d['yaw_deg']:+.1f}deg"
                    )
                    if known_z is not None:
                        line += f"  err={d['Z_mm'] - known_z:+.1f}mm"
                    cv2.putText(
                        vis,
                        line,
                        (8, 38 + 20 * row_i),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.46,
                        (74, 222, 128),
                        1,
                        cv2.LINE_AA,
                    )
                try:
                    cv2.imshow(win_name, vis)
                    if (cv2.waitKey(1) & 0xFF) == ord("q"):
                        break
                except cv2.error:
                    use_gui = False

            if max_frames > 0 and frame_count >= max_frames:
                break
    except KeyboardInterrupt:
        pass
    finally:
        if use_gui:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(all_records, indent=2) + "\n", encoding="utf-8")
        print(f"[OK] Wrote verification JSON to {out_p}")

    return all_records


# ---------------------------------------------------------------------------
# CLI Argument Parsing
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="calibrate_esp32cam.py",
        description=(
            "Turnkey Front & Rear ESP32-CAM (OV2640) calibration & AprilTag distance "
            "verification script — no datasheet focal length required."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--make-checkerboard",
        metavar="OUT_PDF",
        help="Generate pure-vector true-scale A4 9x6 (10x7 x 25.0 mm) checkerboard PDF.",
    )
    mode.add_argument(
        "--calibrate",
        action="store_true",
        help="Run full OpenCV checkerboard camera calibration (recommended, ~1-2 mm accuracy).",
    )
    mode.add_argument(
        "--calibrate-from-2x2",
        action="store_true",
        help=(
            "Zero-reprint full OpenCV calibration using already-printed Page 3 (FRONT 21-24) "
            "or Page 5 (REAR 31-34) rigid 2x2 x 56.0 mm AprilTag board (16 exact corners)."
        ),
    )
    mode.add_argument(
        "--quick-focal",
        action="store_true",
        help="Run 30-second zero-checkerboard quick starter calibration from a tape-measured AprilTag.",
    )
    mode.add_argument(
        "--verify-tag",
        action="store_true",
        help="Verify corridor AprilTag distance Z, bumper clearance, lateral X, and yaw theta.",
    )

    # Shared I/O arguments
    p.add_argument(
        "--source",
        help="MJPEG URL (http://<ip>:81/stream or /capture), folder/glob of JPEGs, image file, or webcam index (0).",
    )
    p.add_argument(
        "--out",
        help="Output calibration JSON path (e.g., cam_front.json or cam_rear.json).",
    )
    p.add_argument(
        "--yaml",
        help="Optional additional OpenCV FileStorage YAML output path (e.g., cam_front.yaml).",
    )
    p.add_argument(
        "--calib",
        help="Calibration JSON or OpenCV YAML file for --verify-tag.",
    )
    p.add_argument(
        "--camera-name",
        help="Optional friendly name saved into calibration JSON (defaults to --out filename stem).",
    )

    # Checkerboard parameters
    p.add_argument("--cols", type=int, default=9, help="Checkerboard inner-corner columns (default: 9).")
    p.add_argument("--rows", type=int, default=6, help="Checkerboard inner-corner rows (default: 6).")
    p.add_argument(
        "--square-mm",
        type=float,
        default=25.0,
        help="Measured physical checkerboard square size in mm (default: 25.0).",
    )
    p.add_argument(
        "--orientation",
        choices=("landscape", "portrait", "auto"),
        default="landscape",
        help="A4 orientation for --make-checkerboard (default: landscape).",
    )

    # 2x2 board calibration parameters
    p.add_argument(
        "--board",
        choices=("auto", "front", "rear"),
        default="auto",
        help="Which printed 2x2 board to use in --calibrate-from-2x2: front (IDs 21-24), rear (31-34), or auto (default).",
    )
    p.add_argument(
        "--min-tags",
        type=int,
        default=4,
        help="Minimum visible tags (2-4) per view in --calibrate-from-2x2 (default: 4 = all 16 corners).",
    )

    # Capture / calibration tuning
    p.add_argument(
        "--bumper-offset-mm",
        type=float,
        default=None,
        help="Horizontal distance (mm) from camera lens front to buggy bumper edge (default: 0 for calibration; uses calib value for --verify-tag).",
    )
    p.add_argument(
        "--target-frames",
        type=int,
        default=20,
        help="Target diverse views for live --calibrate / --calibrate-from-2x2 (default: 20).",
    )
    p.add_argument(
        "--min-frames",
        type=int,
        default=8,
        help="Minimum valid views required for --calibrate / --calibrate-from-2x2 (default: 8).",
    )
    p.add_argument(
        "--cooldown-sec",
        type=float,
        default=1.0,
        help="Minimum seconds between live auto-captures (default: 1.0).",
    )
    p.add_argument(
        "--min-shift-px",
        type=float,
        default=25.0,
        help="Minimum mean corner/centroid shift (px) before live auto-capture snaps another view (default: 25.0).",
    )
    p.add_argument(
        "--auto-capture",
        action="store_true",
        help="Automatically snap live calibration views whenever the target moves enough.",
    )
    p.add_argument(
        "--save-frames",
        help="Optional folder to save captured live calibration JPEGs.",
    )
    p.add_argument(
        "--no-gui",
        action="store_true",
        help="Disable OpenCV preview windows (headless terminal mode).",
    )

    # Quick-focal & verification parameters
    p.add_argument(
        "--known-distance-mm",
        type=float,
        default=None,
        help="Tape-measured perpendicular distance from camera lens to tag wall in mm.",
    )
    p.add_argument(
        "--tag-size-mm",
        type=float,
        default=None,
        help=(
            f"Physical black-square width in mm (default: {DEFAULT_SINGLE_SIZE_MM} for --quick-focal, "
            f"{DEFAULT_BOARD_TAG_MM} for --calibrate-from-2x2)."
        ),
    )
    p.add_argument(
        "--tag-id",
        type=int,
        default=None,
        help="Specific tag36h11 ID for --quick-focal (e.g. 20 for FRONT, 30 for REAR; default: auto).",
    )
    p.add_argument(
        "--frames",
        type=int,
        default=5,
        help="Number of live frames to average in --quick-focal (default: 5).",
    )
    p.add_argument(
        "--single-size-mm",
        type=float,
        default=DEFAULT_SINGLE_SIZE_MM,
        help=f"Measured black width of the giant single corridor tag in mm (default: {DEFAULT_SINGLE_SIZE_MM}).",
    )
    p.add_argument(
        "--board-tag-mm",
        type=float,
        default=DEFAULT_BOARD_TAG_MM,
        help=f"Measured black width of each tag on the 2x2 corridor board in mm (default: {DEFAULT_BOARD_TAG_MM}).",
    )
    p.add_argument(
        "--board-pitch-mm",
        "--pitch-mm",
        dest="board_pitch_mm",
        type=float,
        default=DEFAULT_BOARD_PITCH_MM,
        help=f"Measured center-to-center pitch of the 2x2 corridor board in mm (default: {DEFAULT_BOARD_PITCH_MM}).",
    )
    p.add_argument(
        "--max-frames",
        type=int,
        default=0,
        help="Optional frame cap for --verify-tag on live streams (0 = run until quit).",
    )
    p.add_argument(
        "--json-out",
        help="Optional path to save structured --verify-tag measurements as JSON.",
    )
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.make_checkerboard:
        make_checkerboard_pdf(
            out_path=args.make_checkerboard,
            cols=args.cols,
            rows=args.rows,
            square_mm=args.square_mm,
            orientation=args.orientation,
        )
        return 0

    if args.calibrate:
        if not args.source or not args.out:
            parser.error("--calibrate requires --source and --out.")
        if args.bumper_offset_mm is None:
            args.bumper_offset_mm = 0.0
        run_calibrate(args)
        return 0

    if args.calibrate_from_2x2:
        if not args.source or not args.out:
            parser.error("--calibrate-from-2x2 requires --source and --out.")
        if args.bumper_offset_mm is None:
            args.bumper_offset_mm = 0.0
        if args.tag_size_mm is not None:
            args.board_tag_mm = args.tag_size_mm
        run_calibrate_from_2x2(args)
        return 0

    if args.quick_focal:
        if not args.source or not args.out or args.known_distance_mm is None:
            parser.error("--quick-focal requires --source, --known-distance-mm, and --out.")
        if args.bumper_offset_mm is None:
            args.bumper_offset_mm = 0.0
        if args.tag_size_mm is None:
            args.tag_size_mm = DEFAULT_SINGLE_SIZE_MM
        run_quick_focal(args)
        return 0

    if args.verify_tag:
        if not args.calib or not args.source:
            parser.error("--verify-tag requires --calib and --source.")
        run_verify_tag(args)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
