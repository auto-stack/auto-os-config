#!/usr/bin/env python3
"""Fast deterministic unit tests for verify_spark_settings.py validators (PLAN-019 T-04).

All cases run strictly in-memory without launching windows or building code.
"""

from __future__ import annotations

import copy
import importlib.util
import pathlib
import sys
import time
import unittest

SCRIPT_PATH = pathlib.Path(__file__).resolve().parent / "verify_spark_settings.py"
SPEC = importlib.util.spec_from_file_location("verify_spark_settings", SCRIPT_PATH)
assert SPEC and SPEC.loader
VSS = importlib.util.module_from_spec(SPEC)
sys.modules["verify_spark_settings"] = VSS
SPEC.loader.exec_module(VSS)


def good_settings_roundtrip() -> dict:
    return {
        "ui_triggered": True,
        "root_a": "/tmp/root_a",
        "root_b": "/tmp/root_b",
        "before_root_a_sha256": "aaa111",
        "after_root_a_sha256": "aaa222",
        "before_root_b_sha256": "bbb111",
        "after_root_b_sha256": "bbb111",
        "disk_changed": True,
        "expected_custom_keep": "preserve-root-a",
        "after_custom_keep": "preserve-root-a",
        "theme_store_persisted": True,
        "reopen_root": "/tmp/root_a",
        "reopen_disk_sha256": "aaa222",
        "reopen_ui_matches_expected": True,
        "concurrent_disjoint_merge": "pass",
    }


def good_fault_recovery() -> dict:
    return {
        "invalid_value": {
            "rejected": True,
            "original_bytes_preserved": True,
            "visible_error": True,
            "recovered_save_ok": True,
            "http_400_statuses": [400, 400, 400, 400],
        },
        "readonly_dir": {
            "ro_write_denied_tested": True,
            "rejected": True,
            "original_bytes_preserved": True,
            "visible_error": True,
            "no_root_fallback": True,
            "recovered_save_ok": True,
        },
        "corrupt_file": {
            "isolated_root": True,
            "rejected": True,
            "original_bytes_preserved": True,
            "visible_error": True,
            "no_root_fallback": True,
            "recovered_save_ok": True,
        },
        "service_disconnect": {
            "rejected": True,
            "original_bytes_preserved": True,
            "visible_error": True,
            "no_root_fallback": True,
            "recovered_save_ok": True,
        },
    }


def good_sidecar_controls() -> dict:
    return {
        "missing_sidecar": {"verify_rejected": True, "startup_rejected": True, "spawned_child": False, "error": "missing"},
        "tampered_sidecar": {"verify_rejected": True, "startup_rejected": True, "spawned_child": False, "error": "digest mismatch"},
        "wrong_arch_sidecar": {"verify_rejected": True, "startup_rejected": True, "spawned_child": False, "error": "wrong arch"},
        "forged_manifest_sidecar": {"verify_rejected": True, "startup_rejected": True, "spawned_child": False, "error": "pin mismatch"},
        "env_override": {"startup_rejected": True, "spawned_child": False, "error": "rejecting AUTOTERM_ENGINE_DLL override in packaged mode"},
    }


def good_pty_business() -> dict:
    return {
        "ui_triggered": True,
        "lib_mapped": True,
        "expected_lib_sha256": "libsha1",
        "mapped_lib_sha256": "libsha1",
        "expected_lib_path": "/pkg/lib/libautoterm_core.so",
        "mapped_lib_path": "/pkg/lib/libautoterm_core.so",
        "shell_pid_1": 1001,
        "pty_fd_1": "/dev/pts/4",
        "marker_echo_ok": True,
        "stty_initial": "24 80",
        "stty_resized": "30 100",
        "shell_pid_1_reaped": True,
        "shell_pid_2": 1002,
        "pty_fd_2": "/dev/pts/4",
        "shell_pid_2_reaped": True,
        "missing_lib_rejected": True,
        "missing_lib_spawned_child": False,
        "missing_lib_recovered": True,
        "sidecar_controls": good_sidecar_controls(),
    }


def good_window_cell() -> dict:
    return {
        "mode": "a2r-rq",
        "windows": ["0x200002"],
        "adopted": True,
        "client_healthy": True,
        "daemon_alive_during": True,
        "listener_gone": True,
        "port_released": True,
        "settings_roundtrip": good_settings_roundtrip(),
        "fault_recovery": good_fault_recovery(),
        "pty_business": good_pty_business(),
    }


class VerifySparkSettingsValidatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._t0 = time.monotonic()

    def tearDown(self) -> None:
        elapsed = time.monotonic() - self._t0
        self.assertLessEqual(elapsed, 10.0, f"case exceeded 10s gate: {elapsed:.3f}s")

    def test_01_valid_cell_passes(self) -> None:
        ok, errs = VSS.validate_window_cell(good_window_cell())
        self.assertTrue(ok, errs)
        self.assertEqual(errs, [])

    def test_02_rejects_memory_only_mutation(self) -> None:
        rec = good_settings_roundtrip()
        rec["after_root_a_sha256"] = rec["before_root_a_sha256"]
        rec["disk_changed"] = False
        ok, errs = VSS.validate_settings_roundtrip(rec)
        self.assertFalse(ok)
        self.assertTrue(any("disk" in e or "memory" in e for e in errs), errs)

    def test_03_rejects_wrong_root_reopen(self) -> None:
        rec = good_settings_roundtrip()
        rec["reopen_root"] = rec["root_b"]
        ok, errs = VSS.validate_settings_roundtrip(rec)
        self.assertFalse(ok)
        self.assertTrue(any("reopen_root" in e for e in errs), errs)

        rec2 = good_settings_roundtrip()
        rec2["reopen_disk_sha256"] = "bbb111"
        ok2, errs2 = VSS.validate_settings_roundtrip(rec2)
        self.assertFalse(ok2)
        self.assertTrue(any("reopen_disk_sha256" in e for e in errs2), errs2)

    def test_04_rejects_cross_root_contamination(self) -> None:
        rec = good_settings_roundtrip()
        rec["after_root_b_sha256"] = "bbb999"
        ok, errs = VSS.validate_settings_roundtrip(rec)
        self.assertFalse(ok)
        self.assertTrue(any("root_b" in e for e in errs), errs)

    def test_05_rejects_readonly_without_kernel_denial_probe(self) -> None:
        rec = good_fault_recovery()
        rec["readonly_dir"]["ro_write_denied_tested"] = False
        ok, errs = VSS.validate_fault_recovery(rec)
        self.assertFalse(ok)
        self.assertTrue(any("ro_write_denied_tested" in e for e in errs), errs)

    def test_06_rejects_missing_lib_false_pass_and_wrong_lib_sha(self) -> None:
        rec = good_pty_business()
        rec["missing_lib_spawned_child"] = True
        ok, errs = VSS.validate_pty_business(rec)
        self.assertFalse(ok)
        self.assertTrue(any("missing_lib" in e for e in errs), errs)

        rec2 = good_pty_business()
        rec2["mapped_lib_sha256"] = "wrongsha"
        ok2, errs2 = VSS.validate_pty_business(rec2)
        self.assertFalse(ok2)
        self.assertTrue(any("lib_sha256" in e for e in errs2), errs2)

    def test_07_rejects_unresized_or_unreaped_or_reused_pty(self) -> None:
        rec = good_pty_business()
        rec["stty_resized"] = "24 80"
        ok, errs = VSS.validate_pty_business(rec)
        self.assertFalse(ok)
        self.assertTrue(any("stty_resized" in e for e in errs), errs)

        rec2 = good_pty_business()
        rec2["shell_pid_2"] = rec2["shell_pid_1"]
        ok2, errs2 = VSS.validate_pty_business(rec2)
        self.assertFalse(ok2)
        self.assertTrue(any("shell_pid_2" in e for e in errs2), errs2)

        rec3 = good_pty_business()
        rec3["shell_pid_1_reaped"] = False
        ok3, errs3 = VSS.validate_pty_business(rec3)
        self.assertFalse(ok3)
        self.assertTrue(any("reaped" in e for e in errs3), errs3)

    def test_08_rejects_client_healthy_alone_without_business_evidence(self) -> None:
        cell = {
            "mode": "a2r-rq",
            "windows": ["0x200002"],
            "adopted": True,
            "client_healthy": True,
            "daemon_alive_during": True,
            "listener_gone": True,
            "port_released": True,
        }
        ok, errs = VSS.validate_window_cell(cell)
        self.assertFalse(ok)
        self.assertGreaterEqual(len(errs), 3, errs)

    def test_09_rejects_non_ui_triggered_records(self) -> None:
        s = good_settings_roundtrip()
        s["ui_triggered"] = False
        ok_s, errs_s = VSS.validate_settings_roundtrip(s)
        self.assertFalse(ok_s)
        self.assertTrue(any("ui_triggered" in e for e in errs_s), errs_s)

        p = good_pty_business()
        p["ui_triggered"] = False
        ok_p, errs_p = VSS.validate_pty_business(p)
        self.assertFalse(ok_p)
        self.assertTrue(any("ui_triggered" in e for e in errs_p), errs_p)

    def test_10_a2r_requires_sidecar_controls_and_rejects_path_or_override_gaps(self) -> None:
        cell = good_window_cell()
        cell["pty_business"]["sidecar_controls"] = None
        ok, errs = VSS.validate_window_cell(cell)
        self.assertFalse(ok)
        self.assertTrue(any("sidecar_controls" in e for e in errs), errs)

        p = good_pty_business()
        p["mapped_lib_path"] = "/host/auto-term/libautoterm_core.so"
        ok_p, errs_p = VSS.validate_pty_business(p)
        self.assertFalse(ok_p)
        self.assertTrue(any("mapped_lib_path" in e for e in errs_p), errs_p)

        sc = good_sidecar_controls()
        sc["env_override"]["error"] = "generic failure"
        ok_s, errs_s = VSS.validate_sidecar_controls(sc)
        self.assertFalse(ok_s)
        self.assertTrue(any("override diagnostic" in e for e in errs_s), errs_s)

        sc2 = good_sidecar_controls()
        sc2["forged_manifest_sidecar"]["startup_rejected"] = False
        ok_s2, errs_s2 = VSS.validate_sidecar_controls(sc2)
        self.assertFalse(ok_s2)
        self.assertTrue(any("forged_manifest_sidecar" in e for e in errs_s2), errs_s2)

        hdr = VSS._make_minimal_x86_64_elf()
        self.assertEqual(hdr[:4], b"\x7fELF")
        self.assertEqual(int.from_bytes(hdr[18:20], "little"), 62)


if __name__ == "__main__":
    unittest.main()
