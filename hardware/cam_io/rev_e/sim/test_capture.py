"""Synthetic oscilloscope samples only."""
import io
import math
import unittest
from capture import COLUMNS, evaluate


def read(data):
    return evaluate(io.StringIO(",".join(COLUMNS)+"\n"+data))


class Capture(unittest.TestCase):
    def test_offset_peaks_and_reversal(self):
        data = read("1,12,4,7,3,7,0\n2,12,4,7,0,7,3\n4,12,3,7,0,7,-3\n")
        self.assertEqual(data["peak_coincident_forward_W"], 21)
        self.assertEqual(data["duration_s"], 3)
        self.assertEqual(data["largest_gap_s"], 2)
        self.assertEqual(data["channels"]["tilt"]["returned_J"],10.5)
        self.assertAlmostEqual(data["channels"]["tilt"]["rms_A"],math.sqrt(3))
        self.assertEqual(data["warnings"], [])

    def test_limits(self):
        data = read("0,12,5,7.4,3,6,1\n1,12,5.1,7.5,4.4,4.6,1\n")
        self.assertEqual(len(data["warnings"]),4)

    def test_reject_bad_input(self):
        for bad in ("", "1,12,1,7,1,7,1\n", "0,12,1,7,1,7,1\n0,12,1,7,1,7,1\n",
                    "0,12,1,7,1,7,1\n1,12,1,7,nan,7,1\n", "1,2,3\n"):
            with self.assertRaises(ValueError):
                read(bad)
