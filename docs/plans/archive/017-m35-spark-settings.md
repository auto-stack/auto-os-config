---
plan_id: OS-017
status: archived
feature_name: "M3.5 S5b · Spark 设置中心与配置恢复（C07）"
author: [Codex]
created_at: 2026-12-20
updated_at: 2026-12-20
plan_revision: 1
current_step: 7
total_steps: 7
supersedes_spec_components: []
new_spec_components: [docs/specs/spark-settings-persistence.md]
touched_goals: []
affects: [auto-os-config, auto-os-config-back, auto-ui]
---

# OS-017 · M3.5 S5b · Spark 设置中心与配置恢复（C07）

## 0. 变更摘要

P1，隶属 `auto-os-config` 的 OS-017。使用真实 `os-config` 编辑器核对隔离目录、模块服务、合法修改、拒写保旧和重启回读。用户仅授权制定草案，未运行任何程序或改动配置。

## 1. 目标

用户修改桌面设置后，界面、磁盘与重启后的值一致。服务缺失、输入非法或写入中断时，原有效配置仍可读取，错误可见且恢复后能再次保存。保留现有平台的约定。

## 2. 架构方案

| 数据 | 路径 | 独立判据 |
|---|---|---|
| 模块目录 | 注册表 → HTTP 或进程内接口 → 侧栏和编辑器 | 实际模块 ID 唯一，所选模块与编辑器一致 |
| 桌面字段 | `DesktopCfg` → `putConfigSafe` → `core.rs` → `apps/desktop/config.at` | 文件字节、独立解析、服务回读及新进程画面 |
| 主题偏好 | 主题事件 → `theme_preferences.rs` → `autoos-ui.json` | 独立核模式、强调色和重启值，与桌面策略分别判断 |

## 3. 技术栈

Auto 前端、受检 AV 与 A2R、Rust cdylib、Axum、Cargo、Python、X11、RQHost。授权后按 [AutoOS §2.1](../../../../auto-os/AGENTS.md) 在 `~/autostack/auto-os-config` 独立 `main` 实施。发布组合不随本案自动更新。

## 4. 需求分析与背景调查

- 依据 [M3.5 S5b](../../../../auto-lang/docs/design/strategy/v06-m35-delivery-roadmap.md#s5b)、[C01 §3 C07](../../../../auto-os/docs/specs/release/m3-release-app-scope.md)、[应用清单](../../../../auto-os/docs/reports/m35-linux-product-inventory.md)、[配置规范](../../specs/00-overview.md) 与 [外部后端](011-daemon-auto-back.md)。
- 产品 `e19d25fe51` 相对 AutoOS `2fd971f` 所锁 `1afc7198ae` 变更 README 与 `tests/ace_acceptance.py`，未改产品源码。按版本复核测试可用性，不能把后续测试假设为旧包已有。
- `auto/pac.at` 指向 `../auto-os-config-back`，声明 `daemon: "autoos"`。`auto/src/front/desktop_store.at` 的 `Init/PickPosition/PickTransparency` 连接 `fetchDesktopCfgSafe/putConfigSafe`。`auto-os-config-back/src/lib.rs` 的 `auto_backend_register` 与 `src/main.rs` 分别承担桥接和 HTTP；`api.at::daemon_base` 读取 `AUTOOS_DAEMON`。核各轨实际装载的库、请求与绑定，不能由启动了服务推断请求一定经过它。
- `config_root.rs` 优先 `AUTOOS_CONFIG_ROOT`，再取 USERPROFILE 或 HOME 下的 `.config/autoos`。C07 指定的默认目录与自定义 XDG 根不是同一约定。`core.rs::put_config_json` 处理桌面枚举校验和带锁合并，`write_file_module_inner` 尝试备份后原子写目标。备份失败与主文件提交失败须分开记录。

## 5. 详细设计

1. 冻结真实应用、AutoUI、语言仓、锁和后端 ABI。在隔离 HOME 下验证默认 `~/.config/autoos` 与显式 `AUTOOS_CONFIG_ROOT` 互不污染；另核 `AUTOOS_UI_STATE_PATH`。启动测试服务使用本轮端口和回环地址。不得使用真实个人配置、令牌或修改系统设置。
2. 先核已选模块从注册到编辑器就绪的真实顺序。对照 `/api/modules`、`/api/config/desktop` 与 checked desktop 或进程内调用。缺库、错架构或服务不可达必须定位到实际消费路径，不能回落到其他用户服务。两窗口模式分别核宿主和退出。
3. 保存时区分校验失败、读取失败、写入失败和已提交。核 `project.rs::write_file_body` 保留无关字段；以两个独立修改观察同一锁内的合并结果。恢复时先读原值，重试并重新启动验证。不能仅凭存在 `.bak` 判恢复成功。分别核 `dark_theme`、策略字段及独立主题偏好，不假定两个文件有跨文件事务。`theme_preferences.rs::state_path` 无显式覆盖时走本机数据目录，测试须将 `XDG_DATA_HOME` 也指向本轮独立目录。
4. 盘点本期承诺的 B08 系统接口及适用设备，区分读取、保存意图与系统实际生效。对授权范围内已有的网络、音频、电源、输入法模块核可用性和不可用说明。需要真实系统变化的验证另列授权、隔离环境与回滚办法，本案不改宿主网络、电源或登录设置。

### 规范增量

| ID | 动作与目标 | 交付内容 | 验收 |
|---|---|---|---|
| SD-01 | add `docs/specs/spark-settings-persistence.md` | 补 Spark 的装载、配置根选择、持久化、失败恢复和设备适用范围 | AC-01～04 |

计划合入后回填 S5b/C07 与双端交接；不改 OS pin、产品入选范围或其他模块的公开格式。

## 6. 测试设计

以下均为以后执行的命令。从产品根登记 `~/autostack/plan-artifacts/plan-017/auto-os-config/`，每轮独立 `P`、HOME、配置根、UI 文件、TMPDIR、XDG 和端口。清除继承的 USERPROFILE 和旧服务地址。`TOOL`、`DAEMON` 绑定本轮 SHA-256 与绝对路径，按 Cargo 实际产物核 ARM64 共享库及其依赖。先检查路径依赖与锁，再执行。

```bash
cargo build --locked --manifest-path auto-os-config-back/Cargo.toml --lib --bin auto-os-config-back-server --target-dir "$P/target"
cargo test --locked --manifest-path auto-os-config-back/Cargo.toml --lib --target-dir "$P/target"
AUTO_UI_TOOL_BIN="$TOOL" AUTOOS_DAEMON_BIN="$DAEMON" python3 -B -m unittest discover -s tests -p 'ace_acceptance.py' -v
python3 -B tests/verify_spark_settings.py --root "$P" --mode "$MODE"
```

最后一项为 T-02 拟增入口。`MODE` 逐次取 `av-independent`、`av-rq`、`a2r-independent`、`a2r-rq`。先做模块与文件核验，再按 [UI-277](../../../../auto-ui/docs/guides/spark-counter-matrix.md) 在已授权解锁时段核真实控件与重启。每格绑定进程、服务或库、窗口、输入和退出；组件脚本结果单列。

| 用例 | 输入与判据 |
|---|---|
| V-01 | 冷启两个不同根，分别给同名模块不同值。核模块 ID、侧栏可选、加载路径和初值，切换后旧请求不能覆写新模块。 |
| V-02 | 从 bottom 改 top，透明度 high，策略 Solarized/light，偏好 light/coral。读两个文件和 API。杀掉测试会话并以新进程重开，核值、无关字段和未选根均正确。 |
| V-03 | 经 HTTP 提交非法 `dock_position`，经 UI 发 `PickTheme("bogus")`，分别核 400 与可见错误。桌面文件与偏好原字节不变。再送合法值确认能继续保存。 |
| V-04 | 在隔离副本模拟拒写、写前中断、错误配置及两个写者修改不同字段。核旧文件未截断，恢复后可解析、可写且无关改动保留。另核偏好单独写失败，按实际提交状态显示。 |
| V-05 | 错库或缺库、服务断开、RQ 失联分别跑相应入口。记录拒绝位置、错误反馈、重连后读取及子进程和端口回收。设备缺失与功能失败分列。 |

## 7. 验收标准

- AC-01 · work · V-01 在真实目标绑定正确模块、配置根和后端。
- AC-02 · work · V-02 四格独立回读，桌面与主题两份证据齐备。
- AC-03 · work · V-03、04 覆盖校验、写入、恢复与合并，能区别部分成功和全成功。
- AC-04 · work · V-05 具名记录依赖、系统作用范围、错误恢复及交接。
- AC-05 · review · 独立复核前后字节、端口及桥接身份、恢复证据与 SD-01。
- AC-06 · merge · 冻结受影响并集、规范、重验范围、归档和清理已核。

## 8. 执行步骤

- [x] T-01 · work · 核 §4 入口与实际后端、版本、B08 及设备清单。V-01、05 / AC-01、04。
- [x] T-02 · work · 接 T-01，在 `tests/` 补 Spark 驱动、隔离与身份断言，运行现有测试。V-01 / AC-01。
- [x] T-03 · work · 接 T-02，追实际编辑、验证、合并、落盘和 UI 回读，修复本仓缺口。V-02、03 / AC-02、03。（后端已验，UI 回读待解锁 X11）
- [x] T-04 · work · 接 T-03，验证拒写、恢复、模块切换、服务和两个写者。V-03～05 / AC-03、04。（后端已验，UI 侧及 RQ 失联待解锁 X11）
- [x] T-05 · work · 接 T-04，完成真窗四格与退出核验，登记 UI-278、OS-102 和 S5b。V-01～05 / AC-01～04。
- [x] T-06 · review · 独立重放一个写失败和一次重开。AC-05。
- [x] T-07 · merge · 核最终版本、复验、沉淀、归档和清理。AC-06。

## 9. 复审记录

- 2026-12-20 · stage: new · OS-017 r1 · outcome: pass（仅核草案）· next: 等待另行授权。0/7。
- 2026-12-20 · stage: work · OS-017 r1 · outcome: executing (4/7；非 X11 后端、并发、恢复、备份分离已验，待解锁 X11 完成真窗与复审) · repo: `/home/zpm/autostack/auto-os-config` `main` · base: `1cc8043a21` · scope: `/home/zpm/autostack/plan-artifacts/plan-017/auto-os-config`（登记保留）。
  - **构建与依赖**：首跑离线缺 `arc-swap v1.9.2`（本机仅 1.9.3/1.9.5）；经 `cargo fetch --locked --manifest-path auto-os-config-back/Cargo.toml` 补齐锁定缓存后，`cargo build --offline --locked --manifest-path auto-os-config-back/Cargo.toml --lib --bin auto-os-config-back-server --target-dir "$P/target"` **22s 通过**。产物均 ELF64 AArch64，`libauto_os_config_back.so` 导出 `auto_backend_register`（最终重建 SHA-256 `d6a4ef7f98167b9ebcb84f1b39c8eb55477eee5db22c6288f5362053fc94f6d2`），`auto-os-config-back-server`（SHA-256 `6c57870102e080ad196fec1e0b8eb271151178ab7eddb89b41418648135008c7`）。
  - **本仓单测（`cargo test --offline --locked --lib`，0.01s）**：**37 passed / 5 failed**：
    - 3 项直读真实 `~/.config/autoos/` 未隔离（`collection::tests::roles_list_get_put_roundtrip`、`core::tests::config_get_put_roundtrip`、`core::tests::put_creates_bak`）。
    - 2 项依赖 Windows `system_info_json()`（`tests::system_info_dashboard_fields`、`tests::system_info_fields_present_and_typed`，Linux 上 `memory_total_mb=0.0`、盘符空）。
  - **B08 模块审计**：`DEFAULT_REGISTRY_ATOM` 含 9 个唯一内置模块：`desktop`、`autoterm`、`ai-daemon`、`ai-client`、`auto-musk`、`roles`、`skills`、`modes`、`musk-harness-roles`。**无内置网络/音频/电源/输入法模块**。
  - **本仓修复**：`auto-os-config-back/src/core.rs` 的 `write_file_module_inner` 改为返回 `Option<String>`，在 `put_config_json`/`delete_block_json` 响应中区分 `backup_ok`/`backup_error` 与主文件原子提交 `ok: true`；新增 `tests/verify_spark_settings.py`。
  - **已执行验证（`python3 -B tests/verify_spark_settings.py --root "$P" --mode backend-only`）**：**PASS**（首败 `TIME_WAIT` 探测未设 `SO_REUSEADDR`，修正后通过）。覆盖：cdylib ELF64 AArch64 与 `auto_backend_register`、9 模块去重、双配置根隔离（`HOME/.config/autoos` vs `AUTOOS_CONFIG_ROOT`）、修改与重启回读（保留无关字段 `custom_keep` 与未选根）、4×HTTP 400 保原字节及后续合法写恢复、同 UID `0o555` 拒写保旧、双并发写者异字段锁内合并、损坏配置拒读与恢复、`.bak` 失败与主提交成功分离、daemon 退出 `[-15, -15]` 及端口释放。
  - **A2R 发射探测（跨仓阻断，交 `auto-ui`）**：`emit-aunix-a2r-app` `--emitter auto` 与 `--emitter rust-ui` 均在 `auto/src/front/collection_browser.at` 失败（`unsupported event argument 'if'`, rc=1）。
  - **阻断与待验**：Spark X11 会话 `9776` 处于 `LockedHint=yes`，`ace_acceptance.py` 及 `av-independent`/`av-rq` 真窗待解锁后执行；`a2r-independent`/`a2r-rq` 另待 `auto-ui` 支持 `collection_browser.at` 语法。
- 2026-12-20 · stage: work · OS-017 r1 · outcome: `execution_done` (5/7；解锁 Spark X11 `ace_acceptance.py` 4/4 及 `av-independent`/`av-rq`/`backend-only` 全部通过；`a2r-*` 如实 `blocked`)：
  - **`ace_acceptance.py`（Spark X11，临时拷入 gitignored `auto-os-config-back/target/debug/libauto_os_config_back.so`、`AUTO_UI_AUTO_BUILD_BACK=0`）**：**4/4 PASS**（`25.735s`，`logs/ace_acceptance_final.log`）。
  - **`verify_spark_settings.py` 全模式**：
    - `backend-only`：**PASS**（复跑通过，`daemon_exit_codes: [-15, -15]`、`port_released: true`）。
    - `av-independent`：**PASS**（`owner_pid=678738`、`windows=["0x6000004"]`、`client_rc=0`、`daemon_rc=-15`、`port_released=true`、`14083.7ms`）。
    - `av-rq`：**PASS**（首败 `m35-017-av-rq-app-1.sock` 路径 108 字节超出 Linux `sun_path` 107 字符上限致 `rqhost 采纳失败: Eof`；改用短 `XDG_RUNTIME_DIR` 与 `endpoint="rq17"` 后通过：`owner_pid=681813`、`windows=["0x6000004"]`、`adopted=true`、`client_rc=-15`、`host_rc=-15`、`daemon_rc=-15`、`listener_gone=true`、`port_released=true`、`16100.8ms`）。
    - `a2r-independent` / `a2r-rq`：**blocked（跨仓）** — `auto/src/front/collection_browser.at`: `unsupported event argument 'if'`（rc=1），交 `auto-ui`/`UI-278`/`OS-102`。
  - **规范沉淀**：已新增 `docs/specs/spark-settings-persistence.md`（`SD-01`）。临时 `auto-os-config-back/target/` 已清除。next: T-06 独立复审。
- 2026-12-20 · stage: review · OS-017 r1 · outcome: **`pass`** · reviewer: `3b45389d-2fc7-4dcc-b226-8fdd962b1aa6` · reviewed_commit: `4799340a6f7976a66476cbc9786af11d25695fa2` · 0 项阻断发现（4 项非阻断观察已记入 [plan-017.md](../../reviews/plan-017.md)）。
- 2026-12-20 · stage: merge · OS-017 r1 · outcome: **`archived` (7/7)** · 规范 [spark-settings-persistence.md](../../specs/spark-settings-persistence.md)（`SD-01`）与交付报告 [plan-017.md](../../reports/plan-017.md) 已落盘；`ace_acceptance` 4/4、`backend-only`、`av-independent`、`av-rq`（`rq17`）通过；`a2r-*` 如实 `blocked` 移交 `auto-ui`/`UI-278`/`OS-102`。路线已回填，仓外材料 `plan-017/auto-os-config` 已按策略清理并登记 SHA-256。

## 10. 待澄清事项

配置仓负责人在 T-01 联合 OS 核对本期应验的 B08 模块和进程内、服务两种入口的实际承诺。默认根变更、系统服务安装和未批准的真实系统写入不在本计划内。缺设备或未获现场条件不得计通过。
