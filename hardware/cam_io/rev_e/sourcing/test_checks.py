"""Regression tests on the production files and deliberately corrupted copies."""
import copy
import csv
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile
from catalog import read_bom, BOM, PARTS, PADS
from check import audit, quantities, estimate, part_cost, purchase, money
from placement import compare, verify, find, findall, load, DESIGN, read_cpl, ALIASES
from holes import verify_holes, track_gap
from pins import function_checks
from via_map import ZIP, check_profile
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
        counts = quantities(self.bom, self.parts, self.lands)
        quote = estimate(self.bom, self.parts, counts, 2)["**Manufacturing total**"]
        self.assertEqual(screen(quote, Decimal(0), fx)[2], Decimal("1.60"))
        goods = quote - Decimal("9.00")
        basis, tax, budget = screen(goods, Decimal("13.12"), fx)
        self.assertEqual(round(basis, 2), Decimal("62.19"))
        self.assertGreater(tax, 5)
        self.assertEqual(budget, Decimal("10.60"))
        self.assertLessEqual(screen(goods, budget, fx)[0], 60)
        self.assertGreater(screen(goods, budget + Decimal(".01"), fx)[0], 60)
        self.assertGreater(screen(goods, Decimal("18"), fx)[1], 5)
        self.assertGreater(screen(goods + 9, Decimal("13.12"), fx)[1], 5)
        with self.assertRaises(ValueError):
            screen(goods, Decimal("13.12"), 0)

    def test_assembly_counts(self):
        audit(self.bom, self.parts, self.lands)
        n = quantities(self.bom, self.parts, self.lands)
        self.assertEqual((n["smt"], n["manual"]), (319, 58))
        self.assertEqual((n["SMT Assembly"], n["Wave Soldering"]), (120, 21))
        self.assertEqual((n["Basic"], n["Preferred"], n["Extended"]), (20, 3, 15))
        usb = self.lands["C5187472"]
        self.assertFalse(usb.get("drills"))
        self.assertEqual(sum(p[0] == "0" for p in usb["pads"]), 4)
        total = estimate(self.bom, self.parts, n, 2)
        self.assertEqual(n["wave_ext"], 9)
        self.assertEqual(str(total["Extended SMT feeders"]), "18.54")
        for boards, smt, manual, nitrogen, lot, each in [
            (2, "1.15", "1.93", "0.36", "67.11", "33.56"),
            (5, "2.87", "4.81", "0.91", "100.50", "20.10"),
        ]:
            with self.subTest(boards=boards):
                lines = estimate(self.bom, self.parts, n, boards)
                for key, amount in [
                    ("SMT assembly", smt), ("Manual assembly", manual),
                    ("Nitrogen reflow", nitrogen), ("Hand-soldering labor", "3.61"),
                    ("**Manufacturing total**", lot), ("**Per assembled board**", each),
                ]:
                    self.assertEqual(lines[key], Decimal(amount))
                self.assertEqual(lines["**Manufacturing total**"] - lines["**Assembly and parts**"],
                                 Decimal("8.00"))
                self.assertEqual(money(Decimal(lot) / boards), Decimal(each))

    def test_catalogue_estimates(self):
        # Exact sums, before rounding. Revisit these checks on a price refresh.
        for n, expected, count in [(5, "51.9664", 743), (2, "23.7310", 332)]:
            parts = sum(part_cost(row, self.parts[k], n) for k, row in self.bom.items())
            self.assertEqual(parts, Decimal(expected))
            self.assertEqual(sum(purchase(self.parts[k], len(r["refs"]) * n)
                                 for k, r in self.bom.items()), count)
        for code, fitted, billed in [
            ("C5187472", 2, 5), ("C5187472", 5, 6),
            ("C12891", 100, 100), ("C852635", 10, 20), ("C844262", 10, 12),
            ("C22395569", 2, 15), ("C178931", 2, 2), ("C7420376", 6, 10),
            ("C178931", 0, 0), ("C771743", 4, 4), ("C771743", 10, 10),
        ]:
            self.assertEqual(purchase(self.parts[code], fitted), billed)
        for code, two, five in [
            ("C5187472", "0.3370", "0.4044"),
            ("C178931", "0.3282", "0.8205"), ("C771743", "1.7840", "3.5450"),
        ]:
            for qty, amount in [(2, two), (5, five)]:
                self.assertEqual(part_cost(self.bom[code], self.parts[code], qty), Decimal(amount))
        row = self.bom["C22445513"]
        self.assertEqual(part_cost(row, self.parts["C22445513"], 2), Decimal("7.9004"))
        self.assertEqual(part_cost(row, self.parts["C22445513"], 5), Decimal("16.6310"))

    def test_block_ineligible_stock_or_substitution(self):
        for k, value in [("stock", 1), ("audit", True), ("xray", True),
                         ("service", "Standard"), ("mpn", "STM32F072CBT6"), ("tier", "Unknown")]:
            with self.subTest(field=k), self.assertRaises(ValueError):
                altered = copy.deepcopy(self.parts)
                altered["C49118551"][k] = value
                audit(self.bom, altered, self.lands)

    def test_supplier_pads(self):
        # Keep the supplier patterns, approved order codes and full MPNs paired.
        for code, mpn, refs, x, width, height in [
            ("C178931", "0251007.NRT1L", ["F1"], 6., 2., 2.),
            ("C22395569", "BZT52B12", ["D8"], 1.6351, .91, 1.22),
            ("C844262", "TNPW04022K00BEED", ["R31", "R39"], .4328, .5657, .54),
        ]:
            with self.subTest(code=code):
                self.assertEqual(self.bom[code]["mpn"], mpn)
                self.assertCountEqual(self.bom[code]["refs"], refs)
                self.assertCountEqual(self.lands[code]["pads"], [
                    ["1", -x, 0., width, height], ["2", x, 0., width, height]])

    def test_reject_substitutions(self):
        altered = copy.deepcopy(self.bom)
        altered["C5187472"]["footprint"] = "USB_C_GENERIC"
        with self.assertRaisesRegex(ValueError, "J1: unreviewed"):
            audit(altered, self.parts, self.lands)
        for ref, code in [
            ("J1", "C5187472"),
            ("R31", "C844262"), ("R39", "C844262"), ("D8", "C22395569"),
            ("F1", "C178931"), ("K1", "C771743"), ("K2", "C771743"),
            ("U3", "C22445513"), ("U4", "C22445513"),
            ("L1", "C5359261"), ("L2", "C5359261"),
        ]:
            with self.subTest(ref=ref):
                altered = copy.deepcopy(self.bom)
                altered[code]["refs"].remove(ref)
                altered["C25900"]["refs"].append(ref)
                with self.assertRaisesRegex(ValueError, f"{ref}: expected {code}"):
                    audit(altered, self.parts, self.lands)

    def test_factory_process_and_joints(self):
        for code, wrong, ref in [
            ("C5187472", "Wave Soldering", "J1"),
            ("C178931", "SMT Assembly", "F1"), ("C771743", "SMT Assembly", "K1"),
        ]:
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, ref):
                altered = copy.deepcopy(self.parts)
                altered[code]["process"] = wrong
                audit(self.bom, altered, self.lands)
        missing = copy.deepcopy(self.lands)
        missing["C5187472"]["drills"] = [[12, .50, .50]]
        with self.assertRaisesRegex(ValueError, "drills"):
            audit(self.bom, self.parts, missing)
        omitted = copy.deepcopy(self.lands)
        omitted["C5187472"]["pads"].pop()
        with self.assertRaisesRegex(ValueError, "shell feet"):
            audit(self.bom, self.parts, omitted)

    def test_steipu_supplier_pin_mapping(self):
        # Local pin numbers are NO, coil low, COM, coil high, in that order.
        # The supplier library both renumbers and rotates the relay by 180°.
        code = "C771743"
        self.assertEqual(self.bom[code]["mpn"], "G3F-12MV3")
        self.assertCountEqual(self.bom[code]["refs"], ["K1", "K2"])
        self.assertEqual(ALIASES[code], {"3": ["1"], "5": ["2"], "1": ["3"], "2": ["4"]})
        poses = read_cpl(BOM.with_name("cpl_jlcpcb.csv"))
        origin = find(find(self.board, "setup"), "aux_axis_origin")[1:3]
        for ref in ("K1", "K2"):
            self.assertEqual(poses[ref][2], 90)
            self.assertEqual(find(self.fps[ref], "at")[3] % 360, 270)
            self.review_land(ref, self.fps[ref])
            for a, b in [("3", "1"), ("5", "2"), ("1", "2")]:
                # Wrong supplier numbering must fail even with the correct pose and drill sizes.
                wrong = copy.deepcopy(self.lands[code])
                pins = {p[0]: p for p in wrong["pads"]}
                pins[a][0], pins[b][0] = b, a
                with self.subTest(ref=ref, swap=(a, b)), self.assertRaisesRegex(ValueError, "offset"):
                    compare(ref, code, self.fps[ref], wrong, origin, poses[ref])

    def test_axial_fuse_and_relay_holes(self):
        for ref, count, land, drill in [("F1", 2, 2.0, 1.2), ("K1", 4, 2.2, 1.4), ("K2", 4, 2.2, 1.4)]:
            self.review_land(ref, self.fps[ref])
            pads = list(findall(self.fps[ref], "pad"))
            self.assertEqual(len(pads), count)
            for pad in pads:
                self.assertEqual(pad[2], "thru_hole")
                self.assertEqual(find(pad, "drill")[1:], [drill])
                self.assertEqual(find(pad, "size")[1:], [land, land])
                self.assertCountEqual(find(pad, "layers")[1:], ["*.Cu", "*.Mask"])
                for field, message in [("drill", "wrong drill"), ("size", "land"), ("at", "offset")]:
                    fp = copy.deepcopy(self.fps[ref])
                    wrong = next(p for p in findall(fp, "pad") if p[1] == pad[1])
                    find(wrong, field)[1] += .2
                    with self.subTest(ref=ref, pin=pad[1], field=field), self.assertRaisesRegex(ValueError, message):
                        self.review_land(ref, fp)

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
            ("J1", "B7", "USB_DP"), ("J1", "A1B12", "VBUS"), ("J1", "A4B9", "GND"),
            ("J1", "SH", "VBUS"), ("J1", "A8", "GND"), ("J1", "B8", "USB_DM"), ("R2", "1", "CC1"),
            ("J2", "3", "NC"), ("U3", "8", "GND"), ("U4", "4", "SS2"),
            ("C45", "1", "VIN"), ("C46", "2", "PAN7"), ("C47", "1", "PAN7"), ("C48", "2", "TILT7"),
            ("R55", "1", "VIN"), ("C39", "1", "TILT7"), ("R43", "1", "PAN7"),
            ("J5", "2", "VIN"), ("J6", "3", "TILT7"), ("C60", "1", "GND"),
            ("Q1", "2", "VIN"), ("Q1", "3", "FUSED"), ("D8", "1", "GATE"),
            ("U1", "3", "USB_DM"), ("R3", "2", "GND"), ("U1", "7", "+3V3"),
            ("F1", "1", "FUSED"), ("F1", "2", "JACK"),
            ("K1", "1", "AUX1"), ("K1", "2", "VIN"), ("K1", "3", "OUT1"), ("K1", "4", "COIL1"),
            ("K2", "1", "OUT1"), ("K2", "2", "COIL1"), ("K2", "3", "VIN"), ("K2", "4", "AUX2"),
            ("F2", "2", "AUX2"), ("F3", "2", "AUX1"),
            ("C20", "1", "GND"), ("R54", "1", "GND"), ("D8", "2", "VIN"),
            ("R31", "1", "FB2"), ("R39", "1", "FB1"),
        ]:
            with self.subTest(ref=ref, pin=pin), self.assertRaisesRegex(ValueError, ref):
                function_checks({**nets, (ref, pin): wrong})

    def test_shou_han_land_and_locator_geometry(self):
        origin = find(find(self.board, "setup"), "aux_axis_origin")[1:3]
        pose = read_cpl(BOM.with_name("cpl_jlcpcb.csv"))["J1"]
        def review(fp):
            compare("J1", "C5187472", fp, self.lands["C5187472"], origin, pose)
        review(self.fps["J1"])
        # A simultaneous move in the CPL and KiCad source must still match the USB slot.
        fp = copy.deepcopy(self.fps["J1"])
        find(fp, "at")[2] += 1
        with self.assertRaisesRegex(ValueError, "mouth offset"):
            compare("J1", "C5187472", fp, self.lands["C5187472"], origin,
                    (pose[0], pose[1]-1, pose[2]))
        with ZipFile(ZIP) as archive:
            profile = archive.read("cam_io-Edge_Cuts.gbr")
        check_profile(profile)
        # Move the entire opening sideways or sever the strip in the fabrication file.
        for defect in [profile.replace(b"X21200000", b"X22200000").replace(b"X41800000", b"X42800000"),
                       profile.replace(b"M02*", b"G01*\nX22000000Y0D02*\nX22000000Y1600000D01*\nM02*")]:
            with self.assertRaisesRegex(ValueError, "closed .* USB slot"):
                check_profile(defect)
        for pin, field, bad, message in [
            ("A5", "size", [.25, 1.15], "land"),
            ("A6", "at", [-.25, -2.30], "centre"),
            ("B6", "layers", ["F.Cu", "F.Mask"], "paste"),
            ("SH", "size", [1.60, 1.2], "land"),
            ("SH", "layers", ["F.Cu", "F.Mask"], "paste"),
            ("SH", "net", ["/VBUS"], "grounded"),
            ("A4B9", "size", [.60, 1.10], "land"),
            ("", "drill", [.8], "locator"),
            ("", "at", [-2.90, -1.24], "locator"),
        ]:
            with self.subTest(pin=pin), self.assertRaisesRegex(ValueError, message):
                fp = copy.deepcopy(self.fps["J1"])
                pad = next(p for p in findall(fp, "pad") if p[1] == pin)
                find(pad, field)[1:] = bad
                review(fp)

    def review_land(self, ref, fp):
        code = next(k for k, row in self.bom.items() if ref in row["refs"])
        origin = find(find(self.board, "setup"), "aux_axis_origin")[1:3]
        pose = read_cpl(BOM.with_name("cpl_jlcpcb.csv"))[ref]
        compare(ref, code, fp, self.lands[code], origin, pose)

    def test_rpa_comb_drift_and_stencil(self):
        for ref in ("U3", "U4"):
            self.review_land(ref, self.fps[ref])
            for case, message in [("comb", "VIN comb"), ("drift", "centre"),
                                  ("duplicate", "paste"), ("missing", "split SW/PGND")]:
                with self.subTest(ref=ref, case=case), self.assertRaisesRegex(ValueError, message):
                    fp = copy.deepcopy(self.fps[ref])
                    pads = {p[1]: p for p in findall(fp, "pad")}
                    if case == "comb":
                        tooth = find(find(pads["8"], "primitives"), "gr_rect")
                        find(tooth, "start")[1] += .02
                    elif case == "drift":
                        # Moving closer to the EasyEDA centre must still fail the TI drawing.
                        find(pads["8"], "at")[1] += .005
                    elif case == "duplicate":
                        find(pads["6"], "layers").append("F.Paste")
                    else:
                        fp.remove(next(r for r in findall(fp, "fp_rect") if find(r, "layer")[1] == "F.Paste"))
                    self.review_land(ref, fp)

    def test_molex_drill(self):
        for ref in ("J5", "J6"):
            self.review_land(ref, self.fps[ref])
            with self.subTest(ref=ref), self.assertRaisesRegex(ValueError, "wrong drill"):
                fp = copy.deepcopy(self.fps[ref])
                find(next(p for p in findall(fp, "pad") if p[1] == "2"), "drill")[1] = 1.10
                self.review_land(ref, fp)

    def test_pth_constraints(self):
        verify_holes(self.board)
        kinds = [pad[2] for fp in self.fps.values() for pad in findall(fp, "pad")]
        self.assertEqual(kinds.count("thru_hole"), 58)
        self.assertEqual(kinds.count("np_thru_hole"), 9)
        self.assertEqual(len(list(findall(self.board, "via"))), 342)
        for field, bad, message in [("size", [1.20, 4.30], "ring"),
                                    ("drill", ["oval", 1., 1.8], "slot length"),
                                    ("drill", ["oval", .45, 3.5], "slot width")]:
            with self.subTest(case=message), self.assertRaisesRegex(ValueError, message):
                fp = copy.deepcopy(self.fps["J2"])
                pad = next(p for p in findall(fp, "pad") if p[1] == "1")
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
        for ref in ("U1", "J1", "Q1", "D8", "D2", "C20", "C60", "U3", "U4", "J2", "F1", "K1", "K2", "J5", "Q2"):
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
