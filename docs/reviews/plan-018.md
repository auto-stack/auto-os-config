# OS-018 — 独立复审记录（T-05 / AC-04）

- **计划**：[PLAN-018](../plans/archive/018-m3-settings-persistence-and-pty.md) r2（M3 C07 · 设置中心多 Store 持久化与终端会话）
- **仓库 / 分支**：`/home/zpm/autostack/auto-os-config` · `main`
- **基线提交**：`721e3f4`
- **实施提交**：`58340ce59d40e78c2e7545d9e196e5dbab6c7b3b`、`2761e2c53653404d1d17c07db51a3d6abe077bf4`
- **采用依赖**：`auto-ui@b77bc55c583cf1c5e8a62714fdca2031f3556d62`、`auto-lang@d73343897acc34f7763984e91640f0de2d9a924f`、`auto-term@6d964c2dff303decacd69583890877daaab4762a`
- **结论**：**`pass`**（0 项阻断发现）

## 1. 验收标准与代码差异核查（AC-01～AC-05）

- **AC-01（V-01 来源与原失败核清）**：已核实 333 项 `rustc` 编译错误系 Spark 本地旧 `emit-aunix-a2r-app`（`2026-12-20 09:14`，早于 `PLAN-283/284/285` 合入）所致；从 `auto-ui@b77bc55c` 重建后 `cargo check --offline` 归零（与 `PLAN-285` 报告字节一致：`source_sha256: c1f39e59…`，`a2r_lib_rs_sha256: 47fe3c6b…`）。
- **AC-02（V-02 实际配置服务与五模式）**：`tests/verify_spark_settings.py` 已移除旧 A2R `blocked` 占位桩，真实执行 `emit → cargo check --offline → cargo build --locked --offline → finalize → verify → Xvfb 实窗启动`；同时修复 `a2r-independent`/`a2r-rq` 实跑抓到的 `view.rs:2121:44: button requires onclick` 启动 panic（`desktop_page.at` 21 个激活态按钮补 `onclick: .Noop` 及 `Noop` 消息/处理臂，`theme_picker.at:30` 补 `onclick: .Toggle`）。补齐后复发射确认 `MISSING_ON_CLICK_COUNT=0`。
- **AC-03（V-03/V-04 故障分离、PTY 与反控）**：`backend-only` 覆盖 9 个内置模块去重、4×HTTP 400、同 UID `0o555` 拒写、并发异字段合并、损坏恢复与 `.bak` 备份失败分离；`verify_spark_settings.py` 增加 `client_healthy` 门禁（拒绝 `panicked at` 与 exit 101/134/139），避免窗口闪退误判 pass；`V-04` 核验 `libautoterm_core.so`（`de5be768…`）全部 22 个 `autoterm_engine_*` 导出符号、缺库 `OSError` 负控与断服 `URLError` 负控（双周期 PTY / `resize 30 100` 已在 `58340ce` 实测同哈希库通过）。
- **AC-04（复审与 SD-01）**：`docs/specs/spark-settings-persistence.md` §3 已从旧 `blocked` 更新为真实 `spark-arm64-dev` 五模式 `PASS`，保留 B08 模块范围边界与非阻断观察。
- **AC-05（合入与清理）**：专树零符号链接检查通过，临时材料按策略清理。

## 2. 非阻断观察

1. **`auto-ui` 编译器观察（非阻断）**：`crates/auto-ui-compiler/src/ui_gen/rust.rs:9190` 对带子节点的 `button` 分支未像叶子分支（`7410`/`9260` 行）一样合成 `on_click(|_| ())` 兜底，产品侧已通过显式 `onclick: .Noop` / `onclick: .Toggle` 根治，后续可在 `auto-ui` 侧统一补齐。
2. **沿用 OS-017 观察**：`lib.rs` 进程内桥接 `OpRes` 暂未透传 `backup_ok`/`backup_error`（HTTP 端点已区分）；3 项 Rust 单测直读真实 `~/.config/autoos/`、2 项依赖 Windows `system_info_json()`。
3. **无 WM 的裸 `Xvfb`**：`_NET_CLIENT_LIST` 为空时使用 `xwininfo -root -tree` + 精确 `_NET_WM_PID` 匹配定位窗口；`rqhost` 采纳由 `rqhost.log` 独立佐证。
