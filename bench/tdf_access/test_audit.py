"""Check field diagnostics and paired classifications without external data."""

import struct
import unittest

from audit import explain
from summarize import classify


def frame(tof=(77, 98), rt=17):
    raw = bytearray()
    for fmt, values in [
        ("Q", [1, 1, rt, 0, 0, 0, 1, 2]),
        *(("Q", []) for _ in range(5)),
        ("Q", [0, 2]),
        ("I", tof),
        ("I", [50, 75]),
    ]:
        data = struct.pack("<" + fmt * len(values), *values)
        raw.extend(struct.pack("<Q", len(data)))
        raw.extend(data)
    return raw


class Diagnostics(unittest.TestCase):
    def test_position(self):
        self.assertEqual(
            explain(frame(), frame(tof=[77, 99])),
            {"field": "tof_indices", "position": 1, "control": 98, "stock": 99},
        )

    def test_missing(self):
        self.assertEqual(
            explain(frame(), frame(tof=[77])),
            {"field": "tof_indices", "position": 1, "control": 98, "stock": None},
        )

    def test_float_bits(self):
        # IEEE-754 positive and negative zero must differ.
        self.assertEqual(explain(frame(rt=0), frame(rt=2**63))["field"], "rt_bits")

    def test_noise(self):
        self.assertEqual(classify(0.05, [0.11, 0.17]), "higher")
        self.assertEqual(classify(0.05, [-0.19, -0.13]), "lower")
        self.assertEqual(classify(0.05, [0.01, 0.02]), "within")
        self.assertEqual(classify(0.05, [0.01, 0.19]), "inconclusive")
        self.assertEqual(classify(0.21, [0.03, 0.04]), "inconclusive")


if __name__ == "__main__":
    unittest.main()
