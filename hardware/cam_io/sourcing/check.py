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
BARE_LOT = Decimal("4.00") + Decimal("1.30")


def money(value):
    return Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def price(item, qty):
    return Decimal(str(max((q, p) for q, p in item["usd"] if q <= qty)[1]))


def purchase(item, installed):
    return max(item["minimum"], installed) + item["loss"]


def audit(bom, parts, lands):
    if not set(bom) == set(parts) == set(lands):
        raise ValueError(f"Refresh snapshots for {set(bom) ^ set(parts)} and {set(bom) ^ set(lands)}")
    for code, row in bom.items():
        item = parts[code]
        if row["mpn"] != item["mpn"]:
            raise ValueError(f"{code}: BOM MPN disagrees with catalogue")
        if item["productType"] != 0 or "Economic" not in item["service"]:
            raise ValueError(f"{code}: Economic PCBA eligibility unconfirmed")
        if item["process"] not in (SMT, WAVE) or item["xray"] or item["audit"]:
            raise ValueError(f"{code}: update assembly assumptions")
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
        "Setup and stencil": money(8.18 + 1.53),
        "Extended SMT feeders": money((count["Extended"] - count["wave_ext"]) * 3.07),
        "SMT joints": money(count["smt"] * boards * .0016),
        "Hand soldering, setup and joints": money(3.58 + count["manual"] * boards * .0164),
        "USB shell allowance": money(count["shell"] * boards * .0164),
        "Confirm placement": money(.45),
    }
    lines["**Assembly and parts**"] = sum(lines.values())
    if boards not in (2, 5):
        return lines  # Only assembly and components were priced for other batch sizes.
    lines["Fabrication of five PCBs including lead-free HASL"] = BARE_LOT
    total = lines["**Assembly and parts**"] + BARE_LOT
    lines["**Manufacturing total**"] = total
    lines["**Per assembled board**"] = money(total / boards)
    return lines


def report(bom, snapshot, lands):
    parts = snapshot["parts"]
    audit(bom, parts, lands)
    c = quantities(bom, parts, lands)
    prices = [estimate(bom, parts, c, n) for n in QUANTITIES]
    lines = [
        "# JLCPCB availability and assembly budget", "",
        f"Snapshot taken {snapshot['as_of']}. Checked {len(bom)} distinct codes for Economic PCBA. "
        "All met the stock threshold for both quantities. No X-ray or audit flags were set.", "",
        f"{c['Basic']} Basic, {c['Preferred']} Preferred Extended, {c['Extended']} Extended. "
        f"Each board has {c[SMT]} SMT parts and {c[WAVE]} through-hole parts. "
        f"Allow for {c['smt']} surface joints, {c['manual']} hand-soldered joints "
        f"and {c['shell']} USB shield tabs per board.", "",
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
    for code, row in bom.items():
        item = parts[code]
        n = len(row["refs"])
        method = "Wave" if item["process"] == WAVE else "SMT"
        lines.append(f"| [{code}]({item['url']}) | `{item['mpn']}` | {item['tier']} | {method} | "
                     f"{n} | {item['stock']:,} | {price(item, 1):.4f} | "
                     f"{purchase(item, 2*n)} | {purchase(item, 5*n)} |")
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
    print(text.split("## Component details")[0].rstrip())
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
