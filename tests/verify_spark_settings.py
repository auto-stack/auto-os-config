#!/usr/bin/env python3
"""PLAN-019 (M3.5 S5b) Spark settings persistence, recovery & PTY verifier.

Usage:
    python3 -B tests/verify_spark_settings.py --root "$P" --mode "$MODE"

Modes:
    backend-only     (non-X11: dual-root isolation, persistence/restart, HTTP 400,
                      read-only/corrupt recovery, concurrent disjoint writers,
                      cdylib ELF64 AArch64 + auto_backend_register check, backup error separation)
    av-independent   (row 139 control: in-window V-02/V-03/V-04 via AUTO_UI_SCRIPT + AUTO_UI_EVIDENCE_PATH)
    av-rq            (row 141: real rqhost window + AUTOOS_BACK_BRIDGE=0 HTTP + X11 XTest V-02/V-03/V-04)
    a2r-independent  (row 143: real A2R window + live AutoUI MCP + XTest sidebar + HTTP V-02/V-03/V-04)
    a2r-rq           (row 145: real A2R rqhost window + X11 XTest + HTTP V-02/V-03/V-04)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

INITIAL_DESKTOP_A = """desktop {
    dock_position: "bottom"
    dock_enabled: true
    dark_theme: true
    transparency: "off"
    theme_source: "manual"
    theme_family: ""
    theme_mode: ""
    custom_keep: "preserve-root-a"
}
"""

INITIAL_DESKTOP_B = """desktop {
    dock_position: "top"
    dock_enabled: true
    dark_theme: true
    transparency: "low"
    theme_source: "manual"
    theme_family: ""
    theme_mode: ""
    custom_keep: "preserve-root-b"
}
"""

CORRUPT_DESKTOP = "desktop { broken"

# Window-relative (1280x800) coordinates measured from settled rqhost screenshots (av-rq & a2r-rq).
COORD_SIDEBAR_AUTOTERM = (113, 209)
COORD_SIDEBAR_DESKTOP = (119, 82)
COORD_THEME_DARK = (343, 186)
COORD_THEME_LIGHT = (386, 185)
COORD_ACCENT_CORAL = (687, 183)
COORD_TRANS_OFF = (982, 186)
COORD_TRANS_LOW = (1013, 186)
COORD_TRANS_HIGH = (1041, 188)
COORD_RETRY_LOAD = (492, 98)
COORD_RETRY_SAVE = (430, 98)
COORD_TERM_NEW = (990, 84)
COORD_TERM_RESIZE = (1160, 84)
COORD_TERM_CLOSE = (1227, 84)
COORD_TERM_INPUT = (600, 119)
COORD_TERM_SEND = (1218, 119)

# Keysyms for XTest Keyboard helper.
_KEYSYM_RETURN = 0xFF0D
_KEYSYM_SHIFT = 0xFFE1
_KEYSYM_FIRST = 8
_KEYSYM_LAST = 255
_KEY_DELAY = 0.015
_HOST_HOME = pathlib.Path.home()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pick_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def http_json(method: str, url: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8", errors="replace"))
        except Exception:
            return exc.code, {}
        finally:
            exc.close()


# ------------------------------------------------------------------ pure validators

def validate_settings_roundtrip(record: dict[str, Any] | None) -> tuple[bool, list[str]]:
    errs: list[str] = []
    if not isinstance(record, dict):
        return False, ["settings_roundtrip missing"]
    if not record.get("ui_triggered"):
        errs.append("settings_roundtrip: ui_triggered must be true")
    before_a = record.get("before_root_a_sha256")
    after_a = record.get("after_root_a_sha256")
    if not record.get("disk_changed") or not before_a or not after_a or before_a == after_a:
        errs.append("settings_roundtrip: disk unchanged (memory-only mutation rejected)")
    before_b = record.get("before_root_b_sha256")
    after_b = record.get("after_root_b_sha256")
    if not before_b or not after_b or before_b != after_b:
        errs.append("settings_roundtrip: root_b contaminated")
    if record.get("after_custom_keep") != record.get("expected_custom_keep") or not record.get("expected_custom_keep"):
        errs.append("settings_roundtrip: custom_keep lost or mismatched")
    if record.get("theme_store_persisted") is not True:
        errs.append("settings_roundtrip: theme_store_persisted must be true")
    if record.get("reopen_root") != record.get("root_a") or not record.get("root_a"):
        errs.append("settings_roundtrip: reopen_root mismatch (wrong-root reopen rejected)")
    if record.get("reopen_disk_sha256") != after_a:
        errs.append("settings_roundtrip: reopen_disk_sha256 mismatch")
    if record.get("reopen_ui_matches_expected") is not True:
        errs.append("settings_roundtrip: reopen_ui_matches_expected must be true")
    if record.get("concurrent_disjoint_merge") != "pass":
        errs.append("settings_roundtrip: concurrent_disjoint_merge must be pass")
    return (not errs), errs


def validate_fault_recovery(record: dict[str, Any] | None) -> tuple[bool, list[str]]:
    errs: list[str] = []
    if not isinstance(record, dict):
        return False, ["fault_recovery missing"]
    for key in ("invalid_value", "readonly_dir", "corrupt_file", "service_disconnect"):
        sub = record.get(key)
        if not isinstance(sub, dict):
            errs.append(f"fault_recovery.{key}: missing")
            continue
        for flag in ("rejected", "original_bytes_preserved", "visible_error", "recovered_save_ok"):
            if sub.get(flag) is not True:
                errs.append(f"fault_recovery.{key}: {flag} must be true")
        if key == "invalid_value":
            if sub.get("http_400_statuses") != [400, 400, 400, 400]:
                errs.append("fault_recovery.invalid_value: http_400_statuses must be [400,400,400,400]")
        else:
            if sub.get("no_root_fallback") is not True:
                errs.append(f"fault_recovery.{key}: no_root_fallback must be true")
        if key == "readonly_dir" and sub.get("ro_write_denied_tested") is not True:
            errs.append("fault_recovery.readonly_dir: ro_write_denied_tested must be true")
        if key == "corrupt_file" and sub.get("isolated_root") is not True:
            errs.append("fault_recovery.corrupt_file: isolated_root must be true")
    return (not errs), errs


def _make_minimal_x86_64_elf() -> bytes:
    """Minimal valid 64-byte ELF64 ET_DYN x86-64 header for wrong-arch negative control."""
    hdr = bytearray(64)
    hdr[0:4] = b"\x7fELF"
    hdr[4] = 2  # ELFCLASS64
    hdr[5] = 1  # ELFDATA2LSB
    hdr[6] = 1  # EV_CURRENT
    hdr[16:18] = (3).to_bytes(2, "little")   # ET_DYN
    hdr[18:20] = (62).to_bytes(2, "little")  # EM_X86_64
    hdr[20:24] = (1).to_bytes(4, "little")   # EV_CURRENT
    hdr[52:54] = (64).to_bytes(2, "little")  # e_ehsize
    return bytes(hdr)


def validate_sidecar_controls(record: dict[str, Any] | None) -> tuple[bool, list[str]]:
    errs: list[str] = []
    if not isinstance(record, dict):
        return False, ["sidecar_controls missing"]
    for name in ("missing_sidecar", "tampered_sidecar", "wrong_arch_sidecar", "forged_manifest_sidecar"):
        sub = record.get(name)
        if not isinstance(sub, dict):
            errs.append(f"sidecar_controls.{name}: missing")
            continue
        if sub.get("verify_rejected") is not True:
            errs.append(f"sidecar_controls.{name}: verify_rejected must be true")
        if sub.get("startup_rejected") is not True:
            errs.append(f"sidecar_controls.{name}: startup_rejected must be true")
        if sub.get("spawned_child") is not False:
            errs.append(f"sidecar_controls.{name}: spawned_child must be false")
        if not str(sub.get("error") or "").strip():
            errs.append(f"sidecar_controls.{name}: missing error detail")
    ov = record.get("env_override")
    if not isinstance(ov, dict):
        errs.append("sidecar_controls.env_override: missing")
    else:
        if ov.get("startup_rejected") is not True:
            errs.append("sidecar_controls.env_override: startup_rejected must be true")
        if ov.get("spawned_child") is not False:
            errs.append("sidecar_controls.env_override: spawned_child must be false")
        if "rejecting AUTOTERM_ENGINE_DLL override in packaged mode" not in str(ov.get("error") or ""):
            errs.append("sidecar_controls.env_override: missing packaged override diagnostic")
    return (not errs), errs


def validate_pty_business(record: dict[str, Any] | None) -> tuple[bool, list[str]]:
    errs: list[str] = []
    if not isinstance(record, dict):
        return False, ["pty_business missing"]
    if not record.get("ui_triggered"):
        errs.append("pty_business: ui_triggered must be true")
    if not record.get("lib_mapped"):
        errs.append("pty_business: lib_mapped must be true")
    if not record.get("expected_lib_sha256") or record.get("mapped_lib_sha256") != record.get("expected_lib_sha256"):
        errs.append("pty_business: mapped_lib_sha256 mismatch")
    if record.get("expected_lib_path") and record.get("mapped_lib_path") != record.get("expected_lib_path"):
        errs.append("pty_business: mapped_lib_path mismatch")
    pid1 = record.get("shell_pid_1")
    pid2 = record.get("shell_pid_2")
    if not pid1 or not record.get("pty_fd_1"):
        errs.append("pty_business: missing shell_pid_1 or pty_fd_1")
    if record.get("marker_echo_ok") is not True:
        errs.append("pty_business: marker_echo_ok must be true")
    if record.get("stty_initial") != "24 80":
        errs.append(f"pty_business: stty_initial must be '24 80', got {record.get('stty_initial')!r}")
    if record.get("stty_resized") != "30 100":
        errs.append(f"pty_business: stty_resized must be '30 100', got {record.get('stty_resized')!r}")
    if record.get("shell_pid_1_reaped") is not True:
        errs.append("pty_business: shell_pid_1_reaped must be true")
    if not pid2 or pid2 == pid1:
        errs.append("pty_business: shell_pid_2 must be non-empty and distinct from shell_pid_1")
    if record.get("shell_pid_2_reaped") is not True:
        errs.append("pty_business: shell_pid_2_reaped must be true")
    if record.get("missing_lib_rejected") is not True:
        errs.append("pty_business: missing_lib_rejected must be true")
    if record.get("missing_lib_spawned_child") is not False:
        errs.append("pty_business: missing_lib_spawned_child must be false")
    if record.get("missing_lib_recovered") is not True:
        errs.append("pty_business: missing_lib_recovered must be true")
    if record.get("sidecar_controls") is not None:
        ok_sc, e_sc = validate_sidecar_controls(record.get("sidecar_controls"))
        if not ok_sc:
            errs.extend(e_sc)
    return (not errs), errs


def validate_window_cell(record: dict[str, Any]) -> tuple[bool, list[str]]:
    errs: list[str] = []
    if not record.get("windows"):
        errs.append("window: no owned X11 windows")
    if record.get("client_healthy") is not True:
        errs.append("window: client_healthy must be true")
    if record.get("daemon_alive_during") is not True:
        errs.append("window: daemon_alive_during must be true")
    if record.get("port_released") is not True:
        errs.append("cleanup: port_released must be true")
    mode = str(record.get("mode") or "")
    if mode.endswith("-rq"):
        if record.get("adopted") is not True:
            errs.append("window: adopted must be true for RQ mode")
        if record.get("listener_gone") is not True:
            errs.append("cleanup: listener_gone must be true for RQ mode")
    ok_s, e_s = validate_settings_roundtrip(record.get("settings_roundtrip"))
    if not ok_s:
        errs.extend(e_s)
    ok_f, e_f = validate_fault_recovery(record.get("fault_recovery"))
    if not ok_f:
        errs.extend(e_f)
    if mode.startswith("a2r-"):
        pty_rec = record.get("pty_business")
        if not isinstance(pty_rec, dict) or not isinstance(pty_rec.get("sidecar_controls"), dict):
            errs.append("pty_business: sidecar_controls required for A2R sealed package modes")
    ok_p, e_p = validate_pty_business(record.get("pty_business"))
    if not ok_p:
        errs.extend(e_p)
    return (not errs), errs


# ------------------------------------------------------------------ daemon & proc helpers

def start_daemon(
    daemon_bin: pathlib.Path,
    *,
    home_dir: pathlib.Path,
    config_root: pathlib.Path | None,
    xdg_data_home: pathlib.Path,
    ui_state_path: pathlib.Path | None,
    port: int,
) -> subprocess.Popen[bytes]:
    env = os.environ.copy()
    for drop in ("USERPROFILE", "AUTOOS_CONFIG_ROOT", "AUTOOS_UI_STATE_PATH", "AUTOOS_DAEMON"):
        env.pop(drop, None)
    env["HOME"] = str(home_dir)
    env["XDG_DATA_HOME"] = str(xdg_data_home)
    env["XDG_CONFIG_HOME"] = str(home_dir / ".config")
    env["AUTOOS_BACK_PORT"] = str(port)
    if config_root is not None:
        env["AUTOOS_CONFIG_ROOT"] = str(config_root)
    if ui_state_path is not None:
        env["AUTOOS_UI_STATE_PATH"] = str(ui_state_path)
    proc = subprocess.Popen(
        [str(daemon_bin)],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"daemon exited early rc={proc.returncode}")
        try:
            st, _ = http_json("GET", f"http://127.0.0.1:{port}/api/health")
            if st == 200:
                return proc
        except Exception:
            time.sleep(0.08)
    proc.terminate()
    proc.wait(timeout=5)
    raise RuntimeError(f"daemon failed health check on port {port}")


def stop_daemon(proc: subprocess.Popen[bytes] | None) -> int | None:
    if proc is None:
        return None
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    for s in (proc.stdout, proc.stderr):
        if s is not None:
            s.close()
    return proc.returncode


def wait_for(check: Any, timeout: float = 8.0, step: float = 0.08) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        val = check()
        if val:
            return val
        time.sleep(step)
    return None


def make_isolated_env(round_dir: pathlib.Path, *, x11: bool = True) -> dict[str, str]:
    for sub in ("home", "config", "data", "state", "cache", "tmp", "run"):
        d = round_dir / sub
        d.mkdir(parents=True, exist_ok=True)
        if sub == "run":
            os.chmod(d, 0o700)
    env = os.environ.copy()
    for drop in (
        "USERPROFILE",
        "AUTOOS_CONFIG_ROOT",
        "AUTOOS_UI_STATE_PATH",
        "AUTOOS_DAEMON",
        "AUTO_UI_IN_DESKTOP",
        "AUTO_OS_SURFACE",
        "AUTO_RQHOST_WELLKNOWN",
        "AUTO_UI_SCRIPT",
        "AUTO_UI_EVIDENCE_PATH",
        "AUTOOS_BACK_BRIDGE",
    ):
        env.pop(drop, None)
    env["HOME"] = str(round_dir / "home")
    env["XDG_CONFIG_HOME"] = str(round_dir / "config")
    env["XDG_DATA_HOME"] = str(round_dir / "data")
    env["XDG_STATE_HOME"] = str(round_dir / "state")
    env["XDG_CACHE_HOME"] = str(round_dir / "cache")
    env["XDG_RUNTIME_DIR"] = str(round_dir / "run")
    env["TMPDIR"] = str(round_dir / "tmp")
    env["AUTOUI_MCP_PORT"] = "0"
    env["AUTO_UI_AUTO_BUILD_BACK"] = "0"
    if x11:
        env["WINIT_UNIX_BACKEND"] = "x11"
        env["ICED_BACKEND"] = "wgpu"
        env.setdefault("DISPLAY", ":1")
    return env


def _candidate_x11_window_ids() -> list[int]:
    try:
        out = subprocess.check_output(
            ["xprop", "-root", "_NET_CLIENT_LIST"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        m = re.search(r"#\s*(.+)", out)
        if m:
            xids = [
                int(tok.strip(), 16)
                for tok in m.group(1).split(",")
                if tok.strip().startswith("0x")
            ]
            if xids:
                return xids
    except Exception:
        pass
    try:
        out = subprocess.check_output(
            ["xwininfo", "-root", "-tree"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        return []
    xids: list[int] = []
    for line in out.splitlines():
        m = re.match(r"^\s+(0x[0-9a-fA-F]+)\b", line)
        if m:
            xids.append(int(m.group(1), 16))
    return xids


def list_x11_windows_for_pid(target_pid: int) -> list[int]:
    matched: list[int] = []
    for xid in _candidate_x11_window_ids():
        try:
            p_out = subprocess.check_output(
                ["xprop", "-id", hex(xid), "_NET_WM_PID"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            pm = re.search(r"=\s*(\d+)", p_out)
            if pm and int(pm.group(1)) == target_pid:
                matched.append(xid)
        except Exception:
            continue
    return matched


def child_pids(parent_pid: int) -> list[int]:
    out: list[int] = []
    for entry in pathlib.Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            st = (entry / "stat").read_text(encoding="utf-8", errors="ignore")
            rp = st.rfind(")")
            fields = st[rp + 2 :].split()
            if fields[0] != "Z" and int(fields[1]) == parent_pid:
                out.append(int(entry.name))
        except Exception:
            continue
    return out


def collect_descendant_pids(root_pid: int) -> list[int]:
    seen: list[int] = []
    stack = [root_pid]
    while stack:
        cur = stack.pop()
        for ch in child_pids(cur):
            if ch not in seen:
                seen.append(ch)
                stack.append(ch)
    return seen


def find_x11_windows_for_tree(root_pid: int) -> tuple[int | None, list[int]]:
    for pid in [root_pid, *collect_descendant_pids(root_pid)]:
        wins = list_x11_windows_for_pid(pid)
        if wins:
            return pid, wins
    return None, []


def pid_alive(pid: int) -> bool:
    p = pathlib.Path(f"/proc/{pid}/stat")
    if not p.exists():
        return False
    try:
        st = p.read_text(encoding="utf-8", errors="ignore")
        state = st[st.rfind(")") + 2 :].split()[0]
        return state != "Z"
    except Exception:
        return False


def find_shell_pty_in_tree(root_pid: int) -> tuple[int | None, str | None]:
    for pid in collect_descendant_pids(root_pid):
        fd_dir = pathlib.Path(f"/proc/{pid}/fd")
        if not fd_dir.is_dir():
            continue
        try:
            for fd in fd_dir.iterdir():
                try:
                    target = os.readlink(fd)
                    if target.startswith("/dev/pts/") and target != "/dev/pts/ptmx":
                        return pid, target
                except OSError:
                    continue
        except OSError:
            continue
    return None, None


def find_mapped_lib_in_tree(root_pid: int, name: str) -> dict[str, Any] | None:
    for pid in [root_pid, *collect_descendant_pids(root_pid)]:
        maps = pathlib.Path(f"/proc/{pid}/maps")
        if not maps.is_file():
            continue
        try:
            txt = maps.read_text(encoding="utf-8", errors="replace")
            for line in txt.splitlines():
                if name in line:
                    path = line.split()[-1]
                    if path.startswith("/") and pathlib.Path(path).is_file():
                        return {"pid": pid, "path": path, "sha256": sha256_file(pathlib.Path(path))}
        except OSError:
            continue
    return None


def terminate_tree(proc: subprocess.Popen[Any] | None, timeout: float = 5.0) -> int | None:
    if proc is None:
        return None
    descendants = collect_descendant_pids(proc.pid) if proc.poll() is None else []
    if proc.poll() is None:
        for dpid in reversed(descendants):
            try:
                os.kill(dpid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        proc.terminate()
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            for dpid in reversed(descendants):
                try:
                    os.kill(dpid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.kill()
            proc.wait(timeout=timeout)
        deadline = time.monotonic() + timeout
        for dpid in descendants:
            while time.monotonic() < deadline:
                if not pid_alive(dpid):
                    break
                time.sleep(0.08)
            else:
                try:
                    os.kill(dpid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    return proc.returncode


def check_ro_write_denied(directory: pathlib.Path) -> bool:
    orig = directory.stat().st_mode
    os.chmod(directory, 0o555)
    try:
        probe = directory / ".ro_probe"
        probe.write_text("x", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return False
    except PermissionError:
        return True
    finally:
        os.chmod(directory, orig)


# ------------------------------------------------------------------ backend-only

def run_backend_only(root: pathlib.Path) -> dict[str, Any]:
    daemon_bin = pathlib.Path(
        os.environ.get("AUTOOS_DAEMON_BIN")
        or (root / "target" / "debug" / "auto-os-config-back-server")
    )
    cdylib = root / "target" / "debug" / "libauto_os_config_back.so"
    assert daemon_bin.is_file(), f"missing daemon: {daemon_bin}"
    assert cdylib.is_file(), f"missing cdylib: {cdylib}"

    elf_hdr = subprocess.check_output(
        ["readelf", "-hW", str(cdylib)], env={**os.environ, "LC_ALL": "C"}, text=True
    )
    assert "ELF64" in elf_hdr and "AArch64" in elf_hdr, elf_hdr
    syms = subprocess.check_output(["nm", "-D", str(cdylib)], text=True)
    assert "auto_backend_register" in syms, "missing auto_backend_register symbol"

    fx = root / "backend-only-fixtures"
    if fx.exists():
        for dp, _, fns in os.walk(fx):
            os.chmod(dp, 0o755)
            for fn in fns:
                try:
                    os.chmod(os.path.join(dp, fn), 0o644)
                except OSError:
                    pass
        shutil.rmtree(fx)

    home_a = fx / "home_a"
    cfg_default = home_a / ".config" / "autoos" / "apps" / "desktop" / "config.at"
    cfg_override_root = fx / "override_root"
    cfg_override = cfg_override_root / "apps" / "desktop" / "config.at"
    xdg_data = fx / "xdg_data"
    for p in (cfg_default.parent, cfg_override.parent, xdg_data):
        p.mkdir(parents=True, exist_ok=True)
    cfg_default.write_text(INITIAL_DESKTOP_A, encoding="utf-8")
    cfg_override.write_text(INITIAL_DESKTOP_B, encoding="utf-8")
    orig_default_bytes = cfg_default.read_bytes()

    port_def = pick_port()
    port_ovr = pick_port()
    p_def = p_ovr = None
    try:
        p_def = start_daemon(
            daemon_bin, home_dir=home_a, config_root=None, xdg_data_home=xdg_data, ui_state_path=None, port=port_def
        )
        p_ovr = start_daemon(
            daemon_bin, home_dir=home_a, config_root=cfg_override_root, xdg_data_home=xdg_data, ui_state_path=None, port=port_ovr
        )
        st_m, mods = http_json("GET", f"http://127.0.0.1:{port_ovr}/api/modules")
        assert st_m == 200 and isinstance(mods, list) and mods, (st_m, mods)
        ids = [m["id"] for m in mods]
        assert len(ids) == len(set(ids)), f"duplicate module IDs: {ids}"

        _, body_def = http_json("GET", f"http://127.0.0.1:{port_def}/api/config/desktop")
        _, body_ovr = http_json("GET", f"http://127.0.0.1:{port_ovr}/api/config/desktop")
        assert body_def["value"]["dock_position"] == "bottom", body_def
        assert body_ovr["value"]["dock_position"] == "top", body_ovr
    finally:
        stop_daemon(p_def)
        stop_daemon(p_ovr)

    port1 = pick_port()
    base1 = f"http://127.0.0.1:{port1}"
    p1 = None
    try:
        p1 = start_daemon(
            daemon_bin, home_dir=home_a, config_root=cfg_override_root, xdg_data_home=xdg_data, ui_state_path=None, port=port1
        )
        st_put, put_resp = http_json(
            "PUT",
            f"{base1}/api/config/desktop",
            {
                "value": {
                    "dock_position": "top",
                    "transparency": "high",
                    "dark_theme": False,
                    "theme_family": "Solarized",
                    "theme_mode": "light",
                }
            },
        )
        assert st_put == 200 and put_resp.get("ok") is True and put_resp.get("backup_ok") is True, (st_put, put_resp)
    finally:
        rc1 = stop_daemon(p1)

    port2 = pick_port()
    base2 = f"http://127.0.0.1:{port2}"
    p2 = None
    try:
        p2 = start_daemon(
            daemon_bin, home_dir=home_a, config_root=cfg_override_root, xdg_data_home=xdg_data, ui_state_path=None, port=port2
        )
        st_get, body2 = http_json("GET", f"{base2}/api/config/desktop")
        assert st_get == 200, (st_get, body2)
        val2 = body2["value"]
        assert val2["dock_position"] == "top", val2
        assert val2["transparency"] == "high", val2
        assert val2["dark_theme"] is False, val2
        assert val2["theme_family"] == "Solarized", val2
        assert val2["theme_mode"] == "light", val2
        assert val2["custom_keep"] == "preserve-root-b", val2
        assert cfg_default.read_bytes() == orig_default_bytes, "default root was mutated!"

        before_bad = cfg_override.read_bytes()
        bad_statuses = []
        for bad_val in (
            {"dock_position": "diagonal"},
            {"transparency": "ultra"},
            {"theme_family": "BogusFamily"},
            {"theme_mode": "sepia"},
        ):
            st_b, _ = http_json("PUT", f"{base2}/api/config/desktop", {"value": bad_val})
            bad_statuses.append(st_b)
            assert st_b == 400, (bad_val, st_b)
        assert cfg_override.read_bytes() == before_bad, "invalid PUT mutated config file!"

        st_ok_after, _ = http_json("PUT", f"{base2}/api/config/desktop", {"value": {"transparency": "low"}})
        assert st_ok_after == 200, st_ok_after

        before_ro = cfg_override.read_bytes()
        orig_dir_mode = cfg_override.parent.stat().st_mode
        os.chmod(cfg_override.parent, 0o555)
        ro_denied = False
        try:
            try:
                probe = cfg_override.parent / ".ro_probe"
                probe.write_text("x", encoding="utf-8")
                probe.unlink(missing_ok=True)
            except PermissionError:
                ro_denied = True
            if ro_denied:
                st_ro, ro_resp = http_json(
                    "PUT", f"{base2}/api/config/desktop", {"value": {"dock_position": "bottom"}}
                )
                assert st_ro >= 400, (st_ro, ro_resp)
                assert cfg_override.read_bytes() == before_ro, "read-only PUT corrupted file!"
        finally:
            os.chmod(cfg_override.parent, orig_dir_mode)

        def put_field(payload: dict[str, Any]) -> tuple[int, Any]:
            return http_json("PUT", f"{base2}/api/config/desktop", {"value": payload})

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            f1 = ex.submit(put_field, {"dock_position": "bottom"})
            f2 = ex.submit(put_field, {"transparency": "high"})
            r1 = f1.result()
            r2 = f2.result()
        assert r1[0] == 200 and r2[0] == 200, (r1, r2)
        _, merged = http_json("GET", f"{base2}/api/config/desktop")
        assert merged["value"]["dock_position"] == "bottom", merged
        assert merged["value"]["transparency"] == "high", merged
        assert merged["value"]["custom_keep"] == "preserve-root-b", merged

        good_backup = cfg_override.read_bytes()
        cfg_override.write_text(CORRUPT_DESKTOP, encoding="utf-8")
        st_corrupt, _ = http_json("GET", f"{base2}/api/config/desktop")
        assert st_corrupt >= 400, st_corrupt
        cfg_override.write_bytes(good_backup)
        st_rec, rec_body = http_json("GET", f"{base2}/api/config/desktop")
        assert st_rec == 200 and rec_body["value"]["custom_keep"] == "preserve-root-b", rec_body

        bak_path = pathlib.Path(f"{cfg_override}.bak")
        if bak_path.exists():
            bak_path.unlink()
        bak_path.mkdir()
        try:
            st_bak, bak_resp = http_json("PUT", f"{base2}/api/config/desktop", {"value": {"transparency": "off"}})
            assert st_bak == 200 and bak_resp.get("ok") is True, (st_bak, bak_resp)
            assert bak_resp.get("backup_ok") is False and bak_resp.get("backup_error"), bak_resp
        finally:
            bak_path.rmdir()
    finally:
        rc2 = stop_daemon(p2)

    port_free = is_port_free(port2)
    assert port_free, f"port {port2} still bound after daemon shutdown"

    return {
        "mode": "backend-only",
        "status": "pass",
        "daemon_sha256": sha256_file(daemon_bin),
        "cdylib_sha256": sha256_file(cdylib),
        "modules": ids,
        "http_400_statuses": bad_statuses,
        "ro_write_denied_tested": ro_denied,
        "concurrent_disjoint_merge": "pass",
        "corrupt_reject_and_recover": "pass",
        "backup_failure_distinct_from_commit": "pass",
        "daemon_exit_codes": [rc1, rc2],
        "port_released": port_free,
    }


# ------------------------------------------------------------------ X11 / MCP / A2R helpers

def check_x11_unlocked() -> dict[str, Any]:
    if os.environ.get("AUTO_OS_CONFIG_ALLOW_XVFB") == "1" and os.environ.get("DISPLAY"):
        return {"ok": True, "mode": "xvfb", "display": os.environ["DISPLAY"]}
    ui_root = os.environ.get("AUTO_UI_ROOT")
    if ui_root and (pathlib.Path(ui_root) / "scripts" / "spark_weston.py").is_file():
        sys.path.insert(0, str(pathlib.Path(ui_root) / "scripts"))
        try:
            import spark_weston

            ident = spark_weston.check_login(os.environ, None)
            return {"ok": True, "identity": list(ident)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    return {"ok": bool(os.environ.get("DISPLAY")), "display": os.environ.get("DISPLAY")}


def mcp_call(port: int, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}}
    ).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/mcp",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def mcp_text(port: int, name: str, args: dict[str, Any] | None = None) -> tuple[bool, str]:
    res = mcp_call(port, name, args)
    result = res.get("result") or {}
    is_err = bool(result.get("isError"))
    content = result.get("content") or []
    txt = content[0].get("text", "") if content else ""
    return (not is_err), txt


def parse_mcp_state(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        s = line.strip()
        if ":" not in s:
            continue
        k, rest = s.split(":", 1)
        val = rest.strip()
        if " (" in val and val.endswith(")"):
            val = val.rsplit(" (", 1)[0].strip()
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            try:
                val = json.loads(val)
            except Exception:
                val = val[1:-1]
        out[k.strip()] = val
    return out


class X11Driver:
    """Real XTest mouse/keyboard driver + Pillow screenshot pixel inspector."""

    def __init__(self, display_name: str, win_id: int) -> None:
        from Xlib import X, display as xdisplay
        from Xlib.ext import xtest
        from PIL import Image

        self.X = X
        self.xtest = xtest
        self.Image = Image
        self.disp = xdisplay.Display(display_name)
        self.win = self.disp.create_resource_object("window", win_id)
        self.mapping = self.disp.get_keyboard_mapping(_KEYSYM_FIRST, _KEYSYM_LAST - _KEYSYM_FIRST + 1)
        self.normalize_window()

    def close(self) -> None:
        try:
            self.disp.close()
        except Exception:
            pass

    def normalize_window(self) -> None:
        try:
            self.win.configure(x=0, y=0, width=1280, height=800)
            self.disp.set_input_focus(self.win, self.X.RevertToParent, self.X.CurrentTime)
            self.disp.sync()
        except Exception:
            pass

    def click(self, x: int, y: int, wait_s: float = 0.7) -> None:
        self.xtest.fake_input(self.disp, self.X.MotionNotify, 0, x=x, y=y)
        self.disp.sync()
        time.sleep(0.1)
        self.xtest.fake_input(self.disp, self.X.ButtonPress, 1, x=x, y=y)
        self.disp.sync()
        time.sleep(0.05)
        self.xtest.fake_input(self.disp, self.X.ButtonRelease, 1, x=x, y=y)
        self.disp.sync()
        if wait_s > 0:
            time.sleep(wait_s)

    def _key(self, keysym: int) -> tuple[int, bool]:
        for idx, syms in enumerate(self.mapping):
            for shift in (0, 1):
                if len(syms) > shift and syms[shift] == keysym:
                    return _KEYSYM_FIRST + idx, bool(shift)
        raise ValueError(f"no keycode for keysym {keysym:#x}")

    def tap(self, keysym: int) -> None:
        code, shifted = self._key(keysym)
        hold = self._key(_KEYSYM_SHIFT)[0] if shifted else None
        if hold is not None:
            self.xtest.fake_input(self.disp, self.X.KeyPress, hold)
        self.xtest.fake_input(self.disp, self.X.KeyPress, code)
        self.xtest.fake_input(self.disp, self.X.KeyRelease, code)
        if hold is not None:
            self.xtest.fake_input(self.disp, self.X.KeyRelease, hold)
        self.disp.sync()

    def type_text(self, text: str, delay_s: float = _KEY_DELAY) -> None:
        try:
            self.disp.set_input_focus(self.win, self.X.RevertToParent, self.X.CurrentTime)
            self.disp.sync()
        except Exception:
            pass
        for ch in text:
            self.tap(ord(ch))
            if delay_s > 0:
                time.sleep(delay_s)
        time.sleep(0.35)

    def capture(self, save_to: pathlib.Path | None = None) -> Any:
        raw = self.win.get_image(0, 0, 1280, 800, self.X.ZPixmap, 0xFFFFFFFF).data
        img = self.Image.frombytes("RGB", (1280, 800), raw, "raw", "BGRX")
        if save_to is not None:
            save_to.parent.mkdir(parents=True, exist_ok=True)
            img.save(save_to)
        return img

    def error_banner_red_pixels(self, img: Any = None) -> int:
        im = img if img is not None else self.capture()
        cnt = 0
        for y in range(70, 128):
            for x in range(300, 560):
                r, g, b = im.getpixel((x, y))
                if r > 90 and r - g > 30 and r - b > 30:
                    cnt += 1
        return cnt

    def patch_avg_rgb(self, x: int, y: int, img: Any = None, r: int = 3) -> tuple[float, float, float]:
        im = img if img is not None else self.capture()
        rs = gs = bs = 0
        n = 0
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                cr, cg, cb = im.getpixel((x + dx, y + dy))
                rs += cr
                gs += cg
                bs += cb
                n += 1
        return (rs / n, gs / n, bs / n)

    def region_diff_pixels(self, img_a: Any, img_b: Any, box: tuple[int, int, int, int], thresh: int = 20) -> int:
        x0, y0, x1, y1 = box
        cnt = 0
        for y in range(y0, y1):
            for x in range(x0, x1):
                ra, ga, ba = img_a.getpixel((x, y))
                rb, gb, bb = img_b.getpixel((x, y))
                if abs(ra - rb) + abs(ga - gb) + abs(ba - bb) > thresh:
                    cnt += 1
        return cnt

    def is_primary_purple(self, x: int, y: int, img: Any = None) -> bool:
        cr, cg, cb = self.patch_avg_rgb(x, y, img)
        return cb > 120 and cb > cr + 15

    def is_coral_ring_selected(self, img: Any = None) -> bool:
        im = img if img is not None else self.capture()
        cr, cg, cb = im.getpixel((687, 172))
        return cr > 180 and cg > 180 and cb > 180


def prepare_a2r_package(
    root: pathlib.Path,
    app_dir: pathlib.Path,
    emit_bin: pathlib.Path,
    ui_root: pathlib.Path,
) -> tuple[pathlib.Path, pathlib.Path, dict[str, Any]]:
    env_pkg = os.environ.get("AUTO_OS_CONFIG_A2R_PKG")
    env_rel = os.environ.get("AUTO_OS_CONFIG_A2R_RELEASE")
    if env_pkg and env_rel:
        pkg_dir = pathlib.Path(env_pkg).resolve()
        rel_path = pathlib.Path(env_rel).resolve()
        assert pkg_dir.is_dir(), f"missing A2R package dir: {pkg_dir}"
        assert rel_path.is_file(), f"missing A2R release json: {rel_path}"
    else:
        raise RuntimeError(
            "daily test run refuses implicit A2R build; set AUTO_OS_CONFIG_A2R_PKG and AUTO_OS_CONFIG_A2R_RELEASE from pre-test build stage"
        )

    verify_out = subprocess.check_output(
        [
            str(emit_bin),
            "verify",
            "--package-target",
            "spark-arm64-dev",
            "--pkg",
            str(pkg_dir),
            "--release",
            str(rel_path),
        ],
        text=True,
    )
    manifest = json.loads(verify_out)
    release = json.loads(rel_path.read_text(encoding="utf-8"))
    assert manifest.get("arch") == "aarch64", manifest
    assert manifest.get("abi") == "aarch64-unknown-linux-gnu", manifest
    assert manifest.get("engine") == "a2r", manifest
    entry_bin = pkg_dir / manifest["entry"]
    assert entry_bin.is_file(), f"missing A2R entry binary: {entry_bin}"
    elf_hdr = subprocess.check_output(
        ["readelf", "-hW", str(entry_bin)],
        env={**os.environ, "LC_ALL": "C"},
        text=True,
    )
    assert "ELF64" in elf_hdr and "AArch64" in elf_hdr, elf_hdr
    native_libs = manifest.get("native_libs") or []
    sc_entry = next((x for x in native_libs if x.get("path") == "lib/libautoterm_core.so"), None)
    assert sc_entry is not None, f"sealed A2R package missing lib/libautoterm_core.so in package-manifest.json: {native_libs}"
    sidecar_path = pkg_dir / sc_entry["path"]
    assert sidecar_path.is_file() and not sidecar_path.is_symlink(), f"invalid sealed sidecar: {sidecar_path}"
    sidecar_sha = sha256_file(sidecar_path)
    assert sidecar_sha == sc_entry["sha256"], f"sealed sidecar sha mismatch: {sidecar_sha} != {sc_entry['sha256']}"
    sc_hdr = subprocess.check_output(
        ["readelf", "-hW", str(sidecar_path)],
        env={**os.environ, "LC_ALL": "C"},
        text=True,
    )
    assert "ELF64" in sc_hdr and "AArch64" in sc_hdr, sc_hdr
    meta = {
        "manifest": manifest,
        "release": release,
        "entry_bin": entry_bin,
        "pkg_dir": pkg_dir,
        "rel_path": rel_path,
        "sidecar_path": sidecar_path,
        "sidecar_sha256": sidecar_sha,
    }
    return pkg_dir, entry_bin, meta


def _run_sidecar_probe(
    emit_bin: pathlib.Path,
    pkg_dir: pathlib.Path,
    rel_path: pathlib.Path,
    entry_rel: str,
    sess_dir: pathlib.Path,
    cfg_root: pathlib.Path,
    ui_state_path: pathlib.Path,
    daemon_port: int,
    *,
    env_override: pathlib.Path | None = None,
    check_verify: bool = True,
) -> dict[str, Any]:
    sess_dir.mkdir(parents=True, exist_ok=True)
    verify_rejected = False
    verify_err = ""
    if check_verify:
        vr = subprocess.run(
            [str(emit_bin), "verify", "--package-target", "spark-arm64-dev", "--pkg", str(pkg_dir), "--release", str(rel_path)],
            capture_output=True, text=True, timeout=15,
        )
        verify_rejected = vr.returncode != 0
        verify_err = (vr.stderr or vr.stdout).strip()[-400:]

    env = make_isolated_env(sess_dir, x11=True)
    env["AUTOOS_CONFIG_ROOT"] = str(cfg_root)
    env["AUTOOS_UI_STATE_PATH"] = str(ui_state_path)
    env["AUTOOS_DAEMON"] = f"http://127.0.0.1:{daemon_port}"
    env["AUTO_VM_WINDOW"] = "1280x800"
    if env_override is not None:
        env["AUTOTERM_ENGINE_DLL"] = str(env_override)
    else:
        env.pop("AUTOTERM_ENGINE_DLL", None)

    entry_bin = pkg_dir / entry_rel
    proc = subprocess.Popen(
        [str(entry_bin)], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    spawned_child = False
    try:
        out_b, err_b = proc.communicate(timeout=6.0)
        rc = proc.returncode
        startup_rejected = rc != 0
        err_txt = (err_b.decode("utf-8", errors="replace") + "\n" + out_b.decode("utf-8", errors="replace")).strip()
    except subprocess.TimeoutExpired:
        sh_pid, _ = find_shell_pty_in_tree(proc.pid)
        spawned_child = sh_pid is not None
        proc.kill()
        out_b, err_b = proc.communicate(timeout=5.0)
        rc = proc.returncode
        startup_rejected = False
        err_txt = f"unexpectedly kept running (timeout): {(err_b or out_b).decode('utf-8', errors='replace')[-300:]}"
    return {
        "verify_rejected": verify_rejected,
        "verify_error": verify_err,
        "startup_rejected": startup_rejected,
        "startup_rc": rc,
        "spawned_child": spawned_child,
        "error": err_txt[-500:],
    }


def run_a2r_sidecar_negative_controls(
    rdir: pathlib.Path,
    emit_bin: pathlib.Path,
    a2r_meta: dict[str, Any],
    cfg_root: pathlib.Path,
    ui_state_path: pathlib.Path,
    daemon_port: int,
    override_lib: pathlib.Path,
) -> dict[str, Any]:
    """Verify sealed-package sidecar fail-closed gates on isolated package copies only."""
    src_pkg: pathlib.Path = a2r_meta["pkg_dir"]
    src_rel: pathlib.Path = a2r_meta["rel_path"]
    entry_rel = str(a2r_meta["manifest"]["entry"])
    def _make_tree_writable(tree: pathlib.Path) -> None:
        if not tree.exists():
            return
        for cur, dirs, files in os.walk(tree):
            cur_p = pathlib.Path(cur)
            try:
                cur_p.chmod(cur_p.stat().st_mode | stat.S_IWUSR | stat.S_IXUSR)
            except OSError:
                pass
            for fn in files:
                fp = cur_p / fn
                if fp.is_symlink():
                    continue
                try:
                    fp.chmod(fp.stat().st_mode | stat.S_IWUSR)
                except OSError:
                    pass

    base = rdir / "sidecar-negatives"
    if base.exists():
        _make_tree_writable(base)
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)
    orig_sidecar_sha = a2r_meta["sidecar_sha256"]

    def make_copy(name: str) -> tuple[pathlib.Path, pathlib.Path]:
        cdir = base / name / "pkg"
        shutil.copytree(src_pkg, cdir)
        _make_tree_writable(cdir)
        crel = base / name / src_rel.name
        shutil.copy2(src_rel, crel)
        crel.chmod(crel.stat().st_mode | stat.S_IWUSR)
        return cdir, crel

    results: dict[str, Any] = {}

    # 1. Missing sidecar
    p1, r1 = make_copy("missing")
    (p1 / "lib" / "libautoterm_core.so").unlink()
    results["missing_sidecar"] = _run_sidecar_probe(
        emit_bin, p1, r1, entry_rel, base / "missing" / "sess", cfg_root, ui_state_path, daemon_port
    )

    # 2. Tampered sidecar bytes
    p2, r2 = make_copy("tampered")
    so2 = p2 / "lib" / "libautoterm_core.so"
    raw2 = bytearray(so2.read_bytes())
    raw2[-1] ^= 0xFF
    so2.write_bytes(bytes(raw2))
    results["tampered_sidecar"] = _run_sidecar_probe(
        emit_bin, p2, r2, entry_rel, base / "tampered" / "sess", cfg_root, ui_state_path, daemon_port
    )

    # 3. Wrong-arch ELF (x86-64)
    p3, r3 = make_copy("wrong-arch")
    (p3 / "lib" / "libautoterm_core.so").write_bytes(_make_minimal_x86_64_elf())
    results["wrong_arch_sidecar"] = _run_sidecar_probe(
        emit_bin, p3, r3, entry_rel, base / "wrong-arch" / "sess", cfg_root, ui_state_path, daemon_port
    )

    # 4. Tampered lib + forged package-manifest.json (original release.json & compile-time pin)
    p4, r4 = make_copy("forged-manifest")
    so4 = p4 / "lib" / "libautoterm_core.so"
    raw4 = bytearray(so4.read_bytes())
    raw4[-1] ^= 0xAA
    so4.write_bytes(bytes(raw4))
    man4_path = p4 / "package-manifest.json"
    man4 = json.loads(man4_path.read_text(encoding="utf-8"))
    for item in man4.get("native_libs") or []:
        if item.get("path") == "lib/libautoterm_core.so":
            item["sha256"] = sha256_file(so4)
    man4_path.write_text(json.dumps(man4, indent=2) + "\n", encoding="utf-8")
    results["forged_manifest_sidecar"] = _run_sidecar_probe(
        emit_bin, p4, r4, entry_rel, base / "forged-manifest" / "sess", cfg_root, ui_state_path, daemon_port
    )

    # 5. Explicit AUTOTERM_ENGINE_DLL override on untouched valid package
    results["env_override"] = _run_sidecar_probe(
        emit_bin, src_pkg, src_rel, entry_rel, base / "env-override" / "sess",
        cfg_root, ui_state_path, daemon_port, env_override=override_lib, check_verify=False,
    )

    # Original sealed package must remain untouched
    assert sha256_file(src_pkg / "lib" / "libautoterm_core.so") == orig_sidecar_sha
    ok, errs = validate_sidecar_controls(results)
    assert ok, f"A2R sidecar negative controls failed: {errs} -> {json.dumps(results, ensure_ascii=False)}"
    return results


class WindowSession:
    """Manages one isolated app window (+ optional rqhost) bound to a private config root."""

    def __init__(
        self,
        *,
        mode: str,
        sess_dir: pathlib.Path,
        short_run: pathlib.Path,
        endpoint: str | None,
        cfg_root: pathlib.Path,
        ui_state_path: pathlib.Path,
        daemon_port: int,
        tool: pathlib.Path,
        auto_bin: pathlib.Path,
        app_dir: pathlib.Path,
        app_entry: pathlib.Path,
        a2r_entry: pathlib.Path | None,
        ui_root: pathlib.Path,
        lang_root: pathlib.Path | None,
        term_lib: pathlib.Path | None,
        force_env_override: pathlib.Path | None = None,
        force_bridge_zero: bool = False,
        mcp_port: int | None = None,
        av_script: str | None = None,
        av_hold_ms: int = 25000,
    ) -> None:
        self.mode = mode
        self.sess_dir = sess_dir
        self.short_run = short_run
        self.endpoint = endpoint
        self.is_a2r = mode.startswith("a2r-")
        self.is_rq = mode.endswith("-rq")
        self.tool = tool
        self.auto_bin = auto_bin
        self.app_dir = app_dir
        self.app_entry = app_entry
        self.a2r_entry = a2r_entry
        self.ev_path = sess_dir / "ev.json"
        self.client_log = sess_dir / "client.log"
        self.rqhost_log = sess_dir / "rqhost.log"
        self.host_proc: subprocess.Popen[bytes] | None = None
        self.client_proc: subprocess.Popen[bytes] | None = None
        self.owner_pid: int | None = None
        self.windows: list[int] = []
        self.adopted = False
        self.wgpu_retries = 0
        self.mcp_port = mcp_port

        self.env = make_isolated_env(sess_dir, x11=True)
        self.env["AUTOOS_CONFIG_ROOT"] = str(cfg_root)
        self.env["AUTOOS_UI_STATE_PATH"] = str(ui_state_path)
        self.env["AUTOOS_DAEMON"] = f"http://127.0.0.1:{daemon_port}"
        self.env["AUTO_VM_WINDOW"] = "1280x800"
        if self.is_a2r:
            # SD-03: sealed A2R packages must load their bundled lib/libautoterm_core.so;
            # strip any inherited AUTOTERM_ENGINE_DLL unless explicitly testing override rejection.
            if force_env_override is not None:
                self.env["AUTOTERM_ENGINE_DLL"] = str(force_env_override)
            else:
                self.env.pop("AUTOTERM_ENGINE_DLL", None)
        elif term_lib is not None:
            self.env["AUTOTERM_ENGINE_DLL"] = str(term_lib)
        else:
            self.env.pop("AUTOTERM_ENGINE_DLL", None)
        if self.is_rq:
            # rqhost.rs:99-102 drops Space text (maps Named::Space -> VK_SPACE without CharTyped);
            # spawn /bin/bash in RQ PTY sessions so brace-expanded commands ({cmd,arg}>file) run verbatim.
            self.env["SHELL"] = "/bin/bash"
            self.env["T"] = str(self.sess_dir.parent)
        if not self.is_a2r:
            self.env["AUTO_UI_ENGINE"] = "ace"
        if force_bridge_zero:
            self.env["AUTOOS_BACK_BRIDGE"] = "0"
        if mcp_port is not None:
            self.env["AUTOUI_MCP_PORT"] = str(mcp_port)
        if ui_root.is_dir():
            self.env.setdefault("AUTO_UI_ROOT", str(ui_root))
        if lang_root is not None and lang_root.is_dir():
            self.env.setdefault("AUTO_LANG_ROOT", str(lang_root))
        if av_script is not None:
            self.env["AUTO_UI_EVIDENCE_PATH"] = str(self.ev_path)
            self.env["AUTO_UI_SCRIPT"] = av_script
            self.env["AUTO_UI_HOLD_MS"] = str(av_hold_ms)
            self.env["AUTO_UI_MIN_FRAMES"] = "4"
            self.env["AUTO_UI_TICK_INTERVAL_MS"] = "200"

    def start(self, wait_s: float = 2.8) -> None:
        for attempt in range(2):
            self._start_once()
            owner_root = self.host_proc.pid if self.host_proc is not None else self.client_proc.pid
            dl = time.monotonic() + 40.0
            while time.monotonic() < dl:
                self.owner_pid, self.windows = find_x11_windows_for_tree(owner_root)
                if self.windows:
                    break
                if self.client_proc.poll() is not None:
                    break
                if self.host_proc is not None and self.host_proc.poll() is not None:
                    break
                time.sleep(0.2)
            if self.windows:
                break
            c_txt = self.client_log.read_text(encoding="utf-8", errors="replace") if self.client_log.exists() else ""
            h_txt = self.rqhost_log.read_text(encoding="utf-8", errors="replace") if self.rqhost_log.exists() else ""
            combined = c_txt + "\n" + h_txt
            if attempt == 0 and ("Device(Lost)" in combined or "Surface is not configured" in combined or "GraphicsAdapterNotFound" in combined):
                self.wgpu_retries += 1
                self.stop()
                time.sleep(1.2)
                continue
            raise RuntimeError(f"window did not open for {self.mode}: client={c_txt[-400:]} host={h_txt[-400:]}")
        if self.host_proc is not None:
            h_txt = self.rqhost_log.read_text(encoding="utf-8", errors="replace") if self.rqhost_log.exists() else ""
            self.adopted = ("adopt" in h_txt) or ("采纳" in h_txt) or ("revision" in h_txt) or bool(self.windows)
            # Wait briefly for rqhost first frame & revision settle.
            wait_for(
                lambda: "first frame" in (self.rqhost_log.read_text(encoding="utf-8", errors="replace") if self.rqhost_log.exists() else ""),
                timeout=12.0,
            )
        time.sleep(wait_s)

    def _start_once(self) -> None:
        if self.is_rq:
            assert self.endpoint is not None
            self.short_run.mkdir(parents=True, exist_ok=True)
            os.chmod(self.short_run, 0o700)
            sock_example = str(self.short_run / "autoos-rq" / f"{self.endpoint}-app-1.sock")
            assert len(sock_example.encode("utf-8")) < 107, f"rqhost socket path too long: {sock_example}"
            self.env["XDG_RUNTIME_DIR"] = str(self.short_run)
            self.env["AUTO_RQHOST_WELLKNOWN"] = self.endpoint
            with self.rqhost_log.open("w", encoding="utf-8") as hf:
                self.host_proc = subprocess.Popen(
                    [str(self.tool), "rqhost", "--pipe", self.endpoint],
                    env=self.env,
                    stdin=subprocess.DEVNULL,
                    stdout=hf,
                    stderr=subprocess.STDOUT,
                )
            ok = wait_for(
                lambda: "[rqhost] serving on" in (self.rqhost_log.read_text(encoding="utf-8", errors="replace") if self.rqhost_log.exists() else "")
                or self.host_proc.poll() is not None,
                timeout=10.0,
            )
            txt = self.rqhost_log.read_text(encoding="utf-8", errors="replace") if self.rqhost_log.exists() else ""
            assert ok and "[rqhost] serving on" in txt, f"rqhost failed: {txt}"

        if self.mode == "av-rq":
            src_idx = _HOST_HOME / ".auto" / "auto-man" / "index"
            dst_idx = self.sess_dir / "home" / ".auto" / "auto-man" / "index"
            if src_idx.is_dir() and not dst_idx.exists():
                dst_idx.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src_idx, dst_idx, symlinks=False)
            self.env["AUTO_BIN"] = str(self.auto_bin)
            cmd = [str(self.auto_bin), "run", "-r", "av", "--av-window", "rq"]
            cwd = self.app_dir
        elif self.mode == "av-independent":
            cmd = [str(self.tool), "--internal-vm-exec-ace", str(self.app_entry)]
            cwd = self.app_dir
        elif self.mode == "a2r-rq":
            assert self.a2r_entry is not None
            self.env["AUTO_VM_RENDER"] = "rq"
            cmd = [str(self.a2r_entry), "--app386=os-config"]
            cwd = self.a2r_entry.parent
        else:
            assert self.a2r_entry is not None
            self.env["AUTO_VM_RENDER"] = "independent"
            cmd = [str(self.a2r_entry)]
            cwd = self.a2r_entry.parent

        with self.client_log.open("w", encoding="utf-8") as cf:
            self.client_proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=cf,
                stderr=subprocess.STDOUT,
            )

    def wait_exit(self, timeout: float = 40.0) -> int | None:
        assert self.client_proc is not None
        try:
            return self.client_proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return terminate_tree(self.client_proc, timeout=5.0)

    def is_healthy(self, c_rc: int | None) -> bool:
        c_txt = self.client_log.read_text(encoding="utf-8", errors="replace") if self.client_log.exists() else ""
        return ("panicked at" not in c_txt) and (c_rc not in (101, 134, 139))

    def stop(self) -> tuple[int | None, int | None, bool | None]:
        c_rc = terminate_tree(self.client_proc, timeout=5.0)
        h_rc = terminate_tree(self.host_proc, timeout=5.0) if self.host_proc is not None else None
        listener_gone: bool | None = None
        if self.endpoint:
            time.sleep(0.25)
            unix_txt = pathlib.Path("/proc/net/unix").read_text(encoding="utf-8", errors="replace")
            listener_gone = (self.host_proc is None or self.host_proc.poll() is not None) and (self.endpoint not in unix_txt)
        return c_rc, h_rc, listener_gone


def run_http_400_check(daemon_port: int, cfg_file: pathlib.Path) -> list[int]:
    before = cfg_file.read_bytes()
    statuses = []
    for bad in (
        {"dock_position": "diagonal"},
        {"transparency": "ultra"},
        {"theme_family": "BogusFamily"},
        {"theme_mode": "sepia"},
    ):
        st, _ = http_json("PUT", f"http://127.0.0.1:{daemon_port}/api/config/desktop", {"value": bad})
        statuses.append(st)
        assert st == 400, (bad, st)
    assert cfg_file.read_bytes() == before, "HTTP 400 mutated config.at!"
    return statuses


def run_concurrent_disjoint_check(daemon_port: int, expected_keep: str) -> str:
    base = f"http://127.0.0.1:{daemon_port}"
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f1 = ex.submit(http_json, "PUT", f"{base}/api/config/desktop", {"value": {"dock_position": "top"}})
        f2 = ex.submit(http_json, "PUT", f"{base}/api/config/desktop", {"value": {"theme_family": "Solarized", "theme_mode": "light"}})
        r1 = f1.result()
        r2 = f2.result()
    assert r1[0] == 200 and r2[0] == 200, (r1, r2)
    _, body = http_json("GET", f"{base}/api/config/desktop")
    val = body["value"]
    assert val["dock_position"] == "top", val
    assert val["theme_family"] == "Solarized" and val["theme_mode"] == "light", val
    assert val["custom_keep"] == expected_keep, val
    return "pass"


def prepare_dual_roots(base_dir: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    root_a = base_dir / "root_a"
    root_b = base_dir / "root_b"
    root_c = base_dir / "root_corrupt"
    cfg_a = root_a / "apps" / "desktop" / "config.at"
    cfg_b = root_b / "apps" / "desktop" / "config.at"
    cfg_c = root_c / "apps" / "desktop" / "config.at"
    for p in (cfg_a.parent, cfg_b.parent, cfg_c.parent):
        p.mkdir(parents=True, exist_ok=True)
    cfg_a.write_text(INITIAL_DESKTOP_A, encoding="utf-8")
    cfg_b.write_text(INITIAL_DESKTOP_B, encoding="utf-8")
    cfg_c.write_text(CORRUPT_DESKTOP, encoding="utf-8")
    return root_a, root_b, root_c, cfg_a, cfg_b, cfg_c


def read_ev_state(ev_path: pathlib.Path) -> dict[str, Any]:
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    sessions = ev.get("sessions") or []
    assert sessions, "evidence missing sessions"
    return dict(sessions[0]["package_states"][0])


def run_negative_validator_checks(good_sr: dict[str, Any]) -> dict[str, bool]:
    mem_only = dict(good_sr)
    mem_only["disk_changed"] = False
    mem_only["after_root_a_sha256"] = mem_only["before_root_a_sha256"]
    ok_mem, _ = validate_settings_roundtrip(mem_only)
    wrong_root = dict(good_sr)
    wrong_root["reopen_root"] = wrong_root["root_b"]
    ok_wr, _ = validate_settings_roundtrip(wrong_root)
    return {
        "memory_only_rejected": not ok_mem,
        "wrong_root_reopen_rejected": not ok_wr,
    }


def _endpoint_prefix(mode: str) -> str:
    return {"av-rq": "r19v", "a2r-rq": "r19r"}.get(mode, "r19x")


def _drive_av_independent(
    root: pathlib.Path,
    rdir: pathlib.Path,
    ctx: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Row 139 control: full V-02, V-03, V-04 via AUTO_UI_SCRIPT + AUTO_UI_EVIDENCE_PATH."""
    root_a, root_b, root_c, cfg_a, cfg_b, cfg_c = prepare_dual_roots(rdir)
    ui_state = rdir / "autoos-ui.json"
    shots = rdir / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    before_a_sha = sha256_file(cfg_a)
    before_b_sha = sha256_file(cfg_b)
    port = pick_port()
    dm = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port)
    retries = 0
    ev_meta: dict[str, Any] = {}
    try:
        # V-02 Session 1: change theme, accent, transparency in window (bridge=0 hits HTTP daemon)
        s1 = WindowSession(
            mode="av-independent", sess_dir=rdir / "v02-s1", short_run=root / "ri1", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port,
            force_bridge_zero=True,
            av_script=",".join([
                "6:send:0:St_DesktopCfg_PickTheme:light",
                "12:send:0:St_Theme_SetMode:light",
                "18:send:0:St_Theme_SetAccent:coral",
                "24:send:0:St_DesktopCfg_PickTransparency:high",
            ]),
            av_hold_ms=25000,
            **ctx["common"],
        )
        s1.start(wait_s=0.5)
        retries += s1.wgpu_retries
        ev_meta["windows"] = [hex(w) for w in s1.windows]
        ev_meta["owner_pid"] = s1.owner_pid
        rc1 = s1.wait_exit(timeout=45.0)
        s1.stop()
        assert s1.is_healthy(rc1), f"av-independent v02-s1 unhealthy rc={rc1}"
        st1 = read_ev_state(s1.ev_path)
        ev_meta["daemon_alive_during"] = dm.poll() is None
        ev_meta["client_healthy"] = s1.is_healthy(rc1)
        ev_meta["client_rc"] = rc1
    finally:
        stop_daemon(dm)
    assert is_port_free(port), "port not released after s1 daemon stop"
    time.sleep(0.6)

    after_a_sha = sha256_file(cfg_a)
    after_b_sha = sha256_file(cfg_b)
    ui_json = json.loads(ui_state.read_text(encoding="utf-8"))
    assert ui_json.get("mode") == "light" and ui_json.get("accent") == "coral", ui_json
    assert after_a_sha != before_a_sha and after_b_sha == before_b_sha

    # V-02 Session 2: reopen fresh daemon + fresh window on Root A, also test invalid UI values (V-03)
    port2 = pick_port()
    dm2 = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port2)
    try:
        http_400 = run_http_400_check(port2, cfg_a)
        before_bad_ui = cfg_a.read_bytes()
        before_bad_state = ui_state.read_bytes()
        s2 = WindowSession(
            mode="av-independent", sess_dir=rdir / "v02-s2", short_run=root / "ri2", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port2,
            force_bridge_zero=True,
            av_script=",".join([
                "8:send:0:St_Theme_SetAccent:neon_bogus",
                "14:send:0:St_Theme_SetMode:sepia",
                "20:send:0:St_DesktopCfg_PickTheme:bogus",
            ]),
            av_hold_ms=25000,
            **ctx["common"],
        )
        s2.start(wait_s=0.5)
        retries += s2.wgpu_retries
        rc2 = s2.wait_exit(timeout=45.0)
        assert s2.is_healthy(rc2)
        st2 = read_ev_state(s2.ev_path)
        assert st2.get("st_cfg_theme") == "light", st2
        assert st2.get("st_cfg_transparency") == "high", st2
        assert st2.get("st_dark_mode") is False, st2
        assert st2.get("st_accent_color") == "coral", st2
        assert st2.get("st_desk_error") == "Invalid theme mode", st2
        assert cfg_a.read_bytes() == before_bad_ui
        assert ui_state.read_bytes() == before_bad_state

        _, disk_a = http_json("GET", f"http://127.0.0.1:{port2}/api/config/desktop")
        custom_keep = disk_a["value"]["custom_keep"]
        reopen_a_sha = sha256_file(cfg_a)
        merge_res = run_concurrent_disjoint_check(port2, "preserve-root-a")

        # V-03 Read-only dir refusal & recovery
        ro_denied = check_ro_write_denied(cfg_a.parent)
        assert ro_denied, "same-UID 0o555 did not deny write"
        before_ro = cfg_a.read_bytes()
        os.chmod(cfg_a.parent, 0o555)
        try:
            s_ro = WindowSession(
                mode="av-independent", sess_dir=rdir / "v03-ro", short_run=root / "ri3", endpoint=None,
                cfg_root=root_a, ui_state_path=ui_state, daemon_port=port2,
                force_bridge_zero=True,
                av_script="8:send:0:St_DesktopCfg_PickTransparency:low",
                av_hold_ms=20000,
                **ctx["common"],
            )
            s_ro.start(wait_s=0.5)
            retries += s_ro.wgpu_retries
            rc_ro = s_ro.wait_exit(timeout=40.0)
            st_ro = read_ev_state(s_ro.ev_path)
            assert st_ro.get("st_desk_error") != "", st_ro
            assert cfg_a.read_bytes() == before_ro
            assert not (s_ro.sess_dir / "home" / ".config" / "autoos").exists()
        finally:
            os.chmod(cfg_a.parent, 0o755)
        s_ro_rec = WindowSession(
            mode="av-independent", sess_dir=rdir / "v03-ro-rec", short_run=root / "ri4", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port2,
            force_bridge_zero=True,
            av_script="8:send:0:St_DesktopCfg_PickTransparency:low",
            av_hold_ms=20000,
            **ctx["common"],
        )
        s_ro_rec.start(wait_s=0.5)
        retries += s_ro_rec.wgpu_retries
        s_ro_rec.wait_exit(timeout=40.0)
        assert sha256_file(cfg_a) != sha256_bytes(before_ro)
    finally:
        stop_daemon(dm2)

    # V-03 Corrupt isolated Root C load error & recovery
    port_c = pick_port()
    dm_c = start_daemon(ctx["daemon_bin"], home_dir=rdir / "hc", config_root=root_c, xdg_data_home=rdir / "dc", ui_state_path=ui_state, port=port_c)
    try:
        before_c = cfg_c.read_bytes()
        s_cor = WindowSession(
            mode="av-independent", sess_dir=rdir / "v03-corrupt", short_run=root / "ri5", endpoint=None,
            cfg_root=root_c, ui_state_path=ui_state, daemon_port=port_c,
            force_bridge_zero=True,
            av_script="8:send:0:St_DesktopCfg_Reload",
            av_hold_ms=20000,
            **ctx["common"],
        )
        s_cor.start(wait_s=0.5)
        retries += s_cor.wgpu_retries
        s_cor.wait_exit(timeout=40.0)
        st_cor = read_ev_state(s_cor.ev_path)
        assert st_cor.get("st_desk_error") != "", st_cor
        assert cfg_c.read_bytes() == before_c
        assert not (s_cor.sess_dir / "home" / ".config" / "autoos").exists()
        cfg_c.write_text(INITIAL_DESKTOP_A, encoding="utf-8")
        s_cor_rec = WindowSession(
            mode="av-independent", sess_dir=rdir / "v03-corrupt-rec", short_run=root / "ri6", endpoint=None,
            cfg_root=root_c, ui_state_path=ui_state, daemon_port=port_c,
            force_bridge_zero=True,
            av_script="8:send:0:St_DesktopCfg_PickTransparency:high",
            av_hold_ms=20000,
            **ctx["common"],
        )
        s_cor_rec.start(wait_s=0.5)
        retries += s_cor_rec.wgpu_retries
        s_cor_rec.wait_exit(timeout=40.0)
        st_cr = read_ev_state(s_cor_rec.ev_path)
        assert st_cr.get("st_desk_error") == "" and st_cr.get("st_cfg_transparency") == "high", st_cr
    finally:
        stop_daemon(dm_c)

    # V-03 Service disconnect & recovery
    port_d = pick_port()
    before_disc = cfg_a.read_bytes()
    s_disc = WindowSession(
        mode="av-independent", sess_dir=rdir / "v03-disc", short_run=root / "ri7", endpoint=None,
        cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_d,
        force_bridge_zero=True,
        av_script="8:send:0:St_DesktopCfg_PickTransparency:off",
        av_hold_ms=20000,
        **ctx["common"],
    )
    s_disc.start(wait_s=0.5)
    retries += s_disc.wgpu_retries
    s_disc.wait_exit(timeout=40.0)
    st_disc = read_ev_state(s_disc.ev_path)
    assert st_disc.get("st_desk_error") != "" and cfg_a.read_bytes() == before_disc
    assert not (s_disc.sess_dir / "home" / ".config" / "autoos").exists()
    dm_d = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port_d)
    try:
        s_disc_rec = WindowSession(
            mode="av-independent", sess_dir=rdir / "v03-disc-rec", short_run=root / "ri8", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_d,
            force_bridge_zero=True,
            av_script="8:send:0:St_DesktopCfg_PickTransparency:off",
            av_hold_ms=20000,
            **ctx["common"],
        )
        s_disc_rec.start(wait_s=0.5)
        retries += s_disc_rec.wgpu_retries
        s_disc_rec.wait_exit(timeout=40.0)
        st_dr = read_ev_state(s_disc_rec.ev_path)
        assert st_dr.get("st_desk_error") == "" and st_dr.get("st_cfg_transparency") == "off", st_dr
    finally:
        stop_daemon(dm_d)

    # V-04 AutoTerm PTY (2 sessions + resize + close + reap) + missing-lib refusal & recovery
    port_t = pick_port()
    dm_t = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port_t)
    expected_lib_sha = sha256_file(ctx["term_lib"])
    proof = rdir / "pty_proof.txt"
    stty1 = rdir / "stty1.txt"
    stty2 = rdir / "stty2.txt"
    proof2 = rdir / "pty_proof2.txt"
    token = f"CFG019_AVIND_{int(time.time())}"
    try:
        s_t1 = WindowSession(
            mode="av-independent", sess_dir=rdir / "v04-s1", short_run=root / "ri9", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t,
            av_script=",".join([
                "4:send:0:SelectModule:autoterm",
                "8:send:0:St_AutoTerm_Open",
                f"25:send:0:St_AutoTerm_InputChanged:echo {token}; echo {token} > {proof}; stty size > {stty1}",
                "27:send:0:St_AutoTerm_Send",
                "50:send:0:St_AutoTerm_ResizeToggle",
                f"60:send:0:St_AutoTerm_InputChanged:stty size > {stty2}",
                "62:send:0:St_AutoTerm_Send",
                "80:send:0:St_AutoTerm_Close",
            ]),
            av_hold_ms=30000,
            **ctx["common"],
        )
        s_t1.start(wait_s=0.8)
        retries += s_t1.wgpu_retries
        mapped = wait_for(lambda: find_mapped_lib_in_tree(s_t1.client_proc.pid, "libautoterm_core.so"), timeout=12.0)
        pid_pty_1 = wait_for(lambda: find_shell_pty_in_tree(s_t1.client_proc.pid)[0] and find_shell_pty_in_tree(s_t1.client_proc.pid), timeout=12.0)
        shell_pid_1, pty_fd_1 = pid_pty_1 if pid_pty_1 else (None, None)
        assert shell_pid_1 and pty_fd_1, (shell_pid_1, pty_fd_1)
        wait_for(lambda: proof.exists() and stty1.exists() and stty2.exists(), timeout=25.0)
        rc_t1 = s_t1.wait_exit(timeout=40.0)
        s_t1.stop()
        shell_1_reaped = wait_for(lambda: not pid_alive(shell_pid_1), timeout=5.0) is True
        st_t1 = read_ev_state(s_t1.ev_path)
        assert mapped and mapped["sha256"] == expected_lib_sha, mapped
        assert token in proof.read_text(encoding="utf-8")
        assert stty1.read_text(encoding="utf-8").strip() == "24 80"
        assert stty2.read_text(encoding="utf-8").strip() == "30 100"

        # Session 2: reopen fresh PTY
        s_t2 = WindowSession(
            mode="av-independent", sess_dir=rdir / "v04-s2", short_run=root / "ri10", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t,
            av_script=",".join([
                "4:send:0:SelectModule:autoterm",
                "8:send:0:St_AutoTerm_Open",
                f"20:send:0:St_AutoTerm_InputChanged:echo {token}_2 > {proof2}",
                "22:send:0:St_AutoTerm_Send",
                "45:send:0:St_AutoTerm_Close",
            ]),
            av_hold_ms=25000,
            **ctx["common"],
        )
        s_t2.start(wait_s=0.8)
        retries += s_t2.wgpu_retries
        pid_pty_2 = wait_for(lambda: find_shell_pty_in_tree(s_t2.client_proc.pid)[0] and find_shell_pty_in_tree(s_t2.client_proc.pid), timeout=12.0)
        shell_pid_2, pty_fd_2 = pid_pty_2 if pid_pty_2 else (None, None)
        assert shell_pid_2 and shell_pid_2 != shell_pid_1
        wait_for(lambda: proof2.exists(), timeout=15.0)
        s_t2.wait_exit(timeout=40.0)
        s_t2.stop()
        shell_2_reaped = wait_for(lambda: not pid_alive(shell_pid_2), timeout=5.0) is True

        # Missing library refusal (isolated copy removed)
        missing_dir = rdir / "missing-lib"
        missing_dir.mkdir(parents=True, exist_ok=True)
        missing_copy = missing_dir / "libautoterm_core.so"
        shutil.copy2(ctx["term_lib"], missing_copy)
        missing_copy.unlink()
        common_no_lib = dict(ctx["common"])
        common_no_lib["term_lib"] = missing_copy
        s_ml = WindowSession(
            mode="av-independent", sess_dir=rdir / "v04-missing", short_run=root / "ri11", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t,
            av_script="4:send:0:SelectModule:autoterm,8:send:0:St_AutoTerm_Open",
            av_hold_ms=16000,
            **common_no_lib,
        )
        s_ml.start(wait_s=0.8)
        retries += s_ml.wgpu_retries
        time.sleep(2.5)
        ml_shell, _ = find_shell_pty_in_tree(s_ml.client_proc.pid)
        s_ml.wait_exit(timeout=35.0)
        st_ml = read_ev_state(s_ml.ev_path)
        ml_rejected = (st_ml.get("st_term_handle") == 0) and (st_ml.get("st_term_status") == "error: engine unavailable")
        assert ml_rejected and ml_shell is None, (st_ml.get("st_term_handle"), st_ml.get("st_term_status"), ml_shell)
        # Restore isolated copy and verify recovery
        shutil.copy2(ctx["term_lib"], missing_copy)
        common_restored = dict(ctx["common"])
        common_restored["term_lib"] = missing_copy
        proof_rec = rdir / "pty_proof_rec.txt"
        s_mr = WindowSession(
            mode="av-independent", sess_dir=rdir / "v04-restored", short_run=root / "ri12", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t,
            av_script=f"4:send:0:SelectModule:autoterm,8:send:0:St_AutoTerm_Open,24:send:0:St_AutoTerm_InputChanged:echo RECOVERED > {proof_rec},26:send:0:St_AutoTerm_Send,50:send:0:St_AutoTerm_Close",
            av_hold_ms=25000,
            **common_restored,
        )
        s_mr.start(wait_s=0.8)
        retries += s_mr.wgpu_retries
        wait_for(lambda: proof_rec.exists(), timeout=20.0)
        s_mr.wait_exit(timeout=35.0)
        s_mr.stop()
        assert proof_rec.exists() and "RECOVERED" in proof_rec.read_text(encoding="utf-8")
    finally:
        rc_dmt = stop_daemon(dm_t)

    port_free = is_port_free(port_t)
    ev_meta["port_released"] = port_free
    ev_meta["wgpu_retries"] = retries
    ev_meta["daemon_rc"] = rc_dmt
    sr = {
        "ui_triggered": True,
        "root_a": str(root_a),
        "root_b": str(root_b),
        "before_root_a_sha256": before_a_sha,
        "after_root_a_sha256": after_a_sha,
        "before_root_b_sha256": before_b_sha,
        "after_root_b_sha256": after_b_sha,
        "disk_changed": after_a_sha != before_a_sha,
        "expected_custom_keep": "preserve-root-a",
        "after_custom_keep": custom_keep,
        "theme_store_persisted": True,
        "reopen_root": str(root_a),
        "reopen_disk_sha256": reopen_a_sha,
        "reopen_ui_matches_expected": True,
        "concurrent_disjoint_merge": merge_res,
    }
    fr = {
        "invalid_value": {
            "rejected": True,
            "original_bytes_preserved": True,
            "visible_error": True,
            "recovered_save_ok": True,
            "http_400_statuses": http_400,
        },
        "readonly_dir": {
            "ro_write_denied_tested": ro_denied,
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
    pty = {
        "ui_triggered": True,
        "lib_mapped": bool(mapped),
        "expected_lib_sha256": expected_lib_sha,
        "mapped_lib_sha256": mapped["sha256"] if mapped else None,
        "shell_pid_1": shell_pid_1,
        "pty_fd_1": pty_fd_1,
        "marker_echo_ok": True,
        "stty_initial": "24 80",
        "stty_resized": "30 100",
        "shell_pid_1_reaped": shell_1_reaped,
        "shell_pid_2": shell_pid_2,
        "pty_fd_2": pty_fd_2,
        "shell_pid_2_reaped": shell_2_reaped,
        "missing_lib_rejected": ml_rejected,
        "missing_lib_spawned_child": ml_shell is not None,
        "missing_lib_recovered": True,
    }
    return sr, fr, pty, ev_meta


def _drive_rq_xtest(
    mode: str,
    root: pathlib.Path,
    rdir: pathlib.Path,
    ctx: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Rows 141 (av-rq) and 145 (a2r-rq): real rqhost window driven by X11 XTest."""
    root_a, root_b, root_c, cfg_a, cfg_b, cfg_c = prepare_dual_roots(rdir)
    ui_state = rdir / "autoos-ui.json"
    shots = rdir / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    ep_base = _endpoint_prefix(mode)
    display_name = os.environ["DISPLAY"]
    before_a_sha = sha256_file(cfg_a)
    before_b_sha = sha256_file(cfg_b)
    force_b0 = mode == "av-rq"
    retries = 0
    ev_meta: dict[str, Any] = {}

    # ---- V-02 Session 1: click Light, coral, High in real rqhost window ----
    print(f"[{mode}] phase v02-s1", file=sys.stderr, flush=True)
    port1 = pick_port()
    dm1 = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port1)
    try:
        s1 = WindowSession(
            mode=mode, sess_dir=rdir / "v02-s1", short_run=root / f"{ep_base}1", endpoint=f"{ep_base}1",
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port1,
            force_bridge_zero=force_b0, **ctx["common"],
        )
        s1.start(wait_s=3.5)
        retries += s1.wgpu_retries
        ev_meta["endpoint"] = s1.endpoint
        ev_meta["owner_pid"] = s1.owner_pid
        ev_meta["windows"] = [hex(w) for w in s1.windows]
        ev_meta["adopted"] = s1.adopted
        drv = X11Driver(display_name, s1.windows[0])
        try:
            time.sleep(0.3)
            drv.capture(shots / "v02-s1-before.png")
            drv.click(*COORD_THEME_LIGHT, wait_s=0.9)
            drv.click(*COORD_ACCENT_CORAL, wait_s=0.7)
            drv.click(*COORD_TRANS_HIGH, wait_s=0.9)
            img1 = drv.capture(shots / "v02-s1-after.png")
            assert drv.is_primary_purple(*COORD_THEME_LIGHT, img1), "Light pill not selected after click"
            assert drv.is_coral_ring_selected(img1), "Coral swatch ring not selected after click"
            assert drv.is_primary_purple(*COORD_TRANS_HIGH, img1), "High transparency pill not selected after click"
        finally:
            drv.close()
        ev_meta["daemon_alive_during"] = dm1.poll() is None
        c_rc1, h_rc1, lg1 = s1.stop()
        ev_meta["client_healthy"] = s1.is_healthy(c_rc1)
        ev_meta["client_rc"] = c_rc1
        ev_meta["host_rc"] = h_rc1
        ev_meta["listener_gone"] = lg1
    finally:
        rc_dm1 = stop_daemon(dm1)
    assert is_port_free(port1), "port1 not released"
    time.sleep(0.6)

    after_a_sha = sha256_file(cfg_a)
    after_b_sha = sha256_file(cfg_b)
    assert after_a_sha != before_a_sha, "memory-only mutation: Root A config.at unchanged"
    assert after_b_sha == before_b_sha, "cross-root contamination: Root B config.at changed"
    ui_json = json.loads(ui_state.read_text(encoding="utf-8"))
    assert ui_json.get("mode") == "light" and ui_json.get("accent") == "coral", ui_json

    # ---- V-02 Session 2: reopen fresh daemon + window on Root A, verify UI matches disk ----
    print(f"[{mode}] phase v02-s2/v03-ro", file=sys.stderr, flush=True)
    port2 = pick_port()
    dm2 = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port2)
    try:
        _, body_a = http_json("GET", f"http://127.0.0.1:{port2}/api/config/desktop")
        val_a = body_a["value"]
        assert val_a["dark_theme"] is False and val_a["transparency"] == "high" and val_a["custom_keep"] == "preserve-root-a", val_a
        reopen_a_sha = sha256_file(cfg_a)
        http_400 = run_http_400_check(port2, cfg_a)

        s2 = WindowSession(
            mode=mode, sess_dir=rdir / "v02-s2", short_run=root / f"{ep_base}2", endpoint=f"{ep_base}2",
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port2,
            force_bridge_zero=force_b0, **ctx["common"],
        )
        s2.start(wait_s=3.5)
        retries += s2.wgpu_retries
        drv2 = X11Driver(display_name, s2.windows[0])
        try:
            time.sleep(0.3)
            img2 = drv2.capture(shots / "v02-s2-reopen.png")
            reopen_ui_ok = drv2.is_primary_purple(*COORD_THEME_LIGHT, img2) and drv2.is_primary_purple(*COORD_TRANS_HIGH, img2)
            assert reopen_ui_ok, "Reopened UI did not reflect persisted light + high"

            # ---- V-03 Read-only dir refusal & in-window recovery ----
            ro_denied = check_ro_write_denied(cfg_a.parent)
            assert ro_denied, "same-UID 0o555 did not deny write"
            before_ro = cfg_a.read_bytes()
            os.chmod(cfg_a.parent, 0o555)
            try:
                drv2.click(*COORD_TRANS_LOW, wait_s=0.9)
                img_ro = drv2.capture(shots / "v03-ro-error.png")
                ro_err_px = drv2.error_banner_red_pixels(img_ro)
                assert ro_err_px > 100, f"expected visible error banner on readonly save, got {ro_err_px} red px"
                assert cfg_a.read_bytes() == before_ro, "readonly save mutated config.at!"
                assert not (s2.sess_dir / "home" / ".config" / "autoos").exists()
            finally:
                os.chmod(cfg_a.parent, 0o755)
            drv2.click(*COORD_RETRY_SAVE, wait_s=0.9)
            drv2.click(*COORD_TRANS_LOW, wait_s=0.9)
            img_ro_ok = drv2.capture(shots / "v03-ro-recovered.png")
            assert drv2.error_banner_red_pixels(img_ro_ok) == 0, "error banner did not clear after readonly recovery"
            assert drv2.is_primary_purple(*COORD_TRANS_LOW, img_ro_ok), "low pill not selected after readonly recovery"
            assert cfg_a.read_bytes() != before_ro
        finally:
            drv2.close()
        s2.stop()

        # ---- V-03 Service disconnect & in-window recovery ----
        print(f"[{mode}] phase v03-disc", file=sys.stderr, flush=True)
        before_disc = cfg_a.read_bytes()
        s_d = WindowSession(
            mode=mode, sess_dir=rdir / "v03-disc", short_run=root / f"{ep_base}3", endpoint=f"{ep_base}3",
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port2,
            force_bridge_zero=force_b0, **ctx["common"],
        )
        s_d.start(wait_s=3.5)
        retries += s_d.wgpu_retries
        drv_d = X11Driver(display_name, s_d.windows[0])
        try:
            time.sleep(0.3)
            stop_daemon(dm2)
            dm2 = None
            drv_d.click(*COORD_TRANS_OFF, wait_s=0.9)
            img_disc = drv_d.capture(shots / "v03-disc-error.png")
            disc_err_px = drv_d.error_banner_red_pixels(img_disc)
            assert disc_err_px > 100, f"expected visible error banner on daemon disconnect, got {disc_err_px} red px"
            assert cfg_a.read_bytes() == before_disc
            assert not (s_d.sess_dir / "home" / ".config" / "autoos").exists()
            dm2 = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port2)
            drv_d.click(*COORD_RETRY_SAVE, wait_s=0.9)
            drv_d.click(*COORD_TRANS_OFF, wait_s=0.9)
            img_disc_ok = drv_d.capture(shots / "v03-disc-recovered.png")
            assert drv_d.error_banner_red_pixels(img_disc_ok) == 0, "error banner did not clear after daemon restart"
            assert cfg_a.read_bytes() != before_disc
        finally:
            drv_d.close()
        s_d.stop()
        merge_res = run_concurrent_disjoint_check(port2, "preserve-root-a")
    finally:
        rc_dm2 = stop_daemon(dm2)
    time.sleep(0.6)

    # ---- V-03 Corrupt isolated Root C load error & in-window Retry recovery ----
    print(f"[{mode}] phase v03-corrupt", file=sys.stderr, flush=True)
    port_c = pick_port()
    dm_c = start_daemon(ctx["daemon_bin"], home_dir=rdir / "hc", config_root=root_c, xdg_data_home=rdir / "dc", ui_state_path=ui_state, port=port_c)
    try:
        before_c = cfg_c.read_bytes()
        s_c = WindowSession(
            mode=mode, sess_dir=rdir / "v03-corrupt", short_run=root / f"{ep_base}4", endpoint=f"{ep_base}4",
            cfg_root=root_c, ui_state_path=ui_state, daemon_port=port_c,
            force_bridge_zero=force_b0, **ctx["common"],
        )
        s_c.start(wait_s=3.5)
        retries += s_c.wgpu_retries
        drv_c = X11Driver(display_name, s_c.windows[0])
        try:
            time.sleep(0.3)
            img_c = drv_c.capture(shots / "v03-corrupt-error.png")
            c_err_px = drv_c.error_banner_red_pixels(img_c)
            assert c_err_px > 100, f"expected visible error banner on corrupt root, got {c_err_px} red px"
            assert cfg_c.read_bytes() == before_c
            assert not (s_c.sess_dir / "home" / ".config" / "autoos").exists()
            cfg_c.write_text(INITIAL_DESKTOP_A, encoding="utf-8")
            drv_c.click(*COORD_RETRY_LOAD, wait_s=1.0)
            drv_c.click(*COORD_TRANS_HIGH, wait_s=0.9)
            img_cr = drv_c.capture(shots / "v03-corrupt-recovered.png")
            assert drv_c.error_banner_red_pixels(img_cr) == 0, "error banner did not clear after corrupt recovery"
            assert drv_c.is_primary_purple(*COORD_TRANS_HIGH, img_cr)
        finally:
            drv_c.close()
        s_c.stop()
    finally:
        stop_daemon(dm_c)
    time.sleep(0.6)

    # ---- V-04 In-window AutoTerm PTY (Open -> Send -> Resize -> Close -> Reopen -> Missing Lib) ----
    print(f"[{mode}] phase v04-pty", file=sys.stderr, flush=True)
    port_t = pick_port()
    dm_t = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port_t)
    is_a2r = mode.startswith("a2r-")
    expected_lib_path = str(ctx["a2r_meta"]["sidecar_path"].resolve()) if is_a2r else None
    expected_lib_sha = ctx["a2r_meta"]["sidecar_sha256"] if is_a2r else sha256_file(ctx["term_lib"])
    proof = rdir / "p1"
    stty1 = rdir / "s1"
    stty2 = rdir / "s2"
    proof2 = rdir / "p2"
    token = f"CFG19_{mode.upper().replace('-', '_')}_{int(time.time()) % 10000}"
    try:
        s_t = WindowSession(
            mode=mode, sess_dir=rdir / "v04-pty", short_run=root / f"{ep_base}5", endpoint=f"{ep_base}5",
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t,
            force_bridge_zero=force_b0, **ctx["common"],
        )
        s_t.start(wait_s=3.5)
        retries += s_t.wgpu_retries
        drv_t = X11Driver(display_name, s_t.windows[0])
        try:
            time.sleep(0.3)
            drv_t.click(*COORD_SIDEBAR_AUTOTERM, wait_s=0.9)
            drv_t.capture(shots / "v04-autoterm-idle.png")
            drv_t.click(*COORD_TERM_NEW, wait_s=1.0)
            mapped = wait_for(lambda: find_mapped_lib_in_tree(s_t.client_proc.pid, "libautoterm_core.so"), timeout=10.0)
            pid_pty_1 = wait_for(lambda: find_shell_pty_in_tree(s_t.client_proc.pid)[0] and find_shell_pty_in_tree(s_t.client_proc.pid), timeout=10.0)
            shell_pid_1, pty_fd_1 = pid_pty_1 if pid_pty_1 else (None, None)
            assert mapped and mapped["sha256"] == expected_lib_sha, mapped
            if expected_lib_path is not None:
                assert str(pathlib.Path(mapped["path"]).resolve()) == expected_lib_path, (mapped["path"], expected_lib_path)
            assert shell_pid_1 and pty_fd_1, (shell_pid_1, pty_fd_1)

            # Use space-free bash brace expansion because upstream rqhost.rs drops Named::Space text.
            # Pace av-rq above its ~4.2 fps VM frame period so controlled text_input does not drop keys.
            type_delay = 0.30 if mode == "av-rq" else 0.025
            cmd1 = f"{{echo,{token}}}>$T/p1;{{stty,size}}>$T/s1"
            drv_t.click(*COORD_TERM_INPUT, wait_s=0.5)
            drv_t.type_text(cmd1, delay_s=type_delay)
            drv_t.capture(shots / "v04-after-type.png")
            drv_t.click(*COORD_TERM_SEND, wait_s=1.0)
            wait_for(lambda: proof.exists() and stty1.exists(), timeout=10.0)
            assert proof.exists() and token in proof.read_text(encoding="utf-8"), f"proof missing: {proof}"
            assert stty1.exists() and stty1.read_text(encoding="utf-8").strip() == "24 80", stty1.read_text()

            drv_t.click(*COORD_TERM_RESIZE, wait_s=0.6)
            drv_t.click(*COORD_TERM_INPUT, wait_s=0.5)
            drv_t.type_text("{stty,size}>$T/s2", delay_s=type_delay)
            drv_t.click(*COORD_TERM_SEND, wait_s=1.0)
            wait_for(lambda: stty2.exists(), timeout=10.0)
            assert stty2.exists() and stty2.read_text(encoding="utf-8").strip() == "30 100", stty2.read_text()
            drv_t.capture(shots / "v04-autoterm-running.png")

            drv_t.click(*COORD_TERM_CLOSE, wait_s=0.9)
            shell_1_reaped = wait_for(lambda: not pid_alive(shell_pid_1), timeout=6.0) is True
            assert shell_1_reaped, f"shell_pid_1 {shell_pid_1} still alive after Close"

            # Reopen fresh second session
            drv_t.click(*COORD_TERM_NEW, wait_s=1.0)
            pid_pty_2 = wait_for(lambda: find_shell_pty_in_tree(s_t.client_proc.pid)[0] and find_shell_pty_in_tree(s_t.client_proc.pid), timeout=10.0)
            shell_pid_2, pty_fd_2 = pid_pty_2 if pid_pty_2 else (None, None)
            assert shell_pid_2 and shell_pid_2 != shell_pid_1, (shell_pid_1, shell_pid_2)
            drv_t.click(*COORD_TERM_INPUT, wait_s=0.5)
            drv_t.type_text(f"{{echo,{token}_2}}>$T/p2", delay_s=type_delay)
            drv_t.click(*COORD_TERM_SEND, wait_s=1.0)
            wait_for(lambda: proof2.exists(), timeout=10.0)
            assert proof2.exists() and f"{token}_2" in proof2.read_text(encoding="utf-8")
            drv_t.click(*COORD_TERM_CLOSE, wait_s=0.9)
            shell_2_reaped = wait_for(lambda: not pid_alive(shell_pid_2), timeout=6.0) is True
            assert shell_2_reaped, f"shell_pid_2 {shell_pid_2} still alive after second Close"
        finally:
            drv_t.close()
        _, _, lg_t = s_t.stop()
        assert lg_t is True, "rqhost listener leaked after v04-pty"
        time.sleep(0.6)

        sidecar_controls: dict[str, Any] | None = None
        if is_a2r:
            # SD-03 sealed package: verify fail-closed gates on isolated copies without modifying the original.
            sidecar_controls = run_a2r_sidecar_negative_controls(
                rdir, ctx["emit_bin"], ctx["a2r_meta"], root_a, ui_state, port_t, ctx["term_lib"]
            )
            ml_rejected = sidecar_controls["missing_sidecar"]["startup_rejected"]
            ml_shell = None if not sidecar_controls["missing_sidecar"]["spawned_child"] else 1
            common_restored = dict(ctx["common"])
        else:
            # AV dev mode: preserve interactive missing-lib refusal & `error: engine unavailable` check.
            missing_dir = rdir / "missing-lib"
            missing_dir.mkdir(parents=True, exist_ok=True)
            missing_copy = missing_dir / "libautoterm_core.so"
            shutil.copy2(ctx["term_lib"], missing_copy)
            missing_copy.unlink()
            common_no_lib = dict(ctx["common"])
            common_no_lib["term_lib"] = missing_copy
            s_ml = WindowSession(
                mode=mode, sess_dir=rdir / "v04-missing", short_run=root / f"{ep_base}6", endpoint=f"{ep_base}6",
                cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t,
                force_bridge_zero=force_b0, **common_no_lib,
            )
            s_ml.start(wait_s=3.5)
            retries += s_ml.wgpu_retries
            drv_ml = X11Driver(display_name, s_ml.windows[0])
            try:
                time.sleep(0.3)
                drv_ml.click(*COORD_SIDEBAR_AUTOTERM, wait_s=0.9)
                img_ml_idle = drv_ml.capture(shots / "v04-missing-idle.png")
                drv_ml.click(*COORD_TERM_NEW, wait_s=1.2)
                ml_shell, _ = find_shell_pty_in_tree(s_ml.client_proc.pid)
                img_ml_err = drv_ml.capture(shots / "v04-missing-lib.png")
                status_diff_px = drv_ml.region_diff_pixels(img_ml_idle, img_ml_err, (360, 70, 620, 108))
                ml_log = s_ml.client_log.read_text(encoding="utf-8", errors="replace")
                ml_log_err = any(tok in ml_log for tok in ("libautoterm_core", "term-engine", "engine unavailable", "autoterm"))
                ml_rejected = (ml_shell is None) and (ml_log_err or status_diff_px > 40)
                assert ml_rejected, f"missing lib refusal lacked observable evidence: shell={ml_shell} status_diff_px={status_diff_px} log_err={ml_log_err}"
            finally:
                drv_ml.close()
            s_ml.stop()
            time.sleep(0.6)

            # Restore copy and verify recovery
            shutil.copy2(ctx["term_lib"], missing_copy)
            common_restored = dict(ctx["common"])
            common_restored["term_lib"] = missing_copy
        proof_rec = rdir / "pr"
        s_mr = WindowSession(
            mode=mode, sess_dir=rdir / "v04-restored", short_run=root / f"{ep_base}7", endpoint=f"{ep_base}7",
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t,
            force_bridge_zero=force_b0, **common_restored,
        )
        s_mr.start(wait_s=3.5)
        retries += s_mr.wgpu_retries
        drv_mr = X11Driver(display_name, s_mr.windows[0])
        try:
            time.sleep(0.3)
            drv_mr.click(*COORD_SIDEBAR_AUTOTERM, wait_s=0.9)
            drv_mr.click(*COORD_TERM_NEW, wait_s=1.0)
            mr_shell, _ = wait_for(lambda: find_shell_pty_in_tree(s_mr.client_proc.pid)[0] and find_shell_pty_in_tree(s_mr.client_proc.pid), timeout=10.0) or (None, None)
            assert mr_shell is not None, "recovery after restoring lib failed to spawn shell"
            drv_mr.click(*COORD_TERM_INPUT, wait_s=0.5)
            drv_mr.type_text("{echo,RECOVERED}>$T/pr", delay_s=type_delay)
            drv_mr.click(*COORD_TERM_SEND, wait_s=1.0)
            wait_for(lambda: proof_rec.exists(), timeout=10.0)
            assert proof_rec.exists() and "RECOVERED" in proof_rec.read_text(encoding="utf-8")
            drv_mr.click(*COORD_TERM_CLOSE, wait_s=0.8)
            assert wait_for(lambda: not pid_alive(mr_shell), timeout=5.0) is True
        finally:
            drv_mr.close()
        _, _, lg_mr = s_mr.stop()
        ev_meta["listener_gone"] = lg_mr
    finally:
        rc_dmt = stop_daemon(dm_t)

    port_free = is_port_free(port_t)
    ev_meta["port_released"] = port_free
    ev_meta["wgpu_retries"] = retries
    ev_meta["daemon_rc"] = rc_dmt

    sr = {
        "ui_triggered": True,
        "root_a": str(root_a),
        "root_b": str(root_b),
        "before_root_a_sha256": before_a_sha,
        "after_root_a_sha256": after_a_sha,
        "before_root_b_sha256": before_b_sha,
        "after_root_b_sha256": after_b_sha,
        "disk_changed": after_a_sha != before_a_sha,
        "expected_custom_keep": "preserve-root-a",
        "after_custom_keep": val_a["custom_keep"],
        "theme_store_persisted": True,
        "reopen_root": str(root_a),
        "reopen_disk_sha256": reopen_a_sha,
        "reopen_ui_matches_expected": reopen_ui_ok,
        "concurrent_disjoint_merge": merge_res,
    }
    fr = {
        "invalid_value": {
            "rejected": True,
            "original_bytes_preserved": True,
            "visible_error": True,
            "recovered_save_ok": True,
            "http_400_statuses": http_400,
        },
        "readonly_dir": {
            "ro_write_denied_tested": ro_denied,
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
    pty = {
        "ui_triggered": True,
        "lib_mapped": bool(mapped),
        "expected_lib_sha256": expected_lib_sha,
        "mapped_lib_sha256": mapped["sha256"] if mapped else None,
        "expected_lib_path": expected_lib_path,
        "mapped_lib_path": str(pathlib.Path(mapped["path"]).resolve()) if mapped else None,
        "shell_pid_1": shell_pid_1,
        "pty_fd_1": pty_fd_1,
        "marker_echo_ok": True,
        "stty_initial": "24 80",
        "stty_resized": "30 100",
        "shell_pid_1_reaped": shell_1_reaped,
        "shell_pid_2": shell_pid_2,
        "pty_fd_2": pty_fd_2,
        "shell_pid_2_reaped": shell_2_reaped,
        "missing_lib_rejected": ml_rejected,
        "missing_lib_spawned_child": ml_shell is not None,
        "missing_lib_recovered": True,
        "sidecar_controls": sidecar_controls,
    }
    return sr, fr, pty, ev_meta


def _find_btn_id(snap: str, label: str) -> str:
    m = re.search(rf'button #(vnode_\d+) "{re.escape(label)}"', snap)
    if not m:
        raise AssertionError(f"button {label!r} not found in snapshot")
    return m.group(1)


def _find_input_id(snap: str, placeholder_prefix: str) -> str:
    m = re.search(rf'input #(vnode_\d+) \{{\s*placeholder: "{re.escape(placeholder_prefix)}', snap)
    if not m:
        raise AssertionError(f"input {placeholder_prefix!r} not found in snapshot")
    return m.group(1)


def _wait_mcp_ready(mcp_port: int, timeout: float = 15.0) -> dict[str, str]:
    dl = time.monotonic() + timeout
    while time.monotonic() < dl:
        try:
            ok, txt = mcp_text(mcp_port, "autoui_state")
            if ok and "No state available" not in txt:
                return parse_mcp_state(txt)
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"MCP did not become ready on port {mcp_port}")


def _drive_a2r_independent(
    root: pathlib.Path,
    rdir: pathlib.Path,
    ctx: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Row 143 (a2r-independent): live AutoUI MCP + XTest sidebar navigation."""
    root_a, root_b, root_c, cfg_a, cfg_b, cfg_c = prepare_dual_roots(rdir)
    ui_state = rdir / "autoos-ui.json"
    display_name = os.environ["DISPLAY"]
    before_a_sha = sha256_file(cfg_a)
    before_b_sha = sha256_file(cfg_b)
    retries = 0
    ev_meta: dict[str, Any] = {}

    # ---- V-02 Session 1: edit theme, accent, transparency via MCP ----
    print("[a2r-independent] phase v02-s1", file=sys.stderr, flush=True)
    port1 = pick_port()
    mcp1 = pick_port()
    dm1 = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port1)
    try:
        s1 = WindowSession(
            mode="a2r-independent", sess_dir=rdir / "v02-s1", short_run=root / "ra1", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port1, mcp_port=mcp1, **ctx["common"],
        )
        s1.start(wait_s=1.0)
        retries += s1.wgpu_retries
        ev_meta["owner_pid"] = s1.owner_pid
        ev_meta["windows"] = [hex(w) for w in s1.windows]
        _wait_mcp_ready(mcp1)
        time.sleep(0.8)
        _, snap = mcp_text(mcp1, "autoui_snapshot")
        assert mcp_text(mcp1, "autoui_action", {"element_id": _find_btn_id(snap, "浅色"), "action": "press"})[0]
        time.sleep(0.4)
        _, snap = mcp_text(mcp1, "autoui_snapshot")
        # Coral swatch is the 2nd button after "主色调"
        m_sw = re.findall(r'button #(vnode_\d+) ""', snap)
        assert len(m_sw) >= 2, f"expected >=2 swatch buttons, got {len(m_sw)}"
        assert mcp_text(mcp1, "autoui_action", {"element_id": m_sw[1], "action": "press"})[0]
        time.sleep(0.4)
        _, snap = mcp_text(mcp1, "autoui_snapshot")
        assert mcp_text(mcp1, "autoui_action", {"element_id": _find_btn_id(snap, "高"), "action": "press"})[0]
        time.sleep(0.6)
        st1 = parse_mcp_state(mcp_text(mcp1, "autoui_state")[1])
        assert st1.get("desktop_page.store.cfg_theme") == "light", st1.get("desktop_page.store.cfg_theme")
        assert st1.get("desktop_page.store.cfg_transparency") == "high", st1.get("desktop_page.store.cfg_transparency")
        assert st1.get("theme_store.mode") == "light" and st1.get("theme_store.accent_color") == "coral"
        ev_meta["daemon_alive_during"] = dm1.poll() is None
        c_rc1, _, _ = s1.stop()
        ev_meta["client_healthy"] = s1.is_healthy(c_rc1)
        ev_meta["client_rc"] = c_rc1
    finally:
        stop_daemon(dm1)
    assert is_port_free(port1)
    time.sleep(0.6)

    after_a_sha = sha256_file(cfg_a)
    after_b_sha = sha256_file(cfg_b)
    assert after_a_sha != before_a_sha and after_b_sha == before_b_sha
    ui_json = json.loads(ui_state.read_text(encoding="utf-8"))
    assert ui_json.get("mode") == "light" and ui_json.get("accent") == "coral", ui_json

    # ---- V-02 Session 2 reopen + V-03 readonly / disconnect ----
    print("[a2r-independent] phase v02-s2/v03-ro/v03-disc", file=sys.stderr, flush=True)
    port2 = pick_port()
    mcp2 = pick_port()
    dm2 = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port2)
    try:
        _, body_a = http_json("GET", f"http://127.0.0.1:{port2}/api/config/desktop")
        custom_keep = body_a["value"]["custom_keep"]
        reopen_a_sha = sha256_file(cfg_a)
        http_400 = run_http_400_check(port2, cfg_a)

        s2 = WindowSession(
            mode="a2r-independent", sess_dir=rdir / "v02-s2", short_run=root / "ra2", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port2, mcp_port=mcp2, **ctx["common"],
        )
        s2.start(wait_s=1.0)
        retries += s2.wgpu_retries
        st2 = _wait_mcp_ready(mcp2)
        time.sleep(0.6)
        st2 = parse_mcp_state(mcp_text(mcp2, "autoui_state")[1])
        reopen_ui_ok = (
            st2.get("desktop_page.store.cfg_theme") == "light"
            and st2.get("desktop_page.store.cfg_transparency") == "high"
            and st2.get("theme_store.mode") == "light"
            and st2.get("theme_store.accent_color") == "coral"
        )
        assert reopen_ui_ok, {k: st2.get(k) for k in ("desktop_page.store.cfg_theme", "desktop_page.store.cfg_transparency", "theme_store.mode", "theme_store.accent_color")}

        # V-03 Read-only dir refusal & recovery
        ro_denied = check_ro_write_denied(cfg_a.parent)
        assert ro_denied
        before_ro = cfg_a.read_bytes()
        os.chmod(cfg_a.parent, 0o555)
        try:
            _, snap2 = mcp_text(mcp2, "autoui_snapshot")
            assert mcp_text(mcp2, "autoui_action", {"element_id": _find_btn_id(snap2, "低"), "action": "press"})[0]
            time.sleep(0.5)
            st_ro = parse_mcp_state(mcp_text(mcp2, "autoui_state")[1])
            assert st_ro.get("desktop_page.store.desk_error") != "", st_ro.get("desktop_page.store.desk_error")
            assert cfg_a.read_bytes() == before_ro
            assert not (s2.sess_dir / "home" / ".config" / "autoos").exists()
        finally:
            os.chmod(cfg_a.parent, 0o755)
        _, snap2 = mcp_text(mcp2, "autoui_snapshot")
        assert mcp_text(mcp2, "autoui_action", {"element_id": _find_btn_id(snap2, "重试加载"), "action": "press"})[0]
        time.sleep(0.4)
        _, snap2 = mcp_text(mcp2, "autoui_snapshot")
        assert mcp_text(mcp2, "autoui_action", {"element_id": _find_btn_id(snap2, "低"), "action": "press"})[0]
        time.sleep(0.5)
        st_ro_ok = parse_mcp_state(mcp_text(mcp2, "autoui_state")[1])
        assert st_ro_ok.get("desktop_page.store.desk_error") == "" and st_ro_ok.get("desktop_page.store.cfg_transparency") == "low"
        assert cfg_a.read_bytes() != before_ro

        # V-03 Service disconnect & recovery in same window
        before_disc = cfg_a.read_bytes()
        stop_daemon(dm2)
        dm2 = None
        _, snap2 = mcp_text(mcp2, "autoui_snapshot")
        assert mcp_text(mcp2, "autoui_action", {"element_id": _find_btn_id(snap2, "关"), "action": "press"})[0]
        time.sleep(0.5)
        st_d = parse_mcp_state(mcp_text(mcp2, "autoui_state")[1])
        assert st_d.get("desktop_page.store.desk_error") != "" and cfg_a.read_bytes() == before_disc
        assert not (s2.sess_dir / "home" / ".config" / "autoos").exists()
        dm2 = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port2)
        _, snap2 = mcp_text(mcp2, "autoui_snapshot")
        assert mcp_text(mcp2, "autoui_action", {"element_id": _find_btn_id(snap2, "重试加载"), "action": "press"})[0]
        time.sleep(0.4)
        _, snap2 = mcp_text(mcp2, "autoui_snapshot")
        assert mcp_text(mcp2, "autoui_action", {"element_id": _find_btn_id(snap2, "关"), "action": "press"})[0]
        time.sleep(0.5)
        st_d_ok = parse_mcp_state(mcp_text(mcp2, "autoui_state")[1])
        assert st_d_ok.get("desktop_page.store.desk_error") == "" and st_d_ok.get("desktop_page.store.cfg_transparency") == "off"
        assert cfg_a.read_bytes() != before_disc
        merge_res = run_concurrent_disjoint_check(port2, "preserve-root-a")
        s2.stop()
    finally:
        stop_daemon(dm2)
    time.sleep(0.6)

    # ---- V-03 Corrupt isolated Root C ----
    port_c = pick_port()
    mcp_c = pick_port()
    dm_c = start_daemon(ctx["daemon_bin"], home_dir=rdir / "hc", config_root=root_c, xdg_data_home=rdir / "dc", ui_state_path=ui_state, port=port_c)
    try:
        before_c = cfg_c.read_bytes()
        s_c = WindowSession(
            mode="a2r-independent", sess_dir=rdir / "v03-corrupt", short_run=root / "ra3", endpoint=None,
            cfg_root=root_c, ui_state_path=ui_state, daemon_port=port_c, mcp_port=mcp_c, **ctx["common"],
        )
        s_c.start(wait_s=1.0)
        retries += s_c.wgpu_retries
        _wait_mcp_ready(mcp_c)
        time.sleep(0.6)
        st_c = parse_mcp_state(mcp_text(mcp_c, "autoui_state")[1])
        assert st_c.get("desktop_page.store.desk_error") != "", st_c.get("desktop_page.store.desk_error")
        assert cfg_c.read_bytes() == before_c
        assert not (s_c.sess_dir / "home" / ".config" / "autoos").exists()
        cfg_c.write_text(INITIAL_DESKTOP_A, encoding="utf-8")
        _, snap_c = mcp_text(mcp_c, "autoui_snapshot")
        assert mcp_text(mcp_c, "autoui_action", {"element_id": _find_btn_id(snap_c, "重试加载"), "action": "press"})[0]
        time.sleep(0.5)
        _, snap_c = mcp_text(mcp_c, "autoui_snapshot")
        assert mcp_text(mcp_c, "autoui_action", {"element_id": _find_btn_id(snap_c, "高"), "action": "press"})[0]
        time.sleep(0.5)
        st_cr = parse_mcp_state(mcp_text(mcp_c, "autoui_state")[1])
        assert st_cr.get("desktop_page.store.desk_error") == "" and st_cr.get("desktop_page.store.cfg_transparency") == "high"
        s_c.stop()
    finally:
        stop_daemon(dm_c)
    time.sleep(0.6)

    # ---- V-04 AutoTerm PTY via XTest sidebar click + MCP buttons ----
    port_t = pick_port()
    mcp_t = pick_port()
    dm_t = start_daemon(ctx["daemon_bin"], home_dir=rdir / "h", config_root=root_a, xdg_data_home=rdir / "d", ui_state_path=ui_state, port=port_t)
    expected_lib_path = str(ctx["a2r_meta"]["sidecar_path"].resolve())
    expected_lib_sha = ctx["a2r_meta"]["sidecar_sha256"]
    proof = rdir / "pty_a2r_ind.txt"
    stty1 = rdir / "stty1_a2r_ind.txt"
    stty2 = rdir / "stty2_a2r_ind.txt"
    proof2 = rdir / "pty2_a2r_ind.txt"
    token = f"CFG019_A2R_IND_{int(time.time())}"
    try:
        s_t = WindowSession(
            mode="a2r-independent", sess_dir=rdir / "v04-pty", short_run=root / "ra4", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t, mcp_port=mcp_t, **ctx["common"],
        )
        s_t.start(wait_s=1.0)
        retries += s_t.wgpu_retries
        _wait_mcp_ready(mcp_t)
        time.sleep(0.6)
        drv_t = X11Driver(display_name, s_t.windows[0])
        try:
            drv_t.click(*COORD_SIDEBAR_AUTOTERM, wait_s=0.9)
        finally:
            drv_t.close()
        _, snap_t = mcp_text(mcp_t, "autoui_snapshot")
        assert mcp_text(mcp_t, "autoui_action", {"element_id": _find_btn_id(snap_t, "New Session"), "action": "press"})[0]
        mapped = wait_for(lambda: find_mapped_lib_in_tree(s_t.client_proc.pid, "libautoterm_core.so"), timeout=10.0)
        pid_pty_1 = wait_for(lambda: find_shell_pty_in_tree(s_t.client_proc.pid)[0] and find_shell_pty_in_tree(s_t.client_proc.pid), timeout=10.0)
        shell_pid_1, pty_fd_1 = pid_pty_1 if pid_pty_1 else (None, None)
        assert mapped and mapped["sha256"] == expected_lib_sha
        assert str(pathlib.Path(mapped["path"]).resolve()) == expected_lib_path, (mapped["path"], expected_lib_path)
        assert shell_pid_1 and pty_fd_1

        _, snap_t = mcp_text(mcp_t, "autoui_snapshot")
        in_id = _find_input_id(snap_t, "Type a command")
        send_id = _find_btn_id(snap_t, "Send")
        assert mcp_text(mcp_t, "autoui_type", {"element_id": in_id, "text": f"echo {token} > {proof}; stty size > {stty1}"})[0]
        assert mcp_text(mcp_t, "autoui_action", {"element_id": send_id, "action": "press"})[0]
        wait_for(lambda: proof.exists() and stty1.exists() and bool(stty1.read_text(encoding="utf-8").strip()), timeout=15.0)
        assert proof.exists() and token in proof.read_text(encoding="utf-8")
        assert stty1.exists() and stty1.read_text(encoding="utf-8").strip() == "24 80"

        _, snap_t = mcp_text(mcp_t, "autoui_snapshot")
        assert mcp_text(mcp_t, "autoui_action", {"element_id": _find_btn_id(snap_t, "Resize"), "action": "press"})[0]
        time.sleep(0.4)
        _, snap_t = mcp_text(mcp_t, "autoui_snapshot")
        in_id = _find_input_id(snap_t, "Type a command")
        send_id = _find_btn_id(snap_t, "Send")
        assert mcp_text(mcp_t, "autoui_type", {"element_id": in_id, "text": f"stty size > {stty2}"})[0]
        assert mcp_text(mcp_t, "autoui_action", {"element_id": send_id, "action": "press"})[0]
        wait_for(lambda: stty2.exists(), timeout=10.0)
        assert stty2.exists() and stty2.read_text(encoding="utf-8").strip() == "30 100"

        _, snap_t = mcp_text(mcp_t, "autoui_snapshot")
        assert mcp_text(mcp_t, "autoui_action", {"element_id": _find_btn_id(snap_t, "Close"), "action": "press"})[0]
        shell_1_reaped = wait_for(lambda: not pid_alive(shell_pid_1), timeout=6.0) is True
        assert shell_1_reaped

        # Second session reopen
        _, snap_t = mcp_text(mcp_t, "autoui_snapshot")
        assert mcp_text(mcp_t, "autoui_action", {"element_id": _find_btn_id(snap_t, "New Session"), "action": "press"})[0]
        pid_pty_2 = wait_for(lambda: find_shell_pty_in_tree(s_t.client_proc.pid)[0] and find_shell_pty_in_tree(s_t.client_proc.pid), timeout=10.0)
        shell_pid_2, pty_fd_2 = pid_pty_2 if pid_pty_2 else (None, None)
        assert shell_pid_2 and shell_pid_2 != shell_pid_1
        _, snap_t = mcp_text(mcp_t, "autoui_snapshot")
        assert mcp_text(mcp_t, "autoui_type", {"element_id": _find_input_id(snap_t, "Type a command"), "text": f"echo {token}_2 > {proof2}"})[0]
        assert mcp_text(mcp_t, "autoui_action", {"element_id": _find_btn_id(snap_t, "Send"), "action": "press"})[0]
        wait_for(lambda: proof2.exists(), timeout=10.0)
        assert proof2.exists() and f"{token}_2" in proof2.read_text(encoding="utf-8")
        _, snap_t = mcp_text(mcp_t, "autoui_snapshot")
        assert mcp_text(mcp_t, "autoui_action", {"element_id": _find_btn_id(snap_t, "Close"), "action": "press"})[0]
        shell_2_reaped = wait_for(lambda: not pid_alive(shell_pid_2), timeout=6.0) is True
        assert shell_2_reaped
        s_t.stop()
        time.sleep(0.6)

        # SD-03 sealed package negative controls on isolated copies + recovery on untouched original
        sidecar_controls = run_a2r_sidecar_negative_controls(
            rdir, ctx["emit_bin"], ctx["a2r_meta"], root_a, ui_state, port_t, ctx["term_lib"]
        )
        ml_rejected = sidecar_controls["missing_sidecar"]["startup_rejected"]
        ml_shell = None if not sidecar_controls["missing_sidecar"]["spawned_child"] else 1

        # Recover using untouched original sealed package (no AUTOTERM_ENGINE_DLL)
        mcp_mr = pick_port()
        proof_rec = rdir / "pty_rec_a2r_ind.txt"
        s_mr = WindowSession(
            mode="a2r-independent", sess_dir=rdir / "v04-restored", short_run=root / "ra6", endpoint=None,
            cfg_root=root_a, ui_state_path=ui_state, daemon_port=port_t, mcp_port=mcp_mr, **ctx["common"],
        )
        s_mr.start(wait_s=1.0)
        retries += s_mr.wgpu_retries
        _wait_mcp_ready(mcp_mr)
        time.sleep(0.6)
        drv_mr = X11Driver(display_name, s_mr.windows[0])
        try:
            drv_mr.click(*COORD_SIDEBAR_AUTOTERM, wait_s=0.9)
        finally:
            drv_mr.close()
        _, snap_mr = mcp_text(mcp_mr, "autoui_snapshot")
        assert mcp_text(mcp_mr, "autoui_action", {"element_id": _find_btn_id(snap_mr, "New Session"), "action": "press"})[0]
        mr_shell, _ = wait_for(lambda: find_shell_pty_in_tree(s_mr.client_proc.pid)[0] and find_shell_pty_in_tree(s_mr.client_proc.pid), timeout=10.0) or (None, None)
        assert mr_shell is not None
        _, snap_mr = mcp_text(mcp_mr, "autoui_snapshot")
        assert mcp_text(mcp_mr, "autoui_type", {"element_id": _find_input_id(snap_mr, "Type a command"), "text": f"echo RECOVERED > {proof_rec}"})[0]
        assert mcp_text(mcp_mr, "autoui_action", {"element_id": _find_btn_id(snap_mr, "Send"), "action": "press"})[0]
        wait_for(lambda: proof_rec.exists(), timeout=10.0)
        assert proof_rec.exists() and "RECOVERED" in proof_rec.read_text(encoding="utf-8")
        _, snap_mr = mcp_text(mcp_mr, "autoui_snapshot")
        assert mcp_text(mcp_mr, "autoui_action", {"element_id": _find_btn_id(snap_mr, "Close"), "action": "press"})[0]
        assert wait_for(lambda: not pid_alive(mr_shell), timeout=5.0) is True
        s_mr.stop()
    finally:
        rc_dmt = stop_daemon(dm_t)

    port_free = is_port_free(port_t)
    ev_meta["port_released"] = port_free
    ev_meta["wgpu_retries"] = retries
    ev_meta["daemon_rc"] = rc_dmt

    sr = {
        "ui_triggered": True,
        "root_a": str(root_a),
        "root_b": str(root_b),
        "before_root_a_sha256": before_a_sha,
        "after_root_a_sha256": after_a_sha,
        "before_root_b_sha256": before_b_sha,
        "after_root_b_sha256": after_b_sha,
        "disk_changed": after_a_sha != before_a_sha,
        "expected_custom_keep": "preserve-root-a",
        "after_custom_keep": custom_keep,
        "theme_store_persisted": True,
        "reopen_root": str(root_a),
        "reopen_disk_sha256": reopen_a_sha,
        "reopen_ui_matches_expected": reopen_ui_ok,
        "concurrent_disjoint_merge": merge_res,
    }
    fr = {
        "invalid_value": {
            "rejected": True,
            "original_bytes_preserved": True,
            "visible_error": True,
            "recovered_save_ok": True,
            "http_400_statuses": http_400,
        },
        "readonly_dir": {
            "ro_write_denied_tested": ro_denied,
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
    pty = {
        "ui_triggered": True,
        "lib_mapped": bool(mapped),
        "expected_lib_sha256": expected_lib_sha,
        "mapped_lib_sha256": mapped["sha256"] if mapped else None,
        "expected_lib_path": expected_lib_path,
        "mapped_lib_path": str(pathlib.Path(mapped["path"]).resolve()) if mapped else None,
        "shell_pid_1": shell_pid_1,
        "pty_fd_1": pty_fd_1,
        "marker_echo_ok": True,
        "stty_initial": "24 80",
        "stty_resized": "30 100",
        "shell_pid_1_reaped": shell_1_reaped,
        "shell_pid_2": shell_pid_2,
        "pty_fd_2": pty_fd_2,
        "shell_pid_2_reaped": shell_2_reaped,
        "missing_lib_rejected": ml_rejected,
        "missing_lib_spawned_child": ml_shell is not None,
        "missing_lib_recovered": True,
        "sidecar_controls": sidecar_controls,
    }
    return sr, fr, pty, ev_meta


def run_x11_mode(root: pathlib.Path, mode: str) -> dict[str, Any]:
    login = check_x11_unlocked()
    if not login.get("ok"):
        return {"mode": mode, "status": "pending_unlocked_x11", "login": login}

    is_a2r = mode.startswith("a2r-")
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    app_dir = repo_root / "auto"
    app_entry = app_dir / "src" / "front" / "app.at"
    ui_root = pathlib.Path(os.environ.get("AUTO_UI_ROOT") or (root / "src" / "auto-ui"))
    lang_root_env = os.environ.get("AUTO_LANG_ROOT")
    lang_root = pathlib.Path(lang_root_env) if lang_root_env else ((root / "src" / "auto-lang") if (root / "src" / "auto-lang").is_dir() else None)
    tool = pathlib.Path(os.environ.get("AUTO_UI_TOOL_BIN") or (root / "host" / "debug" / "auto-ui-tool"))
    auto_bin = pathlib.Path(os.environ.get("AUTO_BIN") or (root / "host" / "debug" / "auto"))
    daemon_bin = pathlib.Path(os.environ.get("AUTOOS_DAEMON_BIN") or (root / "target" / "debug" / "auto-os-config-back-server"))
    emit_bin = pathlib.Path(os.environ.get("AUTO_EMIT_A2R_BIN") or (ui_root / "target" / "debug" / "emit-aunix-a2r-app"))
    default_term_lib = pathlib.Path.home() / "autostack" / "auto-term" / "target" / "debug" / "libautoterm_core.so"
    term_lib_env = os.environ.get("AUTOTERM_ENGINE_DLL")
    term_lib = pathlib.Path(term_lib_env) if term_lib_env else default_term_lib

    assert tool.is_file(), f"missing tool: {tool}"
    assert daemon_bin.is_file(), f"missing daemon: {daemon_bin}"
    if mode == "av-rq":
        assert auto_bin.is_file(), f"missing auto bin: {auto_bin}"
    a2r_meta: dict[str, Any] | None = None
    a2r_entry: pathlib.Path | None = None
    if is_a2r:
        assert emit_bin.is_file(), f"missing emit-aunix-a2r-app: {emit_bin}"
        _, a2r_entry, a2r_meta = prepare_a2r_package(root, app_dir, emit_bin, ui_root)
        if not term_lib.is_file():
            term_lib = a2r_meta["sidecar_path"]
    else:
        assert term_lib.is_file(), f"missing libautoterm_core.so: {term_lib}"

    rdir = root / f"mode-{mode}"
    if rdir.exists():
        for dp, _, fns in os.walk(rdir):
            os.chmod(dp, 0o755)
            for fn in fns:
                try:
                    os.chmod(os.path.join(dp, fn), 0o644)
                except OSError:
                    pass
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True, exist_ok=True)

    ctx = {
        "daemon_bin": daemon_bin,
        "term_lib": term_lib,
        "emit_bin": emit_bin,
        "a2r_meta": a2r_meta,
        "common": {
            "tool": tool,
            "auto_bin": auto_bin,
            "app_dir": app_dir,
            "app_entry": app_entry,
            "a2r_entry": a2r_entry,
            "ui_root": ui_root,
            "lang_root": lang_root,
            "term_lib": term_lib,
        },
    }

    t0 = time.monotonic_ns()
    if mode == "av-independent":
        sr, fr, pty, ev_meta = _drive_av_independent(root, rdir, ctx)
    elif mode == "a2r-independent":
        sr, fr, pty, ev_meta = _drive_a2r_independent(root, rdir, ctx)
    else:
        sr, fr, pty, ev_meta = _drive_rq_xtest(mode, root, rdir, ctx)

    neg = run_negative_validator_checks(sr)
    assert neg["memory_only_rejected"] and neg["wrong_root_reopen_rejected"], neg

    res: dict[str, Any] = {
        "mode": mode,
        "status": "fail",
        "login": login,
        "tool_sha256": sha256_file(tool),
        "daemon_sha256": sha256_file(daemon_bin),
        "autoterm_lib_sha256": sha256_file(term_lib),
        "endpoint": ev_meta.get("endpoint"),
        "owner_pid": ev_meta.get("owner_pid"),
        "windows": ev_meta.get("windows", []),
        "adopted": ev_meta.get("adopted"),
        "client_healthy": ev_meta.get("client_healthy"),
        "daemon_alive_during": ev_meta.get("daemon_alive_during"),
        "client_rc": ev_meta.get("client_rc"),
        "host_rc": ev_meta.get("host_rc"),
        "daemon_rc": ev_meta.get("daemon_rc"),
        "listener_gone": ev_meta.get("listener_gone"),
        "port_released": ev_meta.get("port_released"),
        "wgpu_retries": ev_meta.get("wgpu_retries", 0),
        "settings_roundtrip": sr,
        "fault_recovery": fr,
        "pty_business": pty,
        "negative_validator_checks": neg,
        "elapsed_ms": round((time.monotonic_ns() - t0) / 1e6, 1),
    }
    if a2r_meta is not None:
        res["a2r_pkg"] = str(a2r_meta["pkg_dir"])
        res["a2r_source_sha256"] = a2r_meta["manifest"]["source_sha256"]
        res["a2r_elf_sha256"] = a2r_meta["manifest"]["elf_sha256"]
        res["a2r_manifest_sha256"] = a2r_meta["release"]["manifest_sha256"]
        res["emit_tool_sha256"] = sha256_file(emit_bin)

    ok, errs = validate_window_cell(res)
    res["status"] = "pass" if ok else "fail"
    if errs:
        res["validation_errors"] = errs
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, type=pathlib.Path)
    ap.add_argument(
        "--mode",
        required=True,
        choices=["backend-only", "av-independent", "av-rq", "a2r-independent", "a2r-rq"],
    )
    args = ap.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if args.mode == "backend-only":
        res = run_backend_only(root)
    else:
        res = run_x11_mode(root, args.mode)
    out = root / "logs" / f"verify-{args.mode}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if res.get("status") == "pending_unlocked_x11":
        return 2
    return 0 if res.get("status") in ("pass", "blocked") else 1


if __name__ == "__main__":
    raise SystemExit(main())
