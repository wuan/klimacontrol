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
        self.assertFalse(args.matrix_baseline)

    def test_matrix_baseline_values(self) -> None:
        self.assertEqual(campaign.MATRIX_BASELINE, {"display": {"enabled": False}})

    def test_matrix_baseline_flag_parses(self) -> None:
        args = campaign.build_parser().parse_args(
            ["--device", "http://device", "--matrix-baseline"]
        )
        self.assertTrue(args.matrix_baseline)


class MatrixBaselineTest(unittest.TestCase):
    def test_applies_only_settings_that_differ(self) -> None:
        current = {
            "settings/energy": {"wifi_power": 34, "wifi_sleep_mode": 2},
            "display": {"enabled": True},
        }
        applied = []

        def fake_get(base: str, endpoint: str, timeout: float) -> dict:
            return current[endpoint]

        def fake_apply(base: str, spec: dict, *rest: object) -> None:
            applied.append(spec)

        with (
            mock.patch.object(campaign, "api_get", side_effect=fake_get),
            mock.patch.object(campaign, "apply_patch", side_effect=fake_apply),
        ):
            changed = campaign.establish_matrix_baseline(
                "http://device", 5.0, 120.0, 2.0
            )

        self.assertEqual(
            applied,
            [{"endpoint": "display", "patch": {"enabled": False}}],
        )
        self.assertEqual(changed, {"display": {"enabled": True}})

    def test_leaves_matching_settings_alone(self) -> None:
        current = {
            "settings/energy": {"wifi_power": 8, "wifi_sleep_mode": 2},
            "display": {"enabled": False},
        }
        applied = []

        def fake_get(base: str, endpoint: str, timeout: float) -> dict:
            return current[endpoint]

        def fake_apply(base: str, spec: dict, *rest: object) -> None:
            applied.append(spec)

        with (
            mock.patch.object(campaign, "api_get", side_effect=fake_get),
            mock.patch.object(campaign, "apply_patch", side_effect=fake_apply),
        ):
            changed = campaign.establish_matrix_baseline(
                "http://device", 5.0, 120.0, 2.0
            )

        self.assertEqual(applied, [])
        self.assertEqual(changed, {})

    def test_restores_original_settings(self) -> None:
        applied = []
        with mock.patch.object(
            campaign,
            "apply_patch",
            side_effect=lambda base, spec, *rest: applied.append(spec),
        ):
            campaign.restore_matrix_baseline(
                "http://device", {"display": {"enabled": True}}, 5.0, 120.0, 2.0
            )

        self.assertEqual(
            applied, [{"endpoint": "display", "patch": {"enabled": True}}]
        )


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
                mock.patch.object(campaign, "meter_ready", return_value=True),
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


class MeasurementRetryTest(unittest.TestCase):
    def test_retries_a_failed_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(campaign, "meter_ready", return_value=True),
                mock.patch.object(
                    campaign,
                    "run_logger",
                    side_effect=[campaign.MeasurementError("meter stalled"), {}],
                ),
                mock.patch.object(
                    campaign,
                    "read_summary",
                    side_effect=[
                        {"error": "meter stalled", "samples": 0},
                        {"samples": 4, "avg_ma": 20.0},
                    ],
                ),
                mock.patch.object(campaign, "wait_for_meter", return_value=None),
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
                    retries=1,
                )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["summary"], {"samples": 4, "avg_ma": 20.0})

    def test_records_a_window_that_still_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(campaign, "meter_ready", return_value=True),
                mock.patch.object(
                    campaign,
                    "run_logger",
                    side_effect=campaign.MeasurementError("meter stalled"),
                ),
                mock.patch.object(
                    campaign,
                    "read_summary",
                    return_value={"error": "meter stalled", "samples": 0},
                ),
                mock.patch.object(campaign, "wait_for_meter", return_value=None),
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
                    retries=1,
                )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], "meter stalled")
        self.assertEqual(result["summary"]["samples"], 0)

    def test_missing_meter_fails_without_running_the_logger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(campaign, "meter_ready", return_value=False),
                mock.patch.object(campaign, "meter_usb_present", return_value=False),
                mock.patch.object(campaign, "run_logger") as logger,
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
                    retries=1,
                    meter_wait=0,
                )

        self.assertEqual(result["status"], "failed")
        self.assertIn("replug the meter", result["error"])
        logger.assert_not_called()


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
