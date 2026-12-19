#!/usr/bin/env python3
"""OS-017 (M3.5 S5b C07) Spark settings persistence & recovery verifier.

Usage:
    python3 -B tests/verify_spark_settings.py --root "$P" --mode "$MODE"

Modes:
    backend-only (non-X11: dual-root isolation, persistence/restart, HTTP 400,
                  read-only/corrupt recovery, concurrent disjoint writers,
                  cdylib ELF64 AArch64 + auto_backend_register check, disconnect/reconnect)
    av-independent, av-rq, a2r-independent, a2r-rq (require unlocked local X11)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

INITIAL_DESKTOP = """desktop {
    dock_position: "bottom"
    dock_enabled: true
    dark_theme: true
    transparency: "off"
    theme_source: "manual"
    theme_family: ""
    theme_mode: ""
    custom_keep: "preserve-me"
}
"""


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def pick_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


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
        env["AUTOOS_UI_STATE_PATH"] = str(str(ui_state_path))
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
            time.sleep(0.1)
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


def run_backend_only(root: pathlib.Path) -> dict[str, Any]:
    daemon_bin = pathlib.Path(
        os.environ.get("AUTOOS_DAEMON_BIN")
        or (root / "target" / "debug" / "auto-os-config-back-server")
    )
    cdylib = root / "target" / "debug" / "libauto_os_config_back.so"
    assert daemon_bin.is_file(), f"missing daemon: {daemon_bin}"
    assert cdylib.is_file(), f"missing cdylib: {cdylib}"

    # Verify cdylib ELF64 AArch64 and auto_backend_register symbol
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

    # V-01: Two distinct roots (default HOME/.config/autoos vs explicit AUTOOS_CONFIG_ROOT)
    home_a = fx / "home_a"
    cfg_default = home_a / ".config" / "autoos" / "apps" / "desktop" / "config.at"
    cfg_override_root = fx / "override_root"
    cfg_override = cfg_override_root / "apps" / "desktop" / "config.at"
    xdg_data = fx / "xdg_data"
    for p in (cfg_default.parent, cfg_override.parent, xdg_data):
        p.mkdir(parents=True, exist_ok=True)
    cfg_default.write_text(INITIAL_DESKTOP, encoding="utf-8")
    cfg_override.write_text(
        INITIAL_DESKTOP.replace('dock_position: "bottom"', 'dock_position: "top"'),
        encoding="utf-8",
    )
    orig_default_bytes = cfg_default.read_bytes()

    port_def = pick_port()
    port_ovr = pick_port()
    p_def = None
    p_ovr = None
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

    # V-02: Mutate override root, restart daemon, verify persisted + unrelated field kept + default untouched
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
        assert val2["custom_keep"] == "preserve-me", val2
        assert cfg_default.read_bytes() == orig_default_bytes, "default root was mutated!"

        # V-03: HTTP 400 invalid enum values preserve bytes byte-for-byte, then valid write succeeds
        before_bad = cfg_override.read_bytes()
        bad_statuses = []
        for bad_val in (
            {"dock_position": "left"},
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

        # V-04a: Read-only directory write denial preserves original bytes; restoring recovers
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

        # V-04b: Two concurrent writers modifying disjoint fields under with_lock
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
        assert merged["value"]["custom_keep"] == "preserve-me", merged

        # V-04c: Corrupt config rejected cleanly without truncation; restoring recovers
        good_backup = cfg_override.read_bytes()
        cfg_override.write_text("desktop { broken", encoding="utf-8")
        st_corrupt, _ = http_json("GET", f"{base2}/api/config/desktop")
        assert st_corrupt >= 400, st_corrupt
        cfg_override.write_bytes(good_backup)
        st_rec, rec_body = http_json("GET", f"{base2}/api/config/desktop")
        assert st_rec == 200 and rec_body["value"]["custom_keep"] == "preserve-me", rec_body

        # V-04d: Backup-only failure is distinguished from main commit success
        bak_path = pathlib.Path(f"{cfg_override}.bak")
        if bak_path.exists():
            bak_path.unlink()
        bak_path.mkdir()  # Makes atomic_write(.bak) fail while main config.at stays writable
        try:
            st_bak, bak_resp = http_json("PUT", f"{base2}/api/config/desktop", {"value": {"transparency": "off"}})
            assert st_bak == 200 and bak_resp.get("ok") is True, (st_bak, bak_resp)
            assert bak_resp.get("backup_ok") is False and bak_resp.get("backup_error"), bak_resp
        finally:
            bak_path.rmdir()
    finally:
        rc2 = stop_daemon(p2)

    # V-05: Confirm port released after shutdown (SO_REUSEADDR ignores TCP TIME_WAIT)
    port_free = False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port2))
            port_free = True
        except OSError:
            port_free = False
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


def check_x11_unlocked() -> dict[str, Any]:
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
        out = root / "logs" / "verify-backend-only.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    login = check_x11_unlocked()
    if not login.get("ok"):
        print(json.dumps({"mode": args.mode, "status": "pending_unlocked_x11", "login": login}, indent=2))
        return 2
    raise SystemExit("live X11 modes require unlocked session")


if __name__ == "__main__":
    raise SystemExit(main())
