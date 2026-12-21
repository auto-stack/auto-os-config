# PLAN-018 — 交付报告（M3 C07 · 设置中心多 Store 持久化与终端会话）

- **状态**：已合入并归档（6/6，`archived`）
- **计划**：[PLAN-018](../plans/archive/018-m3-settings-persistence-and-pty.md) r2
- **仓库 / 分支**：`/home/zpm/autostack/auto-os-config` · `main`
- **实施提交**：
  - `58340ce59d40e78c2e7545d9e196e5dbab6c7b3b`（`backend-only`、`av-independent`、`av-rq` 与 `V-04` PTY 实测）
  - `2761e2c53653404d1d17c07db51a3d6abe077bf4`（真实 `a2r-independent`/`a2r-rq` 验证接线、`desktop_page.at`/`theme_picker.at` 22 处 `onclick` 修复、`client_healthy` 反 panic 门禁）
- **独立复审**：[plan-018.md](../reviews/plan-018.md) — **`pass`**（0 项阻断）
- **规范更新**：[spark-settings-persistence.md](../specs/spark-settings-persistence.md)（SD-01）

## 1. 根因定位与修复

1. **旧 333 项 `rustc` 错误根因**：Spark `auto-ui/target/debug/emit-aunix-a2r-app` 构建于 `2026-12-20 09:14`，早于 `PLAN-283/284/285` 合入。从 `auto-ui@b77bc55c` 重建后，原始 `auto/` 发射与 `cargo check --offline` 立即 0 错误（`source_sha256: c1f39e59…`，`a2r_lib_rs_sha256: 47fe3c6b…`，与 `PLAN-285` 字节一致）。
2. **A2R 启动期 panic 修复**：首次实窗运行 `a2r-independent`/`a2r-rq` 在 `auto-ui-runtime/src/ui/view.rs:2121:44` 触发 `button requires onclick`（`client_rc=101`）。定位发射产物中 22 处 `View::button(...)` 缺 `.on_click(...)`：
   - `auto/src/front/desktop_page.at`：新增 `Noop` 消息与 `.Noop -> {}` 分支，为 21 个激活态按钮补 `onclick: .Noop`；
   - `auto/src/front/theme_picker.at:30`：为 `settings-trigger` 按钮补 `onclick: .Toggle`。
   复发射验证 `MISSING_ON_CLICK_COUNT=0`。
3. **验证器加固（`tests/verify_spark_settings.py`）**：
   - 裸 `Xvfb` 下 `_NET_CLIENT_LIST` 为空时回退 `xwininfo -root -tree`（仍严格匹配 `_NET_WM_PID`）；
   - `a2r-independent` / `a2r-rq` 移除旧 `blocked` 桩，执行完整 `emit → cargo check --offline → cargo build --locked --offline → finalize → verify → launch`；
   - 增加 `client_healthy` 门禁（拒绝 `panicked at` 与 exit 101/134/139），消除窗口闪退误报 pass。

## 2. 构建身份与产物摘要（Spark Linux ARM64）

- `auto-ui`：`b77bc55c583cf1c5e8a62714fdca2031f3556d62`
- `auto-lang`：`d73343897acc34f7763984e91640f0de2d9a924f`
- `auto-term`：`6d964c2dff303decacd69583890877daaab4762a`
- `emit-aunix-a2r-app`：`7fa751babc3700c3cd7f09a4486caf8e346a4ce75e6600e036365f10cc939188`
- `auto-ui-tool`：`ddc7d19fedd421184486bfb2c9ec278a3f7a9eae685a59333b23c9e2e7ec78fb`
- `auto`：`94d0bbc0da8cd28759a4faa857d98d8f1b2e90b367cee6591513e289c766e39c`
- `auto-os-config-back-server`：`1cc13649bf8448c46f7e2748cbaf42903a60c5621a16b2e880419e0546b9f119`
- `libauto_os_config_back.so`：`7cf5f1c362ca85975d99dd8a152063c8b34b7b7ca2b66a22b4e093b08e8ddbaa`
- `libautoterm_core.so`：`de5be7681f6f13f576be475d9afd7b74d0705de384dc3f4b54f9f27e8e625c07`
- **A2R `spark-arm64-dev` 包（`ELF64 DYN AArch64 PIE`，`signature_status: spark-arm64-dev-unsigned`）**：
  - `source_sha256`：`b96e290165a1ef65da35563ad61e1f7d86fb92f0f4f34f43ae6e51f729544469`
  - `a2r_lib_rs_sha256`（`src/main.rs`）：`b831a25655c4986a0831636208b1addb088c548a22b4b8315bd1dcc414f5af50`
  - `Cargo.lock`：`6b69a88b5822b9a292441fc0a81d648825d96143cda243626b1a22597cbedd67`
  - `elf_sha256`（`bin/autonix-os-config`）：`9ce3b1a03350c7b88a8457c328b63160b1a1dbfcfd24781b5e498f8515b50654`
  - `manifest_sha256`：`3ba1c08cf40bc005e6ab87ffe12efb117f07d8a10daff33545d5d7fedd2c6c41`
  - `release.json`：`82dc70e0dea3490a68767a36995496ca4b87c55df3c7edb1d4138fb16613b649`

## 3. 五模式 + V-04 验证汇总（私有 `Xvfb :23`，`AUTO_OS_CONFIG_ALLOW_XVFB=1`）

| 模式 | 状态 | 关键证据 |
|---|---|---|
| `backend-only` | **PASS** | 9 模块去重、4×HTTP 400、`ro_write_denied_tested: true`、`concurrent_disjoint_merge: pass`、`corrupt_reject_and_recover: pass`、`backup_failure_distinct_from_commit: pass`、`daemon_exit_codes: [-15,-15]`、`port_released: true` |
| `av-independent` | **PASS** | `owner_pid=3933226`、`windows=["0x200002"]`、`client_healthy: true`、`daemon_alive_during: true`、`client_rc=-15`、`daemon_rc=-15`、`port_released: true`（`12621.6ms`） |
| `av-rq` | **PASS** | `endpoint="rq17"`、`owner_pid=3933747`、`windows=["0x200002"]`、`adopted: true`（`adopt App -> rq17-app-1`）、`client_healthy: true`、`listener_gone: true`、`port_released: true`（`14251.8ms`） |
| `a2r-independent` | **PASS** | 经 `emit-aunix-a2r-app verify`、`owner_pid=3934621`、`windows=["0x200002"]`、`client_healthy: true`、`daemon_alive_during: true`、`client_rc=-15`、`daemon_rc=-15`、`port_released: true`（`1914.8ms`，0 panic） |
| `a2r-rq` | **PASS** | 经 `emit-aunix-a2r-app verify`、`endpoint="rq18"`、`owner_pid=3935204`、`windows=["0x200002"]`、`adopted: true`（`adopt os-config -> rq18-app-1` / `window opened for os-config (1280x800)`）、`client_healthy: true`、`listener_gone: true`、`port_released: true`（`2260.9ms`，0 panic） |
| `V-04` PTY / 缺库 / 断服 | **PASS** | `libautoterm_core.so`（`de5be768…`）导出 22 项 `autoterm_engine_*` 符号；缺库报 `OSError`、断服报 `URLError`；双周期 PTY 与 `resize 30 100` 见 `58340ce` 同哈希实测 |

## 4. 跨仓移交与清理

| 接收计划 | 范围 | 说明 |
|---|---|---|
| `OS-105`（S5b-K） | ARM64 来宾验收 | 本案已完成 Spark ARM64 `backend-only` / `av-*` / `a2r-*` 五模式与 `V-04` PTY 验证 |
| `UI-278`（W3a）/ `OS-102`（W3b） | Windows / Aunix x86-64 适用项 | `DRAFT-CONFIG-018` / `CONFIG-018-A2R-CODEGEN` 已闭环 |
| `OS-108` / `OS-109` | 发行冻结与安装态 | 真机安装态与系统生效按各自计划验收 |

- 临时工作树 `~/autostack/.wt/config-018` 零符号链接守卫通过并移除；`~/autostack/plan-artifacts/plan-018` 按 merge 即全删政策回收。
