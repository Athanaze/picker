#!/usr/bin/env python3
"""Build the project-local KiCad library of fsr_usb_ch32x035 (lib/ is committed; run this only to rebuild it).

    python3 build_lib.py <hardware dir>

Inputs (read as data only):
  ../fsr_usb_rp2040/hardware/lib/   the RP2040 board's library (KiCad parts already adapted there: R, C, LED,
                                    SOT-23, SRV05-4, USB-C, TS-1187A, test pad, M2 hole, power symbols)
  $FSR_UPSTREAM/kicad-*/            KiCad 10.0.8 library files fetched by fetch_upstream.sh (TSSOP-20, JST GH)
  make_models.py                    the TS-1187A 3D model (own work), run with freecadcmd if available
Output: <hw>/lib/{fsr_usb_ch32x035.kicad_sym, fsr_usb_ch32x035.pretty/, 3dmodels/}
"""
import copy, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
from sexp import Sym, S, find, findall, remove

OUT = os.path.abspath(sys.argv[1])
LIB = "fsr_usb_ch32x035"
RPLIB = os.path.abspath(os.path.join(OUT, "..", "..", "fsr_usb_rp2040", "hardware", "lib"))
UP = os.environ.get("FSR_UPSTREAM", os.path.expanduser("~/.cache/fsr_usb_ch32x035-upstream"))
PRETTY = os.path.join(OUT, "lib", LIB + ".pretty")
M3D = os.path.join(OUT, "lib", "3dmodels")
os.makedirs(PRETTY, exist_ok=True)
os.makedirs(M3D, exist_ok=True)
MODEL_PREFIX = "${KIPRJMOD}/lib/3dmodels/"
GEN = "fsr_usb_ch32x035_build_lib"

# ----------------------------------------------------------------- symbols
rpsyms = {s[1]: s for s in findall(sexp.load(os.path.join(RPLIB, "fsr_usb_rp2040.kicad_sym")), "symbol")}
symbols = [copy.deepcopy(rpsyms[n]) for n in
           ("R", "C", "LED", "SRV05-4", "USB_C_Receptacle_USB2.0_16P", "SW_Push", "TestPoint", "MountingHole",
            "Conn_01x02", "XC6206PxxxMR", "GND", "+3V3", "VBUS", "PWR_FLAG")]


def font(size=1.27):
    return S(":effects", S(":font", S(":size", size, size)))


def sprop(name, val, x, y, hide=False, justify=None):
    p = S(":property", name, val, S(":at", x, y, 0), S(":show_name", ":no"), S(":do_not_autoplace", ":no"))
    if hide:
        p.append(S(":hide", ":yes"))
    eff = font()
    if justify:
        eff.append(S(":justify", Sym(justify)))
    p.append(eff)
    return p


def spin(etype, x, y, ang, name, num, length=2.54):
    return S(":pin", Sym(etype), ":line", S(":at", x, y, ang), S(":length", length),
             S(":name", name, font()), S(":number", num, font()))


# CH32X035F7P6, TSSOP-20 (pinout: CH32X035 datasheet V2.3 p.11 and Table 2-1). Pins grouped by function.
W, H = 15.24, 17.78          # half body size: every pin end on the 2.54 mm grid
L = [("6", "PA0/A0"), ("7", "PA1/A1"), ("10", "PA4/A4"), ("11", "PA5/A5"), None, ("8", "PA2/A2/TX2"),
     ("9", "PA3/A3/RX2"), None, ("12", "PA6/A6"), ("13", "PA7/A7"), ("14", "PB1/A9"), ("5", "PC1/A11")]
R = [("18", "PC17/UDP"), ("17", "PC16/UDM"), None, ("19", "PC18/DIO"), ("20", "PC19/DCK"), None,
     ("2", "PC14/CC1"), ("3", "PC15/CC2"), None, ("1", "PB12"), ("4", "PC3/RST/A13")]
pins = []
for i, p in enumerate(L):
    if p:
        pins.append(spin("bidirectional", -(W + 2.54), 15.24 - 2.54 * i, 0, p[1], p[0]))
for i, p in enumerate(R):
    if p:
        pins.append(spin("bidirectional", W + 2.54, 15.24 - 2.54 * i, 180, p[1], p[0]))
pins.append(spin("power_in", 0, H + 2.54, 270, "VDD", "16"))
pins.append(spin("power_in", 0, -(H + 2.54), 90, "GND", "15"))
mcu = S(":symbol", "CH32X035F7P6", S(":pin_names", S(":offset", 1.016)),
        S(":exclude_from_sim", ":no"), S(":in_bom", ":yes"), S(":on_board", ":yes"), S(":in_pos_files", ":yes"),
        S(":duplicate_pin_numbers_are_jumpers", ":no"),
        sprop("Reference", "U", -W, H + 1.27, justify="left"),
        sprop("Value", "CH32X035F7P6", 1.27, H + 1.27, justify="left"),
        sprop("Footprint", LIB + ":TSSOP-20_4.4x6.5mm_P0.65mm", 0, 0, hide=True),
        sprop("Datasheet", "https://www.wch-ic.com/downloads/CH32X035DS0_PDF.html", 0, 0, hide=True),
        sprop("Description", "WCH CH32X035F7P6: 48 MHz RISC-V MCU, USB 2.0 FS device (internal 1.5k D+ pull-up), "
              "USB PD/Type-C PHY, 12-bit ADC, 62 KB flash, 20 KB RAM, ROM USB bootloader, TSSOP-20", 0, 0, hide=True),
        sprop("ki_keywords", "WCH RISC-V microcontroller USB Type-C", 0, 0, hide=True),
        sprop("ki_fp_filters", "TSSOP*4.4x6.5mm*P0.65mm*", 0, 0, hide=True),
        S(":symbol", "CH32X035F7P6_0_1",
          S(":rectangle", S(":start", -W, H), S(":end", W, -H), S(":stroke", S(":width", 0.254), S(":type", ":default")),
            S(":fill", S(":type", ":background")))),
        S(":symbol", "CH32X035F7P6_1_1", *pins),
        S(":embedded_fonts", ":no"))
symbols.insert(0, mcu)
lib = S(":kicad_symbol_lib", S(":version", 20251024), S(":generator", GEN), S(":generator_version", "10.0"), *symbols)
sexp.save(lib, os.path.join(OUT, "lib", LIB + ".kicad_sym"))
print("symbols:", [s[1] for s in symbols])


# -------------------------------------------------------------- footprints
def set_model(fp, model_file, offset=(0, 0, 0), rot=(0, 0, 0)):
    remove(fp, "model")
    if model_file:
        fp.append(S(":model", MODEL_PREFIX + model_file, S(":offset", S(":xyz", *offset)),
                    S(":scale", S(":xyz", 1, 1, 1)), S(":rotate", S(":xyz", *rot))))


def widen_silk(node, minw=0.15):
    for x in node:
        if isinstance(x, list):
            if x and x[0] in ("fp_line", "fp_arc", "fp_circle", "fp_rect", "fp_poly"):
                lay, st = find(x, "layer"), find(x, "stroke")
                if lay and lay[1] in ("F.SilkS", "B.SilkS") and st:
                    w = find(st, "width")
                    if w and w[1] < minw:
                        w[1] = minw
            widen_silk(x, minw)


def save_fp(fp, name):
    fp[1] = name
    g = find(fp, "generator")
    if g and g[1] == "fsr_usb_rp2040_build_lib":
        g[1] = GEN
    widen_silk(fp)
    sexp.save(fp, os.path.join(PRETTY, name + ".kicad_mod"))


def model_name(fp):
    m = find(fp, "model")
    return m[1].split("/")[-1] if m else None


def tight_courtyard(fp, margin=0.1):
    """Courtyard = union of the pads and the F.Fab body outline + margin (instead of KiCad's 0.25 mm), so the
    parts of this very small board can sit close. Applied to the TSSOP-20, SOT-23 and TS-1187A footprints."""
    xs, ys = [], []
    for p in findall(fp, "pad"):
        at, sz = find(p, "at"), find(p, "size")
        r = at[3] if len(at) > 3 else 0
        w, h = (sz[1], sz[2]) if r in (0, 180) else (sz[2], sz[1])
        xs += [at[1] - w / 2, at[1] + w / 2]; ys += [at[2] - h / 2, at[2] + h / 2]
    for g in fp:
        if isinstance(g, list) and g and g[0] in ("fp_line", "fp_rect", "fp_poly") and find(g, "layer") \
                and find(g, "layer")[1] == "F.Fab":
            pts = [find(g, "start"), find(g, "end")] if g[0] != "fp_poly" else find(g, "pts")[1:]
            xs += [p[1] for p in pts if p]; ys += [p[2] for p in pts if p]
    fp[:] = [x for x in fp if not (isinstance(x, list) and x and x[0] in ("fp_rect", "fp_line", "fp_poly", "fp_circle")
                                   and find(x, "layer") and find(x, "layer")[1] == "F.CrtYd")]
    fp.append(S(":fp_rect", S(":start", round(min(xs) - margin, 3), round(min(ys) - margin, 3)),
                S(":end", round(max(xs) + margin, 3), round(max(ys) + margin, 3)),
                S(":stroke", S(":width", 0.05), S(":type", ":solid")), S(":fill", ":no"), S(":layer", "F.CrtYd")))


# 1) parts already adapted for the RP2040 board: copy (same footprint and KiCad 3D model)
for name in ("R_0402_1005Metric", "R_0603_1608Metric", "C_0402_1005Metric", "C_0603_1608Metric",
             "LED_0603_1608Metric", "SOT-23-3", "SOT-23-6", "MountingHole_2.2mm_M2", "TestPoint_Pad_D1.0mm"):
    fp = sexp.load(os.path.join(RPLIB, "fsr_usb_rp2040.pretty", name + ".kicad_mod"))
    m = model_name(fp)
    if m:
        shutil.copy(os.path.join(RPLIB, "3dmodels", m), os.path.join(M3D, m))
    if name.startswith("SOT-23"):
        tight_courtyard(fp)
    if name == "SOT-23-6":
        # the ESD array sits right behind the BOOT button: no body outline (it would overlap the button's
        # silkscreen), only a pin-1 dot outside the pads
        fp[:] = [x for x in fp if not (isinstance(x, list) and x and x[0] in ("fp_line", "fp_poly", "fp_arc", "fp_circle")
                                       and find(x, "layer") and find(x, "layer")[1] == "F.SilkS")]
        fp.append(S(":fp_circle", S(":center", -2.2, -1.45), S(":end", -2.05, -1.45),
                    S(":stroke", S(":width", 0.1), S(":type", ":solid")), S(":fill", ":yes"), S(":layer", "F.SilkS")))
    save_fp(fp, name)

# 2) TS-1187A switch: same footprint, own 3D model (see make_models.py)
fp = sexp.load(os.path.join(RPLIB, "fsr_usb_rp2040.pretty", "SW_Push_1P1T_XKB_TS-1187A.kicad_mod"))
set_model(fp, "SW_XKB_TS-1187A.step")
tight_courtyard(fp)
save_fp(fp, "SW_Push_1P1T_XKB_TS-1187A")
here = os.path.dirname(os.path.abspath(__file__))
if shutil.which("freecadcmd"):
    out = os.path.join(M3D, "SW_XKB_TS-1187A.step")
    subprocess.run(["freecadcmd", "-c", "import sys; sys.argv=['x', %r]; exec(open(%r).read())"
                    % (out, os.path.join(here, "make_models.py"))], check=True, capture_output=True)
elif not os.path.exists(os.path.join(M3D, "SW_XKB_TS-1187A.step")):
    print("WARNING: freecadcmd not found, switch 3D model missing")

# 3) USB-C SHOU HAN TYPE-C 16PIN 2MD(073) (C2765186): the RP2040 board's footprint (drawn from the maker's
#    drawing on the EasyEDA/JLC origin, pin-in-paste shell legs). 3D model: KiCad's GCT USB4105 16P top-mount
#    receptacle, which has the same pad pattern and body (8.94 x 7.35 mm, mouth 7.35 mm ahead of the pad row);
#    its footprint origin is 1.30 mm further back than this one, hence the -1.30 mm model y offset.
fp = sexp.load(os.path.join(RPLIB, "fsr_usb_rp2040.pretty", "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073.kicad_mod"))
gct = "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step"
set_model(fp, gct, offset=(0, -1.3, 0))
shutil.copy(os.path.join(UP, "kicad-packages3D", "Connector_USB.3dshapes", gct), os.path.join(M3D, gct))
for d in findall(fp, "descr"):
    d[1] = d[1].replace("top mount, from", "top mount (3D model: GCT USB4105, same body), from")
save_fp(fp, "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073")

# 4) TSSOP-20 4.4 x 6.5 mm, 0.65 mm pitch (KiCad library; model path, courtyard 0.1 mm around pads + body)
fp = sexp.load(os.path.join(UP, "kicad-footprints", "Package_SO.pretty", "TSSOP-20_4.4x6.5mm_P0.65mm.kicad_mod"))
set_model(fp, "TSSOP-20_4.4x6.5mm_P0.65mm.step")
tight_courtyard(fp)
shutil.copy(os.path.join(UP, "kicad-packages3D", "Package_SO.3dshapes", "TSSOP-20_4.4x6.5mm_P0.65mm.step"),
            os.path.join(M3D, "TSSOP-20_4.4x6.5mm_P0.65mm.step"))
save_fp(fp, "TSSOP-20_4.4x6.5mm_P0.65mm")

# 5) JST GH 1.25 mm, 2 pins, SMD side entry (SM02B-GHS-TB land pattern from KiCad's library = JST drawing).
#    The JLC part (Hong Cheng HC-GH1.25-2PWT, C53151897) has exactly this land pattern in JLC's library, with
#    its origin midway between the contact row and the mounting-pad row. KiCad's origin is 0.25 mm towards
#    the contacts, so everything is moved +0.25 mm in y: CPL Mid X/Y = JLC origin, rotation offset 0.
#    Mating face at y = +2.725 (the mounting pads reach 0.225 mm beyond it).
fp = sexp.load(os.path.join(UP, "kicad-footprints", "Connector_JST.pretty",
                            "JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal.kicad_mod"))
DY = 0.25


def shift(node):
    for x in node:
        if isinstance(x, list) and x:
            if x[0] in ("at", "start", "end", "center", "mid") and len(x) >= 3 and isinstance(x[2], (int, float)):
                x[2] = round(x[2] + DY, 4)
            elif x[0] == "xy":
                x[2] = round(x[2] + DY, 4)
            elif x[0] not in ("model",):
                shift(x)


for x in fp:
    if isinstance(x, list) and x and x[0] in ("fp_line", "fp_rect", "fp_poly", "fp_arc", "fp_circle", "fp_text", "pad", "property"):
        shift(x)
for p in findall(fp, "property"):
    if p[1] == "KiLib_Generator":
        fp.remove(p)
for d in findall(fp, "descr"):
    d[1] = ("JST GH SM02B-GHS-TB land pattern (KiCad library), origin moved 0.25 mm to the centre between the "
            "contact and mounting-pad rows (= JLC/EasyEDA origin of HC-GH1.25-2PWT, LCSC C53151897). On the "
            "fsr_usb_ch32x035 board the pin nearer the board's middle is +3V3 (J1, J3: pin 1; J2, J4: pin 2) and "
            "the other pin is the FSR input. Mating face at y=+2.725. " + d[1].split("(")[-1].rstrip(")"))
gh = "JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal.step"
set_model(fp, gh, offset=(0, -DY, 0))
shutil.copy(os.path.join(UP, "kicad-packages3D", "Connector_JST.3dshapes", gh), os.path.join(M3D, gh))
save_fp(fp, "JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC")

# 6) JLCPCB tooling hole (generated from JLC's rules)
import tooling_hole
tooling_hole.write(OUT)

print("footprints:", sorted(os.listdir(PRETTY)))
print("models:", sorted(os.listdir(M3D)))
