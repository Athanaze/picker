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
        event = data["channels"]["tilt"]["largest_reverse_event"]
        self.assertEqual((event["start_s"], event["end_s"], event["duration_s"]), (3, 4, 1))
        self.assertFalse(event["truncated_start"])
        self.assertTrue(event["truncated_end"])
        self.assertTrue(event["undersampled"])
        self.assertTrue(any("tilt returned" in w for w in data["warnings"]))
        self.assertEqual(data["channels"]["pan"]["reverse_events"], 0)
        self.assertIsNone(data["channels"]["pan"]["largest_reverse_event"])

    def test_two_events_by_energy_and_zero_crossings(self):
        # Pan port power +3, -1, -1, -1, +1 W across uneven time intervals.
        # First event starts at 3 us and ends at 7 us. The single-sample
        # second event is larger despite its shorter elapsed time.
        data = read("0,12,0,6,.5,7,0\n4e-6,12,0,5,-.2,7,0\n"
                    "5e-6,12,0,5,-.2,7,0\n6e-6,12,0,5,-.2,7,0\n"
                    "8e-6,12,0,5,.2,7,0\n10e-6,12,0,5,-.8,7,0\n"
                    "11e-6,12,0,5,.2,7,0\n")
        stats = data["channels"]["pan"]
        self.assertEqual(stats["reverse_events"], 2)
        self.assertEqual(stats["truncated_reverse_events"], 0)
        self.assertEqual(stats["undersampled_reverse_events"], 2)
        self.assertAlmostEqual(stats["returned_J"], 7.8e-6, places=14)
        event = stats["largest_reverse_event"]
        self.assertAlmostEqual(event["start_s"], 8.4e-6, places=14)
        self.assertAlmostEqual(event["end_s"], 10.8e-6, places=14)
        self.assertAlmostEqual(event["duration_s"], 2.4e-6, places=14)
        self.assertAlmostEqual(event["energy_J"], 4.8e-6, places=14)
        self.assertEqual(event["negative_samples"], 1)
        self.assertTrue(event["undersampled"])
        self.assertTrue(any("pan undersampled" in w for w in data["warnings"]))

    def test_zero_separates_events_and_only_single_event_warns(self):
        # Two 6 µJ events at pan exceed 10.9 µJ in total only.
        data = read("".join(f"{i}e-6,12,0,5,{a},7,0\n"
                            for i, a in enumerate([0, -.4, -.4, -.4, 0, -.4, -.4, -.4, 0])))
        stats = data["channels"]["pan"]
        self.assertEqual(stats["reverse_events"], 2)
        self.assertAlmostEqual(stats["returned_J"], 12e-6, places=14)
        self.assertAlmostEqual(stats["largest_reverse_event"]["energy_J"], 6e-6, places=14)
        self.assertEqual(stats["undersampled_reverse_events"], 0)
        self.assertEqual(data["warnings"], [])

    def test_event_threshold_per_servo_excludes_jack(self):
        # A triangle returning exactly 10.9 µJ at pan, twice that at tilt.
        data = read("0,12,0,5,0,5,0\n10.9e-6,12,-1,5,-.2,5,-.4\n"
                    "21.8e-6,12,0,5,0,5,0\n")
        flagged = [w.split()[0] for w in data["warnings"] if "illustrative" in w]
        self.assertEqual(flagged, ["pan", "tilt"])
        self.assertEqual(data["servo_event_reference_J"], 10.9e-6)
        self.assertEqual(data["channels"]["jack"]["reverse_events"], 1)
        self.assertAlmostEqual(data["channels"]["jack"]["returned_J"], 130.8e-6, places=14)
        self.assertFalse(data["channels"]["pan"]["largest_reverse_event"]["truncated_start"])
        self.assertFalse(data["channels"]["pan"]["largest_reverse_event"]["truncated_end"])

    def test_boundary_and_gap_warning(self):
        data = read("0,12,-.5,5,-.1,5,0\n1e-6,12,-.5,5,0,5,-.1\n"
                    "2e-6,12,-.5,5,-.3,5,-.1\n3e-6,12,-.5,5,-.3,5,-.1\n"
                    "10e-6,12,-.5,5,0,5,0\n")
        jack = data["channels"]["jack"]
        self.assertEqual(jack["truncated_reverse_events"], 1)
        both = jack["largest_reverse_event"]
        self.assertTrue(both["truncated_start"] and both["truncated_end"])
        self.assertTrue(any("jack reverse power at capture boundary" in w for w in data["warnings"]))
        # The smaller pan event is clipped at the start.
        pan = data["channels"]["pan"]
        self.assertEqual(pan["truncated_reverse_events"], 1)
        self.assertFalse(pan["largest_reverse_event"]["truncated_start"])
        self.assertTrue(any("pan reverse power at capture boundary" in w for w in data["warnings"]))
        tilt = data["channels"]["tilt"]["largest_reverse_event"]
        self.assertEqual(tilt["negative_samples"], 3)
        self.assertAlmostEqual(tilt["largest_gap_s"], 7e-6, places=14)
        self.assertTrue(tilt["undersampled"])

    def test_limits(self):
        data = read("0,12,5,7.4,3,6,1\n1,12,5.1,7.5,4.4,4.6,1\n")
        self.assertEqual(len(data["warnings"]),4)

    def test_reject_bad_input(self):
        for bad in ("", "1,12,1,7,1,7,1\n", "0,12,1,7,1,7,1\n0,12,1,7,1,7,1\n",
                    "0,12,1,7,1,7,1\n1,12,1,7,nan,7,1\n", "1,2,3\n"):
            with self.assertRaises(ValueError):
                read(bad)
