# OS-017 — 交付报告（M3.5 S5b · C07）

- **计划**：[OS-017](../plans/archive/017-m35-spark-settings.md)（7/7，`archived`）
- **仓库 / 分支**：`/home/zpm/autostack/auto-os-config` · `main`
- **基线提交**：`1cc8043a21cab6e9c98e0f194225cd3d0b7b19a7`
- **实施提交**：`454a125617`（备份失败分离与 `verify_spark_settings.py`）、`4799340a6f7976a66476cbc9786af11d25695fa2`（解锁 X11 实窗验证与 `SD-01`）
- **独立复审**：[plan-017.md](../reviews/plan-017.md) — **`pass`**（0 项阻断）
- **规范沉淀**：[spark-settings-persistence.md](../specs/spark-settings-persistence.md)（`SD-01`）

## 1. 交付改动

1. **`auto-os-config-back/src/core.rs`**：`write_file_module_inner` 改为返回 `Result<Option<String>, String>`；`put_config_json` / `delete_block_json` 区分 `backup_ok` / `backup_error` 与主文件原子提交 `ok: true`（注：进程内 `lib.rs` `OpRes` 桥接当前仍折叠为 `{"ok": true, "error": ""}`，后续按需透传）。
2. **`tests/verify_spark_settings.py`**：覆盖 `backend-only`、`av-independent`、`av-rq`、`a2r-independent`、`a2r-rq` 五模式，包含双根隔离、并发异字段合并、4×HTTP 400、同 UID `0o555` 拒写、损坏恢复、`.bak` 失败分离、短 `sun_path` `rqhost` 端点（`rq17`）、`SO_REUSEADDR` 端口释放与结构化 A2R `blocked` 回执。

## 2. 验证结果

### 产物摘要（`build-r2` `03:59`，ELF64 AArch64）

- `libauto_os_config_back.so`：`d6a4ef7f98167b9ebcb84f1b39c8eb55477eee5db22c6288f5362053fc94f6d2`（导出 `auto_backend_register`）
- `auto-os-config-back-server`：`6c57870102e080ad196fec1e0b8eb271151178ab7eddb89b41418648135008c7`
- `auto-ui-tool`：`6d54b3283a1795815ce642a0892f26bc55818a235aaecd908a669aeb5bfc2aec`

### 测试汇总

| 项目 | 结果 | 关键证据 |
|---|---|---|
| `cargo build --offline --locked` | **PASS**（`22s`） | `cargo fetch --locked` 补齐 `arc-swap v1.9.2` 缓存，锁文件未变 |
| `cargo test --offline --locked --lib` | **37 PASS / 5 FAIL**（`0.01s`） | 3 项直读真实 `~/.config/autoos/` 未隔离；2 项依赖 Windows `system_info_json()` |
| `tests/ace_acceptance.py`（Spark X11 解锁） | **4/4 PASS**（`25.735s`） | `logs/ace_acceptance_final.log` |
| `verify_spark_settings.py --mode backend-only` | **PASS** | 9 模块去重（0 内置网络/音频/电源/IME）、双根隔离、重启保 `custom_keep`、4×HTTP 400、`0o555` 拒写、并发合并、损坏恢复、`.bak` 失败分离、daemon `[-15, -15]`、`port_released=true` |
| `av-independent`（Spark X11 解锁） | **PASS** | `owner_pid=678738`、`windows=["0x6000004"]`、`client_rc=0`、`daemon_rc=-15`、`port_released=true`、`14083.7ms` |
| `av-rq`（Spark X11 解锁） | **PASS** | `endpoint="rq17"`（规避 107 字符 Linux `sun_path` 上限）、`owner_pid=681813`、`windows=["0x6000004"]`、`adopted=true`、`listener_gone=true`、`port_released=true`、`16100.8ms` |
| `a2r-independent` / `a2r-rq` | **blocked（跨仓）** | `auto/src/front/collection_browser.at:312, 427` `unsupported event argument 'if'`（rc=1） |

## 3. 跨仓移交与后续事项

| 责任方 | 事项 | 复验条件 |
|---|---|---|
| `auto-ui` / `UI-278` / `OS-102` | `emit-aunix-a2r-app` `--emitter auto` 与 `--emitter rust-ui` 均因 `collection_browser.at` `unsupported event argument 'if'` 失败 | 编译器支持后重跑 `verify_spark_settings.py --mode a2r-independent/a2r-rq` |
| `auto-os-config-back`（非阻断） | `lib.rs:586-604` 进程内桥接透传 `backup_ok`/`backup_error`；`core.rs:151, 183` 动态化 `.bak` 提示；清理 `core.rs:83` 未使用 `write_file_module`；隔离 3 项直读 `~/.config/autoos/` 的 Rust 单测 | 后续独立 PR |
| `auto-os` / B08 | 当前 `DEFAULT_REGISTRY_ATOM` 无内置网络/音频/电源/IME 模块 | 模块接入后增量复验 |

## 4. 清理与约束

- 未推送远端，未修改 `auto-os/apps/*` 指针，临时拷入 `auto-os-config-back/target/` 已清理。
- 仓外材料 `/home/zpm/autostack/plan-artifacts/plan-017/auto-os-config` 已按策略删除并登记 SHA-256 至 `/home/zpm/autostack/plan-artifacts/.retention/policy.json`。
