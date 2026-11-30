#!/usr/bin/env python3
"""Build the project-local KiCad libraries for fsr_usb_rp2040.

Inputs (downloaded, read as data only):
  dl_sym/    KiCad official symbols (kicad-symbols, .kicad_symdir files)
  dl_fp/     KiCad official footprints (kicad-footprints)
  dl_3d/     KiCad official STEP models (kicad-packages3D)
  dl_min/    Raspberry Pi RP2040 minimal design (MIT) -> RP2040 footprint
  dl_easyeda EasyEDA/JLC footprints + models (USB-C, button 3D models)
Output: <out>/lib/{fsr_usb_rp2040.kicad_sym, fsr_usb_rp2040.pretty/, 3dmodels/}
"""
import copy, os, shutil, sys
sys.path.insert(0, os.path.dirname(__file__))
import sexp
from sexp import Sym, S, find, findall, remove

HW = os.environ.get("FSR_UPSTREAM", os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))   # dir holding dl_min/, dl_sym/, dl_fp/, dl_3d/, dl_easyeda/
OUT = sys.argv[1]
LIB = "fsr_usb_rp2040"
os.makedirs(os.path.join(OUT, "lib", LIB + ".pretty"), exist_ok=True)
os.makedirs(os.path.join(OUT, "lib", "3dmodels"), exist_ok=True)
MODEL_PREFIX = "${KIPRJMOD}/lib/3dmodels/"

# ----------------------------------------------------------------- symbols
def load_sym(fname):
    lib = sexp.load(os.path.join(HW, "dl_sym", fname))
    return find(lib, "symbol")

def rename_units(sym, old, new):
    for u in findall(sym, "symbol"):
        if isinstance(u[1], str) and u[1].startswith(old + "_"):
            u[1] = new + u[1][len(old):]

def flatten(child_file, parent_file):
    child = load_sym(child_file)
    parent = copy.deepcopy(load_sym(parent_file))
    pname, cname = parent[1], child[1]
    parent[1] = cname
    # replace properties with child's
    remove(parent, "property")
    props = findall(child, "property")
    # insert properties after the flags (before first sub-symbol)
    idx = next(i for i, x in enumerate(parent) if isinstance(x, list) and x[0] == "symbol")
    parent[idx:idx] = props
    rename_units(parent, pname, cname)
    return parent

symbols = []
plain = ["MCU_RaspberryPi__RP2040", "Device__Crystal_GND24", "Device__R", "Device__C", "Device__LED",
         "Power_Protection__SRV05-4", "Connector__USB_C_Receptacle_USB2.0_16P", "Switch__SW_Push",
         "Connector__TestPoint", "Mechanical__MountingHole", "Connector_Generic__Conn_01x02",
         "power__GND", "power__+3V3", "power__VBUS", "power__+1V1", "power__PWR_FLAG"]
for f in plain:
    symbols.append(load_sym(f + ".kicad_sym"))
symbols.append(flatten("Memory_Flash__W25Q128JVS.kicad_sym", "Memory_Flash__W25Q32JVSS.kicad_sym"))
symbols.append(flatten("Regulator_Linear__XC6206PxxxMR.kicad_sym", "Regulator_Linear__APE8865N-12-HF-3.kicad_sym"))
# +3V3A : filtered analog 3.3 V rail (ADC reference + FSR supply)
a = copy.deepcopy(load_sym("power__+3V3.kicad_sym"))
a[1] = "+3V3A"
rename_units(a, "+3V3", "+3V3A")
for p in findall(a, "property"):
    if p[1] == "Value":
        p[2] = "+3V3A"
    if p[1] == "Description":
        p[2] = 'Power symbol creates a global label with name "+3V3A" (RC-filtered 3.3 V: ADC_AVDD and FSR supply)'
symbols.append(a)

lib = S(":kicad_symbol_lib", S(":version", 20251024), S(":generator", "fsr_usb_rp2040_build_lib"),
        S(":generator_version", "10.0"), *symbols)
sexp.save(lib, os.path.join(OUT, "lib", LIB + ".kicad_sym"))
print("symbols:", [s[1] for s in symbols])

# -------------------------------------------------------------- footprints
def set_model(fp, model_file, offset=(0, 0, 0), rot=(0, 0, 0)):
    remove(fp, "model")
    if model_file:
        fp.append(S(":model", MODEL_PREFIX + model_file,
                    S(":offset", S(":xyz", *offset)), S(":scale", S(":xyz", 1, 1, 1)),
                    S(":rotate", S(":xyz", *rot))))

def widen_silk(node, minw=0.15):
    for x in node:
        if isinstance(x, list):
            if x and x[0] in ("fp_line", "fp_arc", "fp_circle", "fp_rect", "fp_poly"):
                lay = find(x, "layer")
                st = find(x, "stroke")
                if lay and lay[1] in ("F.SilkS", "B.SilkS") and st:
                    w = find(st, "width")
                    if w and w[1] < minw:
                        w[1] = minw
            widen_silk(x, minw)

def save_fp(fp, name):
    fp[1] = name
    widen_silk(fp)
    sexp.save(fp, os.path.join(OUT, "lib", LIB + ".pretty", name + ".kicad_mod"))

def copy_model(src_dir, fname, dst=None):
    shutil.copy(os.path.join(HW, src_dir, fname), os.path.join(OUT, "lib", "3dmodels", dst or fname))

std = {  # footprint : 3D model (KiCad)
    "R_0402_1005Metric": "R_0402_1005Metric.step",
    "R_0603_1608Metric": "R_0603_1608Metric.step",
    "C_0402_1005Metric": "C_0402_1005Metric.step",
    "C_0603_1608Metric": "C_0603_1608Metric.step",
    "C_0805_2012Metric": "C_0805_2012Metric.step",
    "LED_0603_1608Metric": "LED_0603_1608Metric.step",
    "Crystal_SMD_3225-4Pin_3.2x2.5mm": "Crystal_SMD_3225-4Pin_3.2x2.5mm.step",
    "SOIC-8_5.3x5.3mm_P1.27mm": "SOIC-8_5.3x5.3mm_P1.27mm.step",
    "SOT-23-3": "SOT-23-3.step",
    "SOT-23-6": "SOT-23-6.step",
    "TestPoint_Pad_D1.0mm": None,
    "MountingHole_2.2mm_M2": None,
}
def tight_courtyard(fp, margin=0.15):
    """replace the courtyard by the pad bounding box + margin (IPC-7351 'least' density)."""
    xs, ys = [], []
    for p in findall(fp, "pad"):
        at, sz = find(p, "at"), find(p, "size")
        xs += [at[1] - sz[1] / 2, at[1] + sz[1] / 2]; ys += [at[2] - sz[2] / 2, at[2] + sz[2] / 2]
    for g in findall(fp, "fp_rect") + findall(fp, "fp_line"):
        lay = find(g, "layer")
        if lay and lay[1] == "F.Fab" and g[0] == "fp_rect":
            st, en = find(g, "start"), find(g, "end"); xs += [st[1], en[1]]; ys += [st[2], en[2]]
    fp[:] = [x for x in fp if not (isinstance(x, list) and x[0] in ("fp_rect", "fp_line", "fp_poly")
                                   and find(x, "layer") and find(x, "layer")[1] == "F.CrtYd")]
    x0, x1, y0, y1 = min(xs) - margin, max(xs) + margin, min(ys) - margin, max(ys) + margin
    fp.append(S(":fp_rect", S(":start", round(x0, 3), round(y0, 3)), S(":end", round(x1, 3), round(y1, 3)),
                S(":stroke", S(":width", 0.05), S(":type", ":solid")), S(":fill", ":no"), S(":layer", "F.CrtYd")))

HOLE_KEEPOUT_R = 2.8   # mm: M2 washer (ISO 7089, d2 = 5.0 -> r 2.5) / pan head (ISO 7045, r 2.0) + 0.3 margin
HOLE_COURTYARD_R = 2.6  # mm: the washer itself + 0.1 (physical envelope for courtyard checks)

def hole_keepout(fp, r=HOLE_KEEPOUT_R, rc=HOLE_COURTYARD_R, n=36):
    """Copper keep-out (rule area, both copper layers) of radius r around the hole, plus a courtyard of
    radius rc, so a screw head or washer only ever touches bare laminate under solder mask.
    The zone is part of the footprint, so it moves with the hole when the board is edited."""
    fp[:] = [x for x in fp if not (isinstance(x, list) and x[0] == "fp_circle"
                                   and find(x, "layer") and find(x, "layer")[1] == "F.CrtYd")]
    import math
    pts = [S(":xy", round(r * math.cos(2 * math.pi * k / n), 4), round(r * math.sin(2 * math.pi * k / n), 4))
           for k in range(n)]
    fp.append(S(":fp_circle", S(":center", 0, 0), S(":end", rc, 0), S(":stroke", S(":width", 0.05), S(":type", ":solid")),
                S(":fill", ":no"), S(":layer", "F.CrtYd")))
    fp.append(S(":fp_circle", S(":center", 0, 0), S(":end", r, 0), S(":stroke", S(":width", 0.1), S(":type", ":dash")),
                S(":fill", ":no"), S(":layer", "F.Fab")))
    fp.append(S(":zone", S(":layers", "F.Cu", "B.Cu"), S(":name", "M2 head/washer copper keep-out"),
                S(":hatch", ":edge", 0.5), S(":connect_pads", S(":clearance", 0)), S(":min_thickness", 0.25),
                S(":keepout", S(":tracks", ":not_allowed"), S(":vias", ":not_allowed"), S(":pads", ":allowed"),
                  S(":copperpour", ":not_allowed"), S(":footprints", ":allowed")),
                S(":fill", S(":thermal_gap", 0.5), S(":thermal_bridge_width", 0.5)),
                S(":polygon", S(":pts", *pts))))
    for d in findall(fp, "descr"):
        d[1] += "; copper keep-out r=%.1f mm on both layers (M2 head/washer isolation)" % r

for name, model in std.items():
    fp = sexp.load(os.path.join(HW, "dl_fp", name + ".kicad_mod"))
    set_model(fp, model)
    if name.split("_")[0] in ("R", "C", "LED"):
        tight_courtyard(fp)
    if name.startswith("MountingHole"):
        hole_keepout(fp)
    if model:
        copy_model("dl_3d", model)
    save_fp(fp, name)

# Tact switch XKB TS-1187A: KiCad footprint (matches XKB drawing: pads 1.0x0.75 at x=+-3.0,
# y=+-1.875; A-B (top row) and C-D (bottom row) are internally connected).
fp = sexp.load(os.path.join(HW, "dl_fp", "SW_Push_1P1T_XKB_TS-1187A.kicad_mod"))
for x in fp:
    if isinstance(x, list) and x[0] == "duplicate_pad_numbers_are_jumpers":
        x[1] = Sym("yes")
set_model(fp, "SW_XKB_TS-1187A_EasyEDA.step")
copy_model("dl_easyeda/easy.3dshapes", "SW-SMD_4P-L5.1-W5.1-P3.70-LS6.5-TL_H1.5.step", "SW_XKB_TS-1187A_EasyEDA.step")
save_fp(fp, "SW_Push_1P1T_XKB_TS-1187A")

# RP2040: Raspberry Pi's own footprint from the official minimal design (MIT licence),
# incl. 9 thermal vias in the exposed pad and the windowed paste/mask polygons.
pcb = sexp.load(os.path.join(HW, "dl_min", "RPI-RP2040-MINIMAL_R3-S1_public", "RPI-RP2040-MINIMAL_R3-S1.kicad_pcb"))
src = next(f for f in findall(pcb, "footprint") if f[1] == "RPI_COMPILED:rpi_rp2040_vias")
fp = S(":footprint", "RP2040_QFN-56_7x7mm_RPi_EPvias", S(":version", 20260206), S(":generator", "pcbnew"),
       S(":generator_version", "10.0"), S(":layer", "F.Cu"),
       S(":descr", "RP2040 QFN-56 7x7mm P0.4mm, 3.2x3.2mm exposed pad with 9 vias. Copied from Raspberry Pi "
         "RP2040 Minimal Design R3 (rpi_rp2040_vias), MIT licence, (c) Raspberry Pi Ltd"),
       S(":tags", "RP2040 QFN-56"))
keep_props = {"Reference", "Value", "Datasheet", "Description"}
for x in src[2:]:
    if not isinstance(x, list):
        continue
    h = x[0]
    if h in ("uuid", "at", "path", "sheetname", "sheetfile", "layer", "model", "embedded_fonts"):
        continue
    if h == "property":
        if x[1] not in keep_props:
            continue
        x = copy.deepcopy(x)
        remove(x, "uuid")
        if x[1] == "Datasheet":
            x[2] = "https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf"
        fp.append(x)
        continue
    x = copy.deepcopy(x)
    remove(x, "uuid"); remove(x, "net"); remove(x, "pinfunction"); remove(x, "pintype")
    fp.append(x)
# Reference text: KiCad default style
for p in findall(fp, "property"):
    if p[1] == "Reference":
        p[:] = S(":property", "Reference", "REF**", S(":at", 0, -4.8, 0), S(":layer", "F.SilkS"),
                 S(":effects", S(":font", S(":size", 1, 1), S(":thickness", 0.15))))
    if p[1] == "Value":
        p[2] = "RP2040"
set_model(fp, "QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm.step")
copy_model("dl_3d", "QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm.step")
save_fp(fp, "RP2040_QFN-56_7x7mm_RPi_EPvias")

# USB-C receptacle SHOU HAN TYPE-C 16PIN 2MD(073) (LCSC C2765186).
# Pad geometry from the SHOU HAN drawing ("recommended PCB layout"), origin and orientation
# identical to the EasyEDA/JLC library footprint (so JLC's placement reference matches):
#   signal pads 0.30 x 1.15 (A1/B12 etc. 0.60), centre row at y=-2.38 (4.745 behind the
#   front shell-leg centreline), front shell legs at y=+2.38 (slot 0.6x1.4), rear legs at
#   y=-1.83 (slot 0.6x1.7), 0.65 mm locating pegs at (+-2.89,-1.30).
#   The receptacle mouth faces +y; its front face is at y~+4.97.
# Shell-leg pads: the drawing's layout is for a 0.8 mm board and its legs are only ~1.0 mm long, so on
# this 1.6 mm board they end inside the plated slots and cannot be wave/hand soldered from below.
# They are therefore pin-in-paste: F.Paste on the slot pads (aperture = pad + 0.1 mm) so JLC's stencil
# prints paste over the slots and the top-side reflow solders the legs. Copper widened from the
# drawing's ~1.0 mm to a 0.25 mm annular ring (JLC recommended minimum for plated slots).
def pad_smd(num, x, y, w, h):
    return S(":pad", num, ":smd", ":roundrect", S(":at", x, y), S(":size", w, h),
             S(":layers", "F.Cu", "F.Mask", "F.Paste"), S(":roundrect_rratio", 0.25))
def pad_slot(num, x, y, pw, ph, dw, dh, paste_margin=None):
    lay = ["*.Cu", "*.Mask"] + (["F.Paste"] if paste_margin is not None else [])
    pad = S(":pad", num, ":thru_hole", ":oval", S(":at", x, y), S(":size", pw, ph),
            S(":drill", ":oval", dw, dh), S(":layers", *lay), S(":remove_unused_layers", ":no"))
    if paste_margin is not None:
        pad.append(S(":solder_paste_margin", paste_margin))
    return pad
def line(x1, y1, x2, y2, layer, w):
    return S(":fp_line", S(":start", x1, y1), S(":end", x2, y2), S(":stroke", S(":width", w), S(":type", ":solid")), S(":layer", layer))
def prop(name, val, x, y, layer, hide=False, size=1.0):
    p = S(":property", name, val, S(":at", x, y, 0), S(":layer", layer))
    if hide:
        p.append(S(":hide", ":yes"))
    p.append(S(":effects", S(":font", S(":size", size, size), S(":thickness", 0.15))))
    return p

py = -2.38
fp = S(":footprint", "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073", S(":version", 20260206),
       S(":generator", "fsr_usb_rp2040_build_lib"), S(":generator_version", "10.0"), S(":layer", "F.Cu"),
       S(":descr", "USB 2.0 Type-C receptacle, SHOU HAN TYPE-C 16PIN 2MD(073), LCSC C2765186, top mount, "
         "from manufacturer drawing; origin = EasyEDA/JLC footprint origin"),
       S(":tags", "USB C Type-C receptacle USB2.0 16P"),
       prop("Reference", "REF**", 0, -4.3, "F.SilkS"),
       prop("Value", "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073", 0, 6.4, "F.Fab"),
       prop("Datasheet", "https://jlcpcb.com/partdetail/C2765186", 0, 0, "F.Fab", hide=True),
       prop("Description", "USB 2.0 Type-C receptacle 16P", 0, 0, "F.Fab", hide=True),
       S(":attr", ":smd"), S(":duplicate_pad_numbers_are_jumpers", ":no"))
sig = [("A1", -3.20, .6), ("B12", -3.20, .6), ("A4", -2.40, .6), ("B9", -2.40, .6), ("B8", -1.75, .3),
       ("A5", -1.25, .3), ("B7", -0.75, .3), ("A6", -0.25, .3), ("A7", 0.25, .3), ("B6", 0.75, .3),
       ("A8", 1.25, .3), ("B5", 1.75, .3), ("B4", 2.40, .6), ("A9", 2.40, .6), ("B1", 3.20, .6), ("A12", 3.20, .6)]
for num, x, w in sig:
    if num in ("A1", "B12", "B1", "A12"):
        fp.append(pad_smd(num, x, py - 0.05, w, 1.05))   # 0.28 mm to the locating pegs
    else:
        fp.append(pad_smd(num, x, py, w, 1.15))
for sx in (-4.32, 4.32):
    fp.append(pad_slot("SH", sx, -1.83, 1.1, 2.2, 0.6, 1.7, paste_margin=0.1))   # rear legs, pin-in-paste
    fp.append(pad_slot("SH", sx, 2.38, 1.1, 1.9, 0.6, 1.4, paste_margin=0.1))    # front legs, pin-in-paste
for sx in (-2.89, 2.89):
    fp.append(S(":pad", "", ":np_thru_hole", ":circle", S(":at", sx, -1.30), S(":size", 0.65, 0.65),
                S(":drill", 0.65), S(":layers", "*.Cu", "*.Mask")))
# body outline (8.94 wide, front face at +4.97, rear at -2.38) on Fab; silk avoiding pads
for seg in [(-4.47, -2.38, 4.47, -2.38), (4.47, -2.38, 4.47, 4.97), (4.47, 4.97, -4.47, 4.97), (-4.47, 4.97, -4.47, -2.38)]:
    fp.append(line(*seg, "F.Fab", 0.1))
fp.append(line(-4.47, 0.10, -4.47, 1.30, "F.SilkS", 0.15))
fp.append(line(4.47, 0.10, 4.47, 1.30, "F.SilkS", 0.15))
fp.append(line(-4.47, 3.45, -4.47, 4.3, "F.SilkS", 0.15))
fp.append(line(4.47, 3.45, 4.47, 4.3, "F.SilkS", 0.15))
fp.append(line(-4.47, 4.97, 4.47, 4.97, "F.Fab", 0.1))
# courtyard
for seg in [(-5.0, -3.25, 5.0, -3.25), (5.0, -3.25, 5.0, 5.25), (5.0, 5.25, -5.0, 5.25), (-5.0, 5.25, -5.0, -3.25)]:
    fp.append(line(*seg, "F.CrtYd", 0.05))
fp.append(S(":fp_text", ":user", "PCB edge near here", S(":at", 0, 4.4, 0), S(":layer", "F.Fab"),
            S(":effects", S(":font", S(":size", 0.5, 0.5), S(":thickness", 0.08)))))
# EasyEDA/LCSC 3D model (their only model for C2765186 is the shell of the 6-pin variant, same body).
# The STEP body is centred on z=0 (z -1.58..+1.58) with its mouth at model y=-3.665; easyeda2kicad gave
# no offset. Raise it by 1.581 mm (body bottom on the board) and move it 1.305 mm toward the mouth so the
# front face lands on the drawing's +4.97 (KiCad model y is up, i.e. footprint -y).
set_model(fp, "USB_C_ShouHan_TYPE-C-16PIN-2MD-073_EasyEDA.step", offset=(0, -1.305, 1.581))
copy_model("dl_easyeda/easy.3dshapes", "USB-C-SMD_TYPE-C-6PIN-2MD-073.step", "USB_C_ShouHan_TYPE-C-16PIN-2MD-073_EasyEDA.step")
save_fp(fp, "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073")

# FSR wire pads: 2 plated holes, 2.54 mm pitch (fits a 2-pin 2.54 mm pin header; board-mounted JST-XH
# housings (7.4 x 5.75 mm) do NOT fit, the pairs are only 5.08 mm apart).
fp = S(":footprint", "FSR_WirePads_1x02_P2.54mm", S(":version", 20260206),
       S(":generator", "fsr_usb_rp2040_build_lib"), S(":generator_version", "10.0"), S(":layer", "F.Cu"),
       S(":descr", "Solder pads for one force-sensing resistor: pad 1 = +3V3A (square), pad 2 = ADC input. "
         "1.0 mm plated holes, 2.54 mm pitch; a 1x02 2.54 mm pin header also fits"),
       S(":tags", "FSR wire pads"),
       prop("Reference", "REF**", 0, -2.0, "F.SilkS", hide=True),
       prop("Value", "FSR", 0, 2.0, "F.Fab"),
       prop("Datasheet", "", 0, 0, "F.Fab", hide=True),
       prop("Description", "FSR wire pads", 0, 0, "F.Fab", hide=True),
       S(":attr", ":through_hole", ":exclude_from_pos_files", ":exclude_from_bom"),
       S(":duplicate_pad_numbers_are_jumpers", ":no"),
       S(":pad", "1", ":thru_hole", ":rect", S(":at", -1.27, 0), S(":size", 1.7, 1.7), S(":drill", 1.0),
         S(":layers", "*.Cu", "*.Mask"), S(":remove_unused_layers", ":no")),
       S(":pad", "2", ":thru_hole", ":circle", S(":at", 1.27, 0), S(":size", 1.7, 1.7), S(":drill", 1.0),
         S(":layers", "*.Cu", "*.Mask"), S(":remove_unused_layers", ":no")))
for seg in [(-2.54, -1.27, 2.54, -1.27), (2.54, -1.27, 2.54, 1.27), (2.54, 1.27, -2.54, 1.27), (-2.54, 1.27, -2.54, -1.27)]:
    fp.append(line(*seg, "F.Fab", 0.1))
for seg in [(-2.65, -1.15, 2.65, -1.15), (2.65, 1.15, -2.65, 1.15)]:
    pass
for seg in [(-2.37, -1.1, 2.37, -1.1), (2.37, -1.1, 2.37, 1.1), (2.37, 1.1, -2.37, 1.1), (-2.37, 1.1, -2.37, -1.1)]:
    fp.append(line(*seg, "F.CrtYd", 0.05))
save_fp(fp, "FSR_WirePads_1x02_P2.54mm")
# JLCPCB SMT tooling hole (generated from JLC's rules, no upstream source)
import tooling_hole
tooling_hole.write(OUT)
print("footprints:", sorted(os.listdir(os.path.join(OUT, "lib", LIB + ".pretty"))))
print("models:", sorted(os.listdir(os.path.join(OUT, "lib", "3dmodels"))))
