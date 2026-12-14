"""Check Rev E3 relay placement and hot pickup. No third-party Python modules."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REV = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REV / "design/scripts"))
from sexp import find, findall, load
import screen

CODE = "C771743"
MPN = "G3F-12MV3"
# STEIPU printed p. 33, form M (1A). Origin COM, drawing +Y down, bottom view.
# Local pin, supplier land, X, Y, electrical function. Coils are nonpolar.
DRAWING = (("1", "3", 2 + 12.2, -6, "OUT{}"), ("2", "5", 2, 6, "COIL{}"),
           ("3", "1", 0, 0, "AUX{}"), ("4", "2", 2, -6, "VIN"))
SHEET = "https://datasheet.lcsc.com/datasheet/pdf/0bb13cc1f31e2f756ace3fa55a3c0dac.pdf?productCode=C771743"
HOT = "https://www.ia.omron.com/support/guide/17/further_information.html"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def placement():
    """Go from the drawing to board holes directly, independent of CPL aliases."""
    screen.check_parts()
    with screen.BOM.open(encoding="utf-8-sig", newline="") as f:
        relays = [r for r in csv.DictReader(f) if r["LCSC Part #"] == CODE]
    require(len(relays) == 1 and relays[0]["Comment"] == MPN
            and sorted(r.strip() for r in relays[0]["Designator"].split(",")) == ["K1", "K2"],
            "Review the two relay order codes")
    with screen.BOM.with_name("cpl_jlcpcb.csv").open(encoding="utf-8-sig", newline="") as f:
        cpl = [r for r in csv.DictReader(f) if r["Designator"] in ("K1", "K2")]
    board = load(screen.BOARD)
    ox, oy = find(find(board, "setup"), "aux_axis_origin")[1:3]
    supplier = json.loads((REV / "sourcing/easyeda_pads_cache.json").read_text())[CODE]
    lands = {n: (x, y) for n, x, y, w, h in supplier["pads"]}
    require(len(lands) == 4, "Review supplier lead count")
    errors = []
    for fp in findall(board, "footprint"):
        props = {p[1]: p[2] for p in findall(fp, "property")}
        ref = props["Reference"]
        if ref not in ("K1", "K2"):
            continue
        row, = [r for r in cpl if r["Designator"] == ref]
        cpl.remove(row)
        cx, cy = (float(row[k].removesuffix("mm")) for k in ("Mid X", "Mid Y"))
        bx, by, angle = find(fp, "at")[1:]
        require(props["LCSC"] == CODE and props["MPN"] == MPN and find(fp, "layer")[1] == "F.Cu"
                and row["Layer"] == "Top" and angle % 360 == 270 and float(row["Rotation"]) == 90
                and math.dist((cx, cy), (bx - ox, oy - by)) < .001, f"{ref} part or orientation")
        pads = findall(fp, "pad")
        require(len(pads) == 4, f"{ref} lead count")
        for local, external, x, y, net in DRAWING:
            pad, = [p for p in pads if p[1] == local]
            label = f"{ref}.{local}"
            require(find(pad, "net")[1].lstrip("/") == net.format(ref[1:]), f"{label} function")
            require(pad[2] == "thru_hole" and find(pad, "drill")[1:] == [1.4]
                    and find(pad, "size")[1:] == [2.2, 2.2], f"{label} land or drill")
            # Mirror bottom view in Y, recenter halfway between COM and NO.
            # CPL positive Y points up. +90° supplier rotation gives (Y, X).
            sx, sy = lands[external]
            px, py = find(pad, "at")[1:3]
            hole = (bx - ox - py, oy - by - px)
            require(math.dist(hole, (cx - y, cy + x - 7.1)) < .001, f"{label} drawing")
            errors.append(math.dist(hole, (cx + sy, cy + sx)))
    require(not cpl and len(errors) == 8 and max(errors) < .001, "Review CPL lead positions")
    return max(errors)


def bus(i, lamps, corner):
    """Solve V = source - R × (reserve + lamps + two coils + converter demand)."""
    source, cable, rail = screen.CORNERS[corner]
    r = cable + screen.JACK + screen.FUSE + screen.FET + screen.FOIL
    a = 1 + 2 * r / 360
    b = source - r * (.030 + lamps * .5)
    c = r * 2 * rail * i / .90
    v = (b + math.sqrt(b*b - 4*a*c)) / (2*a)
    return v, (source - v) / r


def cases():
    lines = []
    for corner in ("bench", "bench_high"):
        source, cable, rail = screen.CORNERS[corner]
        for amps in (1., 1.5, 2., 2.5, 3.):
            before, _ = bus(amps, 1, corner)
            after, total = bus(amps, 2, corner)
            check = screen.electrical(amps, True, .90, corner)
            require(abs(check["protected_V"] - after) < 1e-6 and abs(check["input_A"] - total) < 1e-6
                    and check["over_5A"] == (total > 5), "Reconcile power model and 5 A limit")
            def margin(temp):
                pickup = 9 * (1 + .004 * (temp - 23))
                return " / ".join(f"{before - drop - pickup:+.2f}" for drop in (.10, .30))
            demand = f"**{total:.2f} A over**" if total > 5 else f"{total:.2f} A"
            lines.append(f"| {source:g} V / {cable:g} Ω / {rail:g} V | {amps:g} A | {before:.2f} | "
                         f"{after:.2f} | {demand} | {margin(60)} | {margin(80)} |")
    return "\n".join(lines)


def report():
    delta = placement()
    runs = list(json.loads((HERE / "interfaces.json").read_text())["signals"].values())
    require(len(runs) == 56 and all(0 < r["vce"] < .1 and 0 < r["demag"] < r["decay_1ma"]
                                   and 0 < -r["gpio_rel"] < .006 and r["fly_peak"] < 14 for r in runs),
            "Review the assumed relay drive, flyback and decay times")
    def span(field):
        values = [abs(r[field]) * 1000 for r in runs]
        return f"{min(values):.2f}–{max(values):.2f}"
    series = screen.JACK + screen.FUSE + screen.FET + screen.FOIL
    return f"""# K1 and K2 on Rev E3

**Keep both light outputs unloaded during motor qualification.** A hot relay can miss a command even below the shared 5 A ceiling. The controller has no contact feedback. Limit J3 and J4 to 0.5 A each at 12 V DC with resistive loads and stay within the [combined power and heat limits](README.md).

## Assembly check

[STEIPU G3F-12MV3, C771743](https://jlcpcb.com/partdetail/STEIPU-G3F12MV3/C771743) is the four-pin, normally open M version. [GEO 3F, printed pp. 29–33]({SHEET}) gives 10 A at 28 V DC resistive for the contact alone. The board limit remains 0.5 A. The manufacturer specifies −40 to +85 °C ambient. The winding can run hotter than the surroundings.

The check mirrors the bottom view on p. 33 to compare all eight holes with KiCad and the [supplier lands](../sourcing/easyeda_pads_cache.json). The two coil leads on each relay are 12 mm apart. Their line is 2 mm from COM and 12.2 mm from the normally open lead. Both KiCad footprints use 270° and both [assembly placements](../design/production/cpl_jlcpcb.csv) use 90°. The largest supplier-to-board lead error is {delta:.4f} mm.

| Function | KiCad pin | Supplier land | Connection |
|---|---:|---:|---|
| Normally open | 1 | 3 | J3 or J4 positive |
| Coil return | 2 | 5 | Q2 or Q3 collector, flyback diode anode |
| Common | 3 | 1 | F2 or F3 protected contact feed |
| Coil supply | 4 | 2 | VIN, flyback diode cathode |

The 2.2 mm lands have 1.4 mm plated holes and 0.40 mm nominal rings. The supplier hole matches the upper end of the drawing’s 1.3 mm +0.1 mm callout. Confirm finished hole tolerance and solder fill with the assembler. Check the 19.2 × 15.5 × 15.25 mm envelope, four leads and orientation on the first board. With all power and external wiring disconnected, verify that COM to NO is open.

## Drive and turn-off

At 23 °C each coil is 400 Ω ±10%, nominally 30 mA at 12 V. At 12.6 V and 360 Ω the DC upper estimate is 35 mA and 441 mW before transistor drop. A 100 mΩ contact at 0.5 A adds 25 mW. The [56 signal runs](interfaces.md) model {span('gpio_rel')} mA from PB7 or PB8, {span('coil_i')} mA through the coil, {span('vce')} mV across the transistor and up to {max(r['fly_peak'] for r in runs):.2f} V at its collector.

The sheet gives 9 V maximum operate voltage and 0.6 V minimum release voltage at 23 °C. With 440 Ω, 0.6 V corresponds to 1.36 mA. The flyback model takes {span('demag')} ms to reach 3 mA and {span('decay_1ma')} ms to reach 1 mA after command removal. Inductance is assumed at 0.1–1 H. These are electrical decay times. Measure contact opening and bounce with the fitted diode before relying on the sheet’s 5 ms release or 10 ms operate values.

## Restart with a hot winding

The table tests closure of a second contact with the first drawing 0.5 A. Both coils are energized. The model estimates VIN before and after adding the second 0.5 A lamp. The calculation assumes 90% conversion, 30 mA reserve, {series:.3f} Ω board path plus cable and two 360 Ω coils for pessimistic supply sag. A separate sensitivity uses [approximately 0.4%/°C for copper]({HOT}) and fixed pull-in current. The 9 V threshold rises to 10.33 V at 60 °C and 11.05 V at 80 °C. These are assumed winding temperatures, independent of the 30 °C ambient target.

Each margin pair subtracts 0.10 V / 0.30 V transistor drop from VIN before closure, then subtracts the estimated threshold. Negative margin flags possible missed pickup. Positive margin does not cover motor transients, hot cables or lamp inrush. **Over** rows exceed the 5 A ceiling and are unavailable as operating points.

| Source / cable / rail | Per servo | VIN before (V) | VIN after (V) | Input after | 60 °C margin (V) | 80 °C margin (V) |
|---|---:|---:|---:|---:|---:|---:|
{cases()}

## First-board checks

1. Leave the arm supported and use current-limited bench loads. With J3 and J4 disconnected, confirm both outputs clear at reset, disarm, USB loss and firmware update.
2. Test each channel separately using a resistive load within the available budget. Check the actual terminal voltage and drop, then check both only if measured demand permits.
3. At 30 °C ambient repeat after thermal soak at the lowest measured VIN. Scope coil voltage and contact voltage while commanding off, then on. Stop on chatter, missed pickup, delayed release, excess heating or supply limiting. Measure the intended lamp’s startup current separately.
Firmware drives PB7/PB8 high for on and clears both on disarm. A command confirms the requested state only. Firmware cannot enforce the input budget or detect a stuck contact.

Run `python3 sim/interfaces.py` then `python3 sim/relay.py` from the revision directory. After reviewing changes use `--write` on each in that order to refresh the saved results.
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    path = HERE / "relay.md"
    result = report()
    if parser.parse_args().write:
        path.write_text(result)
    else:
        require(path.read_text() == result, "Review changed relay results before refreshing relay.md")
    print("Checked eight relay leads, 56 driver simulations and ten pickup cases. Verify hot restart.")
