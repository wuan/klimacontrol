#!/usr/bin/env python3
"""Unit tests for the host-side power campaign wrapper."""

import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock


MODULE_PATH = pathlib.Path(__file__).with_name("run_power_campaign.py")
SPEC = importlib.util.spec_from_file_location("run_power_campaign", MODULE_PATH)
campaign = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(campaign)


def baseline() -> dict:
    return {
        "display": {"enabled": True, "interval": 60},
        "settings/energy": {
            "wifi_power": 8,
            "wifi_sleep_mode": 2,
            "led_dark_after_s": 60,
        },
        "mqtt": {"interval": 15},
    }


class ParseRunsTest(unittest.TestCase):
    def test_expands_commas_and_uppercases(self) -> None:
        self.assertEqual(campaign.parse_runs(["L1,L2", "w2", " C1 "]), ["L1", "L2", "W2", "C1"])


class PatchTest(unittest.TestCase):
    def test_l1_matches_only_when_interval_is_10(self) -> None:
        spec = campaign.RUN_SPECS["L1"]
        values = baseline()
        self.assertFalse(campaign.patch_matches(spec, values))
        values["display"]["interval"] = 10
        self.assertTrue(campaign.patch_matches(spec, values))

    def test_restore_l1_uses_baseline_interval(self) -> None:
        spec = campaign.RUN_SPECS["L1"]
        self.assertEqual(campaign.restore_patch(spec, baseline()), {"interval": 60})

    def test_restore_w2_uses_baseline_wifi_power(self) -> None:
        spec = campaign.RUN_SPECS["W2"]
        self.assertEqual(campaign.restore_patch(spec, baseline()), {"wifi_power": 8})

    def test_l4_skip_detection_when_display_already_disabled(self) -> None:
        spec = campaign.RUN_SPECS["L4"]
        values = baseline()
        values["display"]["enabled"] = False
        self.assertTrue(campaign.patch_matches(spec, values))


class EnergyMatrixTest(unittest.TestCase):
    def test_p34_restores_baseline_power(self) -> None:
        spec = campaign.RUN_SPECS["P34"]
        self.assertEqual(campaign.restore_patch(spec, baseline()), {"wifi_power": 8})
        self.assertEqual(spec["patch"], {"wifi_power": 34})

    def test_s0_restores_baseline_sleep_mode(self) -> None:
        spec = campaign.RUN_SPECS["S0"]
        self.assertEqual(campaign.restore_patch(spec, baseline()), {"wifi_sleep_mode": 2})
        self.assertEqual(spec["patch"], {"wifi_sleep_mode": 0})

    def test_display_state_runs(self) -> None:
        self.assertEqual(campaign.RUN_SPECS["DON"]["patch"], {"enabled": True})
        self.assertEqual(campaign.RUN_SPECS["DOFF"]["patch"], {"enabled": False})

    def test_display_off_is_the_matrix_baseline(self) -> None:
        values = baseline()
        values["display"]["enabled"] = False
        self.assertTrue(campaign.patch_matches(campaign.RUN_SPECS["DOFF"], values))
        self.assertFalse(campaign.patch_matches(campaign.RUN_SPECS["DON"], values))

    def test_default_window_and_warmup(self) -> None:
        args = campaign.build_parser().parse_args(["--device", "http://device"])
        self.assertEqual(args.seconds, 600)
        self.assertEqual(args.warmup, 60)
        self.assertFalse(args.force)


class RunOneTest(unittest.TestCase):
    def test_force_measures_baseline_without_applying_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(
                    campaign,
                    "apply_patch",
                    side_effect=AssertionError("baseline series must not POST"),
                ),
                mock.patch.object(
                    campaign,
                    "restore_baseline",
                    side_effect=AssertionError("baseline series must not restore"),
                ),
                mock.patch.object(campaign, "run_logger", return_value={}),
                mock.patch.object(
                    campaign,
                    "read_summary",
                    return_value={"avg_ma": 20.0},
                ),
                mock.patch.object(campaign.time, "sleep", return_value=None),
            ):
                result = campaign.run_one(
                    "http://device",
                    "P8",
                    baseline(),
                    pathlib.Path(tmp),
                    pathlib.Path("logger.py"),
                    "/dev/jtum120",
                    600,
                    0,
                    5.0,
                    120.0,
                    2.0,
                    force=True,
                )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["summary"], {"avg_ma": 20.0})

    def test_without_force_skips_a_baseline_match(self) -> None:
        result = campaign.run_one(
            "http://device",
            "P8",
            baseline(),
            pathlib.Path("unused"),
            pathlib.Path("logger.py"),
            "/dev/jtum120",
            600,
            0,
            5.0,
            120.0,
            2.0,
        )
        self.assertEqual(result["status"], "skipped")


class LoggerCommandTest(unittest.TestCase):
    def test_includes_label_and_device(self) -> None:
        command = campaign.logger_command(
            pathlib.Path("/repo/scripts/measure_usb_power.py"),
            "/dev/jtum120",
            1800,
            pathlib.Path("/repo/measurements/run-l1.csv"),
            pathlib.Path("/repo/measurements/run-l1.json"),
            "L1",
        )
        self.assertIn("1800", command)
        self.assertIn("/dev/jtum120", command)
        self.assertIn("L1", command)
        self.assertEqual(command[-4:-2], ["--label", "L1"])


class B0CheckTest(unittest.TestCase):
    def test_detects_board_cdc(self) -> None:
        self.assertTrue(campaign.board_cdc_present("Bus 003 Device 003: ID 239a:8111 Adafruit"))
        self.assertTrue(campaign.board_cdc_present("Bus 003 Device 003: ID 303a:0002 Espressif"))
        self.assertFalse(campaign.board_cdc_present("Bus 003 Device 002: ID 2e3c:5558 Joy-IT"))


if __name__ == "__main__":
    unittest.main()
