#!/usr/bin/env python3
"""Offline Economic PCBA parts and placement audit. See README for assumptions."""
import argparse
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
import json
from catalog import read_bom, PARTS, PADS, ROOT

WAVE = "Wave Soldering"
SMT = "SMT Assembly"
QUANTITIES = (2, 5)
# USD, Economic PCBA checkout, 13 Dec 2026. Five fabricated and five assembled.
BARE_LOT = Decimal("8.00")
FEEDER = Decimal("3.09")
QUOTED_ASSEMBLIES = 5
FIXED = {"Setup": "8.24", "Stencil": "1.55", "Hand-soldering labor": "3.61"}
# The two-board comparison was a projection. Only the five-board lot was quoted.
BASELINE = {2: Decimal("72.60"), 5: Decimal("106.57")}
QUOTED_SMT = 313
QUOTED_MANUAL = 60  # Includes the four through-hole shell joints on J1.
VARIABLE = {"SMT assembly": "2.82", "Manual assembly": "4.98", "Nitrogen reflow": "0.91"}

# Protect the reviewed parts, including the two independent 5.1 kΩ sink resistors.
REVIEWED = {
    "J2": ("C5155559", WAVE), "F1": ("C178931", WAVE), "C60": ("C48970442", WAVE),
    "K1": ("C771743", WAVE), "K2": ("C771743", WAVE),
    "J5": ("C587036", WAVE), "J6": ("C587036", WAVE),
    "U3": ("C22445513", SMT), "U4": ("C22445513", SMT),
    "L1": ("C5359261", SMT), "L2": ("C5359261", SMT),
    # Six output ceramics on each independent servo rail.
    **{f"C{n}": ("C12891", SMT) for n in (25, 26, 27, 39, 45, 46, 33, 34, 35, 43, 47, 48)},
    "R30": ("C852635", SMT), "R38": ("C852635", SMT),
    "R31": ("C844262", SMT), "R39": ("C844262", SMT),
    "R35": ("C25867", SMT), "R43": ("C25867", SMT),
    "R36": ("C25890", SMT), "R44": ("C25890", SMT),
    "U1": ("C49118551", SMT), "R3": ("C25900", SMT),
    "J1": ("C22464422", SMT), "Q1": ("C2564", WAVE), "C20": ("C48970442", WAVE),
    "F2": ("C135409", WAVE), "F3": ("C135409", WAVE),
    "D8": ("C22395569", SMT), "R54": ("C25879", SMT),
    "R1": ("C25905", SMT), "R2": ("C25905", SMT),
}


def money(value):
    return Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def price(item, qty):
    return Decimal(str(max((q, p) for q, p in item["usd"] if q <= qty)[1]))


def purchase(item, installed):
    # Calibrated on the reference checkout. Recheck the new codes and quantities.
    if installed == 0 or item["tier"] == "Basic":
        return installed
    return max(item["minimum"], installed + item["loss"])


def audit(bom, parts, lands):
    if not set(bom) == set(parts) == set(lands):
        raise ValueError(f"Refresh snapshots for {set(bom) ^ set(parts)} and {set(bom) ^ set(lands)}")
    for ref, (code, process) in REVIEWED.items():
        if ref not in bom.get(code, {}).get("refs", []) or parts[code]["process"] != process:
            raise ValueError(f"{ref}: expected {code} with {process}")
    for code, row in bom.items():
        item = parts[code]
        if row["mpn"] != item["mpn"]:
            raise ValueError(f"{code}: BOM MPN disagrees with catalogue")
        if item["productType"] != 0 or "Economic" not in item["service"]:
            raise ValueError(f"{code}: Economic PCBA eligibility unconfirmed")
        if item["process"] not in (SMT, WAVE) or item["xray"] or item["audit"]:
            raise ValueError(f"{code}: update assembly assumptions")
        if item["tier"] not in ("Basic", "Preferred", "Extended"):
            raise ValueError(f"{code}: unknown fee tier")
        # Among the SMT parts only the USB shell has through-hole solder joints.
        expected = list(range(len(lands[code]["pads"]))) if item["process"] == WAVE else []
        if code == "C22464422":
            expected = [i for i, p in enumerate(lands[code]["pads"]) if p[0] == "EP"]
            if len(expected) != 4 or len(lands[code]["pads"]) != 20:
                raise ValueError("J1: expected 16 contacts and four shell stakes")
        if sorted(d[0] for d in lands[code].get("drills", [])) != expected:
            raise ValueError(f"{code}: drills disagree with assembly process")
        if item["stock"] < purchase(item, len(row["refs"]) * max(QUANTITIES)):
            raise ValueError(f"{code}: short on inventory")


def quantities(bom, parts, lands):
    counts = Counter()
    for code, row in bom.items():
        item, pkg, n = parts[code], lands[code], len(row["refs"])
        counts[item["tier"]] += 1
        counts[item["process"]] += n
        joints = len(pkg["pads"])
        if item["process"] == WAVE:
            counts["manual"] += n * joints
            counts["wave_ext"] += int(item["tier"] == "Extended")
        else:
            drilled = len(pkg.get("drills", []))
            counts["smt"] += n * (joints - drilled)
            counts["shell"] += n * drilled
    return counts


def part_cost(row, item, boards):
    n = purchase(item, len(row["refs"]) * boards)
    return n * price(item, n)


def estimate(bom, parts, count, boards):
    if boards not in QUANTITIES:
        raise ValueError("Pricing covers two or five full assemblies on a five-board PCB order")
    materials = sum(part_cost(row, parts[key], boards) for key, row in bom.items())
    # Scale each joint charge from its original five-board subtotal. Keep the
    # hand-soldering labor fee fixed. Only round after applying both ratios.
    scale = {
        "SMT assembly": Decimal(count["smt"]) / QUOTED_SMT,
        "Manual assembly": Decimal(count["manual"] + count["shell"]) / QUOTED_MANUAL,
        "Nitrogen reflow": Decimal(1),
    }
    lines = {
        "Parts including allowances": money(materials),
        "Extended SMT feeders": money((count["Extended"] - count["wave_ext"]) * FEEDER),
        **{name: Decimal(cost) for name, cost in FIXED.items()},
        **{name: money(Decimal(cost) * scale[name] * boards / QUOTED_ASSEMBLIES)
           for name, cost in VARIABLE.items()},
    }
    lines["**Assembly and parts**"] = sum(lines.values())
    lines["Fabrication of five PCBs"] = BARE_LOT
    total = lines["**Assembly and parts**"] + BARE_LOT
    lines["**Manufacturing total**"] = total
    lines["**Per assembled board**"] = money(total / boards)
    return lines


def report(bom, snapshot, lands):
    parts = snapshot["parts"]
    audit(bom, parts, lands)
    c = quantities(bom, parts, lands)
    feeders = ["/".join(row["refs"]) for code, row in bom.items()
               if parts[code]["tier"] == "Extended" and parts[code]["process"] == SMT]
    prices = [estimate(bom, parts, c, n) for n in QUANTITIES]
    lines = [
        "# Rev E3 manufacturing estimate for JLCPCB assembly BOM 4", "",
        f"Both estimates allow ${BARE_LOT:.2f} for five bare PCBs, pending a new quote. "
        "The prototype order populates two and leaves three bare. "
        "Each per-board figure includes its share of the entire order. "
        "Freight, taxes, discounts and unquoted services are excluded.", "",
        "## Savings at the same assembly quantity", "",
        "All prices are USD. The comparison uses the 13 December 2026 five-assembly checkout and a "
        "two-assembly projection from the same checkout. Both new totals are estimates.", "",
        "| Assembled | Reference lot | New lot | Reference each | New each | Saved each | Saved per lot |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for qty, amounts in zip(QUANTITIES, prices):
        reference = BASELINE[qty]
        total = amounts["**Manufacturing total**"]
        saved = reference - total
        lines.append(f"| {qty} | {reference:.2f} | {total:.2f} | {money(reference/qty):.2f} | "
                     f"**{money(total/qty):.2f}** | **{money(saved/qty):.2f}** | {saved:.2f} |")
    lines += [
        "", "Savings per board use the lot difference before rounding.", "",
        "## Factory and component costs in USD", "",
        f"Snapshot taken {snapshot['as_of']}. Checked {len(bom)} distinct codes for Economic PCBA. "
        "All met the stock threshold for both quantities. No X-ray or audit flags were set.", "",
        f"{c['Basic']} Basic, {c['Preferred']} Preferred Extended, {c['Extended']} Extended. "
        f"Each board has {c[SMT]} SMT parts and {c[WAVE]} through-hole parts. "
        f"Per board there are {c['smt']} surface joints including 16 USB contacts, "
        f"{c['manual']} through-hole component joints and {c['shell']} USB shell joints. "
        "The two unplated locator holes are excluded.", "",
        f"**{len(feeders)} feeder charges per order** at USD {FEEDER} each apply to "
        f"{', '.join(feeders)}. The {c['wave_ext']} Extended through-hole types incur no feeder fee.", "",
        f"SMT assembly scales with {c['smt']}/{QUOTED_SMT} joints and manual assembly with "
        f"{c['manual'] + c['shell']}/{QUOTED_MANUAL}, including the USB shell. Both also scale with the "
        "number assembled. See [pricing assumptions](README.md#what-the-budget-covers).", "",
        "| Item | 2 assembled · estimate | 5 assembled · estimate |", "|---|---:|---:|",
        *[f"| {k} | {v:.2f} | {prices[1][k]:.2f} |" for k, v in prices[0].items()],
        "", "## Component details", "",
        "Quantities in the last two columns include allowances for minimums and loss. "
        "Click a part number to check current stock. The first price break is shown in USD.", "",
        "| JLCPCB | MPN | Tier | Method | Per PCB | Stock | Unit | Buy for 2 | Buy for 5 |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    def lines_for(code, qty):
        item, row = parts[code], bom[code]
        fees = FEEDER if item["tier"] == "Extended" and item["process"] == SMT else Decimal(0)
        return part_cost(row, item, qty), fees
    order = sorted(bom, key=lambda code: (-sum(lines_for(code, 2)), code))
    detail = ["## Cost by component for two assemblies", "",
              "USD per batch, sorted by cost for two assemblies. Each total includes the feeder where applicable. "
              "The four decimals preserve the precision of the supplier export. "
              "Setup, assembly and fabrication are listed separately above.", "",
              "| Part | Locations | Materials for 2 | Feeder | Total for 2 | Total for 5 |",
              "|---|---|---:|---:|---:|---:|"]
    subtotal = {n: Decimal(0) for n in QUANTITIES}
    for code in order:
        row = bom[code]
        item = parts[code]
        material, fee = lines_for(code, 2)
        for qty in QUANTITIES:
            subtotal[qty] += sum(lines_for(code, qty))
        detail.append(f"| [{item['mpn']}]({item['url']}) | {', '.join(row['refs'])} | "
                      f"{material:.4f} | {fee:.2f} | {material+fee:.4f} | {sum(lines_for(code, 5)):.4f} |")
        n = len(row["refs"])
        method = "Wave" if item["process"] == WAVE else "SMT"
        lines.append(f"| [{code}]({item['url']}) | `{item['mpn']}` | {item['tier']} | {method} | "
                     f"{n} | {item['stock']:,} | {price(item, 1):.4f} | "
                     f"{purchase(item, 2*n)} | {purchase(item, 5*n)} |")
    for qty, amounts in zip(QUANTITIES, prices):
        if money(subtotal[qty]) != amounts["Parts including allowances"] + amounts["Extended SMT feeders"]:
            raise ValueError(f"Cost by component does not reconcile for {qty} assemblies")
    detail.append(f"| **Subtotal** | | | | **{subtotal[2]:.4f}** | **{subtotal[5]:.4f}** |")
    index = lines.index("## Component details")
    lines[index:index] = [*detail, ""]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--parts-only", action="store_true", help="skip board/CPL cross-check")
    mode.add_argument("--schematic", action="store_true", help="also export and compare KiCad netlist")
    parser.add_argument("--write", action="store_true", help="refresh generated cost report")
    args = parser.parse_args()
    bom = read_bom()
    lands = json.loads(PADS.read_text())
    text = report(bom, json.loads(PARTS.read_text()), lands)
    print(text.split("## Cost by component")[0].rstrip())
    if args.write:
        (ROOT / "budget.md").write_text(text)
    elif (ROOT / "budget.md").read_text() != text:
        raise SystemExit("budget.md stale. Review inputs and regenerate with --write.")
    if not args.parts_only:
        from placement import verify
        footprints = verify(bom, lands)
        if args.schematic:
            from pins import verify_pins
            verify_pins(bom, footprints)
