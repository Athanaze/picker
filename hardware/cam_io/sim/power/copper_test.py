"""Reference problems for the DC grid. Run with the copper solver environment."""
import math
import unittest

import copper


def fixture():
    # Two parallel rows of 100 cells with uniform current on each end.
    # Each row has 99 intervening sheet resistors.
    return {
        "copper": [("F", "line", [(0, 0), (10, 0), (10, .2), (0, .2)], [])],
        "holes": [],
        "pads": {"A": ("line", (.05, .10), .10), "B": ("line", (9.95, .10), .10)},
    }


def four_layer_fixture(bridge):
    # Two drills, with a single ring cell per layer and terminal. The chosen
    # layer alone carries a nine-square strip between those cells. The other
    # layers have isolated annuli, so their extra barrel segments draw zero.
    data = {
        "copper": [], "thickness": 1.6,
        "holes": [("line", (.05, .05), .1, .1, "A"),
                  ("line", (1.15, .05), .1, .1, "B")],
        "pads": {"A": ("line", (.05, .05), .2), "B": ("line", (1.15, .05), .2)},
    }
    for layer in ("F", "I1", "I2", "B"):
        pieces = [(0, 1.2)] if layer == bridge else [(0, .2), (1, 1.2)]
        for left, right in pieces:
            data["copper"].append((layer, "line", [(left, 0), (right, 0),
                                                   (right, .1), (left, .1)], []))
    return data


class GridTests(unittest.TestCase):
    def test_entry_path(self):
        load = copper.loading()
        self.assertAlmostEqual(load["FUSED"]["Q1.2"], -4.70)
        self.assertAlmostEqual(load["VIN"]["Q1.3"], 4.70)
        for net, refs in load.items():
            self.assertAlmostEqual(sum(refs.values()), 0, msg=net)
        self.assertEqual(load["VIN"]["C20.1"], 0)
        self.assertEqual(load["GND"]["C20.2"], 0)

    def test_plated_barrel(self):
        # Two planes joined by two drills. Drive the upper sheet at the
        # top of the barrel, then travel through the lower sheet.
        data = {
            "copper": [("F", "line", [(0, 0), (2, 0), (2, 2), (0, 2)], []),
                       ("B", "line", [(0, 0), (6, 0), (6, 2), (0, 2)], []),
                       ("F", "line", [(4, 0), (6, 0), (6, 2), (4, 2)], [])],
            "holes": [("line", (1, 1), .8, .8, "A"), ("line", (5, 1), .8, .8, "B")],
            "pads": {"A": ("line", (1, 1), 2), "B": ("line", (5, 1), 2)},
            "thickness": 1.6,
        }
        result = copper.solve(data, "line", {"A": 1, "B": -1}, .1)
        self.assertGreater(result["loss_mW"], 0)
        self.assertAlmostEqual(result["mV"]["A"] - result["mV"]["B"], result["loss_mW"], delta=.001)
        data["holes"].pop()
        with self.assertRaisesRegex(ValueError, "Disconnected"):
            copper.solve(data, "line", {"A": 1, "B": -1}, .1)

    def test_four_layer_sheet_and_barrel(self):
        # The same current must traverse the right number of vertical
        # segments at each end of a bridge on each possible copper layer.
        for layer, depth, foil in (("F", 0, 30), ("I1", .2355, 15.2),
                                   ("I2", 1.3157, 15.2), ("B", 1.5512, 30)):
            with self.subTest(layer=layer):
                data = four_layer_fixture(layer)
                r = copper.solve(data, "line", {"A": 1, "B": -1}, .1)
                strip = 9 * copper.RHO / (foil * 1e-6)
                walls = 2 * depth * copper.RHO / (math.pi * .1 * copper.PLATING)
                self.assertAlmostEqual(-r["mV"]["B"], (strip + walls)*1e3, places=4)
                self.assertAlmostEqual(r["loss_mW"], (strip + walls)*1e3, places=3)

    def test_four_layer_isolated_annuli(self):
        with self.assertRaisesRegex(ValueError, "Disconnected"):
            copper.solve(four_layer_fixture(None), "line", {"A": 1, "B": -1}, .1)

    def test_incomplete_stack(self):
        data = four_layer_fixture("I1")
        data["copper"] = [p for p in data["copper"] if p[0] != "I2"]
        with self.assertRaisesRegex(ValueError, "incomplete copper stack"):
            copper.solve(data, "line", {"A": 1, "B": -1}, .1)

    def test_strip(self):
        result = copper.solve(fixture(), "line", {"A": 1, "B": -1}, .1)
        expected = 99 * copper.SHEET * 1e3 / 2
        self.assertEqual(result["cells"], 200)
        self.assertAlmostEqual(result["loss_mW"], expected, places=3)
        self.assertAlmostEqual(result["mV"]["B"], -expected, places=4)

    def test_disconnected(self):
        data = fixture()
        data["copper"] = [
            ("F", "line", [(0, 0), (4, 0), (4, .2), (0, .2)], []),
            ("F", "line", [(6, 0), (10, 0), (10, .2), (6, .2)], []),
        ]
        with self.assertRaisesRegex(ValueError, "Disconnected"):
            copper.solve(data, "line", {"A": 1, "B": -1}, .1)

    def test_unbalanced(self):
        with self.assertRaisesRegex(ValueError, "Unbalanced"):
            copper.solve(fixture(), "line", {"A": 1, "B": -2}, .1)


if __name__ == "__main__":
    unittest.main()
