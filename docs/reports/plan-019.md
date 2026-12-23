# PLAN-019 · 交付报告（M3.5 S5b · 设置中心三种窗口持久化、故障恢复与 PTY）

- **计划**：[019-m35-spark-window-settings-pty.md](../plans/archive/019-m35-spark-window-settings-pty.md)（r1）
- **独立终审**：[docs/reviews/plan-019.md](../reviews/plan-019.md)（结论：`pass`，0 项阻断，9 项非阻断观察）
- **规范沉淀**：[docs/specs/spark-settings-persistence.md](../specs/spark-settings-persistence.md)（SD-01；未改动 `specs.json`）
- **交付日期**：2026-12-23
- **仓库 / 分支**：`/home/zpm/autostack/auto-os-config` · `main`（无远端推送）
- **基线提交**：`d18d4f8d506a4ad93caa3d0d743d737a3a228133`
- **实施提交**：
  - `ff6a0b2`：`fix(settings,pty): add reload error banner, A2R store wiring, slug alias, and lenient JSON body parsing (PLAN-019)`
  - `edcef24`：`test(spark): add in-window V-02/V-03/V-04 verifier and validator unit tests (PLAN-019)`（冻结矩阵受测 HEAD）
  - `f603fb1`：`docs(plan-019): record T-01..T-04 execution_done receipt and final matrix`

---

## 1. 交付范围与目标行结果

承接 M3.5 S5b `os-config` 第 **141（`av-rq`）**、**143（`a2r-independent`）**、**145（`a2r-rq`）** 行，并以第 **139（`av-independent`）** 行及 `backend-only` 为对照，全部在私有 `Xvfb :119`（`1600x1000x24`）及完全隔离的 `HOME`/XDG/`AUTOOS_CONFIG_ROOT`/端口/Unix socket 下完成真实窗内修改、重启读回、四类故障恢复与真实 AutoTerm PTY 消费、回收和缺库拒绝验证。

| 矩阵行 | 模式 | 结论 | 关键证据 | `elapsed_ms` | `wgpu_retries` | 资源回收 |
| --- | --- | --- | --- | --- | --- | --- |
| 对照 | `backend-only` | **PASS** | 双根隔离、9 模块去重、4×HTTP 400、0o555、并发合并、损坏恢复、`.bak` 分离 | `690`（wall `0.69s`） | n/a | `port_released=true` |
| 139 对照 | `av-independent` | **PASS** | `AUTO_UI_SCRIPT` + `AUTO_UI_EVIDENCE_PATH` + `AUTOOS_BACK_BRIDGE=0`；PTY PID `3927208 -> 3928136` | `165546.6` | `0` | `port_released=true` |
| 141 目标 | `av-rq` | **PASS** | 真实 `rqhost` + `AUTOOS_BACK_BRIDGE=0` + XTest；PTY PID `3935197 -> 3937359` | `188940.8` | `0` | `adopted=true`, `listener_gone=true`, `port_released=true` |
| 143 目标 | `a2r-independent` | **PASS** | 真实 A2R 窗 + 实时 MCP + XTest 侧栏；PTY PID `3953906 -> 3954007` | `30604.1` | `0` | `port_released=true` |
| 145 目标 | `a2r-rq` | **PASS** | 真实 A2R `rqhost` + XTest；PTY PID `3964518 -> 3964651` | `76213.2` | `0` | `adopted=true`, `listener_gone=true`, `port_released=true` |

四模式共同核验：
- **V-02**：`root_a` `config.at` 哈希 `4515d6b1…` → `bbbc0e8f…`（最终 `ad497cc7…`），保留 `custom_keep: "preserve-root-a"`；`root_b` 恒为 `aaa222c3…`；`autoos-ui.json` = `{"mode":"light","accent":"coral"}`；重开读回与并发无重叠字段合并均通过。
- **V-03**：非法值 4×HTTP 400 + UI `Invalid theme mode`；同 UID `0o555` 内核拒写探针 `ro_write_denied_tested=true`；独立损坏根 C；断服与重启；均保全原字节、无静默换根、可见红框错误横幅并经「重试加载」恢复保存。
- **V-04**：`/proc/<pid>/maps` 映射 `libautoterm_core.so`（`0a3a2334…`）；`/dev/pts/2` 真实子 shell 唯一标记回显、`stty 24 80 -> 30 100`、关闭回收、重开不同 PID 二次回收、移除隔离副本缺库拒绝（无子进程，`[term-engine] libautoterm_core.so 未找到` 且界面显示 `error: engine unavailable`）及恢复。

---

## 2. 本仓修复与非阻断上游记录

### 本仓已落地修复（`ff6a0b2`，零兄弟仓修改，零 `Cargo.lock` 改动）

1. **`auto/src/front/desktop_store.at` & `desktop_page.at`**：新增 `Reload` 消息与红框错误横幅（含「重试加载」按钮），保持页签与控件可见，支持故障恢复后窗内重试。
2. **`auto/src/front/autoterm_store.at`**：`.Open` 在 `termSpawn <= 0` 时写入 `.term_status = "error: engine unavailable"`。
3. **Bug #1（`auto/src/front/app.at`）**：增加 `use desktop_store: DesktopCfg` 与 `DesktopCfg.Init("desktop")`，修复 A2R 发射器下 `DesktopPage.store` 与 `Modules.desktop_store` 实例分离。
4. **Bug #2（`auto/src/front/modules_store.at` & `sidebar.at`）**：为 `members`/`grps`/`sa` 增补 `slug` 别名并在 `sidebar.at` 使用 `slug`，规避 `auto-ui` `rust.rs:15312` 将 `"id"` 强转为 `i32` `0` 的缺陷。
5. **Bug #3（`auto-os-config-back/src/main.rs`）**：将 Axum `ExtractJson` 替换为原始 `Bytes` + `parse_json_body`（合法无 `Content-Type` JSON 返回 HTTP 200，畸形 JSON 返回 HTTP 400），并清理未用 `put` 导入。

### 非阻断观察与上游跟进项

- **上游 `auto-ui` `crates/auto-ui-compiler/src/ui_gen/rust.rs:15312`**：`value_field_access` 将 `"id"`/`*_id` 强转为 `i32` `0`（本仓已用 `slug` 别名规避）。
- **上游 `auto-ui` `crates/auto-ui-runtime/src/ui/desktop_protocol/rqhost.rs:99-102`**：`Named::Space` 映射为 `VK_SPACE` 而丢弃文本（本仓 RQ PTY 测试以 `SHELL=/bin/bash` 与无空格花括号命令规避）。
- **上游 `auto-lang` VM `http.put`**：省略 `Content-Type: application/json` 请求头（本仓服务端已用 `parse_json_body` 兼容）。
- **`desktop_store.at:26-28`**：`DesktopCfg.accent` 为 v1 镜像字段（默认 `"indigo"`，`Init` 不调用 `loadAccent()`），虽 `autoos-ui.json` 与 `Theme.accent_color` 确已持久化 `"coral"`，但 `av-rq`/`a2r-rq` 重开帧 `主色调` 选中环落在 Indigo；可后续单开小修回读同步。
- **`autoterm_page.at` 暗色对比度**：`New Session`/`Interrupt`/`Resize` 按钮呈白底白字，状态栏左侧 `AutoTerm` 标题在暗色背景下呈深色低对比文本。
- **`verify_spark_settings.py:1909`**：缺库断言 `ml_log_err or status_diff_px > 40` 实测两者同时成立，后续可收紧为 `and`。
- **`cargo test --lib` 既有环境依赖**：37 pass / 5 既有开发机失败（`~/.config/autoos/ai-daemon.at`、`memory_total_mb`/drive、`roles`）。

---

## 3. 冻结产物摘要（`edcef24`）

| 构件 | SHA-256 |
| --- | --- |
| `auto-os-config-back-server` | `7b5b4a8934a392f060b41ed50663997b9d8ad400b6d30a518a30b4861d234afd` |
| `libauto_os_config_back.so` | `11bbfe873ad47284975b0ce6190d06dff57d7ec7d8f4638b3063a331c537869b` |
| `auto-ui-tool` | `efa63d6dc3f0ea121613336e4652c25be041951d138d2538496582d8609d958c` |
| `emit-aunix-a2r-app` | `7fa751babc3700c3cd7f09a4486caf8e346a4ce75e6600e036365f10cc939188` |
| `auto` | `94d0bbc0da8cd28759a4faa857d98d8f1b2e90b367cee6591513e289c766e39c` |
| `libautoterm_core.so` (`auto-term@c6aeaaf`) | `0a3a233402a1e2f1f81a8dc6ec507937b8b7e79e55a4facc1c0679a512dd4ad5` |
| A2R `source_sha256` | `fd847522455bafad9284a0c731bd541497f05ad576ccdd642a88f24638c6cfa9` |
| A2R `elf_sha256` | `0a3182eb4cc983f5459acb9869354f41340f50304748c839f7a570516aab1a99` |
| A2R `manifest_sha256` | `1d80cdfba5b02526373bfe90951a9cce71b5eac91117cc450997a9d730868fe4` |

观察到的兄弟仓 HEAD：`auto-os@49e460b`、`auto-lang@59b4e8259`、`auto-ui@5245b313`、`auto-term@c6aeaaf`、`auto-man@e9602e06b975`（PLAN-019 未修改任何兄弟仓）。

---

## 4. 测试与耗时汇总

| 测试模块 / 轮次 | 结果 | 数量 | runner 耗时 | wall 耗时 | 备注 |
| --- | --- | --- | --- | --- | --- |
| `tests/test_verify_spark_settings.py`（`final/`） | PASS | 9/9 | `0.000s` | `0.06s` | 无隐式编译，debug/in-memory |
| `tests/test_verify_spark_settings.py`（终审独立重跑） | PASS | 9/9 | `0.000363s` | `0.000363s` | 单例 `0.000011s`–`0.000077s`（均 `<= 10.000s`） |
| `tests/ace_acceptance.py -v`（`final/`） | PASS | 4/4 | `16.018s` | `16.06s` | 私有 Xvfb，prebuilt env |
| `verify_spark_settings.py --mode backend-only`（`final/`） | PASS | 全项 | n/a | `0.69s` | 终审独立重跑 `0.705s` |
| `verify_spark_settings.py --mode av-independent`（`final/`） | PASS | 行 139 | `165.547s` | ~`166s` | `wgpu_retries: 0` |
| `verify_spark_settings.py --mode av-rq`（`final/`） | PASS | 行 141 | `188.941s` | ~`189s` | `wgpu_retries: 0` |
| `verify_spark_settings.py --mode a2r-independent`（`final/`） | PASS | 行 143 | `30.604s` | ~`31s` | `wgpu_retries: 0` |
| `verify_spark_settings.py --mode a2r-rq`（`final/`） | PASS | 行 145 | `76.213s` | ~`76s` | `wgpu_retries: 0` |
| 终审负例校验器变体 + `parse_json_body` 实时 HTTP 探针 | PASS | 4/4 + 2/2 | `<0.5s` | `<0.5s` | 见复审 §3 |

---

## 5. 交接与清理

- **路线交接**：将 `os-config` 第 141、143、145 行实测结果、双根哈希隔离、服务/窗口归属与 `libautoterm_core.so` PTY 消费证据交接 [OS-111](../../../auto-os/docs/plans/111-m35-aunix-arm64-first-apps.md) 与 `1420`；安装态 C07-A 由 `OS-108`/`OS-109` 接收。本案未并发修改联合排期文档；Windows/x86-64 与 Aunix/x86-64 均由 Win 集中验收。
- **清理状态**：本报告提交后将按仓规执行零符号链接检查并删除 `/home/zpm/autostack/plan-artifacts/plan-019`，同时在 `/home/zpm/autostack/plan-artifacts/.retention/policy.json` 登记 `deleted` 条目并补交最终 `cleaned` 回执提交。
