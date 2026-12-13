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
# JLCPCB public web quote on 13 Dec 2026, USD. See sourcing/README.md.
BARE_LOT = Decimal("8.00")
FEEDER = Decimal("3.07")
# Protect the reviewed parts, including the two independent 5.1 kΩ sink resistors.
REVIEWED = {
    "J2": ("C5155559", WAVE), "F1": ("C187562", SMT), "C60": ("C48970442", WAVE),
    "J5": ("C587036", WAVE), "J6": ("C587036", WAVE),
    "U3": ("C22445513", SMT), "U4": ("C22445513", SMT),
    "L1": ("C5359261", SMT), "L2": ("C5359261", SMT),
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
    return max(item["minimum"], installed) + item["loss"]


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


def estimate(bom, parts, count, boards):
    components = Decimal(0)
    for code, row in bom.items():
        item = parts[code]
        q = purchase(item, len(row["refs"]) * boards)
        components += money(q * price(item, q))
    lines = {
        "Parts including allowances": components,
        "Setup and stencil": Decimal("9.71"),
        "Extended SMT feeders": money((count["Extended"] - count["wave_ext"]) * FEEDER),
        "SMT joints": money(count["smt"] * boards * Decimal(".0016")),
        "Hand soldering, setup and joints": money(Decimal("3.58") + count["manual"] * boards * Decimal(".0164")),
        "USB shell joints": money(count["shell"] * boards * Decimal(".0164")),
        "Confirm placement": money(.45),
    }
    lines["**Assembly and parts**"] = sum(lines.values())
    if boards not in (2, 5):
        return lines  # Only assembly and components were priced for other batch sizes.
    lines["Fabrication of five PCBs including lead-free OSP"] = BARE_LOT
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
        "# Rev E JLCPCB availability and assembly budget", "",
        f"Snapshot taken {snapshot['as_of']}. Checked {len(bom)} distinct codes for Economic PCBA. "
        "All met the stock threshold for both quantities. No X-ray or audit flags were set.", "",
        f"{c['Basic']} Basic, {c['Preferred']} Preferred Extended, {c['Extended']} Extended. "
        f"Each board has {c[SMT]} SMT parts and {c[WAVE]} through-hole parts. "
        f"Per board there are {c['smt']} surface joints including 16 USB contacts, "
        f"{c['manual']} through-hole component joints and {c['shell']} USB shell joints. "
        "The two unplated locator holes are excluded.", "",
        f"**{len(feeders)} feeder charges per order** at USD {FEEDER} each apply to "
        f"{', '.join(feeders)}. The {c['wave_ext']} Extended through-hole types incur no feeder fee.", "",
        "## Estimated total for the batch in USD", "",
        "Both options include five bare PCBs. Select two or five for full top-side assembly. "
        "The unit cost divides the whole manufacturing bill by the number assembled. "
        "Shipping, import charges, taxes and coupons are excluded. "
        "See [pricing assumptions](README.md#what-the-budget-covers) before comparing to checkout.", "",
        "| Item | 2 assembled | 5 assembled |", "|---|---:|---:|",
        *[f"| {k} | {v:.2f} | {prices[1][k]:.2f} |" for k, v in prices[0].items()],
        "", "## Component details", "",
        "Quantities in the last two columns include allowances for minimums and loss. "
        "Click a part number to check current stock. The first price break is shown in USD.", "",
        "| JLCPCB | MPN | Tier | Method | Per PCB | Stock | Unit | Buy for 2 | Buy for 5 |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    def lines_for(code, qty):
        item, row = parts[code], bom[code]
        n = purchase(item, qty * len(row["refs"]))
        fees = FEEDER if item["tier"] == "Extended" and item["process"] == SMT else Decimal(0)
        return money(price(item, n)*n), fees
    order = sorted(bom, key=lambda code: (-sum(lines_for(code, 2)), code))
    detail = ["## Cost by component for two assemblies", "",
              "USD per order, highest total first. The two cost columns include purchase allowances and "
              "one charge per Extended SMT code. Soldering, setup and fabrication are listed separately above.", "",
              "| Part | Locations | Materials | Feeder | Total |", "|---|---|---:|---:|---:|"]
    subtotal = Decimal(0)
    for code in order:
        row = bom[code]
        item = parts[code]
        material, fee = lines_for(code, 2)
        subtotal += material + fee
        detail.append(f"| [{item['mpn']}]({item['url']}) | {', '.join(row['refs'])} | "
                      f"{material:.2f} | {fee:.2f} | {material+fee:.2f} |")
        n = len(row["refs"])
        method = "Wave" if item["process"] == WAVE else "SMT"
        lines.append(f"| [{code}]({item['url']}) | `{item['mpn']}` | {item['tier']} | {method} | "
                     f"{n} | {item['stock']:,} | {price(item, 1):.4f} | "
                     f"{purchase(item, 2*n)} | {purchase(item, 5*n)} |")
    if subtotal != prices[0]["Parts including allowances"] + prices[0]["Extended SMT feeders"]:
        raise ValueError("Cost by component does not reconcile")
    detail.append(f"| **Subtotal** | | | | **{subtotal:.2f}** |")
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
