# OS-017 — 独立复审记录（T-06 / AC-05）

- **计划**：[OS-017](../plans/archive/017-m35-spark-settings.md) r1（M3.5 S5b · C07）
- **仓库 / 分支**：`/home/zpm/autostack/auto-os-config` · `main`
- **基线提交**：`1cc8043a21cab6e9c98e0f194225cd3d0b7b19a7`
- **审查提交（`HEAD`）**：`4799340a6f7976a66476cbc9786af11d25695fa2`（含 `454a125` + `4799340`）
- **复审人**：独立只读复审子代理（`3b45389d-2fc7-4dcc-b226-8fdd962b1aa6`）
- **结论**：**`pass`**（0 项阻断发现）

## 1. 代码与反控核查

- **`auto-os-config-back/src/core.rs:67-78, 128-189`**：`write_file_module_inner` 返回 `Result<Option<String>, String>`；`.bak` 原子写失败记录为 `backup_err` 而不中断主文件原子提交；`put_config_json` 与 `delete_block_json` 均在 `with_lock` 内保留无关字段并返回 `ok: true`、`backup_ok` 与（失败时的）`backup_error`。HTTP 服务（`src/main.rs:51, 60`）原样透传。
- **反控落盘校验（`tests/verify_spark_settings.py:306-316`）**：在 `<cfg>.bak` 建目录制造备份失败、主文件仍可写；确认返回 HTTP `200`、`ok: true`、`backup_ok: false` 与非空 `backup_error`；`override_root/apps/desktop/config.at` 含最终写入且保留 `custom_keep: "preserve-me"`，`home_a/.config/autoos/apps/desktop/config.at` 保持未改。
- **临时目录清理**：已确认 `auto-os-config-back/target/` 已移除，工作树干净。

## 2. 原始回执核对（`plan-017/auto-os-config/logs/`）

- 二进制 SHA-256（`03:59` `build-r2`）：`libauto_os_config_back.so` `d6a4ef7f98167b9ebcb84f1b39c8eb55477eee5db22c6288f5362053fc94f6d2`、`auto-os-config-back-server` `6c57870102e080ad196fec1e0b8eb271151178ab7eddb89b41418648135008c7`，与全部通过回执一致。
- `ace_acceptance_final.log`：**4/4 `ok`**（`25.735s`）。
- `verify-backend-only.json`：**`pass`**（ELF64 AArch64 + `auto_backend_register`、9 个唯一内置模块且无网络/音频/电源/IME、4×HTTP 400、同 UID `0o555`、双并发合并、损坏恢复、`.bak` 失败分离、daemon `[-15, -15]`、`port_released: true`）。
- `verify-av-independent.json`：**`pass`**（`owner_pid=678738`、`windows=["0x6000004"]`、`client_rc=0`、`daemon_rc=-15`、`port_released=true`、`14083.7ms`；交叉核对 `av-ev.json` `st_active_id="desktop"`、`st_active_view_name="desktop_page"`、9 模块及 `custom_keep`）。
- `verify-av-rq.json`：**`pass`**（`endpoint="rq17"`、`owner_pid=681813`、`windows=["0x6000004"]`、`adopted=true`、`client_rc=-15`、`host_rc=-15`、`daemon_rc=-15`、`listener_gone=true`、`port_released=true`、`16100.8ms`；`mode-av-rq/rqhost.log` 独立确认 `adopt App -> rq17-app-1`、`window opened`、`first frame App`）。
- `verify-a2r-independent.json` / `verify-a2r-rq.json`：**`blocked`**（`auto/src/front/collection_browser.at:312, 427` `unsupported event argument 'if'`，与 `a2r-emit*.err` 一致，交 `auto-ui`/`UI-278`/`OS-102`）。
- `test.out` / `test-r2.out`：`37 passed; 5 failed`（3 项直读 `~/.config/autoos/` 未隔离，2 项依赖 Windows `system_info_json()`）。

## 3. 非阻断观察（后续可选改进）

1. **进程内桥接未透传备份状态**：`auto-os-config-back/src/lib.rs:586-604`（`put_config_safe_payload` / `delete_block_safe_payload`）将 `Ok(_)` 折叠为 `{"ok": true, "error": ""}`；`backup_ok`/`backup_error` 当前仅经 `core.rs` 与 HTTP 端点暴露。
2. **`core.rs` 静态 `note` 与未使用辅助函数**：第 `151`、`183` 行在 `backup_ok: false` 时仍输出 `"see the .bak file"`；第 `83` 行 `write_file_module` 未使用（dead-code 警告）。
3. **旧 `logs/bins.sha256`**：`03:58` 记录早于 `03:59` `build-r2` 重建，交付报告以 `03:59` 摘要为准。
4. **`adopted` 判定启发式**：`tests/verify_spark_settings.py:628` 含 `or bool(wins)` 回退（本轮已由原始 `rqhost.log` 独立证实真实采纳），后续可去掉该回退以收紧断言。
