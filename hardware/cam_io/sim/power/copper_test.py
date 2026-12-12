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
