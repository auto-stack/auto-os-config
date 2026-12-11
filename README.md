# auto-os-config

AutoOS unified settings center — one daemon, one generic editor, for **every**
config module. An Auto language frontend (generated to Vue 3 by `auto build`)
+ a small Rust backend that read/write any `.at` (auto-atom) config file
directly, with zero per-module code.

```
┌─────────────┬──────────────────────────────────────────┐
│  Sidebar    │  <ConfigEditor :module-id="…" />         │
│             │     or <CollectionBrowser />             │
│ 🔌 AI Daemon│     or <DaemonView />  (the one custom)  │
│ ▼ Harness   │                                          │
│    🧩 Skills│  A form auto-rendered from the config    │
│    🎭 Roles │  file's shape — no hand-written page.    │
│ 🦌 Auto Musk│                                          │
└─────────────┴──────────────────────────────────────────┘
   vite (:17700)  ──/api──▶  auto-os-config-daemon (:17701)
                                  reads/writes ~/.config/autoos/*.at
```

The whole point: **different config modules are registered separately, but their
implementation is unified** — as if they lived in one project. A new module with
a new `.at` shape gets a working, validated editor for free; only genuinely
custom UX (e.g. "test the daemon connection") needs a hand-written component.

## Architecture (Plan 002)

Three pillars:

| Pillar | Role | Location |
|---|---|---|
| **① Unified daemon** | The only config read/write service. URL → file path by convention (`~/.config/autoos/`). Replaces each module shipping its own config API. **Plan 011: Auto 版外部 back**（`#[api]` 契约 + cdylib 桥 + axum 双传输；旧 Rust daemon 已归档 `archive/backend/`）。 | `auto-os-config-back/` |
| **② Generic editor** | Renders a form from the `.at` data *shape* + a few key-name conventions. New module = zero frontend work. | `auto/src/front/config_editor.at` (→ `src/components/ConfigEditor.vue`) |
| **③ Module registry** | Declares each module's id + file/dir. | `auto-os-config-back/src/registry.rs`, `auto/src/front/modules_store.at` |

See [`docs/designs/config-plugin-architecture.md`](docs/designs/config-plugin-architecture.md) for
the architecture design, and [`docs/plans/archive/002-unified-config-daemon.md`](docs/plans/archive/002-unified-config-daemon.md)
for the implementation plan, decisions, and trade-offs.

### How the generic editor decides which control to use

No per-file schema. `inferField(key, value)` maps the value's shape + a few
key-name conventions to a control:

| auto-atom shape | convention | control |
|---|---|---|
| `bool` | — | toggle |
| number | — | number input |
| string + key matches `/_key$|api_key|secret|token|password/i` | secret | **password** (masked) |
| `[roles\|skills\|modes]` | harness trio | **multi-select** (options from the dir scan) |
| other scalar array | — | tag input |
| `tier` / `model_tier` | closed enum | **select** (min/lite/mid/pro/max) |
| `default_provider` | self-referential | select (providers defined in the same file) |
| `default_mode` | dir enum (empty if builtin) | select, falls back to free text + hint |
| `[{obj, obj}]` | homogeneous objects | **table** (add/remove rows) |
| table column `provider` | cross-module enum | **select** (providers of the `ai-daemon` module — e.g. a roles `models` candidate chain); free text when the enum is empty |
| nested object | — | collapsible subform (recursive) |

## ACE desktop runtime

The installed Windows desktop supports AV and A2R. Settings obtains module rows and groups through the checked backend interface. When the app declares an external native backend, the desktop loads that library and surfaces a backend load error if the library is unavailable. The hybrid split backend serves 47 application routes through the native backend and seven terminal routes through checked AV dispatch. Terminal handles belong to the backend session. Releasing a session invalidates its handles.

The `ace-candidate` installer can stage the Windows terminal runtime beside the desktop using `--terminal-runtime-dir`. Installation verification checks the terminal DLL and Ctrl-C helper against the recorded hashes.

## Historical Desktop (VM) track — Plans 007 and 010

The same `auto/` view sources build BOTH tracks (single source, no `*_vm`
forks — one widget tree, two backends):

```sh
python tests/ace_acceptance.py -v   # ACE package-lane acceptance suite (isolated AUTOOS_CONFIG_ROOT / AUTOOS_UI_STATE_PATH / AUTOOS_BACK_PORT)
./scripts/e2e.sh              # web track gate (vite :17700 + Playwright, 28 assertions)
node scripts/e2e-vm.mjs       # desktop track gate (auto run -r vm + MCP, 14 assertions, self-healing)
node scripts/track-parity/capture.mjs --track vue|vm   # dual-track pixel capture
cd auto && auto run -r vm     # launch the desktop window manually
```

The vm track connects to the same daemon directly (`AUTOOS_DAEMON` env
overrides). Cross-track consistency is verified by the pixel-parity harness
(`scripts/track-parity/`, plan 010): same view source, same daemon, per-view
diff ledger — sidebar 0.97%, worst editor view 6.72% against the css-era
baseline (residuals are registered upstream gaps, see
`docs/plans/010-*` 残差台账). See `auto/README.md` for the dual-backend
coding rules (VG list, vm-compat vocabulary) and the consistency chapter.

## Quick start

```sh
# 1. Backend daemon (axum, :17701) — reads/writes ~/.config/autoos/*.at
cd backend && cargo run                 # → http://127.0.0.1:17701

# 2. Frontend (vite, :17700) — proxies /api → :17701
cd .. && npm install && npm run dev     # → http://localhost:17700
```

Open http://localhost:17700. The sidebar lists the modules; click one to edit.
**Only the AI Daemon's "Test connection" button needs another service online**
(aaid :17654, to actually call the LLM) — everything else works offline against
the config files.

## The frontend is Auto language source (Plan 006)

Everything under `src/components/` and `src/stores/auto/` is **generated** from
Auto (`.at`) sources in [`auto/src/front/`](auto/src/front/) — never edit the
generated files. The handwritten remainder is the bootstrap only:
`index.html`, `src/main.ts` (7-line mount), `src/styles.css` (CSS-variable
design system), `src/lib/api.ts` (fetch transport + projections),
`src/editor/types.ts` (the infer engine).

```sh
# edit auto/src/front/*.at, then:
bash auto/gen/regen.sh        # .at → gen/ → sed-rewrite → src/components/ + src/stores/auto/
npm run build                 # vue-tsc + vite (the typecheck gate)
./scripts/e2e.sh              # three Playwright suites
```

Never run `auto run` / `auto build` from the repo root (it overwrites real code
with placeholders). DSL gotchas and architecture conventions (descriptor-driven
forms, no deep mutation) are documented in [`auto/README.md`](auto/README.md).

### End-to-end tests (Playwright)

```sh
node test-generic-editor.mjs      # ai-daemon + auto-musk (Shape A)
node test-collection-editor.mjs   # roles + skills (Shape B)
node test-theme-switch.mjs        # accent propagation across surfaces
```

Each does a full create → edit → save → verify-file round-trip headlessly.

## Registering a new module (zero edits to auto-os-config)

A third-party module registers itself by dropping **one `.at` file** into
`~/.config/autoos/modules.d/`. The daemon scans that directory at startup and
merges it with the built-in registry; the frontend fetches the result from
`/api/modules`. No edits to auto-os-config's source. The declaration uses the
**auto-atom** format — the same `.at` format as every other config under
`~/.config/autoos/`, so the whole config tree is consistent and drop-in files
are themselves editable by the generic editor.

### Generic editor module (the common case)

Create `~/.config/autoos/modules.d/my-module.at`:
```text
module {
    kind : file               # or collection for a directory of entities
    id : "my-module"
    file : "my-module.at"     # relative to ~/.config/autoos/
    root : "mymod"            # expected root node name
    name : "My Module"        # sidebar display (optional; falls back to id)
    icon : "🔧"               # emoji or short string
    description : "What it configures"
    group : ""                # optional; non-empty clusters into a section
}
```
Restart the daemon. The module appears in the sidebar and renders a working,
validated form (selects, multi-selects, password fields, tables) from its `.at`
shape — **no frontend code at all**.

### Custom-UX module (when you need bespoke UI)

> **Removed in Plan 006.** The remote `createComponent(Vue)` protocol was
> retired with the frontend's Auto migration — declarative sources have no
> equivalent for dynamically loading third-party Vue bundles, and the protocol
> had no real users. `custom`-kind drop-ins now render a removal notice; the
> reference implementation is archived at [`archive/remote-module/`](archive/remote-module/).
> If a module needs bespoke UX, the path today is: extend the generic editor's
> conventions (infer engine) or add a builtin view like DaemonView.

## Notes & limitations

- **Write-back reformatting.** Saving rewrites the file from its parsed AST: it
  normalizes indentation, re-quotes bare identifiers (`zhipu` → `"zhipu"`,
  semantically identical), and **drops comments**. A `.bak` backup is written
  next to every file before each save; the first save in a browser asks for
  confirmation. Field order is preserved (insertion-ordered).
- **No new top-level blocks via the editor (v1).** The merge updates existing
  fields/rows; adding a brand-new named block (e.g. a whole new provider in
  `ai-daemon.at`) isn't supported — edit the file by hand for that.
- **Config root** is `~/.config/autoos/` (resolved via `dirs::home_dir()`),
  matching the convention used across auto-ai / auto-musk. On Windows this is
  `C:\Users\<user>\.config\autoos\`.
- **Skills are read-only** in v1 (they're Markdown prompts, not settings).

## 主题（auto-os/PLAN-057 接入）

本产品已接入 AutoUI **官方主题包**正式消费面（2026-11-04，PLAN-057 T-03）：

- `auto/vendor/themes` 为 UI 管理渠道发布的固定版本快照（`themes` 0.2.0，
  内容 digest `9fa07742dc68aa5377ae06cb2d966386002063f184c515b6c5dddf8a6bef838e`），
  经 `auto/pac.at` `dep themes` 消费；快照不可二次编辑、非第二权威源。
- 主合同（宿主策略/通知/持久化/拒绝语义）在 **auto-os/PLAN-057**
  （`auto-os` 仓 `docs/plans/057-desktop-utilities-theme-adoption.md`
  与其 canonical specs）：pac 无显式 `theme` 键 = **follow 宿主**（宿主策略
  完整快照 > 本 `design` 默认 > legacy 回退）；`auto/src/front/app.at`
  `design { theme: "Auto", mode: dark_mode 派生 }`（Theme store 根状态，
  默认暗色语义不变，`use themes.themes: Auto` 注册收集链——C-11 合同）。
- **053 policy 收敛（PLAN-057 T-03 专属）**：宿主是 policy 唯一真源。
  Desktop 模块页新增「主题包策略」卡——family（未选/Auto/Solarized）×
  mode（浅色/深色/跟随系统）经既有 `PUT /api/config/desktop` 链写
  `theme_family`/`theme_mode` 两键（Plan 504 config-plugin-architecture
  同一文件单源承诺），宿主 config 外写轮询差分臂送 053 唯一提交入口
  （stage 校验→version/digest 回填→publish revision；拒绝具名保旧，
  刷新读回呈现）。`theme_rev` 只读回显，外部写方不手改。既有 mode/accent
  偏好（autoos-ui.json，Theme store loadMode/saveMode）保持为独立默认腿
  与 legacy 字段，其他设置/字段零触碰。
- 品牌 accent 五圆点（固定 hex 常量）为 App 命名空间豁免；模块配置、
  daemon、集合编辑器等业务面不受换肤影响。
