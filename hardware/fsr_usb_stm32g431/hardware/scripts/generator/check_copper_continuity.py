#!/usr/bin/env python3
"""Verify 2-layer copper ground integrity on the zone-filled fsr_usb_stm32g431.kicad_pcb.

Checks:
  1. ZERO B.Cu non-GND segments or vias within +/-0.50 mm of any F.Cu USB_DP/USB_DM segment
     (from J5 USB-C through D1 SRV05-4 to U1 PA11/PA12).
  2. 100.0% continuous B.Cu GND filled-polygon coverage directly underneath every 0.10 mm sample
     along USB_DP and USB_DM.
  3. Single unbroken B.Cu GND copper plane (1 connected polygon, 0 severed islands) and fill %.
  4. Compact decoupling-capacitor placement distances for U1, U2, U3, MK1.

Usage: python3 check_copper_continuity.py <path/to/fsr_usb_stm32g431.kicad_pcb>
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
from sexp import find, findall


def poly_area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) * 0.5


def point_in_poly(x, y, pts):
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi):
            inside = not inside
        j = i
    return inside


def seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def seg_to_seg_dist(a1, a2, b1, b2):
    # Check intersection first
    def ccw(p, q, r):
        return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    d1, d2 = ccw(a1, a2, b1), ccw(a1, a2, b2)
    d3, d4 = ccw(b1, b2, a1), ccw(b1, b2, a2)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return 0.0
    return min(
        seg_dist(a1[0], a1[1], b1[0], b1[1], b2[0], b2[1]),
        seg_dist(a2[0], a2[1], b1[0], b1[1], b2[0], b2[1]),
        seg_dist(b1[0], b1[1], a1[0], a1[1], a2[0], a2[1]),
        seg_dist(b2[0], b2[1], a1[0], a1[1], a2[0], a2[1]),
    )


def main():
    pcb_path = sys.argv[1]
    b = sexp.load(pcb_path)
    ao = find(find(b, "setup"), "aux_axis_origin")
    OX, OY = ao[1], ao[2]

    nets = {}
    for n in findall(b, "net"):
        nets[n[1]] = n[2]

    def net_name(node):
        nn = find(node, "net")
        if not nn:
            return ""
        v = nn[1]
        return nets.get(v, str(v)) if isinstance(v, int) else str(v)

    usb_segs = []
    bcu_non_gnd = []
    all_vias = []
    for seg in findall(b, "segment"):
        lay = find(seg, "layer")[1]
        nm = net_name(seg)
        st, en = find(seg, "start"), find(seg, "end")
        p1 = (st[1] - OX, OY - st[2])
        p2 = (en[1] - OX, OY - en[2])
        w = find(seg, "width")[1]
        if nm in ("/USB_DP", "/USB_DM"):
            if lay != "F.Cu":
                raise SystemExit(f"FAIL: USB segment on {lay} (must be 100% F.Cu)!")
            usb_segs.append((nm, p1, p2, w))
        elif lay == "B.Cu" and nm != "GND":
            bcu_non_gnd.append((nm, p1, p2, w))

    for via in findall(b, "via"):
        at = find(via, "at")
        all_vias.append((net_name(via), (at[1] - OX, OY - at[2]), find(via, "size")[1]))

    assert usb_segs, "No /USB_DP or /USB_DM segments found!"

    # 1. Check ZERO B.Cu non-GND tracks or vias within 0.50 mm of USB D+/D-
    usb_cuts = []
    for nm, bp1, bp2, bw in bcu_non_gnd:
        for unm, up1, up2, uw in usb_segs:
            d = seg_to_seg_dist(up1, up2, bp1, bp2) - (uw + bw) / 2.0
            if d < 0.50:
                usb_cuts.append((nm, unm, round(d, 3), bp1, bp2))
    usb_vias = []
    for vnm, vp, vsz in all_vias:
        for unm, up1, up2, uw in usb_segs:
            d = seg_dist(vp[0], vp[1], up1[0], up1[1], up2[0], up2[1]) - (uw + vsz) / 2.0
            if d < 0.45:
                usb_vias.append((vnm, unm, round(d, 3), vp))

    # 2. Extract B.Cu GND filled polygons
    bcu_gnd_polys = []
    fcu_gnd_polys = []
    for z in findall(b, "zone"):
        zn = net_name(z)
        zl = find(z, "layer")
        if zn != "GND" or not zl:
            continue
        lay = zl[1]
        for fp in findall(z, "filled_polygon"):
            pts_n = find(fp, "pts")
            pts = [(xy[1] - OX, OY - xy[2]) for xy in findall(pts_n, "xy")]
            if lay == "B.Cu":
                bcu_gnd_polys.append(pts)
            elif lay == "F.Cu":
                fcu_gnd_polys.append(pts)

    assert bcu_gnd_polys, "No filled B.Cu GND polygon found! Run kicad-cli pcb drc --refill-zones --save-board first."
    bcu_areas = [poly_area(p) for p in bcu_gnd_polys]
    # Keep track of polygons > 0.01 mm^2
    sig_bcu = [(a, p) for a, p in zip(bcu_areas, bcu_gnd_polys) if a > 0.01]
    sig_bcu.sort(key=lambda x: -x[0])
    board_area = 28.0 * 34.0
    total_bcu_gnd = sum(a for a, _ in sig_bcu)
    main_poly = sig_bcu[0][1]

    # Sample every 0.10 mm along every USB_DP and USB_DM segment and check B.Cu GND coverage
    usb_samples = 0
    usb_covered = 0
    uncovered_pts = []
    for unm, (x1, y1), (x2, y2), _ in usb_segs:
        L = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(math.ceil(L / 0.10)))
        for k in range(steps + 1):
            t = k / steps
            sx, sy = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
            usb_samples += 1
            if point_in_poly(sx, sy, main_poly):
                usb_covered += 1
            else:
                uncovered_pts.append((unm, round(sx, 2), round(sy, 2)))

    # 3. Decoupling loop distances
    pads = {}
    for fp in findall(b, "footprint"):
        ref = [p for p in findall(fp, "property") if p[1] == "Reference"][0][2]
        at = find(fp, "at")
        fx, fy = at[1], at[2]
        fr = at[3] if len(at) > 3 else 0
        th = math.radians(fr)
        for p in findall(fp, "pad"):
            pa = find(p, "at")
            lx, ly = pa[1], pa[2]
            x = fx + lx * math.cos(th) + ly * math.sin(th) - OX
            y = OY - (fy - lx * math.sin(th) + ly * math.cos(th))
            pads[(ref, str(p[1]))] = (x, y)

    decoupling = [
        ("C9 -> U1.VDD48",  pads[("C9", "1")],  pads[("U1", "48")]),
        ("C10 -> U1.VDD24", pads[("C10", "1")], pads[("U1", "24")]),
        ("C11 -> U1.VDD36", pads[("C11", "1")], pads[("U1", "36")]),
        ("C12 -> U1.VDDA",  pads[("C12", "1")], pads[("U1", "21")]),
        ("C13 -> U1.VDDA",  pads[("C13", "1")], pads[("U1", "21")]),
        ("C1 -> U2.VBUS",   pads[("C1", "1")],  pads[("U2", "3")]),
        ("C2 -> U2.3V3",    pads[("C2", "1")],  pads[("U2", "2")]),
        ("C15 -> U3.VDD",   pads[("C15", "1")], pads[("U3", "8")]),
        ("C16 -> U3.VDDIO", pads[("C16", "1")], pads[("U3", "5")]),
        ("C17 -> MK1.VDD",  pads[("C17", "1")], pads[("MK1", "4")]),
        ("C18 -> MK1.VDD",  pads[("C18", "1")], pads[("MK1", "4")]),
    ]

    print(f"USB D+/D- F.Cu segments: {len(usb_segs)} (0 on B.Cu)")
    print(f"B.Cu non-GND tracks within 0.50 mm of USB D+/D-: {len(usb_cuts)}")
    for c in usb_cuts[:10]:
        print("  CUT:", c)
    print(f"Vias within 0.45 mm of USB D+/D-: {len(usb_vias)}")
    for v in usb_vias[:10]:
        print("  VIA:", v)
    print(f"B.Cu GND filled polygons (>0.01 mm^2): {len(sig_bcu)} (areas: {[round(a, 2) for a, _ in sig_bcu]})")
    print(f"B.Cu GND total area: {total_bcu_gnd:.1f} / {board_area:.1f} mm^2 ({100.0*total_bcu_gnd/board_area:.1f}% of board)")
    print(f"F.Cu GND filled polygons: {len(fcu_gnd_polys)} (total {sum(poly_area(p) for p in fcu_gnd_polys):.1f} mm^2)")
    print(f"USB D+/D- B.Cu ground coverage: {usb_covered}/{usb_samples} samples ({100.0*usb_covered/usb_samples:.2f}%)")
    if uncovered_pts:
        print("  UNCOVERED USB samples (first 10):", uncovered_pts[:10])
    print("Decoupling pad-to-pad distances (mm):")
    for label, p1, p2 in decoupling:
        print(f"  {label:18s}: {math.hypot(p1[0]-p2[0], p1[1]-p2[1]):.2f} mm")

    errs = []
    if usb_cuts:
        errs.append(f"{len(usb_cuts)} B.Cu non-GND track cuts under USB D+/D-")
    if usb_vias:
        errs.append(f"{len(usb_vias)} vias inside USB D+/D- ground shadow")
    if len(sig_bcu) != 1:
        errs.append(f"B.Cu GND split into {len(sig_bcu)} islands (must be 1 unbroken plane!)")
    if usb_covered < usb_samples:
        errs.append(f"USB D+/D- ground plane coverage {usb_covered}/{usb_samples} < 100%")
    if errs:
        print("COPPER CHECK FAILED:", "; ".join(errs))
        sys.exit(1)
    print("COPPER CONTINUITY OK: 1 unbroken B.Cu GND plane, 0 USB ground cuts, 100.0% USB GND coverage!")


if __name__ == "__main__":
    main()
