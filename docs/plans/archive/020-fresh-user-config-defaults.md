---
plan_id: PLAN-020
status: archived
feature_name: "M3 · 新用户默认配置回落"
author: [Codex]
created_at: 2026-12-23
updated_at: 2026-12-24
plan_revision: 1
supersedes_spec_components: []
new_spec_components: []
touched_goals: []
affects: [auto-os-config/settings]
current_step: 6
total_steps: 6
---

# PLAN-020 · M3 · 新用户默认配置回落

## 0. 变更摘要

修复 [OS-109](../../../../auto-os/docs/plans/archive/109-m3-installed-system-acceptance.md) 在 `d06-r03` 空盘安装机上的首败（auto-os 债务 `OS109-CONFIG-FRESH-USER-NO-DEFAULTS`）：空白安装的普通用户没有 `~/.config/autoos/apps/*/config.at` 与 `ai-*.at`，设置后端 `GET /api/config/:id` 对五个单文件模块一律 404，设置应用点任何项都 `Save failed`。2026-12-23 用户裁定立计划修复并重冻 D06。

## 1. 目标

新用户首次打开设置即可读写全部单文件模块；已有用户文件的行为逐字节不变。

## 2. 架构方案

后端内嵌五个单文件模块的默认模板（仅含合法根节点的空体，不含个人路径或密钥），`read_file_module` 在目标文件**不存在**时回落到模板；写路径在落盘前建父目录。其它读错误（权限等）仍原样报错。集合模块缺目录本就返回空集，不改。

## 3. 技术栈

Rust（`auto-os-config-back/src/{core.rs,defaults.rs}`），沿用现有 `config_root()` 与 `AUTOOS_CONFIG_ROOT` 覆盖，便于单测隔离。

## 4. 需求分析与背景调查

- 现状证据：OS-109 `t02/config-first-failure.txt`（5×404、4×400），复审 F-1。
- 发行包 `share/autoos/packages/config` 不带默认 `config.at`；桌面宿主对缺文件有自己的内置默认，故桌面本身正常，仅设置应用不可用。
- 模板取「空体」而非开发机现值：避免带入个人路径、主题与供应商密钥，也不改变桌面宿主对缺省值的既有解释。

## 5. 详细设计

1. `defaults.rs`：`pub fn default_source(id: &str) -> Option<&'static str>`，`include_str!` 五个模板。
2. `core.rs::read_file_module`：`read_to_string` 遇 `NotFound` 且有模板 → 返回模板内容。
3. `get_config_json`：文件不存在时在 `meta` 加 `"default": true`。
4. `write_file_module_inner`：`create_dir_all(parent)`，首次保存即建立用户文件。

## 6. 测试设计

单测（隔离 `AUTOOS_CONFIG_ROOT` 临时目录，串行锁）：①缺文件 GET 返回默认体且 `meta.default`；②缺文件 PUT 合并写入并建立父目录，复读为写入值、`default` 为假；③已有文件 GET/PUT 逐字节不变（无 `default`）；④集合模块与非单文件、未登记模块保持原错误；⑤无模板的 drop-in 单文件模块缺文件仍报读错误，不回落（非 NotFound 读错误不回落一支只有代码走查，无直接单测——复审 F-1）。

## 7. 验收标准

- AC-01 上述单测全绿，`cargo test -p auto-os-config-back` 无回归。
- AC-02 重冻后的同版空盘安装机上，普通用户在设置应用切换页、编辑、保存、复读、重开、重启持久化均成功（OS-109 C07-A 重验）。

## 8. 执行步骤

- [x] T-01 · work · 默认模板与回落/建目录实现 + 单测（AC-01）
- [x] T-02 · review · 独立复审
- [x] T-03 · merge · 合入 auto-os-config main
- [x] T-05 · work · 带体端点不要求 `Content-Type`（C07-A 第二层，r04 装机复验发现）
- [x] T-04 · 交 OS-109：重冻 D06、同版重验 C07-A（AC-02，在 OS-109 记录）

## 9. 执行记录

### 2026-12-23 · stage: work · T-01

- 实现：`src/defaults.rs`（五个空体模板，`defaults/*.at`）；`core.rs` 的 `read_file_module_at` 在 `NotFound` 时回落、`meta.default` 标明来源；`write_file_module_inner` 落盘前建父目录；`get/put_config_json_at` 显式根形态供隔离测试，公开函数行为不变。集合模块与非 NotFound 读错误不回落；无模板的 drop-in 模块缺文件仍报读错误。
- 单测：`cargo test -p auto-os-config-back` 47 通过（新增 5 项覆盖 §6 ①～⑤）。
- 主机 HTTP 实测（空配置根、调试构建、端口 17977）：五模块 GET 均 200 且 `default: true`；PUT desktop/autoterm 200，`apps/*/config.at` 连同父目录建立，复读为写入值；`/api/collection/roles` 200 `[]`。记录在 auto-os `plan-artifacts/plan-109/auto-os/c07a/os020-host-http.txt`。

next: review（T-02）。

### 2026-12-23 · stage: review · T-02/T-03

- 独立复审 `docs/reviews/plan-020.md`（`reviewed_commit: 36ca54f`）：**pass with notes**。复审重跑 47 项单测全过，并以隔离空配置根独立实测 GET/PUT/DELETE。F-1（低）为 §6 ⑤ 的措辞与实际第五个单测不一致，已改上文；F-2～F-5 为信息项：缺文件时 `delete_block_json` 的 404 文案由「could not read」变为「child block not found」且无写副作用；自枚举查询对新用户返回空表；`require_module_at` 与 `merged_registry()` 重复两行构造，后续可收敛；前端唯一 `meta` 消费点只读 `meta.file`，`meta.default` 无影响，也没有依赖「缺文件 404」的调用方。
- T-03：本仓按伞形规约在独立 clone 的 main 上直接提交（`36ca54f` 修复、本次复审与记录），未推送。

next: T-04 交 OS-109——以修复后的后端重冻 D06（r04），同版空盘机重验 C07-A。

### 2026-12-23 · stage: work · T-05 · 首败第二层

- **r04 装机复验仍是 `Save failed`**（后端 404 已消失）。在目标机以 `strace -f -e trace=network,...` 启动设置应用抓到实际请求：`PUT /api/config/desktop` 的请求头只有 `accept/accept-encoding/host/content-length`，**没有 `Content-Type`**，后端 axum `Json` 提取器以 `415 Unsupported Media Type` 拒绝（`c07a` 证据 `r04-c07a-http.txt`；strace 原始日志在客户机 tmpfs 上，关机即失，**未留档**——复审 F-1，r05 装机时重抓并保存）。同一载荷经 curl 带头发送为 200。故首败有两层：缺文件 404（T-01 已修）与应用侧请求缺头 415。
- 修法取后端放宽：`main.rs` 新增 `AnyJson` 提取器（`Bytes` 读体后 `serde_json::from_slice`，体非 JSON 才 400），用于 `put_config`、`create_entity`、`put_entity`、`action_list_dir` 四个带体端点；路由表抽成 `app()` 供单测。不改前端（原生轨 `http.put` 不发该头属 auto-ui 运行时行为，另记观察）。
- 单测：`cargo test -p auto-os-config-back` 48 通过（新增 `put_without_content_type_is_parsed_as_json`：无头 PUT 由 415 变为走到业务判定、带头请求不变、非 JSON 体 400）。

next: 以 T-01 + T-05 重出 D06 候选（r05），同版空盘机重验 C07-A。

### 2026-12-23 · stage: review · T-05 增量复审

- `docs/reviews/plan-020.md` T-05 节（`reviewed_commit: a94390e`）：**pass with notes**。复审重跑 47+1 项单测，对照 axum 0.7.9 源码确认「缺 `Content-Type` → 415」机制属实；放宽只及四个带体端点，路由表与 CORS 逐行未变，带头请求状态码不变；空体/非 JSON/非 UTF-8 → 400，顶层数组或字符串体沿旧路径为无操作合并；服务只绑 127.0.0.1 且 CORS 本就全开，无新增跨域能力。F-1（信息）strace 原始日志未留档（见上）；F-2（低）§8 勾选与笔误已改。

### 2026-12-23 · stage: work · T-04 交 OS-109

- AC-02 在 OS-109 侧完成：后端以 T-01 + T-05 重构建（ELF `4f3eb662…`），D06 重冻为 `d06-r05`（auto-os `docs/reports/plan-109-freeze.json`，门禁 rc=0）；新空盘安装机 36/36 身份一致；普通用户在设置应用点主题保存成功（不再 `Save failed`），`apps/desktop/config.at` 连同父目录建立，切页编辑合并保留原字段，重开与重启后文件/接口读回一致，非法值仍 400。strace 留档 `plan-artifacts/plan-109/auto-os/c07a/r05-strace-put.txt`（无 `Content-Type` 的 PUT → 200）。
- 交回本仓的遗留：重开后主题按钮高亮仍为深色、与保存的 `dark_theme : "false"` 不一致，且布尔被写成字符串——auto-os 债务 `OS109-CONFIG-THEME-READBACK`（open），另立计划处理。

### 2026-12-24 · stage: review · 归档复审（Win 主检出）

- `reviewed_commit: ebdc161`（Windows 主检出 `D:/autostack/auto-os-config`，非 Spark 冻结机；装机态证据只做文档对账，未重跑）。记录见 [docs/reviews/plan-020.md](../../reviews/plan-020.md)「归档复审」节，结论 **pass**。
- 逐项核验 AC-01/AC-02 与 §9 主张均成立：`cargo test -p auto-os-config-back` 复跑 lib 47 + bin 1 全过（exit 0）；`defaults.rs` 五个空体模板、`read_file_module_at` 仅 `NotFound` 回落、`meta.default`、`write_file_module_inner` 首存建父目录均与 §5 一致；auto-os `docs/plans/DEBTS.md` 中 `OS109-CONFIG-FRESH-USER-NO-DEFAULTS` 已 closed，`plan-109-freeze.json` 候选为 `d06-r05`。
- **名实出入（非缺陷）**：§9 T-05 所记的 `AnyJson` 提取器已被后合入的 PLAN-019（`141e2fd`）改写为 `Bytes` + `parse_json_body`，四带体端点行为不变（无头 200、畸形 400），现行规范以 [spark-settings-persistence.md](../../specs/spark-settings-persistence.md) 为准。
- 遗留登记：`docs/plans/KNOWN-DEBT-AND-RISKS.md` 新增 020 三行（registry 构造重复、非 `NotFound` 分支无直接单测、主题复读债务在外仓）。

### 2026-12-24 · stage: merge · PLAN-020 r1 · outcome: archived

- 规范沉淀 SD-01：更新 [docs/specs/spark-settings-persistence.md](../../specs/spark-settings-persistence.md) §2（新用户默认回落）与 §3，未改 `specs.json`。
- 新增交付报告 [docs/reports/plan-020.md](../../reports/plan-020.md)；本计划移入 `docs/plans/archive/` 并修正文内链接。auto-os（`DEBTS.md`、OS-109 归档件）与 auto-lang（M3/M3.5 排期、交付路线图、v0.6 路线图）共五处入链同步改为归档路径。
- 清理：本案证据全部在 Spark 侧 `plan-artifacts/plan-109/auto-os/c07a/`（归 OS-109 持有），Windows 本机无 `plan-020/auto-os-config` 暂存目录，无可清理项；本仓无本案 worktree。
