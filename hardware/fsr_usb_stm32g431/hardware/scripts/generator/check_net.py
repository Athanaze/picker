#!/usr/bin/env python3
"""Compare the schematic's exported KiCad XML netlist with design.py (100% pin-net verification)."""
import os, sys, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D

root = ET.parse(sys.argv[1]).getroot()
got = {}
for n in root.find("nets"):
    name = n.get("name").lstrip("/")
    if name.startswith("unconnected-"):
        name = "NC"
    for nd in n.findall("node"):
        ref = nd.get("ref")
        if ref.startswith("#"):
            continue
        got[(ref, nd.get("pin"))] = name

want = {}
for c in D.C:
    for p, net in c["pins"].items():
        want[(c["ref"], str(p))] = net

errs = []
for k in sorted(set(want) | set(got)):
    if want.get(k) != got.get(k):
        errs.append(f"MISMATCH {k}: want={want.get(k)!r} got={got.get(k)!r}")
if errs:
    print("\n".join(errs))
    sys.exit(1)
print(f"NETLIST OK: {len(want)} pins verified against design.py")
