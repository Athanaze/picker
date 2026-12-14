"""Cross-check the exported KiCad netlist, PCB and selected supplier pinouts."""
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from placement import check, DESIGN, findall, find


def input_checks(nets):
    """HRO TYPE-C-31-D-06A uses two unconnected SBU contacts. Four shell stakes share SH."""
    for ref, expected in {
        "J1": {"A1": "GND", "A4": "VBUS", "A5": "CC1", "A6": "USB_DP", "A7": "USB_DM",
               "A8": "NC", "A9": "VBUS", "A12": "GND", "B1": "GND", "B4": "VBUS", "B5": "CC2",
               "B6": "USB_DP", "B7": "USB_DM", "B8": "NC", "B9": "VBUS", "B12": "GND", "SH": "GND"},
        "R1": {"1": "CC1", "2": "GND"},
        "R2": {"1": "CC2", "2": "GND"},
        "Q1": {"1": "GATE", "2": "FUSED", "3": "VIN"},
        "D8": {"1": "VIN", "2": "GATE"},
        "R54": {"1": "GATE", "2": "GND"},
        "C20": {"1": "VIN", "2": "GND"},
    }.items():
        actual = {pin: name for (r, pin), name in nets.items() if r == ref}
        check(actual.keys() == expected.keys(), f"{ref}: contacts {actual.keys() ^ expected.keys()}")
        for pin, name in expected.items():
            check(actual[pin] == name, f"{ref}.{pin}: expected {name}, found {actual[pin]}")


def function_checks(nets):
    input_checks(nets)

    def expect(ref, pin, name):
        actual = nets.get((ref, str(pin)))
        check(actual == name, f"{ref}.{pin}: expected {name}, found {actual}")

    def pins(ref, names):
        for i, name in enumerate(names.split(), 1):
            expect(ref, i, name)

    # WCH G8R6 QSOP28. PC17 dual-use USB data and ROM entry.
    pins("U1", "NC USB_DM USB_DP NC NC +3V3 GND NC PAN TILT NC NC LIM1 LIM2 "
               "LIM3 LIM4 LIM5 LIM6 LIM7 NC LIM8 REL1 REL2 LED NC NC SENSE_N NC")
    pins("R3", "BOOT USB_DP")
    pins("C4", "+3V3 GND")
    pins("C5", "+3V3 GND")
    for i, n in enumerate((13,14,15,16,17,18,19,21), 1):
        expect("U1", n, f"LIM{i}")
        pins(f"J{i+6}", f"VSW{i} GND EXT{i}")
        pins(f"R{i+45}", f"+3V3 VSW{i}")
    pins("SW1", "+3V3 BOOT")
    pins("U2", "GND +3V3 VBUS")  # Torex SOT-23. EasyEDA symbol labels disagree.
    pins("D1", "USB_DM GND NC NC +3V3 USB_DP")
    pins("D2", "GND AN")
    pins("D3", "EXT1 GND EXT2 EXT3 +3V3 EXT4")
    pins("D4", "EXT5 GND EXT6 EXT7 +3V3 EXT8")
    pins("J2", "JACK GND GND")
    pins("F1", "JACK FUSED")
    pins("C60", "VIN GND")
    pins("D5", "VIN GND")
    for i, rail in enumerate(("PAN7", "TILT7"), 1):
        pins(f"U{i+2}", f"NC FB{i} GND PWR{i} SS{i} SW{i} BST{i} VIN GND MODE{i}")
        q = 13 + 8*i
        t = 22 + 8*i
        for idx in [q,q+1,q+2,33+4*i,34+4*i]:
            pins(f"C{idx}", "VIN GND")
        for idx in [q+4,q+5,q+6,35+4*i,43+2*i,44+2*i]:
            pins(f"C{idx}", f"{rail} GND")
        pins(f"C{q+7}", f"{rail} FB{i}")
        pins(f"C{36+4*i}", f"SS{i} GND")
        pins(f"R{54+i}", f"MODE{i} GND")
        pins(f"R{t}", f"{rail} FB{i}")
        pins(f"R{t+1}", f"FB{i} GND")
        pins(f"R{t+5}", f"{rail} SIG{i}")
        pins(f"R{t+6}", f"SIG{i} GND")
        pins(f"R{t+7}", f"SIG{i} PWM{i}")
        pins(f"L{i}", f"SW{i} {rail}")
        pins(f"C{16+8*i}", f"BST{i} SW{i}")
        pins(f"J{i+4}", f"GND {rail} PWM{i}")
        pins(f"Q{4+2*i}", f"BASE{i} GND INV{i}")
        pins(f"Q{5+2*i}", f"INV{i} GND SIG{i}")
        pins(f"K{i}", f"OUT{i} COIL{i} AUX{i} VIN")
        pins(f"D{i+5}", f"VIN COIL{i}")
        pins(f"Q{i+1}", f"RB{i} GND COIL{i}")
        pins(f"J{i+2}", f"OUT{i} GND")
        pins(f"F{i+1}", f"VIN AUX{i}")
    pins("Q4", "PWR1 LINK SENSE_N")
    pins("Q5", "PWR2 GND LINK")


def verify_pins(bom, footprints):
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/"export.xml"
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml",
                        "--output", path, DESIGN/"cam_io.kicad_sch"], check=True)
        xml = ET.parse(path)
    codes = {ref: code for code, row in bom.items() for ref in row["refs"]}
    listed = {}
    for c in xml.findall("components/comp"):
        ref = c.get("ref")
        code = c.findtext('fields/field[@name="LCSC"]')
        if not code:
            check(ref.startswith("H"), f"{ref}: missing part code")
            continue
        listed[ref] = code
        check(c.findtext("footprint") == footprints[ref][1], f"{ref}: schematic footprint")
        check(c.findtext('fields/field[@name="MPN"]') == bom[code]["mpn"], f"{ref}: schematic MPN")
    check(codes == listed, "BOM disagrees with schematic")
    nets = {}
    for net in xml.findall("nets/net"):
        for pin in net.findall("node"):
            nets[pin.get("ref"), pin.get("pin")] = net.get("name")
    seen = set()
    for ref, fp in footprints.items():
        for p in findall(fp, "pad"):
            if p[2] == "np_thru_hole":
                continue
            key = ref, p[1]
            name = find(p, "net")
            check(name and name[-1] == nets.get(key), f"{ref}.{p[1]}: board/schematic mismatch")
            seen.add(key)
    check(seen == set(nets), f"Unplaced pins {set(nets) - seen}")
    function_checks({k: "NC" if v.startswith("unconnected-") else v.removeprefix("/")
                     for k, v in nets.items()})
    print(f"Matched {len(nets)} schematic pins and checked selected pin functions.")
