# PLAN-020 · 交付报告（M3 · 新用户默认配置回落）

- **计划**：[020-fresh-user-config-defaults.md](../plans/archive/020-fresh-user-config-defaults.md)（r1）
- **独立复审**：[docs/reviews/plan-020.md](../reviews/plan-020.md)（T-02/T-05 两次 `pass with notes`，归档复审 `pass`）
- **规范沉淀**：[docs/specs/spark-settings-persistence.md](../specs/spark-settings-persistence.md)（SD-01；未改动 `specs.json`）
- **交付日期**：2026-12-24（实施与装机复验 2026-12-23）
- **仓库 / 分支**：`auto-os-config` · `main`
- **实施提交**：
  - `36ca54f`：默认模板回落、`meta.default`、首存建父目录与 5 项单测（T-01）
  - `a94390e`：`fix(config-back): accept JSON bodies without Content-Type so the native settings app can save (Plan 020 T-05)`
  - `8ddd4d0` / `efda71e`：T-05 增量复审记录与 T-04 交接回执

---

## 1. 交付范围与目标行结果

修复 OS-109 `d06-r03` 空盘安装机首败（auto-os 债务 `OS109-CONFIG-FRESH-USER-NO-DEFAULTS`）。首败实为两层，均已修：

| 层 | 现象 | 修法 | 位置 |
| --- | --- | --- | --- |
| ① 新用户无 `config.at` | `GET /api/config/{desktop,autoterm,ai-daemon,ai-client,auto-musk}` 一律 404，设置应用点任何项 `Save failed` | 五个单文件模块内嵌空体默认模板，缺文件时回落并在 `meta.default` 标明；首次保存建立父目录 | `auto-os-config-back/src/defaults.rs`、`core.rs` |
| ② 原生轨 `http.put` 不带 `Content-Type` | r04 装机复验仍 `Save failed`，后端 axum `Json` 以 415 拒绝 | 四个带体端点改为按体内容判定，体非 JSON 才 400 | `auto-os-config-back/src/main.rs` |

层 ② 在 `a94390e` 以 `AnyJson` 提取器实现，随后由 PLAN-019（`141e2fd`）统一改写为 `Bytes` + `parse_json_body`，端点集合与语义不变。

## 2. 验收结果

| 验收项 | 结论 | 依据 |
| --- | --- | --- |
| AC-01 单测全绿、无回归 | **PASS** | `cargo test -p auto-os-config-back` lib 47 + bin 1（新增 6 项：缺文件回落、缺文件 PUT 建目录并持久化、已有文件不变、集合/未登记模块原错误、无模板 drop-in 不回落、无头 PUT 按解析） |
| AC-02 同版空盘安装机普通用户可读、存、复读、重开、重启持久化 | **PASS**（OS-109 侧） | 后端以 T-01 + T-05 重构建（ELF `4f3eb662…`），D06 重冻 `d06-r05`，门禁 rc=0，新空盘安装机 36/36 身份一致；普通用户保存主题成功、切页编辑合并保留原字段、重开与重启后文件与接口读回一致，非法值仍 400 |

装机态原始证据（`os020-host-http.txt`、`r04-c07a-http.txt`、`r05-strace-put.txt`、截图与读回记录）在 Spark 侧 `plan-artifacts/plan-109/auto-os/c07a/`，归 OS-109 持有。

## 3. 遗留与交接

| 项 | 归属 | 状态 |
| --- | --- | --- |
| 设置应用重开后主题按钮高亮不反映已保存值，且布尔被写成字符串（`dark_theme : "false"`） | auto-os 债务 `OS109-CONFIG-THEME-READBACK` | open，另立计划 |
| `require_module_at` 与 `merged_registry()` 重复两行 registry 构造 | 本仓 [KNOWN-DEBT-AND-RISKS](../plans/KNOWN-DEBT-AND-RISKS.md) | 已登记，非阻断 |
| 非 `NotFound` 读错误不回落一支只有代码走查，无直接单测 | 同上 | 已登记，非阻断 |

本案未改动前端与任何兄弟仓。`OS109-CONFIG-FRESH-USER-NO-DEFAULTS` 已于 2026-12-23 在 auto-os `docs/plans/DEBTS.md` 关闭。

## 4. 归档复审与清理

- 归档复审见复审文件「归档复审」节：Windows 主检出 `ebdc161` 复跑单测与代码核对通过；装机态只做文档对账。
- 清理：本机无 `plan-020/auto-os-config` 暂存目录，本仓无本案 worktree；Spark 侧证据由 OS-109 持有。
- 入链修正：auto-os（`DEBTS.md`、OS-109 归档件）与 auto-lang（`v06-m3-m35-execution.md`、`v06-m3-delivery-roadmap.md`、`roadmap-v0.6.md`）指向本计划的链接改为归档路径。
