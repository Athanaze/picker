"""Regression tests on the production files and deliberately corrupted copies."""
import copy
import csv
import json
from pathlib import Path
import tempfile
import unittest
from catalog import read_bom, BOM, PARTS, PADS
from check import audit, quantities, estimate
from placement import verify


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bom = read_bom()
        cls.parts = json.loads(PARTS.read_text())["parts"]
        cls.lands = json.loads(PADS.read_text())
        with BOM.with_name("cpl_jlcpcb.csv").open() as f:
            cls.cpl = list(csv.DictReader(f))

    def test_assembly_counts(self):
        audit(self.bom, self.parts, self.lands)
        n = quantities(self.bom, self.parts, self.lands)
        self.assertEqual((n["smt"], n["manual"], n["shell"]), (329, 45, 4))
        self.assertEqual((n["Basic"], n["Preferred"], n["Extended"]), (19, 4, 12))
        total = estimate(self.bom, self.parts, n, 2)
        self.assertEqual(n["wave_ext"], 4)
        self.assertEqual(str(total["Extended SMT feeders"]), "24.56")
        for boards in (2, 5):
            lines = estimate(self.bom, self.parts, n, boards)
            self.assertEqual(str(lines["**Manufacturing total**"] - lines["**Assembly and parts**"]), "5.30")
            self.assertEqual(lines["**Per assembled board**"],
                             round(lines["**Manufacturing total**"] / boards, 2))

    def test_block_ineligible_stock_or_substitution(self):
        for k, value in [("stock", 1), ("audit", True), ("xray", True),
                         ("service", "Standard"), ("mpn", "STM32F072CBT6")]:
            with self.subTest(field=k), self.assertRaises(ValueError):
                altered = copy.deepcopy(self.parts)
                altered["C80488"][k] = value
                audit(self.bom, altered, self.lands)

    def mutate(self, ref, field, value):
        rows = copy.deepcopy(self.cpl)
        row = next(row for row in rows if row["Designator"] == ref)
        row[field] = value
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/"cpl.csv"
            with path.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(row))
                writer.writeheader()
                writer.writerows(rows)
            verify(self.bom, self.lands, cpl=path)

    def test_polarity(self):
        for ref in ("U1", "J1", "D2", "C20", "K1", "J5", "Q2"):
            angle = next(row["Rotation"] for row in self.cpl if row["Designator"] == ref)
            with self.subTest(ref=ref), self.assertRaisesRegex(ValueError, "offset"):
                self.mutate(ref, "Rotation", str((int(angle)+180) % 360))

    def test_reject_translation_duplicates_and_wrong_layer(self):
        with self.assertRaisesRegex(ValueError, "origin moved"):
            self.mutate("U3", "Mid X", "64.2400mm")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.mutate("U3", "Designator", "U4")
        with self.assertRaisesRegex(ValueError, "wrong layer"):
            self.mutate("U3", "Layer", "Bottom")


if __name__ == "__main__":
    unittest.main()
