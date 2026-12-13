"""Regression tests on the production files and deliberately corrupted copies."""
import copy
import csv
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from catalog import read_bom, BOM, PARTS, PADS
from check import audit, quantities, estimate
from placement import compare, verify, find, findall, load, DESIGN, read_cpl
from holes import verify_holes, track_gap
from pins import function_checks
import sys
sys.path.append(str(Path(__file__).resolve().parents[2] / "sourcing"))
from swiss_budget import screen


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bom = read_bom()
        cls.parts = json.loads(PARTS.read_text())["parts"]
        cls.lands = json.loads(PADS.read_text())
        cls.board = load(DESIGN / "cam_io.kicad_pcb")
        cls.fps = {next(prop[2] for prop in findall(fp, "property") if prop[1] == "Reference"): fp
                   for fp in findall(cls.board, "footprint")}
        with BOM.with_name("cpl_jlcpcb.csv").open() as f:
            cls.cpl = list(csv.DictReader(f))

    def test_swiss_delivery(self):
        fx = Decimal("0.87315")
        goods = Decimal("57.42")
        basis, tax, budget = screen(goods, Decimal("13.12"), fx)
        self.assertEqual(round(basis, 2), Decimal("61.59"))
        self.assertLess(tax, 5)
        self.assertEqual(budget, Decimal("11.29"))
        self.assertLessEqual(screen(goods, budget, fx)[0], 60)
        self.assertGreater(screen(goods, budget + Decimal(".01"), fx)[0], 60)
        self.assertGreater(screen(goods, Decimal("18"), fx)[1], 5)
        self.assertGreater(screen(goods + 9, Decimal("13.12"), fx)[1], 5)
        with self.assertRaises(ValueError):
            screen(goods, Decimal("13.12"), 0)

    def test_assembly_counts(self):
        audit(self.bom, self.parts, self.lands)
        n = quantities(self.bom, self.parts, self.lands)
        self.assertEqual((n["smt"], n["manual"], n["shell"]), (285, 54, 4))
        self.assertEqual((n["SMT Assembly"], n["Wave Soldering"]), (107, 19))
        self.assertEqual((n["Basic"], n["Preferred"], n["Extended"]), (18, 5, 12))
        usb = self.lands["C22464422"]
        self.assertEqual(len(usb["drills"]), 4)
        self.assertEqual(sum(p[0] == "EP" for p in usb["pads"]), 4)
        total = estimate(self.bom, self.parts, n, 2)
        self.assertEqual(n["wave_ext"], 7)
        self.assertEqual(str(total["Extended SMT feeders"]), "15.35")
        for boards in (2, 5):
            lines = estimate(self.bom, self.parts, n, boards)
            self.assertEqual(str(lines["USB shell joints"]), {2: "0.13", 5: "0.33"}[boards])
            self.assertEqual(str(lines["**Manufacturing total**"] - lines["**Assembly and parts**"]), "8.00")
            self.assertEqual(lines["**Per assembled board**"],
                             round(lines["**Manufacturing total**"] / boards, 2))

    def test_block_ineligible_stock_or_substitution(self):
        for k, value in [("stock", 1), ("audit", True), ("xray", True),
                         ("service", "Standard"), ("mpn", "STM32F072CBT6"), ("tier", "Unknown")]:
            with self.subTest(field=k), self.assertRaises(ValueError):
                altered = copy.deepcopy(self.parts)
                altered["C49118551"][k] = value
                audit(self.bom, altered, self.lands)

    def test_factory_process_and_joints(self):
        altered = copy.deepcopy(self.parts)
        altered["C22464422"]["process"] = "Wave Soldering"
        with self.assertRaisesRegex(ValueError, "J1"):
            audit(self.bom, altered, self.lands)
        missing = copy.deepcopy(self.lands)
        missing["C22464422"]["drills"].pop()
        with self.assertRaisesRegex(ValueError, "drills"):
            audit(self.bom, self.parts, missing)

    def test_radial_fuses(self):
        origin = find(find(self.board, "setup"), "aux_axis_origin")[1:3]
        poses = read_cpl(BOM.with_name("cpl_jlcpcb.csv"))
        for ref in ("F2", "F3"):
            def review(fp):
                compare(ref, "C135409", fp, self.lands["C135409"], origin, poses[ref])
            review(self.fps[ref])
            for field, bad in [("drill", [.9]), ("size", [1.8, 1.8]), ("layers", ["*.Cu", "*.Mask", "F.Paste"])]:
                with self.subTest(ref=ref, field=field), self.assertRaisesRegex(ValueError, "A30-110"):
                    wrong = copy.deepcopy(self.fps[ref])
                    find(next(iter(findall(wrong, "pad"))), field)[1:] = bad
                    review(wrong)

    def test_contact_map(self):
        nets = {}
        for ref, fp in self.fps.items():
            for pad in findall(fp, "pad"):
                if find(pad, "net"):
                    name = find(pad, "net")[1]
                    nets[ref, pad[1]] = "NC" if name.startswith("unconnected-") else name.removeprefix("/")
        function_checks(nets)
        for ref, pin, wrong in [
            ("J1", "A5", "CC2"), ("J1", "B5", "CC1"), ("J1", "A6", "USB_DM"),
            ("J1", "B7", "USB_DP"), ("J1", "A1", "VBUS"), ("J1", "B9", "GND"),
            ("J1", "SH", "VBUS"), ("J1", "A8", "GND"), ("J1", "B8", "USB_DM"), ("R2", "1", "CC1"),
            ("Q1", "2", "VIN"), ("Q1", "3", "FUSED"), ("D8", "1", "GATE"),
            ("U1", "3", "USB_DM"), ("R3", "2", "GND"), ("U1", "7", "+3V3"),
            ("F2", "2", "AUX2"), ("F3", "2", "AUX1"),
            ("C20", "1", "GND"), ("R54", "1", "GND"),
        ]:
            with self.subTest(ref=ref, pin=pin), self.assertRaisesRegex(ValueError, ref):
                function_checks({**nets, (ref, pin): wrong})

    def test_hro_land_and_locator_geometry(self):
        origin = find(find(self.board, "setup"), "aux_axis_origin")[1:3]
        pose = read_cpl(BOM.with_name("cpl_jlcpcb.csv"))["J1"]
        def review(fp):
            compare("J1", "C22464422", fp, self.lands["C22464422"], origin, pose)
        review(self.fps["J1"])
        for pin, field, bad, message in [
            ("A5", "size", [.25, 1.15], "land"),
            ("A6", "at", [-.25, -.86], "centre"),
            ("B6", "layers", ["F.Cu", "F.Mask"], "paste"),
            ("SH", "drill", ["oval", 1.1, .6], "wrong drill"),
            ("SH", "layers", ["*.Cu", "*.Mask", "F.Paste"], "paste"),
            ("", "drill", [.8], "locator"),
        ]:
            with self.subTest(pin=pin), self.assertRaisesRegex(ValueError, message):
                fp = copy.deepcopy(self.fps["J1"])
                pad = next(p for p in findall(fp, "pad") if p[1] == pin)
                find(pad, field)[1:] = bad
                review(fp)

    def test_pth_constraints(self):
        verify_holes(self.board)
        for field, bad, message in [("size", [1.50, 1.10], "ring"),
                                    ("drill", ["oval", 1.1, .60], "slot length"),
                                    ("drill", ["oval", 1.2, .45], "slot width")]:
            with self.subTest(case=message), self.assertRaisesRegex(ValueError, message):
                fp = copy.deepcopy(self.fps["J1"])
                pad = next(p for p in findall(fp, "pad") if p[1] == "SH")
                find(pad, field)[1:] = bad
                verify_holes([self.board[0], find(self.board, "setup"), fp, *findall(self.board, "segment")])
        # A segment crossing a slot can miss both end caps.
        slot = ((0, 0), (0, 3), .3)
        self.assertLess(track_gap(slot, ((-1, 1), (1, 1), .1)), 0)
        self.assertAlmostEqual(track_gap(slot, ((.8, 1), (.8, 2), .1)), .4)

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
        for ref in ("U1", "J1", "Q1", "D8", "D2", "C20", "K1", "J5", "Q2"):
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
