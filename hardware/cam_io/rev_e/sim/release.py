"""Check the Rev E5 filter against KiCad, the assembly BOM and the passive ngspice deck."""
import csv
from dataclasses import replace
import math
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from phase import Case, HIGH, LIMIT, LOW, NOM, UPPER_CAP

# Same divider throughout. Treat 5 A as a simulated overload on one rail.
LOW_STATIC = .591 * (1 + 21300 * .9975 / (2000 * 1.0025))
CASES = {
    "Nominal": NOM,
    "High static": HIGH,
    "Low bus": LOW,
    "Upper capacitance": Case(LOW_STATIC, 12., 500e3, 3.76e-6, UPPER_CAP, 2.),
    "Overload": replace(HIGH, load=5.),
}

HERE = Path(__file__).resolve().parent
DESIGN = HERE.parent / "design"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def check_banks():
    """A different part, lost placement or changed rail requires a fresh bias and loop review."""
    with tempfile.TemporaryDirectory() as folder:
        xml = Path(folder) / "filter.xml"
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml",
                        "-o", xml, DESIGN / "cam_io.kicad_sch"], check=True)
        circuit = ET.parse(xml)
    parts = {c.get("ref"): c.findtext("fields/field[@name='LCSC']")
             for c in circuit.findall("components/comp")}
    pins = {(n.get("ref"), n.get("pin")): net.get("name").lstrip("/")
            for net in circuit.findall("nets/net") for n in net.findall("node")}
    bom = {}
    with (DESIGN / "production/bom_jlcpcb.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            for ref in row["Designator"].split(","):
                ref = ref.strip()
                check(ref not in bom, f"Duplicate BOM placement {ref}")
                bom[ref] = row["LCSC Part #"]

    def verify(ref, code, a, b):
        check(bom.get(ref) == parts.get(ref) == code, f"{ref} must be {code} in BOM and schematic")
        check((pins.get((ref, "1")), pins.get((ref, "2"))) == (a, b), f"Check {ref} on {a}, {b}")

    for n in (22, 23, 37, 38, 30, 31, 41, 42):
        verify(f"C{n}", "C12891", "VIN", "GND")
    banks = {"PAN7": (25, 26, 27, 39, 45, 46), "TILT7": (33, 34, 35, 43, 47, 48)}
    for i, (rail, numbers) in enumerate(banks.items()):
        expected = {f"C{n}" for n in numbers}
        actual = {ref for ref in parts if ref.startswith("C")
                  and {pins.get((ref, "1")), pins.get((ref, "2"))} == {rail, "GND"}}
        check(actual == expected, f"Recalculate {rail} bank for {sorted(actual)}")
        for ref in expected:
            verify(ref, "C12891", rail, "GND")
        fb = f"FB{i+1}"
        verify(f"L{i+1}", "C5359261", f"SW{i+1}", rail)
        verify(f"C{28+8*i}", "C1594", rail, fb)
        verify(f"R{30+8*i}", "C852635", rail, fb)
        verify(f"R{31+8*i}", "C844262", fb, "GND")
    print("Verified six C12891 per output, input banks, inductors and feedback against KiCad and BOM.")


def run():
    check_banks()
    notes = (HERE / "filter.md").read_text()
    source = notes.split("```spice\n")[1].split("```")[0]
    check(".param v0=7.1273605 vin=12.6 lval=5.64u cval=42u freq=500k load=3\n" in source,
          "Check standalone deck against the high-static case")
    rows = notes.split("## Load release")[1].splitlines()
    rows = [l for l in rows if l.startswith("| ")][1:]
    with tempfile.TemporaryDirectory() as tmp:
        deck = Path(tmp) / "release.cir"
        for name, line in zip(CASES, rows, strict=True):
            case = CASES[name]
            label, *values = line.strip("| ").split(" | ")
            v0, vin, khz, load, uH, uF, peak, spice, usec = [float(v.split()[0]) for v in values]
            inputs = (vin, khz, load, uH, uF)
            expected = (case.vin, case.freq/1e3, case.load, case.inductance*1e6, case.cap*1e6)
            check(label == name and abs(v0-case.target) < .00051
                  and all(math.isclose(a, b) for a, b in zip(inputs, expected, strict=True)),
                  f"Changed inputs in {name}")
            params = (f".param v0={case.target:.7f} vin={vin:g} lval={uH:g}u "
                      f"cval={uF:g}u freq={khz:g}k load={load:g}")
            deck.write_text(re.sub(r"^\.param v0=.*$", params, source, flags=re.M))
            result = subprocess.run(["ngspice", "-b", str(deck)], cwd=tmp,
                                    capture_output=True, text=True, check=True)

            def measured(key):
                return float(re.search(rf"^{key}\s*=\s*(\S+)", result.stdout, re.M)[1])
            v = measured("v_free")
            t = measured("t_zero") * 1e6
            ripple = case.target * (1 - case.target/vin) / (case.inductance * case.freq)
            ipk = case.load + ripple/2
            bound = math.sqrt(case.target**2 + case.inductance/case.cap*ipk**2)
            check(abs(v-spice) < .001 and abs(t-usec) < .001 and abs(bound-peak) < .001,
                  f"Check documented result for {name}")
            check(abs(v-case.peak(1., 0.)) < .002, f"Revisit turn-off agreement for {name}")
            check((v > LIMIT) == (name == "Overload"), f"Revisit voltage limit for {name}")
            print(f"{name}   {v:.4f} V   {t:.4f} µs   {0.5*uF*(LIMIT**2-v**2):+.2f} µJ to ceiling")


if __name__ == "__main__":
    run()
