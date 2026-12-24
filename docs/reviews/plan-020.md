2026-12-23 · PLAN-020 r1 · stage: review · reviewed_commit: 36ca54f

## 复跑内容

- `cargo test -p auto-os-config-back`（auto-os-config-back/，HEAD=36ca54f）：**47 passed, 0 failed; 0 ignored**（lib 单测），bin 0、doc-tests 0，exit 0。
- 独立实测（隔离根 `%TEMP%/os020-review-root`，端口 17978，调试构建 `target/debug/auto-os-config-back-server.exe`）：
  1. 空 root `GET /api/config/desktop` → 200，`{"value":{},"meta":{"file":"apps/desktop/config.at","root":"desktop","default":true}}`；`GET ai-daemon` 同形；GET 后盘上无任何文件落盘。
  2. `PUT /api/config/desktop` `{"value":{"dock_position":"top"}}` → 200 ok；`apps/desktop/config.at` 连同父目录建立，内容 `desktop { dock_position : "top" }`。
  3. 复读 → 200，`value.dock_position="top"`，`meta.default` 消失。
  4. `GET /api/collection/roles` → 200 `[]`；`DELETE /api/config/desktop/blocks/zhipu`（文件在但无此块）→ 404 `child block 'zhipu' not found`。
  5. 实测后 `taskkill` 收尾；真实 `~/.config/autoos` 未触碰，未用 17977。

## 发现

- **F-1（low）· §6 ⑤ 的测试与文案不符**：计划 §6 第 ⑤ 条写「非 NotFound 错误不回落」，但实际第 5 个新测是 `dropin_without_template_does_not_fall_back`（无模板 drop-in 缺文件仍报读错）。**非 NotFound 分支（权限等）只有代码走查、没有直接单测**——该分支实现正确（`e.kind() == NotFound` 之外的 `Err(e)` 原样报出），但「新增 5 项覆盖 §6 ①～⑤」的说法对 ⑤ 不准确。
- **F-2（info）· delete_block_json 缺文件时错误文案变化**：旧路径报 `could not read …`，现在读默认模板后报 `child block 'x' not found`（实测 404）。两者经 `config_error`（main.rs）都映射 404；失败发生在写盘前，不建目录、不落文件。可接受，属文案级变化。
- **F-3（info）· 其它 `read_file_module` 调用方行为面变化（均良性）**：`enum_self_providers_json`/`enum_self_models_json` 缺文件时由读错误改为返回空清单；`test_daemon_proxy` 缺 `ai-daemon.at` 时错误从 `could not read…` 变为 `provider '' not found in config`（都 404）。均符合「新用户可读」意图，无消费方依赖旧 404。
- **F-4（info）· registry 解析逻辑重复**：`require_module_at` 内联重写了 `merged_registry()` 的两行（baseline + `merged_with_dropins`），今日语义一致无冲突，但两处需同步演化（如 drop-in 路径规则变化）。建议后续收敛为单一构造点。
- **F-5（info）· `meta.default` 无消费方受影响**：前端唯一 meta 读取点是 `back/api.at::metaFile`，只取 `meta.file`；`fetchConfigSafe` 只区分传输错误、不特判 404；`putConfigSafe` 非 200 一律 `Save failed`（修复后为 200）。全仓无「缺文件必须 404」的假设。

## 逐项核验（任务 a–i）

- (a) 回落仅限 `ErrorKind::NotFound` 且仅 `default_source` 命中的五个基线单文件模块；集合模块更早报 `is a collection`；drop-in 模块 `default_source` 返回 None（单测 ④⑤ + 代码确认）。
- (b) 已有用户文件：GET 的 `Ok` 分支 `is_default=false` 不加 `meta.default`；PUT 读盘内容合并，`.bak` 存原文件（单测 ③）；GET 全程无写调用（单测断言 GET 后文件不存在）。
- (c) 首存建父目录：`write_file_module_inner` 先 `create_dir_all(parent)`（实测建立 `apps/desktop/`）。
- (d) 见 F-2，可接受。
- (e) 见 F-5，无破坏。
- (f) 空体文档合并：`project.rs::merge_node_body` 对空根——标量键追加为 prop、对象键建新子块，`node.to_at_source()` 序列化正常（实测 `desktop {}` + PUT 产出合法 `desktop { dock_position : "top" }`）；`parse_root` 校验根名一致。
- (g) `merged_registry()` 与 `require_module_at` 语义一致（同 baseline + 同 modules.d 合并、per-call 重算），仅实现重复（F-4）。
- (h) `_at` 变体显式接收 `&Path`，不读 env、无全局可变状态，registry 重算为纯读——线程安全；env 读取只留在公开包装（`config_root_unwrap`）。
- (i) 见 F-3/F-5，无消费方行为破坏。

## 诚实性审计

§9 三条主张逐条核对：① 实现描述与代码一致（defaults.rs 五个 `root {}` 单行模板、`include_str!` 内嵌；回落、`meta.default`、建父目录均在）；② 「47 通过」与本次复跑完全一致；③ 主机 HTTP 实测结论（五模块 200+`default:true`、PUT 建档复读、roles `[]`）与我在 17978 的独立复测同形吻合。唯一出入是 §6 ⑤ /「覆盖 ①～⑤」的测试覆盖表述（F-1），不涉及实现正确性。AC-01 达成；AC-02（空盘安装机 C07-A 重验）不在本次复审范围，仍待 T-04。

verdict: pass with notes

## T-05 增量复审（a94390e）

2026-12-23 · stage: review · reviewed_commit: a94390e（HEAD，工作树仅未跟踪 `auto/` 目录）

## 复跑与逐项核验

- **复跑**：`cargo test -p auto-os-config-back` lib **47 passed** + bin **1 passed**（`put_without_content_type_is_parsed_as_json`），doc-tests 0，exit 0——与 §9「48 通过」一致。
- (h) 路由保真：c70c8ff→HEAD 路由链逐行 diff 完全一致（仅 `let app =`/分号机械差异），CORS 三项 Any 逐字相同；`AnyJson` 只换到 `put_config`/`create_entity`/`put_entity`/`action_list_dir` 四个带体端点，其余 handler、方法、`action_test_daemon`（本就无体提取器）均未动；`AnyJson` 仅存在于 bin，cdylib 桥（lib）不受影响。
- (b) 带 `Content-Type: application/json` 的请求：axum 0.7.9 源码（~/.cargo/registry）核实旧 `Json` 缺头/错头 → `MissingJsonContentType` = **415**（strace 结论的机制成立），体语法错旧 400 新亦 400——合法带头请求状态行为不变（仅错误文案微差）。
- (c) 边界：空体/非 JSON/非 UTF-8 → `serde_json::from_slice` 失败 → 400；顶层数组/字符串（`[1]`/`"x"`）与旧 `Json<Value>` **同路非回归**——`get("value")`→Null→`merge_node_body` 对非 Object `return 0`（无操作改写），desktop 校验对 Null 早退 Ok；旧实现本就接受任意 JSON 顶层值，仅现在无头请求也达同一语义（AST 重写丢注释/格式并写 .bak，响应 note 已声明）。
- (e) 测试有效：改前无头 PUT 必 415、断言 404 必失败；靶子 `os020-not-registered` 在 `require_module_at` 即失败，先于任何文件 I/O，真实 `~/.config/autoos` 不触碰；端口 0 临时监听不撞 17977/17901。
- (f) `#[axum::async_trait]` 对 0.7.9 正确（axum 自家 `Json` 同款写法）；`Bytes`/`Request` 提取器与 `S: Send + Sync` 边界吻合，带体提取器居参数末位。
- (g) main 固定绑 `127.0.0.1:{port}`（回环）；CORS Any 原已全开且无鉴权，去内容类型检查未新增跨源/局域能力，安全面可接受。

## 发现

- **F-1（info）· strace 原始记录未持久化**：§9 引「strace 记录」，但 plan-artifacts plan-109（c07a/r04、auto-os/c07a 等）与 OS-109 文档均无 strace 捕获文件；机制经 axum 0.7.9 源码独立证实，`r04-c07a-http.txt`（curl 带头 PUT desktop → 200、新用户默认可读写）旁证成立——建议后续补存原始抓包。
- **F-2（low）· 台账小疵**：§8 的 T-05 勾选框仍 `[ ]`（§9 已记完成、current_step 5）；T-04 行「OS-09S-109」疑为「OS-109」笔误（本次提交引入）。

## 诚实性审计

§9 T-05 四条主张逐条核对：① strace 定位缺头 415——机制成立但原始记录未落盘（F-1）；② 四端点 AnyJson + `app()` 抽取——与 diff 一致；③ 48 测试——复跑吻合；④ 无头走业务判定、带头不变、非 JSON 体 400——测试断言与 axum 源码行为一致。AC-01 维持；AC-02 仍待 T-04 空盘机复验。

pass with notes

## 归档复审

2026-12-24 · stage: review · reviewed_commit: ebdc161（HEAD，Windows 主检出；工作树仅未跟踪 `auto/` 目录）

范围：归档前核对两次复审之后的增量（T-04 交 OS-109、PLAN-019 合入对本案改动的覆盖）。装机态在 Spark，本次不重跑 D06，只对文档与冻结清单对账。

- **复跑**：`cargo test -p auto-os-config-back` lib **47 passed** + bin **1 passed**（`put_without_content_type_is_parsed_as_json`），doc-tests 0，exit 0——与 T-05 增量复审一致。
- **AC-01 成立**：`src/defaults.rs` 五个模板均为单行空体（`desktop {}` 等），无路径与密钥；`core.rs::read_file_module_at` 仅 `ErrorKind::NotFound` 且 `default_source` 命中时回落，其余读错误原样报出；`get_config_json_at` 仅在回落时加 `meta.default`；`write_file_module_inner` 落盘前 `create_dir_all(parent)`。
- **AC-02 成立（文档对账）**：auto-os `docs/plans/DEBTS.md` 的 `OS109-CONFIG-FRESH-USER-NO-DEFAULTS` 已于 2026-12-23 closed，关闭记录引 `36ca54f` + `a94390e`；`docs/reports/plan-109-freeze.json` 候选 `d06-r05`；OS-109 归档件 §9 C07-A 记 r05 装机复验通过并留 `c07a/r05-strace-put.txt`（T-05 复审 F-1 的原始抓包未留档一项已由此补齐）。本机未复核这些文件的内容，Spark 侧证据随 OS-109 持有。
- **名实出入（info）**：`a94390e` 引入的 `AnyJson` 提取器在 PLAN-019 `141e2fd` 中被改写为 `Bytes` + `parse_json_body`，`main.rs` 现已无 `AnyJson`。四带体端点集合相同、语义不变（单测仍过），现行规范写的是 `parse_json_body`，无需改代码；§9 T-05 的记录保留为当时事实。
- **告警（info，既有）**：`auto-os-config-back` lib 3 条未用变量告警（`fmt`/`parsed` 等，`system_info_json` 一带，2026-08-29 引入），非本案改动；依赖 `auto-host-runtime`/`auto-terminal-core` 的 17+1 条告警来自 auto-lang 主检出当前工作树，同样与本案无关。
- **环境观察（info）**：在本机直接 `cargo build` 会向 `Cargo.lock` 写入 `chrono` 等 47 行（兄弟仓 auto-lang 主检出含未提交的 `rust/` 变更，`a2r-std` 新增 `chrono` 依赖），已 `git checkout` 还原、未入库。Spark 冻结机未受影响；本仓 `Cargo.lock` 何时跟随上游同步由 auto-lang 侧提交决定。

verdict: pass
