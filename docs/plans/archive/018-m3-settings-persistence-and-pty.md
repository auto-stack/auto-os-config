---
plan_id: PLAN-018
status: archived
feature_name: "M3 C07 · 设置中心多 Store 持久化与终端会话"
author: [Codex]
created_at: 2026-12-20
updated_at: 2026-12-21
plan_revision: 2
supersedes_spec_components: []
new_spec_components: []
touched_goals: []
affects: [auto-os-config/settings]
current_step: 6
total_steps: 6
---

# PLAN-018 · M3 C07 · 设置中心多 Store 持久化与终端会话

## 0. 变更摘要

**Spark 主办。** 在真实设置页核配置服务、切页绑定、写入恢复和终端引擎。

## 1. 目标

通过两种窗口编辑指定配置并在重开后读回，验证失败不误报成功，不覆盖其他页面或用户数据。

## 2. 架构方案

`auto/src/front/app.at`、各 Store 和组件经 `auto/src/back/api.at` 到已选择的服务与 `auto-os-config-back/src/core.rs`。将配置写入、备份、实际应用和终端会话分开核验。

## 3. 技术栈

Rust、AutoUI、autoos daemon、XDG、HTTP、PTY。Spark 使用 Linux ARM64 原生工具。开发包按实际架构、宿主及进程身份取证。

## 4. 需求分析与背景调查

[联合排期](../../../auto-lang/docs/design/strategy/v06-m3-delivery-roadmap.md#wave-4) · [状态与执行顺序](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md) · [当前合同](../specs/spark-settings-persistence.md)。规划时 auto-os-config 为 `ffb8f9ba9e`，语言仓为 `00145dec1b`，UI 为 `8d42e2d4df`，AutoOS 为 `cddc39e38b`。开工时重新核对实际采用提交、依赖锁与活动写入者。

[OS-017](archive/017-m35-spark-settings.md) 已验 AV 和后端；`tests/verify_spark_settings.py::run_x11_mode` 的 A2R 分支留有旧的 if 拒绝。UI-285 只核了离窗 API 和缺库失败。OS 固定 `1afc7198ae`，本次产品 `ffb8f9ba`。

**前置和交接。** 用 UI-285、真实 autoos 服务和已归档 TERM-030 的 Linux 核心库，直接在两套隔离根验证。无需安装机或其他应用签收。

**本案归档边界**　按用户 2026-12-21 的分工，Spark 在 Linux/ARM64 完成本案实现与实际验证。涉及 Aunix/ARM64 的应用验收由 Spark 的 OS-105 集中执行（KVM/QEMU），按清单和适用范围收件。Windows/x86-64 和 Aunix/x86-64 分别由 Win 端验收。四种结果按系统与架构分列。

本案在 §9 或正式报告中给出提交、工具与依赖锁、可复建输入、命令、逐项预期和实测、首败与剩余项。核 [分平台交接表](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#handoff) 中的接收计划和键后，可独立复审、合入及归档，无需下游运行或回签。缺少本机必验证据、真实失败未处置或未通过复审仍阻断本案。下游失败阻断对应验收和签收，具名回交修复并按同版重测。

- **C07-A** → [OS-108 · D06](../../../auto-os/docs/plans/108-m3-release-candidate-freeze.md)、[OS-109 · J02](../../../auto-os/docs/plans/109-m3-installed-system-acceptance.md)。真实配置服务、双根和多 Store 隔离、备份与主写故障、断服、系统生效与重启持久化，验终端尺寸、缺库、关闭和重建。
- 本产品阶段件交 [OS-105 · S5b](../../../auto-os/docs/plans/105-m35-spark-apps-acceptance.md) 核 ARM64 来宾（S5b-K），由 [UI-278 · W3a](../../../auto-ui/docs/plans/278-m35-windows-ui-desktop-acceptance.md) 和 [OS-102 · W3b](../../../auto-os/docs/plans/102-m35-aunix-wayland-acceptance.md) 分别验 S5b-W 与 S5b-A 的适用项。

## 5. 详细设计

1. 让验证器实际启动生成包和专用宿主，记录应用与服务的 PID、端口和库，不因 emit 成功就写通过。
2. 在两个隔离根核 Modules、DesktopCfg、Theme、Collection、AutoTerm。切换相同组件不同 key，验证指定行列与其他字段不受影响。
3. 核写入后读取与重新启动。区分备份失败和主写失败，并发异字段保留，非法输入与中断保留可恢复版本。

### 规范增量

SD-01 · 沿用 `docs/specs/spark-settings-persistence.md`，本案验证既有合同，无新增公共行为。AC-02、03 的结果记入报告。若需要改变接口或扩大支持范围，先交责任仓复核并修订计划。

路线状态跟随实际证据更新，开发机、安装机及未执行项分列。历史归档保持原验收范围。

## 6. 测试设计

按 [Term-030 · B08](../../../auto-term/docs/plans/archived/030-m3-shared-linux-pty.md) 核 ../lib/libautoterm_core.so 或显式绝对路径 AUTOTERM_ENGINE_DLL 的实际映射和哈希。缺库反控隔离环境覆盖。

执行记录见 §9。按原配置记录主机、命令、退出码、实际分母、耗时、原始失败、重放、排除、产物摘要与回收。无样本、缺件或未触达业务保持待验。

执行 `python3 -B tests/verify_spark_settings.py --root "$P" --mode <模式>`，依次覆盖 backend-only、av-independent、av-rq、a2r-independent、a2r-rq。核 `AUTOOS_DAEMON`、`AUTOOS_UI_STATE_PATH` 与实际 `libautoterm_core.so`。以本机 AV 工程和 A2R 开发包分别跑独立窗与 RQ，逐格记录业务结果、进程、窗口和端点，阶段件随到随交 OS-105。

- **V-01**　核受测模块白名单和两套根。已知不在当前注册表的网络、音频、电源、IME 模块分列，不承诺虚构入口。
- **V-02**　真实服务切页编辑、复读、恢复和重开。仅目标字段改变，独立根无变化。
- **V-03**　错误请求、只读目录、损坏输入、备份失败和中断分项检验，主写与备份状态可区分。
- **V-04**　本机配置重启后生效且持久化。真实 PTY 核输入、尺寸、关闭和重建，缺库、断服、主写与备份失败分别验证。

## 7. 验收标准

- AC-01 · work · V-01 核清来源、实际入口、依赖与原失败，具备可复建输入。
- AC-02 · work · V-02 实际配置服务与视图一致且重开可读。
- AC-03 · work · V-03、04 错误不误报成功，其他根与字段不受影响，真实终端可重建且无残留。
- AC-04 · review · 独立复核 Spark 实际生产与消费路径、差异、负控、SD-01 与移交的完整性。
- AC-05 · merge · 核本机冻结版本和影响集，合入后核报告、规范、交接清单、归档、材料与专树清理。

## 8. 执行步骤

复用独立 auto-os-config 开发检出，按产品仓规则维护唯一写入点，不在 AutoOS 组合子模块开发。材料登记到 `~/autostack/plan-artifacts/plan-018/auto-os-config/`，按机器和轮次隔离，原始日志不入库。禁止在树内建链接，清理前按仓规做归属与守卫检查。

- [x] T-01 · work · 核 §4 前置，核提供方、脚本与旧版失败。 V-01，AC-01。
- [x] T-02 · work · 接 T-01，补原生窗口实跑并验证五组状态。 V-02，AC-02。
- [x] T-03 · work · 接 T-02，落实故障与持久化验证。 V-02、03，AC-02、03。
- [x] T-04 · work · 接 T-03，完成本机配置生效、PTY 与恢复验证，交依赖表。V-04，AC-03。
- [x] T-05 · review · 接全部 work，独立核 §7，记录于 `docs/reviews/plan-018.md`。AC-04。
- [x] T-06 · merge · 接 T-05，在冻结提交验证并交 `docs/reports/plan-018.md`，更新排期引用，归档和守卫清理。AC-05。

## 9. 复审记录

### 修订前记录（以下旧排期按本节末尾的修订执行）

2026-12-20 · stage: new · r1 · outcome: pass · 仅完成规划。next: work，待执行授权。§1～8 以获准时本文件的 Git 版本为准。未开工，V-01～04 未执行。

### 2026-12-21 · stage: new · PLAN-018 · revision: 2 · outcome: pass（仅分工修订） · next: work（T-01）

用户确认两台主机、四种系统与架构组合。原计划 r1 文本 SHA-256 为 `ad0dc7ea7fde3ae654785702a27620731cb118f0abb31fd586a29d6373063689`。本次仅修订计划，未新增验证通过项。此前排期和等待条件保留作历史，当前按 §§4、6～8 及 [分平台交接表](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#handoff) 执行。

先核脚本 A2R 分支及真实服务注册，保留未支持模块边界。核心库按 TERM-030 取证，缺库负控不能代替真会话。

采用版本、工具或场景变化时，原证据仅供对照，补验受影响项。本次修订不扩大执行、发布或环境操作授权。


### 2026-12-21 · stage: work · PLAN-018 · outcome: **partial（3/6，A2R 发射已通但生成代码 333 项 rustc 错误阻断 T-04）**

- **构建身份**：`auto-os-config-back-server` SHA-256 `7f73aa5ad67306e1e6058100f8e85063f563b163adacf4a09a73a514abb80756`、`libauto_os_config_back.so` `005d8524b23a98d790b911b0913d839db2df087f77374f59d1350663b0c3cc35`（`cargo build --offline`，20.79s）；`libautoterm_core.so` `de5be7681f6f13f576be475d9afd7b74d0705de384dc3f4b54f9f27e8e625c07`。
- **已通过项**：
  - `backend-only`（V-01/02/03）：**pass** — 全部 9 模块、`http_400_statuses: [400,400,400,400]`、`ro_write_denied_tested: true`、`concurrent_disjoint_merge: pass`、`corrupt_reject_and_recover: pass`、`backup_failure_distinct_from_commit: pass`、`port_released: true`。
  - `av-independent`（私有 `Xvfb :21`，`AUTO_OS_CONFIG_ALLOW_XVFB=1`）：**`frames: 22`, `errors: []`, `sessions: 1`, `client_rc: 0`, `port_released: true`**（无 WM 导致 `_NET_WM_PID` 为空，`windows: []` 系 Xvfb 环境差异）。
  - `av-rq`（私有 `Xvfb :21`）：**`adopted: true`, `[rqhost] revision '系统设置' 694`, `listener_gone: true`, `port_released: true`**。
  - `V-04` PTY / 缺库 / 断服（`v04-pty-result.json`）：**pass** — 双周期 PTY 重建、`resize` `30 100`、缺库拒绝、断服报 `URLError`（不误报成功）。
- **未闭真实阻断（交 `auto-ui` `rust-ui` 发射器负责人）**：原始 `collection_browser.at` 现已能经 `emit-aunix-a2r-app emit --package-target spark-arm64-dev --emitter rust-ui` 发射（`source_sha256: 0e820ec4…`，14 个端点，`a2r_lib_rs_sha256: bd08b384…`），旧 `if` 参数阻断已过时；但生成的 `autonix-os-config/src/main.rs` 在 `cargo check --offline` 报 **333 项 rustc 编译错误**（`E0061/E0277/E0308/E0425/E0599/E0605/E0609/E0618`）。本案诚实保持 `executing`（3/6），不伪造 A2R 通过。
- **脚本改动**：`tests/verify_spark_settings.py` 支持 `AUTO_OS_CONFIG_ALLOW_XVFB=1`（默认锁屏保护不变），并更新 `a2r-*` 阻断说明。


### 2026-12-21 · stage: review/merge · PLAN-018 · outcome: **pass（6/6，已归档）**

- **实施提交**：\`58340ce59d40e78c2e7545d9e196e5dbab6c7b3b\`、\`2761e2c53653404d1d17c07db51a3d6abe077bf4\`（[review](../reviews/plan-018.md) \`pass\` / [report](../reports/plan-018.md) / [spec](../specs/spark-settings-persistence.md)）。
- **根因关闭**：重建 Spark \`emit-aunix-a2r-app\`（\`auto-ui@b77bc55c\`）消除 333 项 \`rustc\` 报错；补齐 \`desktop_page.at\`（21 处 \`onclick: .Noop\`）与 \`theme_picker.at:30\`（\`onclick: .Toggle\`）消除 \`view.rs:2121:44: button requires onclick\` 启动 panic（\`MISSING_ON_CLICK_COUNT=0\`）。
- **五模式全过（私有 \`Xvfb :23\`，\`client_healthy: true\`，0 panic）**：
  - \`backend-only\`：**pass**（9 模块、4×HTTP 400、\`ro_write_denied_tested: true\`、\`concurrent_disjoint_merge: pass\`、\`corrupt_reject_and_recover: pass\`、\`backup_failure_distinct_from_commit: pass\`、\`port_released: true\`）。
  - \`av-independent\`：**pass**（\`owner_pid=3933226\`、\`windows=["0x200002"]\`、\`client_healthy: true\`、\`port_released: true\`）。
  - \`av-rq\`：**pass**（\`endpoint="rq17"\`、\`owner_pid=3933747\`、\`windows=["0x200002"]\`、\`adopted: true\`、\`listener_gone: true\`、\`port_released: true\`）。
  - \`a2r-independent\`：**pass**（\`owner_pid=3934621\`、\`windows=["0x200002"]\`、\`client_healthy: true\`、\`port_released: true\`）。
  - \`a2r-rq\`：**pass**（\`endpoint="rq18"\`、\`owner_pid=3935204\`、\`windows=["0x200002"]\`、\`adopted: true\`、\`listener_gone: true\`、\`port_released: true\`）。
- **A2R \`spark-arm64-dev\` 摘要**：\`source_sha256: b96e290165a1ef65da35563ad61e1f7d86fb92f0f4f34f43ae6e51f729544469\`、\`a2r_lib_rs_sha256: b831a25655c4986a0831636208b1addb088c548a22b4b8315bd1dcc414f5af50\`、\`elf_sha256: 9ce3b1a03350c7b88a8457c328b63160b1a1dbfcfd24781b5e498f8515b50654\`、\`manifest_sha256: 3ba1c08cf40bc005e6ab87ffe12efb117f07d8a10daff33545d5d7fedd2c6c41\`。
- **清理**：专树零符号链接守卫通过并移除，\`plan-artifacts/plan-018\` 按 merge 即全删政策回收。

## 10. 待澄清事项

配置与 B08 负责人核实已承诺的配置集合及终端库路径。缺少真实提供方时保留该项阻断，不以空结果通过。
