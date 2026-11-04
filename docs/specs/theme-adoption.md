# 主题采纳合同（theme-adoption）

> 来源：auto-os/PLAN-057（2026-11-04 work 候选 T-03）。宿主主合同：
> auto-os `docs/specs/shell/host-theme-policy-and-delivery.md`；
> 本批登记页：auto-os `docs/specs/apps/product-theme-batch-057.md`。

## 消费形态

- **固定快照**：`auto/vendor/themes` = UI 管理渠道发布的官方主题包快照
  （`themes` 0.2.0，内容 digest
  `9fa07742dc68aa5377ae06cb2d966386002063f184c515b6c5dddf8a6bef838e`，
  per-file sha256 与源包校验同律）。快照不可二次编辑、非第二权威源；
  升级 = UI 发新快照替换 + 本仓重验。pac 在 `auto/` 子根，dep 路径
  相对 pac 解析。
- **pac 声明**：`dep themes { path: "vendor/themes" }`；`theme` 键保持
  缺省 = **follow 宿主**。本仓 pac 原无显式 theme 键，无退役项。
- **源内导入**：`use themes.themes: Auto`（C-11 收集链注册，031 合同）。
- **design 默认**：Theme store `dark_mode` 根状态派生（theme_store
  plan010 T15/T16 渲染器每帧读根状态；默认 true=暗色，与 store
  `mode="dark"` 启动默认等价）；`autoos-ui.json` 偏好持久化链
  （loadMode/saveMode/loadAccent/saveAccent）保持为独立默认腿与
  legacy 字段。

## 053 policy 收敛（本仓专属面）

- **宿主是 policy 唯一真源**。Desktop 模块页（desktop_page/desktop_store）
  新增「主题包策略」卡：family（未选/Auto/Solarized）× mode（浅色/深色/
  跟随系统），写侧只写 `theme_family`/`theme_mode` 两键，经既有
  `PUT /api/config/desktop` 链（Plan 504 config-plugin-architecture——
  daemon :17701 与桌面宿主、设置窗三方操作同一 `apps/desktop/config.at`）。
- 宿主 config 外写轮询差分臂（P041 双路径）把变更送 053 **唯一提交入口**：
  stage 校验（family 在目录/mode 被声明）→ version/digest 回填 → 原子
  落盘 → publish revision（+1）。拒绝（未知 family/mode 未声明/包目录
  不可用/落盘失败）→ 具名原因回 shell 状态面（`__theme_error`），内存
  policy 与盘面保旧；os-config 刷新读回呈现保旧值。
- `theme_rev` = 宿主单调 revision，**只读回显**，外部写方不手改
  （auto-ui desktop_config.rs 字段契约）；family 未选时 mode 键不动。
- 既有 mode/accent 与其他设置/字段（dock/壁纸/透明度/通知/模块/daemon/
  集合编辑器）零触碰。

## 豁免与不变量

- 品牌 accent 五圆点（固定 hex 常量，ThemePicker/desktop_page 双入口）
  为 App 命名空间豁免。
- 原完整适用门在采纳前后保持：`scripts/e2e.sh`（:17700+daemon 28 断言）、
  `node scripts/e2e-vm.mjs`（14 断言）、`node test-theme-switch.mjs`
  （accent 传播）、`npm run build`（typecheck）结果见批次页回填。

## 验证与测试设施（os-057 冻结工具链：auto.exe 8d1944dd5f66bc6d + auto-ui-tool da5ea1569500c232）

- 运行 env：`AUTO_LANG_ROOT`/`AUTO_WEB_ROOT`=主检出、`AUTO_BIN`=os-057
  组树 auto.exe、`AUTO_UI_TOOL_BIN`=组树工具；daemon 先
  `cargo build`（auto-os-config-back，产品仓自有 Rust，PLAN-057 已构建）。
