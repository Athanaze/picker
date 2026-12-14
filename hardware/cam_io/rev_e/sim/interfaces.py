"""Simulate Rev E3 interfaces in ngspice and verify KiCad, BOM and firmware inputs."""
import argparse
import concurrent.futures
import csv
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
REV = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REV.parent / "sim/power"))
import run as common

RAILS = (6.85, 6.99, 7.13, 7.40)
# Standard combinations from the shared signal deck plus alternate loads.
CASES = {f"{name}_{ua}uA": (name, ua) for name in common.CASES["signals"]
         for ua in (12, 30, 65)}
CASES.update(clamp=("weak_drive", 65), pulldown=("weak_drive", 65))


def check_design():
    """Inspect the exported schematic, assembly list and the firmware pin fixture."""
    with tempfile.TemporaryDirectory() as folder:
        xml = Path(folder) / "io.xml"
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml",
                        "-o", xml, REV / "design/cam_io.kicad_sch"], check=True)
        subprocess.run([sys.executable, REV / "firmware/tests/netlist.py", xml], check=True)
        circuit = ET.parse(xml)
    with (REV / "design/production/bom_jlcpcb.csv").open(encoding="utf-8-sig") as f:
        bom = {ref.strip(): row["LCSC Part #"] for row in csv.DictReader(f)
               for ref in row["Designator"].split(",")}
    parts = {c.get("ref"): c.findtext("fields/field[@name='LCSC']")
             for c in circuit.findall("components/comp")}
    pins = {(n.get("ref"), n.get("pin")): net.get("name").lstrip("/")
            for net in circuit.findall("nets/net") for n in net.findall("node")}

    def expect(ref, code, nodes):
        if parts[ref] != code or bom[ref] != code:
            raise ValueError(f"Check part and BOM for {ref}, expected {code}")
        for i, node in enumerate(nodes.split(), 1):
            if node != "-" and pins[ref, str(i)] != node:
                raise ValueError(f"Check {ref}.{i}, expected {node}")

    expect("R21", "C25744", "SENSE_N +3V3")
    for i, axis in enumerate(("PAN", "TILT")):
        n, rail = i + 1, axis + "7"
        expect(f"U{3+i}", "C22445513", f"- FB{n} GND PWR{n} SS{n} SW{n} BST{n} VIN GND MODE{n}")
        expect(f"J{5+i}", "C587036", f"GND {rail} PWM{n}")
        for k, (code, nodes) in enumerate([
                ("C852635", f"{rail} FB{n}"), ("C844262", f"FB{n} GND"),
                ("C25879", f"{axis} BASE{n}"), ("C25744", f"BASE{n} GND"),
                ("C25900", f"{rail} INV{n}"), ("C25867", f"{rail} SIG{n}"),
                ("C25890", f"SIG{n} GND"), ("C22962", f"SIG{n} PWM{n}")]):
            expect(f"R{30+8*i+k}", code, nodes)
        expect(f"Q{6+2*i}", "C20526", f"BASE{n} GND INV{n}")
        expect(f"Q{7+2*i}", "C20526", f"INV{n} GND SIG{n}")
        expect(f"R{26+2*i}", "C25744", f"{rail} PWR{n}")
        expect(f"R{27+2*i}", "C25879", f"PWR{n} GND")
        expect(f"Q{4+i}", "C20526", "PWR2 GND LINK" if i else "PWR1 LINK SENSE_N")
        expect(f"R{22+2*i}", "C25117", f"REL{n} RB{n}")
        expect(f"R{23+2*i}", "C25744", f"RB{n} GND")
        expect(f"Q{2+i}", "C20526", f"RB{n} GND COIL{n}")
        expect(f"D{6+i}", "C8598", f"VIN COIL{n}")
        expect(f"K{n}", "C771743", f"OUT{n} COIL{n} AUX{n} VIN")
        expect(f"F{2+i}", "C135409", f"VIN AUX{n}")
        expect(f"J{3+i}", "C474892", f"OUT{n} GND")
    for i in range(8):
        n = i + 1
        expect(f"J{7+i}", "C49257", f"VSW{n} GND EXT{n}")
        expect(f"R{46+i}", "C22962", f"+3V3 VSW{n}")
        expect(f"R{5+2*i}", "C11702", f"EXT{n} LIM{n}")
        expect(f"R{6+2*i}", "C25744", f"LIM{n} +3V3")
        expect(f"C{12+i}", "C1525", f"LIM{n} GND")
    for filename, snippets in {
            "board.h": ["PAN = 0, TILT = 1, RELAY1 = 7, RELAY2 = 8, STATUS = 9, POWER_N = 12"],
            "board.c": ["TIM2(0x28) = 47", "TIM2(0x2c) = 19999",
                        "unsigned bits = c->armed ? (c->relays & 3u) : 0",
                        "BSHR(GPIOB) = (bits << RELAY1) | ((bits ^ 3u) << (16 + RELAY1))",
                        "return !(INDR(GPIOB) & BIT(POWER_N))", "mode(GPIOB,POWER_N,PULL)",
                        "mode(port,switch_pin[i],PULL)", "mode(GPIOA,PAN,ALT_PUSH_PULL)",
                        "mode(GPIOA,TILT,ALT_PUSH_PULL)"]}.items():
        source = (REV / "firmware/src" / filename).read_text()
        for snippet in snippets:
            if snippet not in source:
                raise ValueError(f"Review firmware assumption {snippet}")


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError(f"Review common deck assumption {old}")
    return text.replace(old, new)


def buffer(deck, supply):
    deck = replace(deck, f"R35 {supply} sig 1k", f"R35 {supply} sig 1.5k")
    return replace(deck, "R36 sig 0 4.7k", "R36 sig 0 3.3k")


# First inject faults with both rails still high. Then inhibit during a 10 ms
# startup ramp. Last PG opens 64 us after both rails reach 90 percent.
PG = """Cpb12 sense_n 0 5p
Vbad1 bad1 0 PWL(0 0 3.65m 0 3.65001m 1 3.75m 1 3.75001m 0
+ 4.1m 0 4.10001m 1 14.064m 1 14.06401m 0)
Vbad2 bad2 0 PWL(0 0 3.82m 0 3.82001m 1 3.92m 1 3.92001m 0
+ 4.1m 0 4.10001m 1 14.064m 1 14.06401m 0)
.model pg SW(Ron=40 Roff=1G Vt=.5 Vh=.1)
Spg1 b4 0 bad1 0 pg
Spg2 b5 0 bad2 0 pg
.meas tran handover_min MIN v(sense_n) FROM=2m TO=2.02m
.meas tran pan_fault FIND v(sense_n) AT=3.7m
.meas tran tilt_fault FIND v(sense_n) AT=3.87m
.meas tran pan_sink FIND v(b4) AT=3.7m
.meas tran tilt_sink FIND v(b5) AT=3.87m
.meas tran pg_release FIND v(sense_n) AT=3.8m
.meas tran startup_hold MIN v(sense_n) FROM=5m TO=14.063m
.meas tran startup_good FIND v(sense_n) AT=14.1m
.meas tran fault_delay TRIG v(bad1) VAL=.5 RISE=1 TARG v(sense_n) VAL=1.8 TD=3.64m RISE=1
.meas tran startup_delay TRIG v(bad1) VAL=.5 FALL=2 TARG v(sense_n) VAL=.7 TD=14m FALL=1"""

CLAMP = """* Hypothetical silicon input clamp into a stiff internal rail
Vlogic logic 0 3.3
Dinput pwm logic input_d
.model input_d D(Is=1n N=1.5 Rs=5 Cjo=5p)
.meas tran clamp_current FIND i(Vlogic) AT=800u"""


def simulate(circuit, params):
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "corner.inc").write_text(".param " + params + "\n")
        (Path(folder) / "test.cir").write_text(circuit)
        out = subprocess.run(["ngspice", "-b", "test.cir"], cwd=folder, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    values = common.read_log(out.stdout, circuit)
    out.check_returncode()
    return values


def run(pair):
    voltage, name = pair
    case, ua = CASES[name]
    params = re.sub(r"servo=\S+", f"servo={voltage}", common.CASES["signals"][case])
    deck = buffer(common.deck("signals", case), "rail")
    for old, new in (("PA6/PA7", "PA0/PA1"), ("PB0/PB1", "PB7/PB8"),
                     ("VAL=.99", "VAL=.7"), ("VAL=2.31", "VAL=1.8"),
                     (".meas tran sense_at FIND v(pan) WHEN v(sense_n)=.99 FALL=2", PG)):
        deck = replace(deck, old, new)
    deck = replace(deck, "5m 0 11m 6)", "5m 0 15m {servo})", 2)
    # 3 mA is still above the G3F's 0.6 V / 440 ohm release reference.
    # A 1 mA threshold tracks further decay without assuming contact timing.
    deck = replace(deck, ".end", """.meas tran decay_1ma TRIG v(rel) VAL=1.5 FALL=1 TARG i(Lwind) VAL=1m FALL=1
.end""")
    if name != "pulldown":
        deck = replace(deck, ".end", """.meas tran width33 TRIG v(pwm) VAL=3.3 RISE=1 TARG v(pwm) VAL=3.3 FALL=1
.end""")
    pulls = "".join(f"B{n} io {n} I={ua}u*min(1,max(0,(v(io)-v({n}))/.1))\n"
                    for n in ("lim", "sense_n"))
    deck = replace(deck, ".include corner.inc", ".include corner.inc\n" + pulls)
    if name == "clamp":
        deck = replace(deck, "Cservo pwm 0 {cload}", "Cservo pwm 0 {cload}\n" + CLAMP)
    if name == "pulldown":
        params = replace(params, "rload=10k", "rload=2k")
    v = simulate(deck, params)
    if name != "pulldown":
        common.check("signals", {name: v})
        if abs(v["width33"] - .0015) > 5e-6:
            raise ValueError(f"Pulse accuracy at 3.3 V for {name} at {voltage} V")
    high = ("neither", "pan_only", "tilt_only", "lim_hi", "pan_fault", "tilt_fault", "startup_hold")
    if not (max(v[k] for k in ("lim_lo", "both", "pg_release", "startup_good")) < .7
            and min(v[k] for k in high) > 1.8 and 0 < -v["gpio_rel"] < .006
            and 0 < v["demag"] < v["decay_1ma"] < .0165
            and 0 < -v["gpio_pwm"] < .003 and max(v["pan_sink"], v["tilt_sink"]) < .4
            and 0 < v["fault_delay"] < 10e-6 and 0 < v["startup_delay"] < 10e-6):
        raise ValueError((voltage, name, v))
    if name == "clamp" and not 0 < v["clamp_current"] < .002:
        raise ValueError((voltage, name, v))
    if name == "pulldown" and not 2.5 < v["pwm_hi"] < 3.3:
        raise ValueError("Review predicted heavy-load failure")
    return f"{voltage:.2f}V_{name}", v


def modes():
    rows = {}
    deck = buffer(common.deck("modes", ""), "pan")
    for voltage in (6.99, 7.40):
        for key, case in common.CASES["modes"].items():
            params = re.sub(r"(v[pt])=6\b", rf"\g<1>={voltage}", case)
            rows[f"{voltage:.2f}V_{key}"] = simulate(deck, params)
    common.check("modes", rows)
    for name, values in rows.items():
        if name.endswith(("usb_high", "usb_low")) and values["sense"] < 1.8:
            raise ValueError(f"False power indication with USB only {name}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    check_design()
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        signals = dict(pool.map(run, [(v, k) for v in RAILS for k in CASES]))
    data = {"signals": signals, "modes": modes()}
    path = HERE / "interfaces.json"
    if args.write:
        path.write_text(json.dumps(data, indent=2) + "\n")
    else:
        ref = json.loads(path.read_text())
        if ref.keys() != data.keys():
            raise ValueError("Review stored interface groups")
        for group, cases in data.items():
            if ref[group].keys() != cases.keys():
                raise ValueError(f"Review {group} cases")
            for name, values in cases.items():
                old = ref[group][name]
                if old.keys() != values.keys() or any(
                        not math.isclose(x, old[k], rel_tol=.001, abs_tol=1e-9) for k, x in values.items()):
                    raise ValueError(f"Review changed results for {name}")
    print(f"Checked {len(signals)} signal and {len(data['modes'])} power-sequence cases.")
    print("2 kΩ pull-down falls below 3.3 V. Measure actual servo threshold and clamp current.")


if __name__ == "__main__":
    main()
