"""Cross-check the exported KiCad netlist, PCB and selected supplier pinouts."""
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from placement import check, DESIGN, findall, find


def input_checks(nets):
    """GCT USB4145 uses two unconnected SBU contacts. Four shell stakes share SH."""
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

    # LQFP48 power, reset, PA6/PA7 TIM3, PB0/PB1, PA11/PA12 and boot.
    for name, numbers in {
        "+3V3": (1, 9, 24, 36, 48), "GND": (8, 23, 35, 47),
        "NRST": (7,), "BOOT": (44,), "PAN": (16,), "TILT": (17,),
        "REL1": (18,), "REL2": (19,), "USB_DM": (32,), "USB_DP": (33,),
        "LED": (25,), "SENSE_N": (26,), "NC": (30, 31, 34, 37),
    }.items():
        for n in numbers:
            expect("U1", n, name)
    for i, n in enumerate((10, 11, 12, 13, 14, 15, 21, 22), 1):
        expect("U1", n, f"LIM{i}")
        pins(f"J{i+6}", f"VSW{i} GND EXT{i}")
        pins(f"R{i+45}", f"+3V3 VSW{i}")
    pins("SW1", "+3V3 BOOT")
    pins("SW2", "GND NRST")
    pins("U2", "GND +3V3 VBUS")  # Torex SOT-23. EasyEDA symbol labels disagree.
    pins("D1", "USB_DM GND NC NC +3V3 USB_DP")
    pins("D2", "GND AN")
    pins("D3", "EXT1 GND EXT2 EXT3 +3V3 EXT4")
    pins("D4", "EXT5 GND EXT6 EXT7 +3V3 EXT8")
    pins("J2", "JACK GND NC")
    pins("F1", "JACK FUSED")
    pins("D5", "VIN GND")
    for i, rail in enumerate(("PAN6", "TILT6"), 1):
        pins(f"U{i+2}", f"GND SW{i} VIN FB{i} NC BST{i}")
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
