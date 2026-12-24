# spark-settings-persistence — Spark 设置中心装载、双根隔离、持久化与故障恢复

状态：current-state（PLAN-019 · M3.5 S5b C07 窗内持久化、故障恢复与 PTY 实测沉淀；PLAN-020 · 新用户默认回落）。日期：2026-12-24。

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
- **无 `Content-Type` JSON 请求兼容（PLAN-019 修复）**：`auto-os-config-back/src/main.rs::parse_json_body` 对 `put_config`、`action_list_dir`、`create_entity`、`put_entity` 使用原始 `Bytes` + `serde_json::from_slice`，兼容省略 `Content-Type: application/json` 的 `auto-lang` VM `http.put` 请求（返回 HTTP 200），同时对畸形 JSON 保持返回 HTTP 400。
- **窗内错误横幅与重试（PLAN-019 修复）**：`desktop_store.at` 新增 `Reload` 消息；`desktop_page.at` 在 `desk_loading == false && desk_error != ""` 时展示红框错误横幅与「重试加载」按钮并保留页签/控件可见，支持拒写、断服与损坏恢复后窗内重试。
- **A2R Store 连线与侧栏 `slug` 别名（PLAN-019 修复）**：`app.at` 显式引入 `use desktop_store: DesktopCfg` 并在 `.Init` 调用 `DesktopCfg.Init("desktop")`，避免 A2R 发射器将 `DesktopPage.store` 与 `Modules.desktop_store` 隔离；`modules_store.at` 与 `sidebar.at` 为 `members`/`grps`/`sa` 增加 `slug` 别名，规避 `auto-ui` `rust.rs:15312` 将 `"id"` 强转为 `i32` `0`。
- **AutoTerm 缺库可辨识拒绝（PLAN-019 修复）**：`autoterm_store.at` 在 `.Open` 遇到 `termSpawn <= 0` 时写入 `.term_status = "error: engine unavailable"`，不产生子 shell 进程，恢复核心库副本后重开成功。

### 新用户默认回落（PLAN-020）

- **缺文件回落到内嵌模板**：`auto-os-config-back/src/defaults.rs::default_source` 为五个基线单文件模块（`desktop`、`autoterm`、`ai-daemon`、`ai-client`、`auto-musk`）各内嵌一份只含合法根节点的空体（`defaults/*.at`）；`core.rs::read_file_module_at` 仅在 `ErrorKind::NotFound` 且模板命中时返回模板内容，权限等其它读错误原样报出。模板取空体而非开发机现值，不带个人路径、主题或供应商密钥，桌面宿主对缺省值的既有解释不变。
- **来源标明**：`GET /api/config/:id` 的内容来自模板时 `meta.default` 为 `true`，读盘文件时不加该字段；回落读不落盘。
- **首存建目录**：`write_file_module_inner` 在落盘前 `create_dir_all(parent)`，新用户首次保存即建立 `~/.config/autoos/apps/<app>/config.at`；复读为写入值且无 `meta.default`。
- **不回落的范围**：集合模块缺目录仍返回空集；未登记模板的 drop-in 单文件模块缺文件仍报读错误。
- **连带行为变化（均良性）**：`delete_block_json` 缺文件时 404 文案由 `could not read` 变为 `child block '<x>' not found` 且无写副作用；`enum_self_*` 缺文件返回空清单；`test_daemon_proxy` 缺 `ai-daemon.at` 报 `provider '' not found in config`。全仓无依赖「缺文件 404」的消费方。

## 3. 已验证能力与边界/阻断

| 维度 | 状态 | 依据 / 移交 |
|---|---|---|
| `ace_acceptance.py`（Spark 私有 Xvfb） | **4/4 PASS**（`16.018s` / wall `16.06s`） | 隔离配置读写与重开、主题/策略持久化、4×HTTP 400 及非法 UI 动作保原字节、`VM_SESSION_FATAL` 拒绝与守护进程退出 |
| `verify_spark_settings.py --mode backend-only` | **PASS**（wall `0.69s`） | ELF64 AArch64 + `auto_backend_register`、9 模块去重、双根隔离、重启保 `custom_keep`、4×HTTP 400、同 UID `0o555`、并发合并、损坏恢复、`.bak` 失败分离、daemon `[-15, -15]` 及 `SO_REUSEADDR` 端口释放 |
| `av-independent`（行 139 对照，PLAN-019） | **PASS**（`165.547s`，`wgpu_retries: 0`） | `AUTO_UI_SCRIPT` + `AUTO_UI_EVIDENCE_PATH` + `AUTOOS_BACK_BRIDGE=0` 完成 V-02/V-03/V-04：双根哈希隔离、重开读回、4×400/0o555/损坏/断服恢复、真实 PTY（`stty 24 80 -> 30 100`）、两轮 distinct PID 回收、缺库拒绝与恢复 |
| `av-rq`（行 141，PLAN-019） | **PASS**（`188.941s`，`wgpu_retries: 0`） | 真实 `rqhost` 窗 + `AUTOOS_BACK_BRIDGE=0` + X11 XTest 完成 V-02/V-03/V-04（`adopted: true`、`listener_gone: true`、`port_released: true`）；`rqhost.rs:99-102` 丢弃 `Named::Space` 文本，RQ PTY 使用 `SHELL=/bin/bash` 与无空格花括号命令 |
| `a2r-independent`（行 143，PLAN-019） | **PASS**（`30.604s`，`wgpu_retries: 0`） | 真实 A2R 独立窗（`elf_sha256: 0a3182eb…`）+ 实时 AutoUI MCP + XTest 侧栏完成 V-02/V-03/V-04（`port_released: true`），全项核验 `libautoterm_core.so`（`0a3a2334…`）映射与回收 |
| `a2r-rq`（行 145，PLAN-019） | **PASS**（`76.213s`，`wgpu_retries: 0`） | 真实 A2R `rqhost` 窗 + X11 XTest 完成 V-02/V-03/V-04（`adopted: true`、`listener_gone: true`、`port_released: true`），截图确认红框错误横幅/清除、真实 bash PTY 与 `error: engine unavailable` |
| `test_verify_spark_settings.py`（PLAN-019 校验器单测） | **9/9 PASS**（`0.000s` / wall `0.06s`） | 拦截仅改内存、错根重开、跨根污染、未探针只读、缺库误过/错库摘要、未 resize/未 reap/复用 PID、仅 `client_healthy`、非 UI 触发（单例均 `<= 10.000s`） |
| B08 系统模块盘点 | **无内置网络/音频/电源/IME** | `DEFAULT_REGISTRY_ATOM` 仅 9 个内置模块：`desktop`、`autoterm`、`ai-daemon`、`ai-client`、`auto-musk`、`roles`、`skills`、`modes`、`musk-harness-roles` |
| Rust 单测（`cargo test --offline --lib`） | **37 PASS / 5 FAIL（既有环境依赖）** | 3 项直读真实 `~/.config/autoos/` 未隔离（`roles_list_get_put_roundtrip`、`config_get_put_roundtrip`、`put_creates_bak`）；2 项依赖 Windows `system_info_json()`（`system_info_dashboard_fields`、`system_info_fields_present_and_typed`） |
| 既有非阻断跨仓观察（PLAN-019 记录） | **记录待上游收口** | `auto-ui` `rust.rs:15312`（`"id"` 强转 `i32`）、`auto-ui` `rqhost.rs:99-102`（`Named::Space` 丢文本）、`auto-lang` VM `http.put`（缺 `Content-Type`）、`desktop_store.at:26-28`（`accent` 镜像不回读 `loadAccent()`）、`autoterm_page.at` 暗色对比度 |
| 空盘安装新用户读写（`d06-r05`，PLAN-020） | **PASS**（OS-109 C07-A 重验） | 五模块 GET 200 且 `default: true`；普通用户保存主题成功、切页编辑合并保留原字段、重开与重启后文件与接口读回一致，非法值仍 400；strace 留档无 `Content-Type` 的 PUT → 200。遗留主题高亮复读为 auto-os 债务 `OS109-CONFIG-THEME-READBACK`（open） |

### 三种目标模式实测与 PTY 消费路径（PLAN-019）

- **读写与重开链路**：窗口（AV-RQ/A2R-RQ XTest 或 A2R 独立窗 MCP）→ `desktop_page.at` → `desktop_store.at` → `auto/src/back/api.at`（AV 经 `AUTOOS_BACK_BRIDGE=0`、A2R 经 HTTP `AUTOOS_DAEMON`）→ `auto-os-config-back-server`（`/api/config/desktop`）→ `<config_root>/apps/desktop/config.at` + `autoos-ui.json` → 关闭应用与服务 → 同根重启读回验证。四模式均证实 `root_a`（`4515d6b1…` → `bbbc0e8f…`，最终 `ad497cc7…`，保 `custom_keep: "preserve-root-a"`）与 `root_b`（恒 `aaa222c3…`）严格隔离，且 `autoos-ui.json` 落盘 `{"mode":"light","accent":"coral"}`。
- **PTY 消费路径**：侧栏点击 `AutoTerm` → `autoterm_page.at` → `autoterm_store.at`（`Open`/`Send`/`ResizeToggle`/`Close`）→ `termSpawn`/`termWriteLine`/`termResize`/`termFree` → `/proc/<pid>/maps` 映射 `libautoterm_core.so`（`auto-term@c6aeaaf`，SHA-256 `0a3a233402a1e2f1f81a8dc6ec507937b8b7e79e55a4facc1c0679a512dd4ad5`）→ `/dev/pts/2` 真实子 shell。四模式均完成 `24 80` → `30 100` resize、关窗/Close 回收、重开不同 PID 并二次回收及隔离副本缺库拒绝与恢复。

## 4. 相关

[配置概览](00-overview.md) · [计划 017](../plans/archive/017-m35-spark-settings.md) · [交付报告 017](../reports/plan-017.md) · [独立复审 017](../reviews/plan-017.md) · [计划 018](../plans/archive/018-m3-settings-persistence-and-pty.md) · [交付报告 018](../reports/plan-018.md) · [独立复审 018](../reviews/plan-018.md) · [计划 019](../plans/archive/019-m35-spark-window-settings-pty.md) · [交付报告 019](../reports/plan-019.md) · [独立复审 019](../reviews/plan-019.md) · [计划 020](../plans/archive/020-fresh-user-config-defaults.md) · [交付报告 020](../reports/plan-020.md) · [独立复审 020](../reviews/plan-020.md)
