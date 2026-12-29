"""Unit tests for rk3588-hil-mcp core logic (no physical COM port needed)."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from boot_analyzer import BootAnalyzer
from config import SafetyConfig, SerialConfig
from safety import SafetyGate
from serial_worker import SerialWorker, extract_exec_output, strip_ansi_codes


class TestBootAnalyzer(unittest.TestCase):
    def test_rk3588_boot_progression_and_diagnostics(self) -> None:
        analyzer = BootAnalyzer()
        sample = [
            "INFO:    dfs DDR fsp_params[0].freq_mhz= 2112MHz",
            "U-Boot SPL 2017.09_armbian",
            "NOTICE:  BL31: v2.3(): fwver: v1.48",
            "U-Boot 2017.09_armbian (Dec 29 2026)",
            "Starting kernel ...",
            "Linux version 6.1.172-vendor-rk35xx",
            "rk-pcie fe170000.pcie: failed to initialize host",
            "rk_gmac-dwmac fe1b0000.ethernet end0: renamed from eth1",
            "eth0: 192.168.2.55",
            "systemd[1]: Started systemd-udevd",
            "root@firefly-roc-rk3588-rt:~# ",
        ]
        for line in sample:
            analyzer.feed_line(line, "2026-12-29 12:00:00.000")
        rep = analyzer.report.to_dict()
        self.assertEqual(rep["stage"], "LOGIN")
        self.assertIn("SPL", rep["stage_timestamps"])
        self.assertIn("BL31", rep["stage_timestamps"])
        self.assertIn("KERNEL", rep["stage_timestamps"])
        self.assertEqual(len(rep["probe_errors"]), 1)
        self.assertIn("192.168.2.55", rep["ip_addresses"])
        self.assertIn("end0", rep["network_interfaces"])

    def test_panic_and_alert_detection(self) -> None:
        analyzer = BootAnalyzer()
        analyzer.feed_line("ALERT!  PARTUUID=614e0000-0000 does not exist.  Dropping to a shell!")
        analyzer.feed_line("Kernel panic - not syncing: Attempted to kill init!")
        rep = analyzer.report.to_dict()
        self.assertEqual(len(rep["alerts"]), 1)
        self.assertEqual(len(rep["panics"]), 1)


class TestSafetyGate(unittest.TestCase):
    def test_tier0_allowed(self) -> None:
        gate = SafetyGate(SafetyConfig(mode="confirm_actions"))
        self.assertIsNone(gate.check(tier=0, action="serial_read", description="read"))

    def test_tier1_blocks_without_confirmation(self) -> None:
        gate = SafetyGate(SafetyConfig(mode="confirm_actions"))
        res = gate.check(tier=1, action="serial_send", description="send ls")
        self.assertIsNotNone(res)
        assert res is not None
        self.assertFalse(res["allowed"])
        self.assertEqual(res["blocked_reason"], "user_confirmation_required")
        self.assertIsNone(gate.check(tier=1, action="serial_send", description="send ls", user_confirmed=True))

    def test_tier1_dry_run(self) -> None:
        gate = SafetyGate(SafetyConfig(mode="confirm_actions"))
        res = gate.check(tier=1, action="power_cycle", description="cycle", dry_run=True, user_confirmed=True)
        self.assertIsNotNone(res)
        assert res is not None
        self.assertTrue(res["dry_run"])

    def test_tier2_requires_backup_verified_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bdir = pathlib.Path(tmp)
            gate = SafetyGate(SafetyConfig(backups_dir=bdir, require_stage0_backup_for_tier2=True))
            res = gate.check(
                tier=2,
                action="maskrom_flash_emmc",
                description="flash emmc",
                user_confirmed=True,
                require_stage0_backup=True,
            )
            self.assertIsNotNone(res)
            assert res is not None
            self.assertEqual(res["blocked_reason"], "stage0_backup_missing")

            stamp = bdir / "20261229" / "BACKUP_VERIFIED.json"
            stamp.parent.mkdir(parents=True)
            stamp.write_text(json.dumps({"verified": True}), encoding="utf-8")
            ok = gate.check(
                tier=2,
                action="maskrom_flash_emmc",
                description="flash emmc",
                user_confirmed=True,
                require_stage0_backup=True,
            )
            self.assertIsNone(ok)


class TestSerialWorker(unittest.TestCase):
    def test_ansi_strip_and_cursor(self) -> None:
        self.assertEqual(strip_ansi_codes("\x1b[32mOK\x1b[0m"), "OK")
        with tempfile.TemporaryDirectory() as tmp:
            worker = SerialWorker(SerialConfig(log_dir=pathlib.Path(tmp), ring_buffer_lines=100))
            worker.ingest_bytes(b"line1 \x1b[31mred\x1b[0m\r\nline2\n")
            chunk1 = worker.read(since_seq=1)
            self.assertEqual(chunk1["count"], 2)
            self.assertEqual(chunk1["lines"][0]["text"], "line1 red")
            self.assertEqual(chunk1["lines"][1]["text"], "line2")

            worker.ingest_bytes(b"line3\n")
            chunk2 = worker.read(since_seq=chunk1["next_seq"])
            self.assertEqual(chunk2["count"], 1)
            self.assertEqual(chunk2["lines"][0]["text"], "line3")

            found = worker.search_log(r"red")
            self.assertEqual(found["match_count"], 1)

    def test_strip_osc3008_st_terminator(self) -> None:
        self.assertEqual(
            strip_ansi_codes("\r\x1b]3008;start=123;cwd=/root\x1b\\__MCP_BEGIN_deadbeef__"),
            "__MCP_BEGIN_deadbeef__",
        )
        self.assertEqual(strip_ansi_codes("\x1b]0;title\x07ok"), "ok")

    def test_extract_exec_output_with_osc3008_and_echo(self) -> None:
        start_m = "__MCP_BEGIN_abcd__"
        end_m = "__MCP_END_abcd__"
        lines = [
            {"text": f"root@host:~# echo {start_m}; uname -r; echo {end_m}:$?"},
            {"text": f"3008;start=123;cwd=/root{start_m}"},
            {"text": "7.4.0-edge-rockchip64"},
            {"text": f"{end_m}:0"},
        ]
        output, exit_code = extract_exec_output(lines, start_m, end_m)
        self.assertEqual(output, "7.4.0-edge-rockchip64")
        self.assertEqual(exit_code, 0)


if __name__ == "__main__":
    unittest.main()
