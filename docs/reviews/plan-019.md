# PLAN-019 — 独立终审记录（T-05 / AC-04）

- **计划**：[PLAN-019](../plans/archive/019-m35-spark-window-settings-pty.md) r1（M3.5 S5b · 设置中心三种窗口持久化、故障恢复与 PTY）
- **review_scope**：`final`
- **评审者与限制**：独立终审 Subagent（未参与 `ff6a0b2`/`edcef24` 实施；只读核验冻结回执与截图，独立重跑单测、`backend-only`、负例校验器变体、SHA-256、`emit-aunix-a2r-app verify` 与 `parse_json_body` 实时 HTTP 探针；未修改产品代码、未修改 Plan 正文、未提交 Git）
- **仓库 / 分支 / 工作区**：`/home/zpm/autostack/auto-os-config` · `main`
- **基线提交（base）**：`d18d4f8d506a4ad93caa3d0d743d737a3a228133`
- **受审实施提交（`reviewed_commit`）**：`edcef243ed4797bb2ef1382f7a5c8c51049ac8d3`（含产品修复 `ff6a0b26f1444fd201ea1aa12eabee3950f85db6`、测试与校验器 `edcef243ed4797bb2ef1382f7a5c8c51049ac8d3`）
- **当前 HEAD（纯文档回执提交）**：`f603fb106621769d5aac1ec96826c2d2b599d1a9`（仅更新 `docs/plans/019-m35-spark-window-settings-pty.md` §9，与 `final/logs/head.txt` = `edcef243ed4797bb2ef1382f7a5c8c51049ac8d3` 一致）
- **冻结产物目录（`$P_FINAL`）**：`/home/zpm/autostack/plan-artifacts/plan-019/auto-os-config/final`
- **批准语义基准**：`PLAN-019` r1（`d18d4f8` §1–8，AC-01–AC-05，SD-01）
- **采用依赖 / 锁文件**：`auto-os-config-back/Cargo.lock` 零改动；`auto-term@c6aeaaf`（`libautoterm_core.so`）、`auto-ui@5245b313`、`auto-lang@59b4e8259`、`auto-os@49e460b`（注：`auto-ui`、`auto-lang`、`auto-os` 工作区存在其他并行工作带来的既有未提交修改，PLAN-019 自身未改动任何兄弟仓）
- **结论**：**`pass`**（**0 项阻断发现**，9 项非阻断观察）

---

## 1. 差异与边界核查

`git diff --stat d18d4f8..edcef24` 仅涉及 9 个文件（`auto-os-config-back/src/main.rs`、`auto/src/front/{app.at,autoterm_store.at,desktop_page.at,desktop_store.at,modules_store.at,sidebar.at}`、`tests/{verify_spark_settings.py,test_verify_spark_settings.py}`），`edcef24..f603fb1` 仅更新 `docs/plans/019-m35-spark-window-settings-pty.md`。

- **`auto-os-config-back/src/main.rs`**：将 `put_config`、`action_list_dir`、`create_entity`、`put_entity` 的 Axum `ExtractJson` 替换为 `Bytes` + `parse_json_body`（合法无 `Content-Type` JSON 返回 HTTP 200，畸形 JSON 返回 HTTP 400），并移除未用 `put` 导入。
- **`auto/src/front/app.at`**：新增 `use desktop_store: DesktopCfg` 与 `DesktopCfg.Init("desktop")`，修复 A2R 发射器下 `DesktopPage.store` 与 `Modules.desktop_store` 实例分离。
- **`auto/src/front/desktop_store.at` & `desktop_page.at`**：新增 `Reload` 消息与红框错误横幅（含「重试加载」按钮），加载完成但 `desk_error != ""` 时保持页签与控件可见，支持故障恢复后窗内重试。
- **`auto/src/front/autoterm_store.at`**：`.Open` 在 `termSpawn <= 0` 时写入 `.term_status = "error: engine unavailable"`。
- **`auto/src/front/modules_store.at` & `sidebar.at`**：为 `members`/`grps`/`sa` 增补 `slug` 别名并在 `sidebar.at` 使用 `slug`，规避上游 `auto-ui` `rust.rs:15312` 将 `"id"` 强转为 `i32` `0` 的问题。
- **`tests/verify_spark_settings.py` & `tests/test_verify_spark_settings.py`**：补齐 4 个窗口模式的真实业务驱动与纯校验函数 `validate_{settings_roundtrip,fault_recovery,pty_business,window_cell}`。经全文检索，无任何 `cargo`/`rustc`/`ensure_built`/`rebuild` 隐式构建调用；第 948 行出现的 `"--release"` 为 `emit-aunix-a2r-app verify --release <a2r-release.json>` 参数，非 Cargo release profile。

---

## 2. 验收标准与 §6 逐项核查（AC-01～AC-04 / V-01～V-04）

| 准则 / 验证项 | 核查依据与结果 | 结论 |
| --- | --- | --- |
| **AC-01 / V-01, V-02**（窗内写入、双根隔离、重开读回） | 冻结回执 `verify-{av-independent,av-rq,a2r-independent,a2r-rq}.json` 均 `status: "pass"`，`wgpu_retries: 0`；均记录 `ui_triggered: true`、`disk_changed: true`（`root_a` SHA `4515d6b1…` -> `bbbc0e8f…`）、`root_b` 前后哈希恒定 `aaa222c3…`、`custom_keep: "preserve-root-a"`、`theme_store_persisted: true`（磁盘 `autoos-ui.json` 全为 `{"mode":"light","accent":"coral"}`）、`reopen_root == root_a`、`reopen_disk_sha256 == after_root_a_sha256`、`reopen_ui_matches_expected: true`、`concurrent_disjoint_merge: "pass"`；独立核对 `final/mode-*/root_a/apps/desktop/config.at`（`ad497cc7…`）均含 `dock_position: "top"`、`dark_theme: false`、`transparency: "off"`、`theme_family: "Solarized"`、`theme_mode: "light"`、`custom_keep: "preserve-root-a"`，`root_b` 全保持 `aaa222c3…`。`ace_acceptance.log` 4/4 PASS（`16.018s` / wall `16.06s`）。 | PASS |
| **AC-02 / V-03**（非法值、拒写、损坏、断服与恢复） | 全部 4 窗口模式与 `backend-only` 均记录 `http_400_statuses: [400, 400, 400, 400]`、`readonly_dir.ro_write_denied_tested: true`、`corrupt_file.isolated_root: true`、`no_root_fallback: true`、`original_bytes_preserved: true`、`visible_error: true`、`recovered_save_ok: true`；`mode-{av-rq,a2r-rq}/shots/` 直观确认红框 `Save failed`/`Failed to load config` + `重试加载` 按钮与恢复后横幅清除。 | PASS |
| **AC-03 / V-04**（真实 PTY 消费、缺库拒绝、重开与回收） | 全部 4 窗口模式均记录 `ui_triggered: true`、`lib_mapped: true`、`mapped_lib_sha256 == expected_lib_sha256 == 0a3a2334…`（`auto-term@c6aeaaf`）、`stty_initial: "24 80"`、`stty_resized: "30 100"`、`shell_pid_2 != shell_pid_1`、`shell_pid_1_reaped: true`、`shell_pid_2_reaped: true`、`missing_lib_rejected: true`、`missing_lib_spawned_child: false`、`missing_lib_recovered: true`。独立核对磁盘证据文件（`p1`/`p2`/`s1`/`s2`/`pr` 及对应 independent 文件）均含唯一标记、`24 80`、`30 100` 与 `RECOVERED`；全部 `v04-missing/client.log` 均含 `[term-engine] libautoterm_core.so 未找到`。`rqhost.log` 确认 `adopt` 与 `first frame`。 | PASS |
| **AC-04**（防假通过、负例、资源回收、无残留） | `validate_window_cell` 拒绝仅 `client_healthy: true` 而不含业务证据的记录，拒绝内存态假改写、错根重开、跨根污染、未探针只读、库摘要不匹配、未 resize、未回收/复用 PID 与非 UI 触发。全部 `*.log` 零 `panicked at`；独立复核零残留进程、零 `r19*` Unix socket。 | PASS |

---

## 3. 本轮独立执行的验证与耗时

| 测试模块 / 实际范围 | 结果与执行/排除数 | 准备/构建 | 发现 | 测试 | 清理 | 总墙钟耗时 |
| --- | --- | --- | --- | --- | --- | --- |
| `sha256sum -c $P_FINAL/logs/sha256sums.txt` | PASS（6/6 匹配） | 未单计（复用冻结 debug 件） | n/a | n/a | n/a | 含于 `41s` 批检 |
| `emit-aunix-a2r-app verify --package-target spark-arm64-dev` | PASS（`arch=aarch64`, `engine=a2r`, `source_sha256=fd847522…`, `elf_sha256=0a3182eb…`） | 复用冻结 `a2r-pkg` | n/a | n/a | n/a | 含于 `41s` 批检 |
| `tests/test_verify_spark_settings.py`（独立带每例计时运行） | PASS（9/9，0 skip/fail） | `0.000s` | 未单计 | `0.000363s` | `0.000s` | `0.000363s` |
| `verify_spark_settings.py --root /tmp/cfg019-rev-check --mode backend-only` | PASS（9 模块去重、4×400、0o555、并发合并、损坏恢复、`.bak` 分离、`daemon_exit_codes=[-15,-15]`、`port_released=true`） | 复制冻结 debug 双件（无编译） | n/a | `0.705s` | 随 `/tmp/cfg019-rev-check` 删除 | `0.705s` |
| 负例校验器变体（直接调用 `validate_window_cell`） | PASS（4/4 正确拒绝，均返回非空错误列表） | `0.000s` | n/a | `<0.01s` | n/a | `<0.01s` |
| `parse_json_body` 实时 HTTP 探针（隔离临时根） | PASS（畸形 JSON → HTTP `400`；无 `Content-Type` 合法 JSON → HTTP `200`；`daemon_rc=-15`） | 复用冻结 debug daemon | n/a | `<0.5s` | `CLEANED_TMP_REV=yes` | `<0.5s` |
| 复用的冻结窗测证据（`final/logs/verify-*.json`、`ace_acceptance.log`，基线 `edcef24`） | 未在本轮重跑：`ace_acceptance.py` 4/4（`16.018s`）、`av-independent`（`165.547s`）、`av-rq`（`188.941s`）、`a2r-independent`（`30.604s`）、`a2r-rq`（`76.213s`），均 `wgpu_retries=0` | 复用 | n/a | n/a | 已核零残留 | — |

### 新增用例逐例计时（`<= 10.000s` 门禁）

| 新增用例 ID | 校验行为与 oracle | Profile | 本轮实测耗时 | 结果 / `<=10s` 门禁 |
| --- | --- | --- | --- | --- |
| `test_01_valid_cell_passes` | 合法完整窗口记录通过 `validate_window_cell` | Python 3 / in-memory | `0.000077s` | PASS |
| `test_02_rejects_memory_only_mutation` | `disk_changed=False` 且哈希未变被拒绝 | Python 3 / in-memory | `0.000021s` | PASS |
| `test_03_rejects_wrong_root_reopen` | `reopen_root` 或 `reopen_disk_sha256` 错根被拒绝 | Python 3 / in-memory | `0.000017s` | PASS |
| `test_04_rejects_cross_root_contamination` | `root_b` 哈希变更被拒绝 | Python 3 / in-memory | `0.000011s` | PASS |
| `test_05_rejects_readonly_without_kernel_denial_probe` | `ro_write_denied_tested=False` 被拒绝 | Python 3 / in-memory | `0.000013s` | PASS |
| `test_06_rejects_missing_lib_false_pass_and_wrong_lib_sha` | 缺库仍产子进程或 `mapped_lib_sha256` 不符被拒绝 | Python 3 / in-memory | `0.000015s` | PASS |
| `test_07_rejects_unresized_or_unreaped_or_reused_pty` | 未 resize / 未 reap / 复用 `shell_pid_1` 被拒绝 | Python 3 / in-memory | `0.000013s` | PASS |
| `test_08_rejects_client_healthy_alone_without_business_evidence` | 仅 `client_healthy=True` 缺三项业务段被拒绝（>=3 错误） | Python 3 / in-memory | `0.000017s` | PASS |
| `test_09_rejects_non_ui_triggered_records` | `ui_triggered=False`（设置或 PTY）被拒绝 | Python 3 / in-memory | `0.000011s` | PASS |

### 独立负例校验器变体结果

- `NEG_DISK_CHANGED`（`disk_changed=False`）：`(False, ['settings_roundtrip: disk unchanged (memory-only mutation rejected)'])`
- `NEG_LIB_SHA`（`mapped_lib_sha256='0'*64`）：`(False, ['pty_business: mapped_lib_sha256 mismatch'])`
- `NEG_RO_DENIED`（`ro_write_denied_tested=False`）：`(False, ['fault_recovery.readonly_dir: ro_write_denied_tested must be true'])`
- `NEG_HEALTHY_ONLY`（仅 `client_healthy=True`）：`(False, ['settings_roundtrip missing', 'fault_recovery missing', 'pty_business missing'])`

---

## 4. 关键截图人工核查

已逐张目检 `mode-a2r-rq/shots/` 与 `mode-av-rq/shots/` 下的 8 张关键截图（`v02-s1-after.png`、`v02-s2-reopen.png`、`v03-ro-error.png`、`v03-ro-recovered.png`、`v03-corrupt-error.png`、`v03-disc-error.png`、`v04-autoterm-running.png`、`v04-missing-lib.png`）：

- **`v02-s1-after.png`**：两模式均正确高亮 `浅色`、珊瑚色（Coral）主色调圆环与 `高` 透明度。
- **`v02-s2-reopen.png`**：两模式重开均正确回读高亮 `浅色` 与 `高` 透明度；**非阻断视觉观察**：`主色调` 圆环在重开帧落在首枚 Indigo（详见 §5 #6）。
- **`v03-ro-error.png` / `v03-disc-error.png`**：两模式均显示清晰红框 `Save failed` 与 `重试加载` 按钮，下方页签和控件保持可见。
- **`v03-corrupt-error.png`**：两模式均显示清晰红框 `Failed to load config` 与 `重试加载` 按钮，未默默切回默认根。
- **`v03-ro-recovered.png`**：两模式恢复保存后红框错误横幅完全清除，且 `低` 透明度选中生效。
- **`v04-autoterm-running.png`**：两模式均真实渲染 bash PTY 输出（`CFG19_A2R_RQ_5152` / `CFG19_AV_RQ_4899` 及 `{stty,size}>$T/s2`），`running` 状态可见。
- **`v04-missing-lib.png`**：两模式均清晰显示 `error: engine unavailable` 与 `No session — click New Session to spawn a terminal`。
- `mode-av-independent/shots/` 为空且 `mode-a2r-independent/shots/` 不存在，符合二者分别采用 `AUTO_UI_SCRIPT`/`AUTO_UI_EVIDENCE_PATH` 与实时 MCP 断言的设计（非 XTest 截图驱动）。

---

## 5. 发现汇总（阻断：0；非阻断：9）

1. **上游 `auto-ui` `rust.rs:15312`（非阻断，已在 §9 如实记录）**：`value_field_access` 将 `"id"` 强转为 `i32` `0`，本仓以 `slug` 别名规避。
2. **上游 `auto-ui` `rqhost.rs:99-102`（非阻断，已在 §9 如实记录）**：`Named::Space` 未产生文本事件，RQ PTY 测试使用 `SHELL=/bin/bash` 与无空格花括号命令规避。
3. **上游 `auto-lang` VM `http.put`（非阻断，已在 §9 如实记录）**：省略 `Content-Type: application/json`，本仓以 `parse_json_body` 兼容且保留畸形 JSON HTTP 400。
4. **`autoterm_page.at` 暗色模式对比度（非阻断，已在 §9 记录并补充观察）**：`New Session`/`Interrupt`/`Resize` 按钮呈白底白字；截图同时可见状态栏左侧 `AutoTerm` 标题在暗色背景下呈深色低对比文本。
5. **既有 `cargo test --lib` 环境依赖（非阻断，沿用 OS-017/PLAN-018）**：37 pass / 5 既有开发机失败未在本案范围变更。
6. **`desktop_store.at:26-28` `accent` 镜像不回读（非阻断，新补充视觉观察）**：`autoos-ui.json` 与 `Theme.accent_color` 确已持久化 `"coral"`（`a2r-independent` MCP 与四模式 JSON 均证实），但 `DesktopCfg.accent` 为注释已声明的 v1 镜像字段（默认 `"indigo"`，`Init` 不调用 `loadAccent()`），导致 `av-rq`/`a2r-rq` 的 `v02-s2-reopen.png` 中 `主色调` 选中环视觉回到第一枚 Indigo。建议后续单开小修回读同步。
7. **`verify_spark_settings.py:1909` 缺库断言可收紧（非阻断）**：`ml_rejected = (ml_shell is None) and (ml_log_err or status_diff_px > 40)` 使用了 `or`；本轮实测中日志错误与界面 `error: engine unavailable` 均同时成立，后续可改为 `and` 以增强断言严格度。
8. **兄弟仓工作区状态说明（非阻断）**：检查期间 `auto-ui`、`auto-lang`、`auto-os` 存在既有并行未提交修改；确认 PLAN-019 本身未改兄弟仓，亦未触发 `Cargo.lock` 改动。
9. **文档差异归属**：`docs/specs/spark-settings-persistence.md` 仍停留在 `PLAN-018`（2026-12-21），待 T-06 merge 阶段按 SD-01 统一更新。

---

## 6. 规范增量（SD-01）评估与待闭门禁

- **SD-01 评估**：本案交付行为与已批准 `PLAN-019` r1 合同一致，无未授权接口破坏或语义漂移。`docs/specs/spark-settings-persistence.md` §2–3 尚未改写；由 T-06（`merge`）在冻结提交下按三种窗口的真实读写/重开路径、四类故障恢复与 AutoTerm PTY 消费/回收/缺库拒绝实测结果完成更新（保留既有根优先级与原有效值规则）。
- **待闭门禁（`merge` / T-06）**：
  - 更新 `docs/specs/spark-settings-persistence.md` §2–3（SD-01）。
  - 新增 `docs/reports/plan-019.md`，更新 `019-m35-spark-window-settings-pty.md` §8/§9 及归档至 `docs/plans/archive/`。
  - 将第 141、143、145 行实测结果、双根摘要与 PTY 归属交接 OS-111 / 1420，并按仓规清理临时材料。
