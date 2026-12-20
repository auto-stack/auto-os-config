---
plan_id: PLAN-018
status: drafting
feature_name: "M3 C07 · 设置中心多 Store 持久化与终端会话"
author: [Codex]
created_at: 2026-12-20
updated_at: 2026-12-20
plan_revision: 1
supersedes_spec_components: []
new_spec_components: []
touched_goals: []
affects: [auto-os-config/settings]
current_step: 0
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

Rust、AutoUI、autoos daemon、XDG、HTTP、PTY。Spark 使用 Linux ARM64 原生工具。涉及目标系统时，由 Windows 侧在 Aunix x86-64 上单独回验，记录两端的来源差额。

## 4. 需求分析与背景调查

[联合排期](../../../auto-lang/docs/design/strategy/v06-m3-delivery-roadmap.md#wave-4) · [状态与执行顺序](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md) · [当前合同](../specs/spark-settings-persistence.md)。规划时 auto-os-config 为 `ffb8f9ba9e`，语言仓为 `00145dec1b`，UI 为 `8d42e2d4df`，AutoOS 为 `cddc39e38b`。开工时重新核对实际采用提交、依赖锁与活动写入者。

[OS-017](archive/017-m35-spark-settings.md) 已验 AV 和后端；`tests/verify_spark_settings.py::run_x11_mode` 的 A2R 分支留有旧的 if 拒绝。UI-285 只核了离窗 API 和缺库失败。OS 固定 `1afc7198ae`，本次产品 `ffb8f9ba`。

**前置和交接。** 可先用 UI-285 验两格 A2R 与真实服务。[TERM-030 · B08](../../../auto-term/docs/plans/030-m3-shared-linux-pty.md) 交引擎后再验 PTY，W3 和安装候选就绪后完成目标机验证。

## 5. 详细设计

1. 让验证器实际启动生成包和专用宿主，记录应用与服务的 PID、端口和库，不因 emit 成功就写通过。
2. 在两个隔离根核 Modules、DesktopCfg、Theme、Collection、AutoTerm。切换相同组件不同 key，验证指定行列与其他字段不受影响。
3. 核写入后读取与重新启动。区分备份失败和主写失败，并发异字段保留，非法输入与中断保留可恢复版本。

### 规范增量

SD-01 · 沿用 `docs/specs/spark-settings-persistence.md`，本案验证既有合同，无新增公共行为。AC-02、03 的结果记入报告。若需要改变接口或扩大支持范围，先交责任仓复核并修订计划。

路线状态跟随实际证据更新，开发机、安装机及未执行项分列。历史归档保持原验收范围。

## 6. 测试设计

均待执行。按原配置记录主机、命令、退出码、实际分母、耗时、原始失败、重放、排除、产物摘要与回收。无样本、缺件或未触达业务保持待验。

执行 `python3 -B tests/verify_spark_settings.py --root "$P" --mode <模式>`，依次覆盖 backend-only、av-independent、av-rq、a2r-independent、a2r-rq。核 `AUTOOS_DAEMON`、`AUTOOS_UI_STATE_PATH` 与实际 `libautoterm_engine.so`。Spark 的真实开发窗口结果先交 [OS-105 · S5b](../../../auto-os/docs/plans/105-m35-spark-apps-acceptance.md)。M3 安装态另按[应用启动合同](../../../auto-os/docs/specs/release/linux-app-launch.md)在 Aunix 普通账户用菜单和 `ui-desktop --launch-installed <id> --render-mode <independent 或 rq>` 核同版只读包，AV 从工程入口运行。分别记录业务状态、进程、窗口和 RQ 端点。

- **V-01**　核受测模块白名单和两套根。已知不在当前注册表的网络、音频、电源、IME 模块分列，不承诺虚构入口。
- **V-02**　真实服务切页编辑、复读、恢复和重开。仅目标字段改变，独立根无变化。
- **V-03**　错误请求、只读目录、损坏输入、备份失败和中断分项检验，主写与备份状态可区分。
- **V-04**　部署真实终端引擎后核交互、尺寸、关闭和重建，缺库与断服分别拒绝。安装态核配置实际生效与重启持久化。

## 7. 验收标准

- AC-01 · work · V-01 核清来源、实际入口、依赖与原失败，具备可复建输入。
- AC-02 · work · V-02 实际配置服务与视图一致且重开可读。
- AC-03 · work · V-03、04 失败可恢复，目标机和真实 PTY 均有记录。
- AC-04 · review · 独立复核实际生产与消费路径、差异、负控和 SD-01。未解决的必验缺口保持开放。
- AC-05 · merge · 复核冻结版本与受影响验证集。合入后核对报告、规范影响、交接、归档及本案材料和专树清理。

## 8. 执行步骤

复用独立 auto-os-config 开发检出，按产品仓规则维护唯一写入点，不在 AutoOS 组合子模块开发。材料登记到 `~/autostack/plan-artifacts/plan-018/auto-os-config/`，按机器和轮次隔离，原始日志不入库。禁止在树内建链接，清理前按仓规做归属与守卫检查。

- [ ] T-01 · work · 核 §4 前置，核提供方、脚本与旧版失败。 V-01，AC-01。
- [ ] T-02 · work · 接 T-01，补原生窗口实跑并验证五组状态。 V-02，AC-02。
- [ ] T-03 · work · 接 T-02，落实故障与持久化验证。 V-02、03，AC-02、03。
- [ ] T-04 · work · 接 T-03 和 §4 现场条件，复核 PTY 与安装环境。 V-04，AC-03。
- [ ] T-05 · review · 接全部 work，独立核 §7，记录于 `docs/reviews/plan-018.md`。AC-04。
- [ ] T-06 · merge · 接 T-05，在冻结提交验证并交 `docs/reports/plan-018.md`，更新排期引用，归档和守卫清理。AC-05。

## 9. 复审记录

2026-12-20 · stage: new · r1 · outcome: pass · 仅完成规划。next: work，待执行授权。§1～8 以获准时本文件的 Git 版本为准。未开工，V-01～04 未执行。

## 10. 待澄清事项

配置与 B08 负责人核实已承诺的配置集合及终端库路径。缺少真实提供方时保留该项阻断，不以空结果通过。
