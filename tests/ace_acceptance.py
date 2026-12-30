#!/usr/bin/env python3
"""PLAN-064 B-A28 / AC-A28 acceptance suite for auto-os-config.

Exercises the real `auto-ui-tool --internal-vm-exec-ace` package lane against an
isolated `auto-os-config-back-server.exe` daemon (`AUTOOS_CONFIG_ROOT`,
`AUTOOS_UI_STATE_PATH`, ephemeral `AUTOOS_BACK_PORT`):
  1. Cold boot + isolated config read/write & fresh-restart persistence
     (`dock_position`, `transparency`, `$USERPROFILE/.config/autoos` untouched).
  2. Theme & host policy read/write & fresh-restart persistence
     (`mode`, `accent`, `theme_family`, `theme_mode`).
  3. Invalid value rejection preserving original settings byte-for-byte
     (invalid UI actions + HTTP 400 daemon PUT).
  4. Negative `AUTO_UI_ENGINE=vm` refusal (`VM_SESSION_FATAL`) & clean daemon
     shutdown.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_DIR = REPO_ROOT / "auto"
APP_ENTRY = APP_DIR / "src" / "front" / "app.at"
DEFAULT_TOOL = pathlib.Path(
    r"D:\autostack\plan-artifacts\plan-064\auto-os\build\debug\auto-ui-tool.exe"
)
DEFAULT_DAEMON = (
    REPO_ROOT
    / "auto-os-config-back"
    / "target"
    / "debug"
    / "auto-os-config-back-server.exe"
)


def resolve_tool_bin() -> pathlib.Path:
    env_bin = os.environ.get("AUTO_UI_ACE_BIN") or os.environ.get("AUTO_UI_TOOL_BIN")
    if env_bin:
        p = pathlib.Path(env_bin)
        if not p.is_file():
            raise FileNotFoundError(f"AUTO_UI_TOOL_BIN not found: {p}")
        return p
    if DEFAULT_TOOL.is_file():
        return DEFAULT_TOOL
    raise FileNotFoundError(
        f"auto-ui-tool.exe not found at {DEFAULT_TOOL}; set AUTO_UI_TOOL_BIN"
    )


def resolve_daemon_bin() -> pathlib.Path:
    env_bin = os.environ.get("AUTOOS_DAEMON_BIN")
    if env_bin:
        p = pathlib.Path(env_bin)
        if not p.is_file():
            raise FileNotFoundError(f"AUTOOS_DAEMON_BIN not found: {p}")
        return p
    if DEFAULT_DAEMON.is_file():
        return DEFAULT_DAEMON
    raise FileNotFoundError(
        f"auto-os-config-back-server.exe not found at {DEFAULT_DAEMON}"
    )


def pick_ephemeral_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def package_states(ev: dict, instance: int = 0) -> dict:
    sessions = ev.get("sessions") or []
    if not sessions:
        raise AssertionError("evidence missing sessions")
    pkg = sessions[0].get("package_states") or []
    if instance >= len(pkg):
        raise AssertionError(f"missing package_states[{instance}] (len={len(pkg)})")
    return dict(pkg[instance])


def run_ace_os_config(
    *,
    config_root: pathlib.Path,
    ui_state_path: pathlib.Path,
    daemon_port: int,
    script: str = "",
    hold_ms: int = 60000,
    min_frames: int = 4,
    tick_ms: int = 500,
    engine: str = "ace",
    timeout: int = 360,
) -> tuple[int, str, str, dict | None]:
    tool = resolve_tool_bin()
    tmp_dir = pathlib.Path(tempfile.mkdtemp(prefix="os-config-ace-ev-"))
    ev_path = tmp_dir / "evidence.json"
    try:
        env = os.environ.copy()
        env["AUTOOS_CONFIG_ROOT"] = str(config_root)
        env["AUTOOS_UI_STATE_PATH"] = str(ui_state_path)
        env["AUTOOS_DAEMON"] = f"http://127.0.0.1:{daemon_port}"
        env["AUTO_UI_ENGINE"] = engine
        env["AUTO_UI_EVIDENCE_PATH"] = str(ev_path)
        env["AUTO_UI_HOLD_MS"] = str(hold_ms)
        env["AUTO_UI_MIN_FRAMES"] = str(min_frames)
        env["AUTO_UI_TICK_INTERVAL_MS"] = str(tick_ms)
        env.pop("AUTO_UI_HEADLESS", None)
        if script:
            env["AUTO_UI_SCRIPT"] = script
        else:
            env.pop("AUTO_UI_SCRIPT", None)

        with tempfile.TemporaryFile() as out_f, tempfile.TemporaryFile() as err_f:
            proc = subprocess.run(
                [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
                cwd=str(APP_DIR),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out_f,
                stderr=err_f,
                timeout=timeout,
            )
            out_f.seek(0)
            err_f.seek(0)
            stdout = out_f.read().decode("utf-8", errors="replace")
            stderr = err_f.read().decode("utf-8", errors="replace")

        ev = None
        if ev_path.is_file():
            ev = json.loads(ev_path.read_text(encoding="utf-8"))
        return proc.returncode, stdout, stderr, ev
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def http_get_json(url: str) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8", errors="replace"))
        finally:
            exc.close()


def http_put_json(url: str, payload: dict) -> tuple[int, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="PUT",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read().decode("utf-8", errors="replace")
        finally:
            exc.close()


INITIAL_DESKTOP_CONFIG_AT = """desktop {
    dock_position: "bottom"
    dock_enabled: true
    dark_theme: true
    transparency: "off"
    theme_source: "manual"
    theme_family: ""
    theme_mode: ""
}
"""


class OsConfigAceAcceptanceTests(unittest.TestCase):
    tmp_root: pathlib.Path
    config_root: pathlib.Path
    desktop_cfg_path: pathlib.Path
    ui_state_path: pathlib.Path
    daemon_port: int
    daemon_proc: subprocess.Popen | None = None
    daemon_exit_code: int | None = None

    real_cfg_snapshot: dict[str, bytes]

    s1_rc: int
    s1_out: str
    s1_err: str
    s1_ev: dict | None
    s1_states: dict
    s1_disk_cfg: dict
    s1_desktop_bytes: bytes
    s1_ui_state_bytes: bytes

    s2_rc: int
    s2_out: str
    s2_err: str
    s2_ev: dict | None
    s2_states: dict
    s2_desktop_bytes: bytes
    s2_ui_state_bytes: bytes

    bad_put_results: list[tuple[int, str]]
    s3_vm_rc: int
    s3_vm_err: str

    @classmethod
    def _snapshot_real_user_config(cls) -> dict[str, bytes]:
        snap: dict[str, bytes] = {}
        home = pathlib.Path(os.environ.get("USERPROFILE") or str(pathlib.Path.home()))
        real_dir = home / ".config" / "autoos"
        if real_dir.is_dir():
            for p in sorted(real_dir.rglob("*")):
                if p.is_file():
                    snap[str(p)] = p.read_bytes()
        return snap

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_root = pathlib.Path(tempfile.mkdtemp(prefix="os-config-ace-"))
        cls.config_root = cls.tmp_root / "config_root"
        cls.desktop_cfg_path = cls.config_root / "apps" / "desktop" / "config.at"
        cls.desktop_cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cls.desktop_cfg_path.write_bytes(INITIAL_DESKTOP_CONFIG_AT.encode("utf-8"))
        cls.ui_state_path = cls.tmp_root / "autoos-ui.json"
        cls.real_cfg_snapshot = cls._snapshot_real_user_config()
        try:
            cls._run_sessions()
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def _start_daemon(cls) -> None:
        cls.daemon_port = pick_ephemeral_port()
        env = os.environ.copy()
        env["AUTOOS_CONFIG_ROOT"] = str(cls.config_root)
        env["AUTOOS_BACK_PORT"] = str(cls.daemon_port)
        cls.daemon_proc = subprocess.Popen(
            [str(resolve_daemon_bin())],
            cwd=str(REPO_ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for _ in range(40):
            if cls.daemon_proc.poll() is not None:
                raise RuntimeError(
                    f"daemon exited early with {cls.daemon_proc.returncode}"
                )
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{cls.daemon_port}/api/health", timeout=1
                ) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                time.sleep(0.25)
        raise RuntimeError(f"daemon failed health check on port {cls.daemon_port}")

    @classmethod
    def _stop_daemon(cls) -> None:
        proc = cls.daemon_proc
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            cls.daemon_exit_code = proc.returncode
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
            cls.daemon_proc = None

    @classmethod
    def _run_sessions(cls) -> None:
        cls._start_daemon()

        # Session 1: cold boot + isolated read/write mutations (config + theme + policy)
        s1_script = ",".join(
            [
                "8:send:0:St_DesktopCfg_PickPosition:top",
                "18:send:0:St_DesktopCfg_PickTransparency:high",
                "28:send:0:St_Theme_SetMode:light",
                "38:send:0:St_Theme_SetAccent:coral",
                "48:send:0:St_DesktopCfg_PickTheme:light",
                "58:send:0:St_DesktopCfg_PickPolicyFamily:Solarized",
                "68:send:0:St_DesktopCfg_PickPolicyMode:light",
            ]
        )
        cls.s1_rc, cls.s1_out, cls.s1_err, cls.s1_ev = run_ace_os_config(
            config_root=cls.config_root,
            ui_state_path=cls.ui_state_path,
            daemon_port=cls.daemon_port,
            script=s1_script,
            hold_ms=90000,
            min_frames=4,
            tick_ms=500,
            engine="ace",
            timeout=360,
        )
        cls.s1_states = package_states(cls.s1_ev) if cls.s1_ev else {}
        base = f"http://127.0.0.1:{cls.daemon_port}"
        cls.modules_status, cls.modules = http_get_json(f"{base}/api/modules")
        get_status, get_body = http_get_json(f"{base}/api/config/desktop")
        assert get_status == 200, f"GET /api/config/desktop failed: {get_status} {get_body}"
        cls.s1_disk_cfg = dict(get_body.get("value") or {})
        cls.s1_desktop_bytes = (
            cls.desktop_cfg_path.read_bytes() if cls.desktop_cfg_path.is_file() else b""
        )
        cls.s1_ui_state_bytes = (
            cls.ui_state_path.read_bytes() if cls.ui_state_path.is_file() else b""
        )

        # Direct HTTP 400 validation checks before Session 2
        cls.bad_put_results = [
            http_put_json(f"{base}/api/config/desktop", {"value": {"dock_position": "diagonal"}}),
            http_put_json(f"{base}/api/config/desktop", {"value": {"transparency": "ultra"}}),
            http_put_json(f"{base}/api/config/desktop", {"value": {"theme_family": "BogusFamily"}}),
            http_put_json(f"{base}/api/config/desktop", {"value": {"theme_mode": "sepia"}}),
        ]

        # Session 2: fresh ACE restart verifying persisted state + invalid UI mutations rejected
        s2_script = ",".join(
            [
                "10:send:0:St_Theme_SetAccent:neon_bogus",
                "20:send:0:St_Theme_SetMode:sepia",
                "30:send:0:St_DesktopCfg_PickTheme:bogus",
            ]
        )
        cls.s2_rc, cls.s2_out, cls.s2_err, cls.s2_ev = run_ace_os_config(
            config_root=cls.config_root,
            ui_state_path=cls.ui_state_path,
            daemon_port=cls.daemon_port,
            script=s2_script,
            hold_ms=45000,
            min_frames=4,
            tick_ms=500,
            engine="ace",
            timeout=360,
        )
        cls.s2_states = package_states(cls.s2_ev) if cls.s2_ev else {}
        cls.s2_desktop_bytes = (
            cls.desktop_cfg_path.read_bytes() if cls.desktop_cfg_path.is_file() else b""
        )
        cls.s2_ui_state_bytes = (
            cls.ui_state_path.read_bytes() if cls.ui_state_path.is_file() else b""
        )

        # Negative engine check: VM must refuse cleanly
        cls.s3_vm_rc, _, cls.s3_vm_err, _ = run_ace_os_config(
            config_root=cls.config_root,
            ui_state_path=cls.ui_state_path,
            daemon_port=cls.daemon_port,
            hold_ms=5000,
            min_frames=1,
            tick_ms=200,
            engine="vm",
            timeout=120,
        )

        # Clean daemon shutdown
        cls._stop_daemon()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._stop_daemon()
        finally:
            if getattr(cls, "tmp_root", None) and cls.tmp_root.exists():
                shutil.rmtree(cls.tmp_root, ignore_errors=True)

    def test_01_cold_boot_and_isolated_config_read_write_persist(self) -> None:
        self.assertEqual(self.s1_rc, 0, f"session 1 failed:\n{self.s1_err}")
        self.assertEqual(self.s2_rc, 0, f"session 2 failed:\n{self.s2_err}")
        if "[back-proxy:checked-desktop]" in self.s1_err:
            self.assertIn("[back-proxy:checked-desktop] REQ GET /api/fetchModulesRaw", self.s1_err)
            self.assertIn("[back-proxy:checked-desktop] REQ POST /api/fetchDesktopCfgSafe", self.s1_err)
        else:
            # In-process host calls do not pass through the HTTP proxy.
            self.assertIn("[backend] auto-os-config-back: registering api endpoints into host bridge (form b)", self.s1_err)
            self.assertEqual(self.modules_status, 200)
            self.assertIsInstance(self.modules, list)
            self.assertGreater(len(self.modules), 0)
            self.assertEqual(len({m["id"] for m in self.modules}), len(self.modules))
            for ev, states in ((self.s1_ev, self.s1_states), (self.s2_ev, self.s2_states)):
                self.assertEqual(ev["engine"], "package")
                self.assertEqual(ev["errors"], [])
                self.assertEqual(json.loads(states["st_raw"]), self.modules)
                actions = ev["sessions"][0]["package_actions"][0]
                selectors = [a for a in actions if a["message"] == "SelectModule" and a["key"] == "onclick"]
                self.assertEqual(len(selectors), len(self.modules))
                self.assertTrue(all(not a["disabled"] for a in selectors))
                self.assertEqual(states["st_active_view_name"], "desktop_page")
                self.assertEqual(states["st_desk_module_id"], "desktop")
            self.assertEqual(self.s1_states["st_desk_error"], "")
        self.assertEqual(self.s1_states.get("st_active_id"), "desktop")
        self.assertEqual(self.s1_states.get("st_error"), "")
        self.assertEqual(self.s1_states.get("st_cfg_dock_position"), "top")
        self.assertEqual(self.s1_states.get("st_cfg_transparency"), "high")

        # Verify persisted in isolated AUTOOS_CONFIG_ROOT and reloaded on fresh restart
        self.assertTrue(self.s1_desktop_bytes, "apps/desktop/config.at should exist in isolated root")
        self.assertEqual(self.s1_disk_cfg.get("dock_position"), "top")
        self.assertEqual(self.s1_disk_cfg.get("transparency"), "high")
        self.assertEqual(self.s2_states.get("st_cfg_dock_position"), "top")
        self.assertEqual(self.s2_states.get("st_cfg_transparency"), "high")

        # Verify real $USERPROFILE/.config/autoos was not modified
        self.assertEqual(self._snapshot_real_user_config(), self.real_cfg_snapshot)

    def test_02_theme_and_policy_read_write_persist(self) -> None:
        self.assertEqual(self.s1_states.get("st_dark_mode"), False)
        self.assertEqual(self.s1_states.get("st_accent_color"), "coral")
        self.assertEqual(self.s1_states.get("st_cfg_theme"), "light")
        self.assertEqual(self.s1_states.get("st_cfg_theme_family"), "Solarized")
        self.assertEqual(self.s1_states.get("st_cfg_theme_mode"), "light")

        # Verify persisted on disk and reloaded on fresh restart
        self.assertTrue(self.s1_ui_state_bytes, "isolated autoos-ui.json should exist")
        ui_json = json.loads(self.s1_ui_state_bytes.decode("utf-8"))
        self.assertEqual(ui_json.get("mode"), "light")
        self.assertEqual(ui_json.get("accent"), "coral")

        self.assertEqual(self.s1_disk_cfg.get("dark_theme"), False)
        self.assertEqual(self.s1_disk_cfg.get("theme_family"), "Solarized")
        self.assertEqual(self.s1_disk_cfg.get("theme_mode"), "light")

        self.assertEqual(self.s2_states.get("st_dark_mode"), False)
        self.assertEqual(self.s2_states.get("st_accent_color"), "coral")
        self.assertEqual(self.s2_states.get("st_cfg_theme"), "light")
        self.assertEqual(self.s2_states.get("st_cfg_theme_family"), "Solarized")
        self.assertEqual(self.s2_states.get("st_cfg_theme_mode"), "light")

    def test_03_invalid_values_rejected_preserving_original_settings(self) -> None:
        for status, body in self.bad_put_results:
            self.assertEqual(status, 400, f"expected HTTP 400, got {status}: {body}")

        # Byte-for-byte preservation across bad HTTP PUTs + invalid UI actions in s2
        self.assertEqual(self.s2_desktop_bytes, self.s1_desktop_bytes)
        self.assertEqual(self.s2_ui_state_bytes, self.s1_ui_state_bytes)

        # Invalid PickTheme("bogus") sets st_desk_error without mutating valid settings
        self.assertEqual(self.s2_states.get("st_desk_error"), "Invalid theme mode")
        self.assertEqual(self.s2_states.get("st_dark_mode"), False)
        self.assertEqual(self.s2_states.get("st_accent_color"), "coral")
        self.assertEqual(self.s2_states.get("st_cfg_theme"), "light")

    def test_04_vm_engine_refusal_and_daemon_cleanup(self) -> None:
        self.assertNotEqual(self.s3_vm_rc, 0)
        self.assertIn("VM_SESSION_FATAL", self.s3_vm_err)
        self.assertIsNone(self.daemon_proc)
        self.assertIsNotNone(self.daemon_exit_code)


if __name__ == "__main__":
    unittest.main()
