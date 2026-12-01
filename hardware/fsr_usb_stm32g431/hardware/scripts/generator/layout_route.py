# Routing (exec'd by layout.py). Loads deterministic routes from layout_route_data.json,
# adds top/bottom GND pours, silkscreen, and GND stitching vias strictly outside the USB B.Cu shadow.
import json as _json, math as _m, os as _os

G = "GND"
_DATA = _json.load(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "layout_route_data.json")))
for _t in _DATA["tracks"]:
    T(_t["net"], _t["pts"], _t["w"], _t["layer"])
for _v in _DATA["vias"]:
    V(_v["net"], _v["x"], _v["y"], _v["size"], _v["drill"])

# ============================================================ Ground Pours (Both Layers, Whole Board)
M = 0.3
OUTL = [(M, M), (BW - M, M), (BW - M, BH - M), (M, BH - M)]
Z(G, "F.Cu", OUTL, priority=0, clearance=0.20, min_thickness=0.20, name="gnd_top")
Z(G, "B.Cu", OUTL, priority=0, clearance=0.20, min_thickness=0.20, name="gnd_bottom")

# ============================================================ Silkscreen (text >= 1.0 mm / 0.15 mm, JLC legend)
def ST(t, x, y, size=1.0, angle=0, layer="F.SilkS", bold=False):
    X, Y = K(x, y)
    B.text(t, X, Y, size=size, thick=0.15 if size <= 1.2 else 0.2, layer=layer, angle=angle, bold=bold)


def STRI(x, tip_y, base_y, half_w=0.36, layer="F.SilkS"):
    pts = [K(x, tip_y), K(x - half_w, base_y), K(x + half_w, base_y)]
    B.items.append(S(":gr_poly", S(":pts", *[S(":xy", round(px, 4), round(py, 4)) for px, py in pts]),
                     S(":stroke", S(":width", 0.1), S(":type", ":solid")), S(":fill", ":yes"), S(":layer", layer),
                     S(":uuid", pcbkit.uid("tri", x, tip_y, layer))))


# Top silkscreen (cleanly clear of all pads, courtyards, and board edges >= 0.4 mm)
STRI(24.8, 14.85, 15.35); ST("F4", 24.8, 16.05, size=1.05, bold=True)
STRI(24.8, 19.15, 18.65); ST("F3", 24.8, 17.95, size=1.05, bold=True)
ST("F1", 1.8, 15.1, size=1.0, bold=True)
ST("F2", 1.8, 18.9, size=1.0, bold=True)
ST("BOOT", 14.0, 14.55, size=1.0)
ST("QWIIC", 16.8, 30.8, size=1.0)

# Bottom silkscreen (mirrored, clear of TP1..TP6 and edges)
BS = "B.SilkS"
ST("F1 THUMB",  1.6, 11.5, angle=90, layer=BS)
ST("F2 INDEX",  1.6, 22.5, angle=90, layer=BS)
ST("F3 MIDDLE", 26.4, 22.5, angle=90, layer=BS)
ST("F4 RING",   26.4, 11.5, angle=90, layer=BS)
ST("IMU", 10.0, 31.1, size=1.0, layer=BS, bold=True)
ST("MIC", 1.8, 17.0, size=1.0, layer=BS, bold=True)
ST("DIO", 18.4, TPXY["TP1"][1], layer=BS)
ST("CLK", 18.4, TPXY["TP2"][1], layer=BS)
ST("TX",  18.2, TPXY["TP4"][1], layer=BS)
ST("RST", TPXY["TP3"][0] + 0.5, 26.0, layer=BS)
ST("3V3", TPXY["TP5"][0] - 0.5, 26.0, layer=BS)
ST("GND", TPXY["TP6"][0], 20.0, layer=BS)
ST("picker Rev-B", 14.0, 14.8, size=1.05, layer=BS, bold=True)
ST("STM32G431+IMU+MIC", 14.0, 13.0, size=1.0, layer=BS)
ST("Athanaze/picker", 14.0, 11.2, size=1.0, layer=BS)

# ============================================================ GND Stitching Vias (strictly outside USB shadow!)
def _segs():
    out = []
    for it in B.items:
        if it[0] == "segment":
            st, en = sexp.find(it, "start"), sexp.find(it, "end")
            out.append((st[1] - OX, OY - st[2], en[1] - OX, OY - en[2], sexp.find(it, "width")[1] / 2))
        elif it[0] == "via":
            at = sexp.find(it, "at")
            out.append((at[1] - OX, OY - at[2], at[1] - OX, OY - at[2], sexp.find(it, "size")[1] / 2))
    return out


def _dseg(px, py, s):
    x1, y1, x2, y2, hw = s
    dx, dy = x2 - x1, y2 - y1
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L))
    return _m.hypot(px - (x1 + t * dx), py - (y1 + t * dy)) - hw


_S = _segs()
_P = []
for ref, f in B.fps.items():
    for p in f["pads"]:
        w, h = p["size"]
        _P.append((p["x"] - OX, OY - p["y"], _m.hypot(w, h) / 2))
_HOLES = [P(h, "") for h in ("H1", "H2", "H3")]
_TOOL = [P(h, "") for h in ("TH1", "TH2", "TH3")]

stitch = []
yy = 1.2
while yy < BH - 1.0:
    xx = 1.2
    while xx < BW - 1.0:
        # Keep USB D-/D+ B.Cu shadow 100% solid copper without any stitching holes inside it
        in_usb = (12.6 <= xx <= 16.5 and 5.3 <= yy <= 19.1)
        ok = not in_usb
        ok = ok and all(_dseg(xx, yy, s) > 0.30 + 0.30 for s in _S)
        ok = ok and all(_m.hypot(xx - px, yy - py) - r > 0.30 + 0.35 for px, py, r in _P)
        ok = ok and all(_m.hypot(xx - hx, yy - hy) > 2.85 + 0.45 for hx, hy in _HOLES)
        ok = ok and all(_m.hypot(xx - hx, yy - hy) > 1.05 + 0.45 for hx, hy in _TOOL)
        ok = ok and all(_m.hypot(xx - sx, yy - sy) > 2.6 for sx, sy in stitch)
        if ok:
            stitch.append((xx, yy))
            V(G, xx, yy, 0.50, 0.30)
        xx += 0.60
    yy += 0.60
print("stitching vias:", len(stitch))
