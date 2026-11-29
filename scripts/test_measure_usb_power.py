#!/usr/bin/env python3
"""Unit tests for the JT-UM120 report decoder.

The live meter is not required: reports are constructed from the same 64-byte
layout the logger reads, including the CRC-8 byte. Run with:

    python3 -m unittest discover -s scripts -p 'test_*.py' -v
"""

import importlib.util
import pathlib
import unittest


MODULE_PATH = pathlib.Path(__file__).with_name("measure_usb_power.py")
SPEC = importlib.util.spec_from_file_location("measure_usb_power", MODULE_PATH)
measure_usb_power = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(measure_usb_power)


def data_report(voltage: float, current: float, temperature: float) -> bytes:
    """Build one CRC-valid 64-byte report with four identical samples."""
    report = bytearray(64)
    report[0] = 0xAA
    report[1] = 0x04
    for index in range(4):
        offset = 2 + 15 * index
        report[offset:offset + 4] = int(round(voltage * 100000)).to_bytes(4, "little")
        report[offset + 4:offset + 8] = int(round(current * 100000)).to_bytes(4, "little")
        report[offset + 13:offset + 15] = int(round(temperature * 10)).to_bytes(2, "little")
    report[63] = measure_usb_power.crc8(report[1:-1])
    return bytes(report)


def empty_stats() -> dict:
    return {
        "reports": 0,
        "samples": 0,
        "bad_crc": 0,
        "sum_v": 0.0,
        "sum_i": 0.0,
        "sum_p": 0.0,
        "sum_t": 0.0,
        "max_i": 0.0,
        "max_p": 0.0,
    }


class Crc8Test(unittest.TestCase):
    def test_known_vector(self) -> None:
        # CRC-8, poly 0x39, init 0x42, no reflection, over the report body.
        report = data_report(5.1888, 0.021, 27.4)
        self.assertEqual(report[63], measure_usb_power.crc8(report[1:-1]))


class DecodeReportTest(unittest.TestCase):
    def test_decodes_four_samples(self) -> None:
        stats = empty_stats()
        decoded = measure_usb_power.decode_report(data_report(5.1888, 0.021, 27.4), stats)

        self.assertEqual(decoded, 4)
        self.assertEqual(stats["reports"], 1)
        self.assertEqual(stats["samples"], 4)
        self.assertAlmostEqual(stats["sum_v"] / 4, 5.1888, places=5)
        self.assertAlmostEqual(stats["sum_i"] / 4, 0.021, places=5)
        self.assertAlmostEqual(stats["sum_t"] / 4, 27.4, places=1)
        self.assertAlmostEqual(stats["max_i"], 0.021, places=5)
        self.assertAlmostEqual(stats["max_p"], 5.1888 * 0.021, places=5)

    def test_rejects_bad_crc(self) -> None:
        report = bytearray(data_report(5.1888, 0.021, 27.4))
        report[63] ^= 0xFF
        stats = empty_stats()

        decoded = measure_usb_power.decode_report(bytes(report), stats)

        self.assertEqual(decoded, 0)
        self.assertEqual(stats["bad_crc"], 1)
        self.assertEqual(stats["samples"], 0)
        self.assertEqual(stats["reports"], 0)

    def test_ignores_non_data_report(self) -> None:
        report = bytearray(data_report(5.1888, 0.021, 27.4))
        report[1] = 0x03
        stats = empty_stats()

        decoded = measure_usb_power.decode_report(bytes(report), stats)

        self.assertEqual(decoded, 0)
        self.assertEqual(stats["samples"], 0)
        self.assertEqual(stats["bad_crc"], 0)


if __name__ == "__main__":
    unittest.main()
