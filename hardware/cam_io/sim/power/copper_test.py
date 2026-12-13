"""Reference problems for the DC grid. Run with the copper solver environment."""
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
