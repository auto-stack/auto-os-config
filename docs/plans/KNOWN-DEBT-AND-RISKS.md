# Known Debt & Risks

审计/归档时登记的本仓库已知债务与风险。见 `../skills/plan-archiver` 的 Step 2.5。

## ✅ 已修复

| Plan | Category | Description | Reference |
|---|---|---|---|
| 002 | 一致性遗漏 | `collection_dir` 重解析 `config_root()` 而非直接用 `state.config_root` → **已改为 `state.config_root.join(&c.dir)`**。 | `backend/src/collection.rs:40` |
| 003 | 一致性遗漏 | `test-remote-module.mjs` 头注释与 `examples/remote-module/config-page.js` 注释仍写 `.toml` → **已更正为 `.at`**。 | `test-remote-module.mjs:8` |
| 002 | 已知限制 | `POST /api/action/test-daemon` 硬编码 `:17654` → **已改为读配置 `listen_addr` 的端口**（`aaid_listen_addr`，含 3 单测）。 | `backend/src/main.rs` |
| 003 | 未来增强 | E2E 脚本需手动起 daemon+vite → **新增 `scripts/e2e.sh` 一键运行**（自动起服务/复用既有/清理，三套全绿）。 | `scripts/e2e.sh` |
| 004 | 一致性遗漏 | 配置覆盖审计：modes/、ai-client.at、apps/musk/harness/roles/ 三个真实配置未注册 → **已注册**（modes + musk-harness-roles 为 collection，ai-client 为 file + 创建默认文件），`/api/modules` 现暴露 7 模块。顺带修复 E2E 点击选择器为精确匹配（"Roles" vs "Harness Roles" 子串歧义）。 | `registry.rs` DEFAULT_REGISTRY_ATOM |
| 002 | 已知限制 | **§4.2 "v1 不支持新增整个 provider 块" → 已闭合（Plan 005）**：merge 对对象值+非现有子节点创建子节点块；新增 `DELETE /api/config/:id/blocks/:name`；ConfigEditor 增删按钮。实机 ADD→enum 可见→DELETE→消失闭环验证。 | `project.rs` merge_node_body / `main.rs` delete_block |

## 🟡 一致性遗漏

（无未修复项）

## 🟢 已知限制

| Plan | Category | Description | Reference |
|---|---|---|---|
| 002 | 已知限制 | 通用编辑器 PUT 整文件重写，丢注释/重排格式（auto-atom AST 不保留 span/comment）；`.bak` 缓解 + 首次保存确认。 | `src/lib/api.ts` confirmSaveOnce |
| 002 | 已知限制 | modes 是 builtin（无磁盘目录），`/api/enums/dir/modes` 返回空 → 控件降级为自由文本（设计行为）。 | `scalar_fields.at` fallback 分支 |
| 003 | 已知限制 | **remote custom 协议已移除（Plan 006 §1）**：`createComponent(Vue)` 动态加载无声明式等价物且无真实使用者；custom kind 模块现渲染移除提示，`examples/remote-module` 归档至 `archive/`。原"无沙箱/无版本协商"两项随之失效。 | `app_shell.at` custom 分支 |
| 003 | 已知限制 | `/api/enums/self/:id/providers` 用"子节点有 `kind` prop 即 provider"启发式；非 provider 子块若带 kind 会被误判（仅影响下拉选项）。 | `backend/src/main.rs` enum_self_providers |
| 006 | 已知限制 | 前端 Auto 化后 2 张截图与手写版有非布局性像素差——**010 已定量**：css-era 基准像素 diff 01-ai-daemon 1.88% / 02-auto-musk 1.59%（L3 光栅量级，e2e 全绿）；TableField 单元格生成 `v-model` 深写与 `$event` 重建并存（行为正确）。 | `auto/README.md` 双端一致性 |
| 006 | 已知限制 | 21 条 DSL gotcha（G1-G21）以 workaround 形态存在（静默降级/吞链/编译陷阱），见 `auto/README.md`——待 auto-lang 回填后逐条删除。 | `auto/README.md` |
| 011 | 退役登记 | 旧 Rust daemon `backend/` 由 Auto 版外部 back `auto-os-config-back/` 取代(#[api] 契约 + Plan 061 cdylib 桥 + axum 双传输,端口沿用 17701)——源码归档 `archive/backend/`,e2e.sh 服务源已切换。活代码引用清零。 | `archive/backend/`、`auto-os-config-back/` |
| 007 | 已知限制 | **vm 轨 v1 偏差 → 009/010 终态**：侧栏分组折叠 ✓ 集合过滤 ✓ accent 持久化 ✓ 均已平（e2e-vm 断言在案）；字段顺序字母序已由 446 批三 D6 preserve_order 修复（**偏差登记已撤**，2026-08-29）；**仍开放**：select 控件 vm 渲染缺位、table thead 内置暗色——已定性为上游缺口（446 §P4/P5）。 | `docs/plans/010-*` 残差台账 |
| 007 | 已知限制 | **vm 后端薄弱区 → auto-lang Plan 446**（`auto-lang/docs/plans/446-vm-backend-os-config-field-report.md`）：批一（J1/J2 收口、渲染修复）+ 批二（A1/E1/E2/B1）+ 批三（D1/D6/G1、D2/D3 验证解除）已陆续落地；**J4/MCP 轮询硬崩溃终态：010 全程未再现**（健康探针 500ms×60s SURVIVED + e2e-vm/对拍十余次 boot 零崩溃），诊断探针 `scripts/vm-probes/` 三件已撤（2026-08-28 T12 裁决）；**Plan 010 新增 §P 增补 7 项**（U1 事件冻结 P0 / U7 loop 字段 Dot 求值链不一致 P1 / U3 截图通道 P1 / U4 select 缺位 P1 / U2 type×onchange / U5 thead 样式 / U6 快照空壳竞态），观察基线 `1487b5c5d`。 | auto-lang Plan 446 §P（commit e06fb31e0） |
| 007 | 已知限制 | vue codegen 对 widget 内 `use XStore: Store` 直连导入生成错误路径（`@/stores/useXStore` 应为 `src/stores/auto/`）——vm 专属组件已从 web 部署排除（regen.sh VM_ONLY 清单）规避；vue widget 若需直连 store 仍会踩（006 惯例 ext facade 即为此）。 | `auto/gen/regen.sh` |
| 007 | 已知限制 | e2e-vm 依赖 MCP 通道时序（快速连发偶发丢响应），等待阈值已加固；vm 实例偶发闲置死亡（疑似环境/GPU，非代码路径）。**010 补充**：autoui_snapshot 偶发空壳树（105B，空壳期可 >8s，446 §P6）——capture/e2e 已加非空重试缓冲。 | `scripts/e2e-vm.mjs`、`scripts/track-parity/capture.mjs` |
| 010 | 已知限制 | **vm 轨对拍残差**（css-era 基准 00 视图 0.00% 零回归前提）：侧栏 0.97%、最复杂编辑器视图 6.72%；残差主项=上游缺口（446 §P）+ L3 光栅层（字体光栅/hover 缺失/select 形态/滚动条/emoji fallback，登记不入门禁）。U1 事件冻结以门禁段序绕行（集合段排最后）；roles 详情态截图超时（U3）capture 跳过、实机走查覆盖。 | `docs/plans/010-*` §残差台账/§附录 |
| 013 | 已知限制 | **AutoTerm vue 轨未适配**：本计划验收面=vm 桌面（OS-013 §变更摘要）；registry 新增模块对双轨侧栏均可见，但 vue 部署树（regen 未跑）App.vue 无 autoterm_page 分发臂——vue 侧点击 AutoTerm 项无自定义视图（回退通用表单面）。**012 复审精确化（2026-09-07）**：app.at 真源已含 autoterm 臂/Tick 节拍，任何 regen 都会物化 App.vue+AutoTermPage.vue+useAutoTermStore.ts 三件，其中 store 对 `Term` 为无导入裸引用——vue-tsc 必红；收口需 Term web shim（或 regen 排除规则）+ app.at 新增臂的 vue codegen 兼容核验（`<terminal>` 标签 vue 侧未接线）。 | `auto/src/front/app.at`、`auto/gen/regen.sh` |
| 562迁移 | 已知限制 | **562 侧栏族迁移（ebf0076，直接提交无计划文件）漏更 vue e2e 锚**：nav 族退役后 nav-item/nav-name marker 与 data-active 契约锚消失，三套件选择器全红（该提交只验 regen/build/vm 冒烟）。012 复审已修（marker 按惰性测试钩子惯例补回 sidebar.at + theme 激活锚改 `[class*="bg-primary/10"]`）；~~parity 台账未重基线~~ → **已重基线**（010 T17 连带，2026-09-07：vue-vs-vm 8 视图新基线 00=6.04/01=7.59/02=2.75/03=2.77/04=3.73/05=3.66/06=3.00/07=2.13，见 010 §残差台账·重基线；00 涨幅主项=562 sidebar 族形态差+概要页改版，无结构性红块）。 | `auto/src/front/sidebar.at`、`scripts/track-parity/` |
| 012复审 | 已知限制 | **e2e-vm Test-connection 断言依赖 aaid 在线**：门禁只认 ok/fail，aaid（:17654）离线时 honest 终态 unreachable 判 FAIL（vue 侧门禁容忍离线，双轨口径不一致）；另 press('Test', 2000) 窗口偏紧偶发按钮未及渲染。非代码回归（干净 HEAD 对照同挂，aaid 拉起后全绿）。 | `scripts/e2e-vm.mjs` |
| 009复审 | 已知限制 | **N1 类串白名单 lint 未交付（obsolete by supersession）**：check-style-classes.mjs 从未落地，治理对象（手写 `*_vm.at` 类串）已随统一视图 + 012/562 契约组件化整体退役；若未来回退手写类串形态需重新评估 policing。 | `docs/plans/archive/009-*` 复审记录 |
| 009复审 | 已知限制 | **阶段一四项 vue 微残差（vs css-era）**：编辑器首存确认行内条（css-era 为 window.confirm）/ 编辑提交时机 blur·回车（css-era 逐键 live-apply）/ theme_picker ✓ 文本勾（css-era svg）/ modal 背板点击不关闭（.at 视图无法判 e.target）。头部补录在案、量级微小，正式登记以防静默。 | `docs/plans/archive/009-*` 复审记录 |
| 013 | 已知限制 | **stdlib 运行期安装副本同步**：`use auto.term` 模块文件解析真根=~/.auto/libs/stdlib/auto（find_std_lib 落点，非仓内 stdlib/）；上游无分发机制，`scripts/deploy-autoterm.sh` 收编（幂等）。auto-lang 侧 term{,.vm}.at 更新后需重跑部署。 | `scripts/deploy-autoterm.sh` |
| 013 | 已知限制 | **MCP 陈旧 vnode id press 竞态**：.Tick 200ms 重建滚动 vnode id，快照→action 窗口内 id 失效——单次 press 可能落空或误触（实测误触导航离页）。smoke 以重试+ensureTermPage 复位绕开；上游候选=id 锚定（元素稳定键）。 | `scripts/autoterm-vm-smoke.mjs` |
| 013 | 已知限制 | **宿主直关窗口的引擎子进程清理未显式验证**：Close=free 在案；用户直接关桌面窗口时的 cmd 子进程孤儿化行为未测（ConPTY 随进程退出的清理预期成立，观察项）。 | `auto/src/front/autoterm_store.at` |
| 013 | 已知限制 | **interrupt 双投递对 cmd 的击穿副作用**：桌面实测 interrupt 后会话可整体退出（Control-Break 双投递）而非仅中断当前命令——003 §4.1 语义边界内，smoke 以统计/Control-Break/退出三态证据判定。 | `scripts/autoterm-vm-smoke.mjs` |
| 020复审 | 一致性遗漏 | `require_module_at` 内联重写了 `merged_registry()` 的 baseline + `merged_with_dropins` 两行，语义一致但需同步演化（如 drop-in 路径规则变化）。建议收敛为单一构造点。 | `auto-os-config-back/src/core.rs` |
| 020复审 | 已知限制 | 「非 `NotFound` 读错误不回落」一支只有代码走查，无直接单测（Windows 难以稳定构造权限拒绝读错误）；实现为 `Err(e)` 原样报出，正确性经走查确认。 | `auto-os-config-back/src/core.rs::read_file_module_at` |
| 020复审 | 已知限制 | **设置应用重开后主题高亮不反映已保存值**（`d06-r05` 装机复验暴露；布尔被写成字符串 `"false"`，是否相关待查）。归属 auto-os 债务 `OS109-CONFIG-THEME-READBACK`（open），本仓未修，另立计划。 | `auto/src/front/desktop_store.at`、`desktop_page.at` |

## 📋 未来增强

| Plan | Category | Description | Reference |
|---|---|---|---|
| 004 | 未来增强 | a2r 转译树（`auto-ai/crates/ai-config/rust/`）不反映 Plan 381 serde 迁移；auto-ai Plan 016 §4.6 翻转 `[lib]` path 前需在 .at 源/转译器层面同步。 | `auto-ai/crates/ai-config/rust/Cargo.toml` |
| 002 | 未来增强 | `backend/src/config_root.rs` 硬编码 `~/.config/autoos`，无环境变量覆盖（本地单用户工具可接受）。 | `backend/src/config_root.rs` |
| 001 | 未来增强 | `index.html` 的 `window.process` 浏览器 polyfill 是历史残留（Vue dev 模式需要），可随依赖升级评估移除。 | `index.html` |
| 006 | 未来增强 | api.at（`#[api]` 契约 → 生成 client/server）未接入——fetch 传输层保留手写 `src/lib/api.ts`；接入后可删大半 ext 中转。 | `src/lib/api.ts` |
| 006 | 未来增强 | ~~defineModel 深变异 🔴 上游修复提案~~ → **已闭环（2026-08-24）**：auto-lang Plan 443（`38adb1ef`）当日落地（与本仓 Phase 6 提案殊途同归），新 exe regen 后全部 model 变量回归 `ref<>`，深变异运行时实证修复；运行时 canary 并入 auto-lang `041-model-deep-reactivity`（`ab34fa9f`）。本仓 D5/不可变重建**升格为跨后端规范继续保留**（ext 投影与 val 镜像不删）。 | `docs/plans/006-frontend-auto-ization.md` §3 Phase 6 |
| 006 | 未来增强 | ~~桌面版（render: "vm"/"rust"）待立项~~ → **已落地（Plan 007，2026-08-25）**：vm 桌面版与 vue web 版并存（单工程 `-r vm` 切换 + back.api 双解析），`node scripts/e2e-vm.mjs` 为 vm 轨门禁。 | `docs/plans/007-frontend-vm-desktop.md` |
| 007 | 未来增强 | vm 轨功能补齐候选：集合过滤、分组折叠、真 select/popover（待上游修复）、markdown 渲染（待平台协议 comrak 实现）、表格编辑器、块增删、exe 分发（auto build -r vm a2c 链）。 | `auto/README.md` vm 章节 |
| 010 | 未来增强 | **导航/列表语义化演进**：侧栏与集合列表行现以 `<button>` 模拟（CSS 原版基线自身即 button + vm 轨仅 Button 可交互的双端交集）。标准 Web 形态为语义 `<nav>` + 列表 + `aria-current="page"`（WAI-ARIA APG；shadcn-vue Sidebar / el-menu / v-navigation-drawer 均为专用组件族）。演进路径：① vue codegen 将约定标记类（如 `nav-item`）元素包装为 `<nav>`/`<a aria-current>` 输出——web 语义白拿、vm 渲染不受影响；② 长期随上游 Plan 455/457（shadcn-vue 组件内置）落地 Sidebar 内置件，`.at` 一行声明、双端各自渲染原生等价物。已随 T11 回报稿附录 F1 提交 446/457 渠道。 | 本行 + `docs/plans/010-vm-track-parity.md` §附录 F1 |

## 🔴 高风险

（无——当前架构无 UB/数据损坏级风险。）
