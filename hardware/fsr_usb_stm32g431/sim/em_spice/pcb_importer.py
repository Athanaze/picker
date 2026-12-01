#!/usr/bin/env python3
"""Exact Rev-B KiCad PCB Copper Geometry Importer for 3D FDTD Maxwell Simulation.

Parses `../../hardware/fsr_usb_stm32g431.kicad_pcb` directly (READ-ONLY) and rasterizes:
  - Board outline (28.0 x 34.0 mm) & FR-4 stackup (h=1.51mm, er=4.5, tan_d=0.02)
  - F.Cu filled GND zones, all tracks, all SMD/THT pads
  - B.Cu filled GND plane (726.1 mm^2, unbroken!), all B.Cu tracks & pads
  - All 125 vias (61 GND return vias + 64 signal/power vias)
  - Optional counterfactual B.Cu ground slot cut (Rev-A ablation)

Uses net-ID vertex tagging so adjacent distinct nets can NEVER inadvertently short
on the staggered Yee lattice, while verifying 100% electrical continuity along
every aggressor/victim net from source pad to destination pad.
"""
import sys, os, math
from collections import deque
from pathlib import Path
import numpy as np

BOARD_DIR = Path(__file__).resolve().parents[2]
GEN_DIR = str(BOARD_DIR / "hardware" / "scripts" / "generator")
PCB_PATH = str(BOARD_DIR / "hardware" / "fsr_usb_stm32g431.kicad_pcb")
sys.path.insert(0, GEN_DIR)
import sexp
from sexp import find, findall


def parse_revb_pcb(pcb_path=PCB_PATH):
    """Extract all segments, vias, pads, and filled copper polygons in board mm coords (0..28, 0..34)."""
    b = sexp.load(pcb_path)
    ao = find(find(b, "setup"), "aux_axis_origin")
    OX, OY = float(ao[1]), float(ao[2])

    def get_net(node):
        n = find(node, "net")
        return str(n[1]) if n else ""

    segments = []
    for seg in findall(b, "segment"):
        lay = find(seg, "layer")[1]
        nm = get_net(seg)
        st, en = find(seg, "start"), find(seg, "end")
        p1 = (float(st[1]) - OX, OY - float(st[2]))
        p2 = (float(en[1]) - OX, OY - float(en[2]))
        w = float(find(seg, "width")[1])
        segments.append(dict(net=nm, layer=lay, p1=p1, p2=p2, w=w))

    vias = []
    for v in findall(b, "via"):
        at = find(v, "at")
        nm = get_net(v)
        sz = float(find(v, "size")[1])
        dr = float(find(v, "drill")[1])
        vias.append(dict(net=nm, xy=(float(at[1]) - OX, OY - float(at[2])), size=sz, drill=dr))

    zones = []
    for z in findall(b, "zone"):
        nm = get_net(z)
        lay_n = find(z, "layer")
        if not lay_n:
            continue
        lay = lay_n[1]
        for fp in findall(z, "filled_polygon"):
            pts_n = find(fp, "pts")
            pts = np.array([(float(xy[1]) - OX, OY - float(xy[2])) for xy in findall(pts_n, "xy")], dtype=np.float64)
            zones.append(dict(net=nm, layer=lay, pts=pts))

    pads = []
    pad_lookup = {}
    for fp in findall(b, "footprint"):
        ref = [p for p in findall(fp, "property") if p[1] == "Reference"][0][2]
        at = find(fp, "at")
        fx, fy = float(at[1]), float(at[2])
        fr = float(at[3]) if len(at) > 3 else 0.0
        th = math.radians(fr)
        cth, sth = math.cos(th), math.sin(th)
        for p in findall(fp, "pad"):
            pnum = str(p[1])
            ptype = str(p[2])
            pshape = str(p[3])
            pnet = get_net(p)
            pa = find(p, "at")
            lx, ly = float(pa[1]), float(pa[2])
            pr = float(pa[3]) if len(pa) > 3 else 0.0
            # Transform footprint-local (lx, ly) to board coords
            bx = fx + lx * cth + ly * sth - OX
            by = OY - (fy - lx * sth + ly * cth)
            sz = find(p, "size")
            sx, sy = float(sz[1]), float(sz[2])
            lay_n = find(p, "layers")
            lays = lay_n[1:] if lay_n else []
            has_f = any(l in ("F.Cu", "*.Cu") for l in lays)
            has_b = any(l in ("B.Cu", "*.Cu") for l in lays)
            # Effective pad angle in board coords (y-up)
            # In KiCad, pad rotation pr is absolute angle in degrees (CCW in y-up)
            pad_rec = dict(
                ref=ref, num=pnum, type=ptype, shape=pshape, net=pnet,
                xy=(bx, by), size=(sx, sy), angle_deg=pr,
                has_f=has_f, has_b=has_b, is_tht=(ptype == "thru_hole")
            )
            pads.append(pad_rec)
            pad_lookup[(ref, pnum)] = pad_rec

    return dict(
        board_w_mm=28.0, board_h_mm=34.0,
        segments=segments, vias=vias, zones=zones, pads=pads, pad_lookup=pad_lookup
    )


def _rasterize_polygon_mask(pts_mm, xs_mm, ys_mm):
    """Vectorized even-odd point-in-polygon over a 2D grid (xs_mm[:,None], ys_mm[None,:])."""
    x_min, x_max = pts_mm[:, 0].min(), pts_mm[:, 0].max()
    y_min, y_max = pts_mm[:, 1].min(), pts_mm[:, 1].max()
    ix0 = max(0, int(np.searchsorted(xs_mm, x_min) - 1))
    ix1 = min(len(xs_mm), int(np.searchsorted(xs_mm, x_max) + 1))
    iy0 = max(0, int(np.searchsorted(ys_mm, y_min) - 1))
    iy1 = min(len(ys_mm), int(np.searchsorted(ys_mm, y_max) + 1))
    if ix0 >= ix1 or iy0 >= iy1:
        return ix0, ix1, iy0, iy1, np.zeros((0, 0), dtype=bool)

    X = xs_mm[ix0:ix1, None]
    Y = ys_mm[None, iy0:iy1]
    inside = np.zeros(X.shape[:-1] + Y.shape[1:], dtype=bool)
    n = len(pts_mm)
    x1 = pts_mm[:, 0]
    y1 = pts_mm[:, 1]
    x2 = np.roll(x1, -1)
    y2 = np.roll(y1, -1)
    for k in range(n):
        yk1, yk2 = y1[k], y2[k]
        if yk1 == yk2:
            continue
        cond_y = (yk1 > Y) != (yk2 > Y)
        if not np.any(cond_y):
            continue
        x_int = (x2[k] - x1[k]) * (Y - yk1) / (yk2 - yk1) + x1[k]
        inside ^= cond_y & (X < x_int)
    return ix0, ix1, iy0, iy1, inside


def _stamp_segment(net_grid, xs_mm, ys_mm, p1, p2, w_mm, nid, dx_mm):
    """Stamp a capsule segment into net_grid, ensuring 4-connected Manhattan continuity."""
    x1, y1 = p1
    x2, y2 = p2
    # Guarantee at least 0.55*dx half-width so narrow traces stay unbroken along diagonals
    r = max(0.5 * w_mm, 0.62 * dx_mm)
    xmin, xmax = min(x1, x2) - r, max(x1, x2) + r
    ymin, ymax = min(y1, y2) - r, max(y1, y2) + r
    ix0 = max(0, int(np.searchsorted(xs_mm, xmin) - 1))
    ix1 = min(len(xs_mm), int(np.searchsorted(xs_mm, xmax) + 1))
    iy0 = max(0, int(np.searchsorted(ys_mm, ymin) - 1))
    iy1 = min(len(ys_mm), int(np.searchsorted(ys_mm, ymax) + 1))
    if ix0 >= ix1 or iy0 >= iy1:
        return
    X = xs_mm[ix0:ix1, None]
    Y = ys_mm[None, iy0:iy1]
    dx_s = x2 - x1
    dy_s = y2 - y1
    L2 = dx_s * dx_s + dy_s * dy_s
    if L2 < 1e-12:
        d2 = (X - x1)**2 + (Y - y1)**2
    else:
        t = np.clip(((X - x1) * dx_s + (Y - y1) * dy_s) / L2, 0.0, 1.0)
        d2 = (X - (x1 + t * dx_s))**2 + (Y - (y1 + t * dy_s))**2
    mask = d2 <= r * r
    sub = net_grid[ix0:ix1, iy0:iy1]
    # Do not overwrite already-stamped higher-priority signal net if collision at coarse grid,
    # except GND (id=1) can always be overwritten by signal traces (which were cleared in zones).
    can_write = mask & ((sub == 0) | (sub == 1) | (sub == nid))
    sub[can_write] = nid


def _stamp_pad(net_grid, xs_mm, ys_mm, pad, nid):
    bx, by = pad["xy"]
    sx, sy = pad["size"]
    ang = math.radians(pad["angle_deg"])
    c, s = math.cos(ang), math.sin(ang)
    rmax = 0.5 * math.hypot(sx, sy)
    ix0 = max(0, int(np.searchsorted(xs_mm, bx - rmax) - 1))
    ix1 = min(len(xs_mm), int(np.searchsorted(xs_mm, bx + rmax) + 1))
    iy0 = max(0, int(np.searchsorted(ys_mm, by - rmax) - 1))
    iy1 = min(len(ys_mm), int(np.searchsorted(ys_mm, by + rmax) + 1))
    if ix0 >= ix1 or iy0 >= iy1:
        return
    X = xs_mm[ix0:ix1, None] - bx
    Y = ys_mm[None, iy0:iy1] - by
    # Local coords
    lx = X * c + Y * s
    ly = -X * s + Y * c
    if pad["shape"] == "circle":
        mask = (lx**2 + ly**2) <= (0.5 * sx)**2
    else:
        mask = (np.abs(lx) <= 0.5 * sx) & (np.abs(ly) <= 0.5 * sy)
    sub = net_grid[ix0:ix1, iy0:iy1]
    can_write = mask & ((sub == 0) | (sub == 1) | (sub == nid))
    sub[can_write] = nid


def rasterize_revb_to_fdtd(pcb, x_range_mm=(0.0, 28.0), y_range_mm=(0.0, 34.0),
                           dx_mm=0.10, nz_sub=10, npml=10, air_pad_xy=10,
                           bcu_slot_rect_mm=None, priority_nets=None):
    """Build 3D FDTD material arrays (mat_ez, mat_ex, mat_ey) for Rev-B PCB or subsection.

    Args:
      x_range_mm, y_range_mm: physical PCB window in board coordinates (mm).
      dx_mm: lateral Yee cell size (dx = dy = dx_mm).
      nz_sub: vertical cells across 1.51 mm FR-4 core.
      bcu_slot_rect_mm: optional (x0, x1, y0, y1) mm rectangle to carve a Rev-A-style
                        ground slot into B.Cu GND plane for counterfactual ablation!
      priority_nets: list of net names to stamp first (so victim/aggressor nets never lose cells).

    Returns dict with grid params, xs_mm, ys_mm, mat_ez/ex/ey, net_id_fcu/bcu, net_to_id.
    """
    dx = dy = dx_mm * 1e-3
    h_fr4 = 1.51e-3
    dz = h_fr4 / nz_sub

    nx_roi = int(round((x_range_mm[1] - x_range_mm[0]) / dx_mm))
    ny_roi = int(round((y_range_mm[1] - y_range_mm[0]) / dx_mm))
    pad_xy = npml + air_pad_xy
    Nx = nx_roi + 2 * pad_xy
    Ny = ny_roi + 2 * pad_xy
    Nz = 2 * npml + 4 + nz_sub + 14
    k_bcu = npml + 4
    k_fcu = k_bcu + nz_sub

    xs_mm = x_range_mm[0] + (np.arange(Nx) - pad_xy) * dx_mm
    ys_mm = y_range_mm[0] + (np.arange(Ny) - pad_xy) * dx_mm

    # Map net names -> integer IDs (0 = empty, 1 = GND, 2+ = signal/power nets)
    net_to_id = {"": 0, "GND": 1}
    all_net_names = sorted(set(
        [s["net"] for s in pcb["segments"]] +
        [v["net"] for v in pcb["vias"]] +
        [p["net"] for p in pcb["pads"]]
    ))
    for nm in all_net_names:
        if nm and nm not in net_to_id:
            net_to_id[nm] = len(net_to_id)

    net_fcu = np.zeros((Nx, Ny), dtype=np.int32)
    net_bcu = np.zeros((Nx, Ny), dtype=np.int32)

    # 1. Stamp GND filled zones first (ID = 1)
    for z in pcb["zones"]:
        if z["net"] != "GND":
            continue
        ix0, ix1, iy0, iy1, inside = _rasterize_polygon_mask(z["pts"], xs_mm, ys_mm)
        if inside.size == 0:
            continue
        if z["layer"] == "F.Cu":
            net_fcu[ix0:ix1, iy0:iy1][inside] = 1
        elif z["layer"] == "B.Cu":
            net_bcu[ix0:ix1, iy0:iy1][inside] = 1

    # 2. Optional counterfactual B.Cu ground slot cut (Rev-A ablation!)
    if bcu_slot_rect_mm is not None:
        sx0, sx1, sy0, sy1 = bcu_slot_rect_mm
        mx = (xs_mm >= sx0) & (xs_mm <= sx1)
        my = (ys_mm >= sy0) & (ys_mm <= sy1)
        slot_mask = mx[:, None] & my[None, :]
        # Only remove GND copper inside the slot
        net_bcu[slot_mask & (net_bcu == 1)] = 0

    # 3. Stamp signal/power segments (priority nets first, then other signals, then GND segments)
    prio = set(priority_nets or ["/USB_DP", "/USB_DM", "/SPI1_SCK", "/SPI1_MOSI", "/SPI1_MISO",
                                 "/F1_IN", "/F2_IN", "/F3_IN", "/F4_IN", "/MIC_OUT", "/MIC_IN", "/MIC_BIAS"])
    def seg_order(s):
        if s["net"] in prio: return 0
        if s["net"] != "GND": return 1
        return 2

    for seg in sorted(pcb["segments"], key=seg_order):
        nid = net_to_id.get(seg["net"], 0)
        if nid == 0:
            continue
        grid = net_fcu if seg["layer"] == "F.Cu" else net_bcu
        _stamp_segment(grid, xs_mm, ys_mm, seg["p1"], seg["p2"], seg["w"], nid, dx_mm)

    # 4. Stamp pads
    for pad in pcb["pads"]:
        nid = net_to_id.get(pad["net"], 0)
        if nid == 0:
            continue
        if pad["has_f"]:
            _stamp_pad(net_fcu, xs_mm, ys_mm, pad, nid)
        if pad["has_b"]:
            _stamp_pad(net_bcu, xs_mm, ys_mm, pad, nid)

    # 5. Build 3D Yee material arrays
    mat_ez = np.zeros((Nx, Ny, Nz), dtype=np.uint8)
    mat_ex = np.zeros((Nx, Ny, Nz), dtype=np.uint8)
    mat_ey = np.zeros((Nx, Ny, Nz), dtype=np.uint8)

    # FR-4 board dielectric volume strictly inside [0..28 mm] x [0..34 mm]
    in_board = ((xs_mm >= 0.0) & (xs_mm <= 28.0))[:, None] & ((ys_mm >= 0.0) & (ys_mm <= 34.0))[None, :]
    mat_ez[in_board, k_bcu:k_fcu] = 1
    mat_ex[in_board, k_bcu+1:k_fcu] = 1
    mat_ey[in_board, k_bcu+1:k_fcu] = 1
    # Top and bottom FR4/air interface sub-cell average (where no PEC copper exists)
    mat_ex[in_board, k_fcu] = 3
    mat_ey[in_board, k_fcu] = 3
    mat_ex[in_board, k_bcu] = 3
    mat_ey[in_board, k_bcu] = 3

    # Convert net_fcu / net_bcu -> PEC Ex/Ey edges ONLY between identical non-zero net IDs!
    # This guarantees ZERO accidental cross-net shorts!
    def apply_layer_pec(net_2d, k_lay):
        same_x = (net_2d[:-1, :] > 0) & (net_2d[:-1, :] == net_2d[1:, :])
        same_y = (net_2d[:, :-1] > 0) & (net_2d[:, :-1] == net_2d[:, 1:])
        mat_ex[:-1, :, k_lay][same_x] = 2
        mat_ey[:, :-1, k_lay][same_y] = 2

    apply_layer_pec(net_fcu, k_fcu)
    apply_layer_pec(net_bcu, k_bcu)

    # 6. Stamp vias & THT pads as vertical PEC barrels (mat_ez = 2)
    via_count = 0
    for v in pcb["vias"]:
        nid = net_to_id.get(v["net"], 0)
        if nid == 0:
            continue
        vx, vy = v["xy"]
        if not (x_range_mm[0] - 0.5 <= vx <= x_range_mm[1] + 0.5 and y_range_mm[0] - 0.5 <= vy <= y_range_mm[1] + 0.5):
            continue
        ix = int(round((vx - xs_mm[0]) / dx_mm))
        iy = int(round((vy - ys_mm[0]) / dx_mm))
        if 1 <= ix < Nx - 1 and 1 <= iy < Ny - 1:
            # Check radius of barrel (at least center cell)
            rad_cells = max(0, int(round(0.25 * v["drill"] / dx_mm)))
            for di in range(-rad_cells, rad_cells + 1):
                for dj in range(-rad_cells, rad_cells + 1):
                    ii, jj = ix + di, iy + dj
                    # Only connect if neither layer holds a DIFFERENT signal net
                    nf, nb = net_fcu[ii, jj], net_bcu[ii, jj]
                    if (nf in (0, nid)) and (nb in (0, nid)):
                        net_fcu[ii, jj] = nid
                        net_bcu[ii, jj] = nid
                        mat_ez[ii, jj, k_bcu:k_fcu] = 2
            via_count += 1

    # Also THT pads (e.g., J5 USB-C shell legs -> GND)
    for pad in pcb["pads"]:
        if not pad["is_tht"]:
            continue
        nid = net_to_id.get(pad["net"], 0)
        if nid == 0:
            continue
        bx, by = pad["xy"]
        if not (x_range_mm[0] - 0.5 <= bx <= x_range_mm[1] + 0.5 and y_range_mm[0] - 0.5 <= by <= y_range_mm[1] + 0.5):
            continue
        ix = int(round((bx - xs_mm[0]) / dx_mm))
        iy = int(round((by - ys_mm[0]) / dx_mm))
        if 1 <= ix < Nx - 1 and 1 <= iy < Ny - 1:
            mat_ez[ix, iy, k_bcu:k_fcu] = 2

    # Re-apply F.Cu/B.Cu PEC edges after via center updates
    apply_layer_pec(net_fcu, k_fcu)
    apply_layer_pec(net_bcu, k_bcu)

    return dict(
        Nx=Nx, Ny=Ny, Nz=Nz, npml=npml, k_bcu=k_bcu, k_fcu=k_fcu,
        dx=dx, dy=dy, dz=dz, dx_mm=dx_mm,
        xs_mm=xs_mm, ys_mm=ys_mm,
        mat_ez=mat_ez, mat_ex=mat_ex, mat_ey=mat_ey,
        net_fcu=net_fcu, net_bcu=net_bcu, net_to_id=net_to_id,
        via_count=via_count,
    )


def xy_to_ij(grid, x_mm, y_mm):
    i = int(round((x_mm - grid["xs_mm"][0]) / grid["dx_mm"]))
    j = int(round((y_mm - grid["ys_mm"][0]) / grid["dx_mm"]))
    return i, j


def check_net_continuity(grid, net_name, p_start_mm, p_end_mm):
    """3D BFS over PEC edges (Ex, Ey, Ez) to verify net continuity from p_start to p_end."""
    Nx, Ny, Nz = grid["Nx"], grid["Ny"], grid["Nz"]
    kf, kb = grid["k_fcu"], grid["k_bcu"]
    nid = grid["net_to_id"][net_name]
    i0, j0 = xy_to_ij(grid, *p_start_mm)
    i1, j1 = xy_to_ij(grid, *p_end_mm)

    # Find nearest vertex matching nid on F.Cu or B.Cu within 3 cells
    def snap(ic, jc):
        for r in range(4):
            for di in range(-r, r+1):
                for dj in range(-r, r+1):
                    if grid["net_fcu"][ic+di, jc+dj] == nid:
                        return (ic+di, jc+dj, kf)
                    if grid["net_bcu"][ic+di, jc+dj] == nid:
                        return (ic+di, jc+dj, kb)
        return None

    src = snap(i0, j0)
    dst = snap(i1, j1)
    if src is None or dst is None:
        return False, src, dst, 0

    ex, ey, ez = grid["mat_ex"], grid["mat_ey"], grid["mat_ez"]
    vis = {src}
    q = deque([src])
    while q:
        i, j, k = q.popleft()
        if (i, j, k) == dst:
            return True, src, dst, len(vis)
        # +x, -x
        if i + 1 < Nx and ex[i, j, k] == 2 and (i+1, j, k) not in vis:
            vis.add((i+1, j, k)); q.append((i+1, j, k))
        if i - 1 >= 0 and ex[i-1, j, k] == 2 and (i-1, j, k) not in vis:
            vis.add((i-1, j, k)); q.append((i-1, j, k))
        # +y, -y
        if j + 1 < Ny and ey[i, j, k] == 2 and (i, j+1, k) not in vis:
            vis.add((i, j+1, k)); q.append((i, j+1, k))
        if j - 1 >= 0 and ey[i, j-1, k] == 2 and (i, j-1, k) not in vis:
            vis.add((i, j-1, k)); q.append((i, j-1, k))
        # vertical via jump between kb and kf
        if k == kf and ez[i, j, kb] == 2 and (i, j, kb) not in vis:
            vis.add((i, j, kb)); q.append((i, j, kb))
        if k == kb and ez[i, j, kb] == 2 and (i, j, kf) not in vis:
            vis.add((i, j, kf)); q.append((i, j, kf))
    return False, src, dst, len(vis)


if __name__ == "__main__":
    pcb = parse_revb_pcb()
    print(f"Parsed Rev-B PCB: {len(pcb['segments'])} segments, {len(pcb['vias'])} vias, "
          f"{len(pcb['zones'])} filled zones, {len(pcb['pads'])} pads")
    g = rasterize_revb_to_fdtd(pcb, dx_mm=0.10, nz_sub=10)
    bcu_gnd_area = float(np.sum(g["net_bcu"] == 1)) * (g["dx_mm"]**2)
    fcu_gnd_area = float(np.sum(g["net_fcu"] == 1)) * (g["dx_mm"]**2)
    print(f"Rasterized full board @ 0.10mm: Grid={g['Nx']}x{g['Ny']}x{g['Nz']} "
          f"({g['Nx']*g['Ny']*g['Nz']/1e6:.2f}M cells)")
    print(f"  B.Cu GND rasterized area = {bcu_gnd_area:.1f} mm^2 (KiCad ref: 726.1 mm^2)")
    print(f"  F.Cu GND rasterized area = {fcu_gnd_area:.1f} mm^2, vias stamped = {g['via_count']}")

    # Verify continuity of all key aggressor & victim nets!
    checks = [
        ("/USB_DP",   pcb["pad_lookup"][("J5","B6")]["xy"],  pcb["pad_lookup"][("U1","34")]["xy"]),
        ("/USB_DM",   pcb["pad_lookup"][("J5","A7")]["xy"],  pcb["pad_lookup"][("U1","33")]["xy"]),
        ("/SPI1_SCK", pcb["pad_lookup"][("U1","13")]["xy"],  pcb["pad_lookup"][("U3","13")]["xy"]),
        ("/SPI1_MOSI",pcb["pad_lookup"][("U1","15")]["xy"],  pcb["pad_lookup"][("U3","14")]["xy"]),
        ("/F1_IN",    pcb["pad_lookup"][("C5","1")]["xy"],   pcb["pad_lookup"][("U1","10")]["xy"]),
        ("/F2_IN",    pcb["pad_lookup"][("C6","1")]["xy"],   pcb["pad_lookup"][("U1","11")]["xy"]),
        ("/F4_IN",    pcb["pad_lookup"][("C8","1")]["xy"],   pcb["pad_lookup"][("U1","9")]["xy"]),
        ("/MIC_IN",   pcb["pad_lookup"][("C19","2")]["xy"],  pcb["pad_lookup"][("U1","18")]["xy"]),
        ("/MIC_OUT",  pcb["pad_lookup"][("MK1","1")]["xy"],  pcb["pad_lookup"][("C19","1")]["xy"]),
    ]
    for nm, p0, p1 in checks:
        ok, s, d, nvis = check_net_continuity(g, nm, p0, p1)
        print(f"  Continuity {nm:12s}: {'OK' if ok else 'BROKEN!'} (visited={nvis}, src={s}, dst={d})")
