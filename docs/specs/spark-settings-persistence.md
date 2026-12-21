# spark-settings-persistence — Spark 设置中心装载、双根隔离、持久化与故障恢复

状态：current-state（OS-017 / PLAN-018 · M3.5 S5b C07 实测沉淀）。日期：2026-12-21。

## 职责与边界

在 [00-overview](00-overview.md) 之上记录 Spark ARM64 Linux 上 `auto-os-config` 的外部后端装载、配置根隔离、桌面/主题双文件持久化、错误分离恢复、B08 内置模块清单及跨仓阻断。

## 1. 后端装载与双根隔离

- **进程内桥接（AV merged）**：`auto/pac.at` 声明 `back: { project: "../auto-os-config-back" }`。`auto-ui-tool` 按 `<backend_dir>/target/{debug,release}/libauto_os_config_back.so` 装载（设 `AUTO_UI_AUTO_BUILD_BACK=0` 禁止隐式重建），调用 `auto_backend_register` 将 API 注入宿主桥（零 TCP）。
- **独立 HTTP 服务（`auto-os-config-back-server`）**：通过 `AUTOOS_BACK_PORT` 绑定回环端口，供 HTTP 验证与外部调用；`AUTOOS_DAEMON` 指向 `http://127.0.0.1:<port>`。
- **配置根优先级**：`config_root.rs` 按 `AUTOOS_CONFIG_ROOT` > `USERPROFILE/.config/autoos` > `HOME/.config/autoos` 解析。测试须清除继承 `USERPROFILE`/`AUTOOS_DAEMON` 并隔离 `HOME` 与 `XDG_DATA_HOME`（`theme_preferences.rs::state_path` 无 `AUTOOS_UI_STATE_PATH` 时回落 XDG 数据目录）。
- **Linux `rqhost` 套接字长度约束**：Linux `AF_UNIX` `sockaddr_un.sun_path` 上限为 107 字符（含 NUL 共 108 字节）。`rqhost` 的 per-app 套接字路径 `<XDG_RUNTIME_DIR>/autoos-rq/<endpoint>-app-N.sock` 超出 107 字节会导致 `serve_adopt_once` 静默关连、客户端报 `rqhost 采纳失败: Eof`；隔离测试须使用短 `XDG_RUNTIME_DIR` 与短 endpoint（如 `rq17`）。

## 2. 持久化、校验与恢复语义

- **桌面配置与主题偏好分离**：桌面字段（`dock_position`、`transparency`、`dark_theme`、`theme_family`、`theme_mode`）落盘 `<config_root>/apps/desktop/config.at`；UI 偏好（`mode`、`accent`）落盘 `autoos-ui.json`。两者无跨文件事务，须分别校验字节与重启回读。
- **无关字段保留与锁内合并**：`put_config_json` 在锁内保留未触及字段（实测 `custom_keep: "preserve-me"`）；双并发写者修改互不重叠字段时均成功且结果合并完整。
- **非法值拒绝**：`PUT /api/config/desktop` 对非法 `dock_position`/`transparency`/`theme_family`/`theme_mode` 均返回 HTTP 400 且原文件字节不变；UI `PickTheme("bogus")` 置 `st_desk_error="Invalid theme mode"` 且不污染桌面/偏好文件。
- **拒写与损坏恢复**：同 UID `0o555` 目录拒写与损坏语法（`desktop { broken`）均拒绝覆写/误读，恢复权限或有效内容后可再次读写。
- **备份失败与主提交分离（OS-017 修复）**：`auto-os-config-back/src/core.rs::write_file_module_inner` 返回 `Option<String>`，响应字段区分 `backup_ok` / `backup_error` 与主文件原子提交 `ok: true`（例如 `.bak` 不可写但主文件可写时返回 `ok: true, backup_ok: false, backup_error: ...`）。

## 3. 已验证能力与边界/阻断

| 维度 | 状态 | 依据 / 移交 |
|---|---|---|
| `ace_acceptance.py`（Spark X11 解锁） | **4/4 PASS**（`25.735s`） | 隔离配置读写与重开、主题/策略持久化、4×HTTP 400 及非法 UI 动作保原字节、`VM_SESSION_FATAL` 拒绝与守护进程退出 |
| `verify_spark_settings.py --mode backend-only` | **PASS** | ELF64 AArch64 + `auto_backend_register`、9 模块去重、双根隔离、重启保 `custom_keep`、4×HTTP 400、同 UID `0o555`、并发合并、损坏恢复、`.bak` 失败分离、daemon `[-15, -15]` 及 `SO_REUSEADDR` 端口释放 |
| `av-independent` / `av-rq`（Spark X11 解锁） | **PASS** | `av-independent`（`windows=["0x6000004"]`、`daemon_rc=-15`、`port_released=true`）；`av-rq`（`endpoint="rq17"`、`windows=["0x6000004"]`、`adopted=true`、`listener_gone=true`、`port_released=true`） |
| B08 系统模块盘点 | **无内置网络/音频/电源/IME** | `DEFAULT_REGISTRY_ATOM` 仅 9 个内置模块：`desktop`、`autoterm`、`ai-daemon`、`ai-client`、`auto-musk`、`roles`、`skills`、`modes`、`musk-harness-roles` |
| Rust 单测（`cargo test --offline --locked --lib`） | **37 PASS / 5 FAIL（既有环境依赖）** | 3 项直读真实 `~/.config/autoos/` 未隔离（`roles_list_get_put_roundtrip`、`config_get_put_roundtrip`、`put_creates_bak`）；2 项依赖 Windows `system_info_json()`（`system_info_dashboard_fields`、`system_info_fields_present_and_typed`） |
| A2R `spark-arm64-dev` 打包与真窗（PLAN-018） | **PASS（5/5 模式 + V-04）** | `emit-aunix-a2r-app`（`auto-ui@b77bc55c`）发射并离线构建 `ELF64 AArch64`（`elf_sha256: 9ce3b1a0…`、`manifest_sha256: 3ba1c08c…`）；补齐 `desktop_page.at`/`theme_picker.at` 22 处 `onclick` 后，`a2r-independent`/`a2r-rq` 在私有 `Xvfb :23` 均 `pass`（`client_healthy: true`、`adopted: true`、`listener_gone: true`、`port_released: true`，0 panic） |

## 4. 相关

[配置概览](00-overview.md) · [计划 017](../plans/archive/017-m35-spark-settings.md) · [交付报告](../reports/plan-017.md) · [独立复审 017](../reviews/plan-017.md) · [计划 018](../plans/archive/018-m3-settings-persistence-and-pty.md) · [交付报告 018](../reports/plan-018.md) · [独立复审 018](../reviews/plan-018.md)
