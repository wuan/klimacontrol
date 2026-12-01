#!/usr/bin/env python3
"""Unit tests for the compact power-summary renderer."""

import contextlib
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest


MODULE_PATH = pathlib.Path(__file__).with_name("summarize_power.py")
SPEC = importlib.util.spec_from_file_location("summarize_power", MODULE_PATH)
summary = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(summary)


class LoadRunsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = pathlib.Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def _write(self, label, start_epoch, avg_ma, avg_mw, **overrides):
        data = {
            "label": label,
            "start_epoch": start_epoch,
            "avg_ma": avg_ma,
            "avg_mw": avg_mw,
            "energy_wh": avg_mw * 600 / 3_600_000,
            "samples": 60000,
            "sample_coverage_pct": 100.0,
            "poll_failures": 0,
            "bad_crc": 0,
        }
        data.update(overrides)
        (self.directory / f"run-{label}.json").write_text(
            json.dumps(data), encoding="utf-8"
        )

    def test_orders_known_labels_before_unknown(self):
        self._write("Z9", 1, 30.0, 150.0)
        self._write("DOFF", 2, 23.0, 120.0)
        self._write("P52", 3, 24.0, 125.0)

        runs = summary.load_runs(self.directory)

        self.assertEqual([run.label for run in runs], ["P52", "DOFF", "Z9"])

    def test_keeps_latest_run_for_a_repeated_label(self):
        self._write("P52", 1, 24.0, 125.0)
        self._write("P52", 5, 25.0, 130.0)

        runs = summary.load_runs(self.directory)

        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].average_ma, 25.0)

    def test_missing_directory_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            summary.load_runs(self.directory / "missing")

    def test_malformed_summary_is_an_error(self):
        (self.directory / "run-P52.json").write_text("{", encoding="utf-8")

        with self.assertRaises(ValueError):
            summary.load_runs(self.directory)


class ValidityTest(unittest.TestCase):
    def _run(self, **overrides):
        data = {
            "label": "P52",
            "samples": 60000,
            "sample_coverage_pct": 100.0,
            "poll_failures": 0,
            "bad_crc": 0,
        }
        data.update(overrides)
        return summary.Run("P52", pathlib.Path("run-P52.json"), data)

    def test_clean_window_is_ok(self):
        self.assertEqual(self._run().validity, "ok")

    def test_poll_failure_and_bad_crc_are_reported(self):
        run = self._run(poll_failures=2, bad_crc=1)
        self.assertEqual(run.validity, "poll failures 2; bad CRC 1")

    def test_low_coverage_is_reported(self):
        self.assertEqual(self._run(sample_coverage_pct=97.5).validity, "coverage 97.5 %")

    def test_error_summary_is_reported(self):
        self.assertEqual(self._run(error="meter detached").validity, "meter detached")


class RenderTest(unittest.TestCase):
    def _run(self, label, avg_ma, avg_mw):
        return summary.Run(
            label,
            pathlib.Path(f"run-{label}.json"),
            {
                "label": label,
                "start_epoch": 1.0,
                "avg_ma": avg_ma,
                "avg_mw": avg_mw,
                "energy_wh": 0.02,
                "samples": 60000,
                "sample_coverage_pct": 100.0,
                "poll_failures": 0,
                "bad_crc": 0,
            },
        )

    def test_delta_is_relative_to_baseline(self):
        runs = [self._run("DOFF", 23.0, 120.0), self._run("DON", 26.0, 135.0)]

        table = summary.render_markdown(runs, "DOFF")

        self.assertIn("| `DON` | 26.00 | 135.0 | 0.02000 | +3.00 | +15.0 | ok |", table)

    def test_baseline_row_has_no_delta(self):
        runs = [self._run("DOFF", 23.0, 120.0)]

        table = summary.render_markdown(runs, "DOFF")

        self.assertIn("| `DOFF` | 23.00 | 120.0 | 0.02000 | — | — | ok |", table)

    def test_no_delta_omits_comparison_columns(self):
        runs = [self._run("DOFF", 23.0, 120.0), self._run("DON", 26.0, 135.0)]

        table = summary.render_markdown(runs, "DOFF", show_delta=False)

        self.assertNotIn("Δ", table)
        self.assertIn("| Run | Avg mA | Avg mW | Energy Wh | Check |", table)

    def test_missing_baseline_warns_and_omits_deltas(self):
        runs = [self._run("P52", 24.0, 125.0)]
        stream = io.StringIO()

        with contextlib.redirect_stderr(stream):
            table = summary.render_markdown(runs, "DOFF")

        self.assertIn("| `P52` | 24.00 | 125.0 | 0.02000 | ok |", table)
        self.assertIn("baseline run DOFF not found", stream.getvalue())


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = pathlib.Path(self.temp.name)
        self.history = self.directory / "power-history.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def _run(self, label, start_epoch, avg_ma=24.0, avg_mw=125.0, **overrides):
        data = {
            "label": label,
            "start_epoch": start_epoch,
            "window_seconds": 600.0,
            "samples": 60000,
            "avg_ma": avg_ma,
            "avg_mw": avg_mw,
            "energy_wh": avg_mw * 600 / 3_600_000,
            "sample_coverage_pct": 100.0,
            "poll_failures": 0,
            "bad_crc": 0,
        }
        data.update(overrides)
        return summary.Run(label, self.directory / f"run-{label}.json", data)

    def test_update_appends_new_runs_and_deduplicates(self):
        runs = [self._run("P8", 100.0), self._run("DON", 200.0)]

        first = summary.update_history(self.history, runs, {})
        second = summary.update_history(self.history, runs, {})

        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 2)
        self.assertEqual([row["label"] for row in second], ["P8", "DON"])

    def test_update_stamps_firmware_and_device(self):
        runs = [self._run("S0", 100.0, avg_ma=70.0, avg_mw=366.4)]

        records = summary.update_history(
            self.history, runs, {"firmware": "v0.2.0", "device": "46C4E4"}
        )

        self.assertEqual(records[0]["firmware"], "v0.2.0")
        self.assertEqual(records[0]["device"], "46C4E4")

    def test_existing_measurement_is_not_overwritten(self):
        summary.update_history(self.history, [self._run("P52", 100.0)], {})
        records = summary.update_history(
            self.history,
            [self._run("P52", 100.0, avg_ma=99.0, avg_mw=999.0)],
            {"firmware": "v0.2.0"},
        )

        self.assertEqual(records[0]["avg_ma"], 24.0)
        self.assertEqual(records[0]["firmware"], "v0.2.0")

    def test_history_is_sorted_and_rendered(self):
        records = [
            summary.run_record(self._run("DON", 1796120813.0), {"firmware": "v0.2.0"}),
            summary.run_record(self._run("P8", 1796105545.0), {"firmware": "v0.2.0"}),
        ]

        table = summary.render_history_markdown(records)

        rows = [line for line in table.splitlines() if line.startswith("| 2026")]
        self.assertTrue(rows[0].startswith("| 2026-12-01 06:12"))
        self.assertIn("`P8`", rows[0])
        self.assertIn("`DON`", rows[1])

    def test_malformed_history_is_an_error(self):
        self.history.write_text("{not json}\n", encoding="utf-8")

        with self.assertRaises(ValueError):
            summary.load_history(self.history)

    def test_missing_history_is_empty(self):
        self.assertEqual(summary.load_history(self.history), [])


class OneLineTest(unittest.TestCase):
    def _run(self, label, avg_ma, avg_mw):
        return summary.Run(
            label,
            pathlib.Path(f"run-{label}.json"),
            {
                "label": label,
                "start_epoch": 1.0,
                "avg_ma": avg_ma,
                "avg_mw": avg_mw,
                "energy_wh": 0.02,
                "samples": 60000,
                "sample_coverage_pct": 100.0,
                "poll_failures": 0,
                "bad_crc": 0,
            },
        )

    def test_current_runs_render_on_one_line(self):
        runs = [self._run("P8", 23.12, 120.0), self._run("DON", 26.06, 135.2)]

        line = summary.render_one_line(runs)

        self.assertEqual(line.count("\n"), 1)
        self.assertIn("P8: 23.12 mA / 120.0 mW / 0.02000 Wh", line)
        self.assertIn(" · DON: 26.06 mA / 135.2 mW / 0.02000 Wh", line)

    def test_invalid_run_is_annotated(self):
        run = self._run("P52", 24.0, 125.0)
        run.summary["bad_crc"] = 1

        line = summary.render_one_line([run])

        self.assertIn("[bad CRC 1]", line)

    def test_history_renders_on_one_line_in_order(self):
        records = [
            summary.run_record(self._run("DON", 26.0, 135.0), {}),
            summary.run_record(self._run("P8", 23.0, 120.0), {}),
        ]
        records[0]["start_epoch"] = 1796120813.0
        records[1]["start_epoch"] = 1796105545.0

        line = summary.render_history_one_line(records)

        self.assertEqual(line.count("\n"), 1)
        self.assertLess(line.index("P8"), line.index("DON"))
        self.assertIn("2026-12-01 06:12 P8:", line)


if __name__ == "__main__":
    unittest.main()
