#!/usr/bin/env python3
"""Run ngspice and check the electrical assumptions against the design generator."""
import argparse
import concurrent.futures
import hashlib
import json
import math
import re
import runpy
import subprocess
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TI_SHA256 = "52a568f08f1eed44961238a1ff10b68c2ce1faa1cdf2c24659b17b1f820f0026"
CASES = {
    "entry": {
        "cold": "vs=12 rise=2m lead=.10 ind=1u bulk_esr=.08 cin=30u",
        "reverse": "vs=-12.6 rise=2m lead=.10 ind=1u bulk_esr=.08 cin=30u",
        "hot_short": "vs=12.6 rise=.1u lead=.05 ind=.5u bulk_esr=.04 cin=60u",
        "hot_high_esr": "vs=12.6 rise=.1u lead=.05 ind=2u bulk_esr=.3 cin=30u",
        "hot_long": "vs=12.6 rise=.1u lead=.05 ind=2u bulk_esr=.08 cin=30u",
    },
    "signals": {
        "nominal": "gain=100 servo=6.014 gpio=3.3 rload=100k cload=200p supply=12 winding=400 ind=.3 filter=100n",
        "low": "gain=60 servo=5.75 gpio=2.75 rload=10k cload=2n supply=10.2 winding=440 ind=1 filter=120n",
        "high": "gain=300 servo=6.28 gpio=3.4 rload=1Meg cload=100p supply=12.6 winding=360 ind=.1 filter=70n",
        "weak_drive": "gain=60 servo=6.28 gpio=2.75 rload=10k cload=2n supply=12.6 winding=360 ind=1 filter=100n",
    },
    "module": {
        "nominal": "supply=3.3 rl=1k ru=10k cm=100n filter=100n",
        "strong_pullup": "supply=3.15 rl=1k ru=1k cm=220n filter=120n",
        "weak_pullup": "supply=3.45 rl=1k ru=100k cm=220n filter=100n",
    },
    "modes": {
        "barrel_only": "vp=6 vt=6 usb=0 gpio=0 driver=1G",
        "pan_only": "vp=6 vt=0 usb=0 gpio=0 driver=1G",
        "tilt_only": "vp=0 vt=6 usb=0 gpio=0 driver=1G",
        "usb_high": "vp=0 vt=0 usb=3.3 gpio=3.3 driver=1",
        "usb_low": "vp=0 vt=0 usb=3.3 gpio=0 driver=1",
    },
    "ripple": {
        "nominal": "vs=12 lead=.10 esr=.08 cin=15u period=2.5u on=.54 phase=0",
        "reduced": "vs=11.4 lead=.20 esr=.08 cin=10u period=3.448276u on=.60 phase=0",
        "low_esr": "vs=11.4 lead=.20 esr=.04 cin=10u period=3.448276u on=.60 phase=0",
        "staggered": "vs=12.6 lead=.05 esr=.08 cin=10u period=2.5u on=.51 phase=1.25u",
    },
    "fault": {"short": ""},
    "dual": {
        "nominal": "vs=12 lead=.10 bulk_esr=.08 cin=15u cout=43u ind=10u dcr=57m wire=.08 esr=.003 iset=1.5 lag=0",
        "low": "vs=11.4 lead=.20 bulk_esr=.08 cin=10u cout=30u ind=8u dcr=75m wire=.13 esr=.006 iset=.75 lag=0",
        "offset": "vs=12.6 lead=.05 bulk_esr=.1 cin=10u cout=30u ind=12u dcr=57m wire=.08 esr=.003 iset=.75 lag=75u",
    },
}


def check_design():
    """Reject stale assumptions when design.py changes. Does not replace ERC."""
    rows = runpy.run_path(str(HERE.parents[1] / "design/scripts/design.py"))["C"]
    parts = {p["ref"]: p for p in rows}

    def expect(ref, value, nodes=None):
        p = parts[ref]
        observed = " ".join(p["pins"].values())
        actual = p["lcsc"] if value.startswith("C") else p["value"]
        if actual != value or (nodes and observed != nodes):
            raise ValueError(f"Review simulation for {ref}: found {actual} on {observed}")

    expect("Q1", "C16072", "VIN VIN VIN GND FUSED FUSED FUSED FUSED")
    expect("D5", "C19077567", "VIN GND")
    expect("F1", "C57525", "JACK FUSED")
    expect("C20", "C2982822", "VIN GND")
    expect("R21", "10k", "SENSE_N +3V3")
    for i, axis in enumerate(["PAN", "TILT"]):
        n = str(1 + i)
        rail = axis + "6"
        expect("U" + str(i + 3), "C311983", f"GND SW{n} VIN FB{n} NC BST{n}")
        expect("L" + n, "C2983092", f"SW{n} {rail}")
        for k, (code, nodes) in enumerate([
            ("C14663", "VIN GND"), ("C12891", "VIN GND"), ("C12891", "VIN GND"),
            ("C14663", f"BST{n} SW{n}"), *[("C12891", rail + " GND")] * 3,
            ("C28262", f"{rail} FB{n}"),
        ]):
            expect(f"C{21+i*8+k}", code, nodes)
        for k, (value, nodes) in enumerate([
            ("100k", f"{rail} FB{n}"), ("11k", f"FB{n} GND"),
            ("2k2", f"{axis} BASE{n}"), ("10k", f"BASE{n} GND"),
            ("4k7", f"{rail} INV{n}"), ("1k", f"{rail} SIG{n}"),
            ("4k7", f"SIG{n} GND"), ("220R", f"SIG{n} PWM{n}"),
        ]):
            expect(f"R{30+8*i+k}", value, nodes)
        expect(f"Q{6+i*2}", "C20526", f"BASE{n} GND INV{n}")
        expect(f"Q{7+i*2}", "C20526", f"INV{n} GND SIG{n}")
        expect(f"R{22+i*2}", "470R", f"REL{n} RB{n}")
        expect(f"R{23+i*2}", "10k", f"RB{n} GND")
        expect(f"Q{2+i}", "C20526", f"RB{n} GND COIL{n}")
        expect(f"D{6+i}", "C8598", f"VIN COIL{n}")
        expect(f"K{n}", "C93716", f"OUT{n} COIL{n} AUX{n} VIN")
        expect(f"F{2+i}", "C910830", f"VIN AUX{n}")
        expect(f"R{26+i*2}", "10k", f"{rail} PWR{n}")
        expect(f"R{27+i*2}", "2k2", f"PWR{n} GND")
        expect(f"Q{4+i}", "C20526", "PWR1 LINK SENSE_N" if not i else "PWR2 GND LINK")
    for i in range(8):
        expect(f"J{7+i}", "C49257", f"VSW{i+1} GND EXT{i+1}")
        expect(f"R{46+i}", "220R", f"+3V3 VSW{i+1}")
        expect(f"R{5+2*i}", "1k", f"EXT{i+1} LIM{i+1}")
        expect(f"R{6+2*i}", "10k", f"LIM{i+1} +3V3")
        expect(f"C{12+i}", "100n", f"LIM{i+1} GND")


def read_log(log, circuit):
    required = re.findall(r"^\.meas tran (\w+)", circuit, re.M)
    values = dict(re.findall(r"^(\w+)\s*=\s*([+\-.0-9Ee]+)\b", log, re.M))
    if not required or set(required) - values.keys() or "aborted" in log:
        raise RuntimeError("Incomplete ngspice analysis\n" + log[-1900:])
    result = {key: float(values[key]) for key in required}
    if not all(map(math.isfinite, result.values())):
        raise ValueError("Nonfinite result")
    return result


def deck(group, name):
    circuit = (HERE / (group + ".cir")).read_text()
    if group == "dual" and name == "offset":
        # This ESR sensitivity case used the original solver tolerances
        # and no additional switch-node parasitic capacitances.
        circuit = re.sub(r"^Csw[12] .*\n", "", circuit, flags=re.M)
        circuit = re.sub(r"^\.options .*", ".options method=gear reltol=0.005 abstol=1n vntol=1u",
                         circuit, flags=re.M)
    return circuit


def simulate(group, name, library):
    circuit = deck(group, name)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        if CASES[group][name]:
            (path / "corner.inc").write_text(".param " + CASES[group][name] + "\n")
        (path / "test.cir").write_text(circuit)
        if group in {"dual", "fault"}:
            (path / "model.lib").write_bytes(library)
            (path / ".spiceinit").write_text("set ngbehavior=ps\n")
        proc = subprocess.run(["ngspice", "-b", "test.cir"], cwd=tmp, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        results = read_log(proc.stdout, circuit)
        proc.check_returncode()
    return results


def check(group, data):
    for n, v in data.items():
        if group == "signals":
            checks = {
                "PWM levels": v["pwm_lo"] < .4 and 3.3 < v["pwm_hi"] < 5.5,
                "pulse width": abs(v["pwm_width"] - .0015) < 5e-6,
                "relay": .02 < v["coil_i"] < .04 and v["fly_peak"] < 14 and v["vce"] < .3,
                "switch": v["lim_lo"] < .99 and v["lim_hi"] > 2.31 and v["release"] < .002,
                "monitor": min(v["neither"], v["pan_only"], v["tilt_only"]) > 2.31 and v["both"] < .99,
            }
        elif group == "modes":
            checks = {"inactive PWM": v["pwm"] < .4}
        elif group == "ripple":
            checks = {
                "bulk steady": v["rms_idle"] < 1.516,
                "converter input": v["input_min"] > 4.5 and v["input_max"] < 28,
            }
        elif group == "fault":
            checks = {
                "prefault": 5.7 < v["normal_avg"] < 6.3,
                "fault": v["fault_v"] < 1 and v["peak_fault"] < 8,
            }
        elif group == "module":
            checks = {
                "logic": v["lim_lo"] < .94 and v["lim_hi"] > 2.42,
                "delay": max(v["close"], v["release"]) < .0025,
                "single short": v["shorted"] < .016,
            }
        elif group == "dual":
            checks = {
                "inductor saturation": max(v["il1_peak"], v["il2_peak"]) < 8,
                "servo voltage": min(v["far1_min"], v["far2_min"]) > 4.8
                    and max(v["far1_max"], v["far2_max"]) < 7.4,
                "pulse achieved": max(abs(v[f"il{i}_full"] - 3) for i in (1, 2)) < .15,
            }
        else:
            checks = {"input envelope": v["bus_min"] > -.3 and v["bus_max"] < 25}
            if n == "cold":
                checks["cold rise"] = v["i_peak"] < 5 and 11.9 < v["bus_end"] < 12.1
            if n == "reverse":
                checks["reverse"] = abs(v["bus_end"]) < .01
        for criterion, passed in checks.items():
            if not passed:
                raise AssertionError(f"Review {group}/{n} {criterion} {v}")
        if group == "entry" and v["i_peak"] >= 60:
            print(f"WARNING {n} {v['i_peak']:.1f} A exceeds Q1 pulsed rating. Prohibit hot insertion.")
        if group == "dual" and v["line_peak"] >= 5:
            print(f"WARNING {n} model exceeds 5 A. Derate simultaneous loads.")


def audit():
    """Check the stored measurements and board identity without rerunning SPICE."""
    for group, cases in CASES.items():
        data = json.loads((HERE / f"{group}.json").read_text())
        if set(data) != set(cases):
            raise ValueError(f"{group} case list changed")
        for name, values in data.items():
            required = set(re.findall(r"^\.meas tran (\w+)", deck(group, name), re.M))
            if required != set(values) or not all(map(math.isfinite, values.values())):
                raise ValueError(f"Incomplete measurements for {group}/{name}")
        check(group, data)
    board = HERE.parents[1] / "design/cam_io.kicad_pcb"
    copper = json.loads((HERE / "copper.json").read_text())
    if hashlib.sha256(board.read_bytes()).hexdigest() != copper["sha256"]:
        raise ValueError("PCB changed. Rerun copper.py.")
    budget = runpy.run_path(str(HERE / "budget.py"))["budget"]()
    if budget != json.loads((HERE / "budget.json").read_text()):
        raise ValueError("Regenerate budget.json.")
    print(f"Verified {sum(map(len, CASES.values()))} stored cases, board identity and power budget.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ti", type=Path, help="SLVMBL9A.ZIP from Texas Instruments, enables switching runs")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--write", action="store_true", help="Replace measured JSON in this directory")
    parser.add_argument("--audit", action="store_true", help="Check stored measurements and PCB hash")
    args = parser.parse_args()
    check_design()
    if args.audit:
        if args.write or args.ti:
            parser.error("--audit checks existing results and does not run the simulator")
        audit()
        return
    lib = None
    if args.ti:
        with zipfile.ZipFile(args.ti) as archive:
            lib = archive.read("TPS54302_PSPICE_TRANS/TPS54302_TRANS.LIB")
        if hashlib.sha256(lib).hexdigest() != TI_SHA256:
            raise ValueError("TI model changed. Inspect the model before updating the hash.")
    else:
        print("No --ti archive supplied. Skipping switching runs.")
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as workers:
        for group, cases in CASES.items():
            if group in {"dual", "fault"} and not lib:
                continue
            print(f"Running {group}", flush=True)
            pending = {n: workers.submit(simulate, group, n, lib) for n in cases}
            data = {n: result.result() for n, result in pending.items()}
            check(group, data)
            text = json.dumps(data, indent=2) + "\n"
            if args.write:
                (HERE / f"{group}.json").write_text(text)
            else:
                print(text)


if __name__ == "__main__":
    main()
