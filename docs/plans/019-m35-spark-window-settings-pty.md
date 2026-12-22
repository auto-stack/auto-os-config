---
plan_id: PLAN-019
status: drafting
feature_name: "M3.5 S5b · 设置中心三种窗口持久化、故障恢复与 PTY"
author: [Codex]
created_at: 2026-12-22
updated_at: 2026-12-22
plan_revision: 1
supersedes_spec_components: []
new_spec_components: []
touched_goals: []
affects: [auto-os-config/settings]
current_step: 0
total_steps: 6
---

# PLAN-019 · M3.5 S5b · 设置中心三种窗口持久化、故障恢复与 PTY

## 0. 变更摘要

承接 os-config 第 141、143、145 行，在 AV-RQ、A2R 独立窗与 A2R-RQ 补齐真实配置和终端会话业务。 2026-12-22 用户仅授权规划，未授权开工。原 [OS-105](../../../auto-os/docs/plans/archive/105-m35-spark-apps-acceptance.md) 保持归档，历史状态原样保存。

## 1. 目标

由窗口输入触发修改和保存，跨进程重开读回。在坏输入、拒写和服务中断后保全用户状态，验证真实 PTY 交互与回收。

## 2. 架构方案

按窗口 → Store → 真实配置服务 → 隔离文件 → 新窗口反向读回闭环。将终端界面动作关联到同版 AutoTerm 核心和进程。后端直连只辅助核实持久化与异常准备。

## 3. 技术栈

Linux/ARM64，X11 或私有 Xvfb、AV 与 A2R、RQ、Python 3、Rust 服务、HTTP 回环地址、libautoterm_core.so、PTY。

## 4. 需求分析与背景调查

- [M3.5 S5b](../../../auto-lang/docs/design/strategy/v06-m35-delivery-roadmap.md#s5b) · [联合排期](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#spark) · [首发范围](../../../auto-os/docs/specs/release/m3-release-app-scope.md) · [OS-105 报告](../../../auto-os/docs/reports/plan-105.md)。
- [原始台账](../../../auto-os/docs/reports/plan-105-spark-ledger.json) 绑定 auto-os `09a90ca8`。文中序号按 `rows` 从 1 起，复验按入口、后端、窗型、场景与采用版本匹配。非首发 89 行按 2026-12-22 裁定移交 [M8 完成后](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#after-m8)，不扩大本案范围。
- [Config-018](../reports/plan-018.md)、[设置持久化合同](../specs/spark-settings-persistence.md)。`d5523a69` 已有四窗生命周期、backend-only 和分离的 V-04 动态库及 PTY 证据，三种模式未由窗内脚本完成业务。第 139 行 AV 独立窗保留为对照。
- `tests/verify_spark_settings.py` 的 `run_backend_only` 与 `run_x11_mode` 分开判定。`auto-os-config-back/src/config_root.rs` 定义根选择。接 [OS-110](../../../auto-os/docs/plans/110-m35-spark-window-validation.md) T-02 的工具及核心库接口，最终核采用库摘要。只读消费 Term 的公共接口，与其他产品仓并行。

## 5. 详细设计

1. 每轮隔离 HOME、XDG、`AUTOOS_CONFIG_ROOT`、运行端口和 Unix socket。清除继承的 USERPROFILE 与 AUTOOS_DAEMON 再绑定私有服务。分 A/B 两根设置不同哨兵与未编辑字段，按实际应用窗口确认服务及根命中。
2. 通过 `auto/src/front/desktop_page.at`、`desktop_store.at` 及 `auto/src/back/api.at` 的实际入口更改主题和另一项有效偏好，观察保存响应和文件。退出应用及服务、重启同根，核控件与磁盘一致。B 根不受影响，不同字段并发更新不得覆盖。
3. 从 `auto/src/front/autoterm_page.at`、`autoterm_store.at` 追到实际会话。点击 New Session，核 `Open` → `termSpawn`、`Send` → `termWriteLine`、`ResizeToggle` → `termResize` 以及 `Close` → `termFree`。关联窗口、服务、会话句柄和真实子进程。独立的库探针不能替代窗口触发。
4. 对非法值、只读目录、损坏内容与断服分别验证可见错误、旧配置保留、恢复后重新保存和重开。保存失败不能覆盖有效数据。损坏夹具在独立根创建，明确区分原有损坏与新写入。

### 规范增量

SD-01 · 拟更新 `docs/specs/spark-settings-persistence.md` §2～3，分列三种窗口的写入与读回、故障恢复及实际 PTY 消费路径。保留根优先级与原有效值规则。关联 AC-01～03。

**路线交接**　把三行结果、双根摘要、服务和 PTY 归属交 [OS-111](../../../auto-os/docs/plans/111-m35-aunix-arm64-first-apps.md)、1420，安装态 C07-A 由 OS-108、109 接收。 由排期维护者更新 S5b 分工与采用版本，产品计划不并发改联合排期。Windows/x86-64 与 Aunix/x86-64 均由 Win 集中验收，不作为本案归档条件。

## 6. 测试设计

以下均为待执行设计。`P` 为本案本轮独占目录，命令从责任仓运行，失败保留退出码与首次证据。工具、源码、依赖锁、包、实际加载件均记录完整提交或摘要。用例记录实际执行数、耗时、进程退出和资源回收，跳过、未验与通过分列。

- **V-01** `python3 -B tests/ace_acceptance.py`，再运行 `python3 -B tests/verify_spark_settings.py --root "$P" --mode "$MODE"`。分别取 backend-only、av-independent、av-rq、a2r-independent、a2r-rq，使用私有 Xvfb 时按既有条件设置 `AUTO_OS_CONFIG_ALLOW_XVFB=1`。记录同版服务、窗口、库路径及回收状态。
- **V-02** T-02 扩展同一脚本的真实输入和状态观测，在三种欠项窗口内修改、保存、重开。核两根文件哈希、未改字段、另一 Store 和同版界面值。故意仅改内存、重开错根，验证器须拒绝。
- **V-03** 后端非法值核 HTTP 400，窗口核无效选择或错误响应；同 UID 先确认目录确实拒写。模拟断服、损坏文件、恢复及重试。核旧值、原字节与可见状态，不得默默换根。
- **V-04** 在三种窗口分别触发终端消费，核唯一标记回显、输入、调整大小、关闭后 PTY 回收、重开新会话。移除隔离副本中的库或断开服务，要求可辨识失败，恢复后复测。核 socket、端口与子进程，不以 client_healthy 代替业务。

## 7. 验收标准

- AC-01 · work · V-01、02 三种窗内修改与重开读回可复算，双根互不污染，对照有效。
- AC-02 · work · V-03 非法值、拒写、损坏与断服均保护配置，恢复后成功。
- AC-03 · work · V-04 由窗口发起的终端消费可追至真实 PTY，缺库拒绝、重开和回收有证据。
- AC-04 · review · 独立复审按 §6 逐项回查真实入口、失败与恢复，核对一个应拒绝的变体及原始结果。未闭必验、假通过或误用其他平台证据须退回。
- AC-05 · merge · 在冻结提交复核改动与受影响验证并集，补齐规范、报告和交接，说明差额、清理结果与保留理由，完成归档。

## 8. 执行步骤

仅获后续执行授权后，按 AutoOS 应用仓规约在独立 `auto-os-config` 主检出 `main` 单写，禁用组合子模块开发。 登记 `$HOME/autostack/plan-artifacts/plan-019/auto-os-config/<round>/`，按仓隔离。涉及其他仓先确认写入者与各仓规则。按下列编号跟踪，在 §9 记实际结果。

- [ ] T-01 · work · 接 OS-110 T-02，核 `run_x11_mode` 与终端入口及加载路径，建立私有双根对照。V-01，AC-01。
- [ ] T-02 · work · 接 T-01，扩展 `tests/verify_spark_settings.py`，在桌面 Store 与服务链验证读写、重开和拒绝，按复现修复。V-02、03，AC-01、02。
- [ ] T-03 · work · 接 T-01，核终端 Store、侧车与 PTY，补真实消费和异常恢复探针。V-04，AC-03。
- [ ] T-04 · work · 接 T-02、03，同版复测第 141、143、145 行和受影响对照，汇总回执。V-01～04，AC-01～03。
- [ ] T-05 · review · 接 T-01～04，独立复核 AC-01～03 与 §6 全部正反例，查遗漏、告警、回收及规范影响，填写 §9 与影响字段。AC-04。
- [ ] T-06 · merge · 接 T-05 通过，核冻结差额及必要复验，落实 §5，新增 `docs/reports/plan-019.md`，交接并归档至 `docs/plans/archive/`。核材料与进程归属，按仓规清理。AC-05。

## 9. 复审记录

2026-12-22 · stage: new · PLAN-019 r1 · outcome: pass · 仅规划 · next: work（待执行授权）。以首次提交本案完整 r1 正文的 auto-os-config 主线版本 §1～8 为规划基准。所有任务和实测均未启动，无复审或签收结论。

## 10. 待澄清事项

Config 与 Term 负责人在 T-01 核对会话页在三种模式下的后端选择和核心库身份。若存在版本缺件，明确影响范围并协调补齐，不能用独立 PTY 测试替代窗内验收。
