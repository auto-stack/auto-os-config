//! core — 端点共享核心(T4 起):同一实现供 cdylib 桥(vm merged 直调)与
//! axum bin(vue HTTP)双传输消费,单实现双语义来源(Plan 011 复审记录 §T1
//! 裁决依据 2)。数据面全部落 `~/.config/autoos`(config_root 惯例不变)。

use crate::config_root::config_root;
use crate::defaults::default_source;
use crate::project;
use crate::registry::{Module, Registry, DEFAULT_REGISTRY_ATOM};

/// config root 的 unwrap 形态(collection.rs 等模块共用;root 无法解析即 panic
/// ——与旧 daemon 的 `expect("config root must resolve")` 同语义)。
pub fn config_root_unwrap() -> std::path::PathBuf {
    config_root().unwrap_or_else(|e| panic!("config root must resolve: {e}"))
}

/// baseline(内嵌 DEFAULT_REGISTRY_ATOM)+ modules.d 热注册,每次重算
/// (与旧 daemon 的 per-request merged 同语义:drop-in 运行期加入即生效)。
pub fn merged_registry() -> Registry {
    let baseline = Registry::from_atom_baseline(DEFAULT_REGISTRY_ATOM)
        .expect("default registry must parse")
        .modules;
    let root = config_root_unwrap();
    Registry::merged_with_dropins(&baseline, &root.join("modules.d"))
}

/// Resolve a module from the fresh merged view, or error(移植自旧 daemon
/// require_module;drop-in 运行期注册无需重启)。
fn require_module(id: &str) -> Result<Module, String> {
    let root = config_root_unwrap();
    require_module_at(&root, id)
}

fn require_module_at(root: &std::path::Path, id: &str) -> Result<Module, String> {
    let baseline = Registry::from_atom_baseline(DEFAULT_REGISTRY_ATOM)
        .expect("default registry must parse")
        .modules;
    Registry::merged_with_dropins(&baseline, &root.join("modules.d"))
        .find(id)
        .cloned()
        .ok_or_else(|| format!("module '{id}' not registered"))
}

/// Read a registered file module's content + expected root + relative path.
/// 目标文件不存在时回落到内嵌默认模板(PLAN-020);其它读错误原样报出。
/// 末位布尔值表示内容来自模板而非盘上文件。
fn read_file_module_at(
    root: &std::path::Path,
    id: &str,
) -> Result<(String, String, String, bool), String> {
    let module = require_module_at(root, id)?;
    let file_mod = match module {
        Module::File(f) => f,
        _ => return Err(format!("module '{id}' is a collection, not a single file")),
    };
    let path = root.join(&file_mod.file);
    let content = match std::fs::read_to_string(&path) {
        Ok(c) => c,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => match default_source(id) {
            Some(t) => return Ok((t.to_string(), file_mod.root.clone(), file_mod.file.clone(), true)),
            None => {
                return Err(format!(
                    "could not read {} ({}): {e}",
                    file_mod.file,
                    path.display()
                ))
            }
        },
        Err(e) => {
            return Err(format!(
                "could not read {} ({}): {e}",
                file_mod.file,
                path.display()
            ))
        }
    };
    Ok((content, file_mod.root.clone(), file_mod.file.clone(), false))
}

fn read_file_module(id: &str) -> Result<(String, String, String), String> {
    let root = config_root_unwrap();
    let (content, r, file, _) = read_file_module_at(&root, id)?;
    Ok((content, r, file))
}

/// file module 的绝对路径 + 相对名（读/写/锁三方共用）。
fn file_module_path(id: &str) -> Result<(std::path::PathBuf, String), String> {
    let module = require_module(id)?;
    let file_mod = match module {
        Module::File(f) => f,
        _ => return Err(format!("module '{id}' is a collection, not a single file")),
    };
    let path = config_root().map_err(|e| e.to_string())?.join(&file_mod.file);
    Ok((path, file_mod.file.clone()))
}

/// 锁内写实现（调用方已持 `<target>.lock`）：`.bak` 从当前盘值原子拷贝，
/// 再原子替换目标——备份与替换都不可能撕裂（PLAN-044；锁路径跨仓约定
/// 单源 = auto-lang `src/state_file.rs` 模块头，桌面宿主 save() 同锁）。
/// 返回 `Option<String>` 描述备份失败（主提交失败直接返回 `Err`）。
fn write_file_module_inner(path: &std::path::Path, new_content: &str) -> Result<Option<String>, String> {
    let mut backup_err = None;
    // PLAN-020:新用户首次保存时父目录尚不存在。
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(|e| format!("mkdir failed: {e}"))?;
    }
    if let Ok(old) = std::fs::read(path) {
        let bak = std::path::PathBuf::from(format!("{}.bak", path.display()));
        if let Err(e) = auto_host_runtime::state_file::atomic_write(&bak, &old) {
            backup_err = Some(format!("backup failed: {e}"));
        }
    }
    auto_host_runtime::state_file::atomic_write(path, new_content.as_bytes())
        .map_err(|e| format!("write failed: {e}"))?;
    Ok(backup_err)
}

/// Write a registered file module's content, with a `.bak` backup first
/// （`<target>.lock` 互斥下原子完成；锁超时 best-effort 降级放行，语义同
/// auto-lang `state_file::with_lock`）。
fn write_file_module(id: &str, new_content: &str) -> Result<String, String> {
    let (path, rel) = file_module_path(id)?;
    auto_host_runtime::state_file::with_lock(&path, auto_host_runtime::state_file::LOCK_TIMEOUT, || {
        let _ = write_file_module_inner(&path, new_content)?;
        Ok::<(), String>(())
    })
    .into_inner()?;
    Ok(rel)
}

// ── Shape A(single-file config,Plan 005)────────────────────────────────────

/// `GET /api/config/:module_id` → `{ "value": <body>, "meta": {file, root} }`。
pub fn get_config_json(id: &str) -> Result<serde_json::Value, String> {
    get_config_json_at(&config_root_unwrap(), id)
}

/// [`get_config_json`] 的显式根形态(单测隔离用);内容来自内嵌默认模板时
/// `meta.default` 为 true。
pub fn get_config_json_at(root: &std::path::Path, id: &str) -> Result<serde_json::Value, String> {
    let (content, r, file, is_default) = read_file_module_at(root, id)?;
    let value = project::read_file_body(&content, &r).map_err(|e| e.to_string())?;
    let mut meta = serde_json::json!({ "file": file, "root": r });
    if is_default {
        meta["default"] = serde_json::Value::Bool(true);
    }
    Ok(serde_json::json!({
        "value": value,
        "meta": meta
    }))
}

/// `PUT /api/config/:module_id`(body `{ "value": <body> }`):merge 进当前
/// AST 后序列化写盘(.bak 先行)。响应 `{ok, file, note}`。
fn validate_desktop_config_value(value: &serde_json::Value) -> Result<(), String> {
    let Some(obj) = value.as_object() else {
        return Ok(());
    };
    let checks: &[(&str, &[&str])] = &[
        ("dock_position", &["bottom", "top", "left", "right"]),
        ("transparency", &["off", "low", "high"]),
        ("theme_family", &["", "Auto", "Solarized"]),
        ("theme_mode", &["", "light", "dark", "system"]),
        ("theme_source", &["", "manual", "system"]),
    ];
    for (key, allowed) in checks {
        if let Some(raw) = obj.get(*key).and_then(|v| v.as_str()) {
            if !allowed.contains(&raw) {
                return Err(format!("invalid value for `{key}`: `{raw}`"));
            }
        }
    }
    Ok(())
}

pub fn put_config_json(id: &str, value: &serde_json::Value) -> Result<serde_json::Value, String> {
    put_config_json_at(&config_root_unwrap(), id, value)
}

/// [`put_config_json`] 的显式根形态(单测隔离用)。
pub fn put_config_json_at(
    root: &std::path::Path,
    id: &str,
    value: &serde_json::Value,
) -> Result<serde_json::Value, String> {
    if id == "desktop" {
        validate_desktop_config_value(value)?;
    }
    // PLAN-044：read→merge→write 整段 RMW 在 `<target>.lock` 内完成
    // （桌面宿主 save() 与本端点同一把锁，交错不再互相冲字段）。
    let module = require_module_at(root, id)?;
    let file_mod = match module {
        Module::File(f) => f,
        _ => return Err(format!("module '{id}' is a collection, not a single file")),
    };
    let path = root.join(&file_mod.file);
    let (written, backup_err) = auto_host_runtime::state_file::with_lock(
        &path,
        auto_host_runtime::state_file::LOCK_TIMEOUT,
        || -> Result<(String, Option<String>), String> {
            let (content, expected_root, file, _) = read_file_module_at(root, id)?;
            let new_source =
                project::write_file_body(&content, &expected_root, value)
                    .map_err(|e| e.to_string())?;
            let bak_err = write_file_module_inner(&path, &new_source)?;
            Ok((file, bak_err))
        },
    )
    .into_inner()?;
    let mut resp = serde_json::json!({
        "ok": true,
        "file": written,
        "backup_ok": backup_err.is_none(),
        "note": "rewritten from AST; comments and original formatting are not preserved — see the .bak file"
    });
    if let Some(err) = backup_err {
        resp["backup_error"] = serde_json::Value::String(err);
    }
    Ok(resp)
}

/// `DELETE /api/config/:module_id/blocks/:name` — 结构化删块(.bak 先行)。
pub fn delete_block_json(id: &str, name: &str) -> Result<serde_json::Value, String> {
    // PLAN-044：read→merge→write 整段 RMW 锁内完成（同 put_config_json）。
    let (path, _rel) = file_module_path(id)?;
    let (written, backup_err) = auto_host_runtime::state_file::with_lock(
        &path,
        auto_host_runtime::state_file::LOCK_TIMEOUT,
        || -> Result<(String, Option<String>), String> {
            let (content, root, file) = read_file_module(id)?;
            let new_source = project::delete_child_node(&content, &root, name).map_err(
                |e| match e {
                    project::ProjectError::NotFound(m) => m,
                    other => other.to_string(),
                },
            )?;
            let bak_err = write_file_module_inner(&path, &new_source)?;
            Ok((file, bak_err))
        },
    )
    .into_inner()?;
    let mut resp = serde_json::json!({
        "ok": true,
        "file": written,
        "backup_ok": backup_err.is_none(),
        "note": "block deleted; original preserved in the .bak file"
    });
    if let Some(err) = backup_err {
        resp["backup_error"] = serde_json::Value::String(err);
    }
    Ok(resp)
}

/// `GET /api/modules` 的响应体:merged registry 摊平为侧栏条目数组。
/// 字段与旧 daemon 的 ModuleEntry 逐一同名同语义(id/kind/name/icon/
/// description/group/remote/format;name 缺省回退 id)。
pub fn modules_json() -> serde_json::Value {
    let entries: Vec<serde_json::Value> = merged_registry()
        .modules
        .iter()
        .map(|m| {
            let d = m.display();
            // Plan 551 T3：字段级 widget 覆盖投影为对象映射（声明侧是
            // `field:widget` prop 数组——Node::deserialize v1 无 kids）。
            let widgets: serde_json::Map<String, serde_json::Value> = d
                .widgets
                .iter()
                .filter_map(|w| {
                    let (f, g) = w.split_once(':')?;
                    Some((f.to_string(), serde_json::Value::String(g.to_string())))
                })
                .collect();
            serde_json::json!({
                "id": m.id(),
                "kind": m.kind(),
                "name": d.name.clone().unwrap_or_else(|| m.id().to_string()),
                "icon": d.icon.clone().unwrap_or_default(),
                "description": d.description.clone().unwrap_or_default(),
                "group": d.group.clone().unwrap_or_default(),
                "remote": m.remote().map(|s| s.to_string()),
                "format": m.format().map(|s| s.to_string()),
                "view": d.view.clone().unwrap_or_default(),
                "widgets": widgets,
            })
        })
        .collect();
    serde_json::Value::Array(entries)
}

// ── T7:enums + action + health ──────────────────────────────────────────────

/// `GET /api/enums/tiers` → 封闭 tier 集 min/lite/mid/pro/max。
pub fn enum_tiers_json() -> serde_json::Value {
    serde_json::Value::Array(
        ["min", "lite", "mid", "pro", "max"]
            .iter()
            .map(|t| serde_json::json!({ "value": t, "label": t }))
            .collect(),
    )
}

/// auto-lang Plan 551 T5(D6):`POST /api/action/list-dir` 投影——给定目录
/// 的**图片文件**枚举(wallpaper_picker 数据源)。trusted 本地模型下的最小
/// 约束:只读、只报图片后缀(jpg/jpeg/png/webp/bmp/avif)的 name/path,
/// 不读内容、不列其他文件;目录不存在/不可读 → 空表(前端回退手输)。
pub fn list_dir_json(path: &str) -> serde_json::Value {
    const IMAGE_EXTS: [&str; 6] = ["jpg", "jpeg", "png", "webp", "bmp", "avif"];
    let mut out: Vec<serde_json::Value> = Vec::new();
    if path.trim().is_empty() {
        return serde_json::json!(out);
    }
    let dir = std::path::PathBuf::from(path);
    if !dir.is_dir() {
        return serde_json::json!(out);
    }
    let mut entries: Vec<_> = match std::fs::read_dir(&dir) {
        Ok(e) => e.flatten().collect(),
        Err(_) => return serde_json::json!(out),
    };
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let p = entry.path();
        if !p.is_file() {
            continue;
        }
        let is_img = p
            .extension()
            .and_then(|x| x.to_str())
            .map(|x| IMAGE_EXTS.contains(&x.to_ascii_lowercase().as_str()))
            .unwrap_or(false);
        if !is_img {
            continue;
        }
        if let (Some(name), Some(full)) = (p.file_name().and_then(|n| n.to_str()), p.to_str()) {
            out.push(serde_json::json!({ "name": name, "path": full }));
        }
    }
    serde_json::json!(out)
}

/// `GET /api/enums/dir/:kind` → 配置目录名清单(roles/modes 取 *.at 名;
/// skills 取 <name>/SKILL.md 子目录)。目录缺失 → [](前端回退自由文本)。
pub fn enum_dir_json(kind: &str) -> serde_json::Value {
    let dir = match config_root() {
        Ok(r) => r.join(kind),
        Err(_) => return serde_json::json!([]),
    };
    let mut out: Vec<serde_json::Value> = Vec::new();
    let entries = match std::fs::read_dir(&dir) {
        Ok(e) => e,
        Err(_) => return serde_json::json!([]),
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if kind == "skills" {
            if path.is_dir() {
                if let Some(name) = path.file_name().and_then(|n| n.to_str()) {
                    if path.join("SKILL.md").exists() {
                        out.push(serde_json::json!({ "value": name, "label": name }));
                    }
                }
            }
        } else if let Some(name) = path.file_name().and_then(|n| n.to_str()) {
            if let Some(stem) = name.strip_suffix(".at") {
                if !stem.ends_with(".bak") {
                    out.push(serde_json::json!({ "value": stem, "label": stem }));
                }
            }
        }
    }
    serde_json::Value::Array(out)
}

/// `GET /api/enums/self/:module_id/providers` → 文件模块里带 `kind` prop 的
/// 子节点名(provider 约定,同 auto-ai parse_provider_blocks)。
pub fn enum_self_providers_json(module_id: &str) -> Result<serde_json::Value, String> {
    let (content, root, _file) = read_file_module(module_id)?;
    let node = project::parse_root(&content, &root).map_err(|e| e.to_string())?;
    let mut out = Vec::new();
    for (_, kid) in node.kids_iter() {
        if let auto_val::Kid::Node(child) = kid {
            let kind_val = child.get_prop_of("kind");
            if !matches!(kind_val, auto_val::Value::Nil | auto_val::Value::Null | auto_val::Value::Void) {
                let name = child.name.to_string();
                if !name.is_empty() {
                    out.push(serde_json::json!({ "value": name, "label": name }));
                }
            }
        }
    }
    Ok(serde_json::Value::Array(out))
}

/// 指定 provider 块内 `models` 清单 → `{value,label}` 选项数组。
/// 双形态兼容（OS-015）：字符串数组 `models : ["a","b"]`（005 provider 块
/// parity 的实机形态）与对象数组 `models : [{id : "a"}]`（css-era 声明形态,
/// project.rs 夹具在用）。
pub fn enum_models_for_provider(node: &auto_val::Node, provider: &str) -> serde_json::Value {
    let mut out = Vec::new();
    for (_, kid) in node.kids_iter() {
        if let auto_val::Kid::Node(child) = kid {
            if child.name.as_str() == provider {
                let models = child.get_prop_of("models");
                if let auto_val::Value::Array(arr) = models {
                    for item in &arr.values {
                        let id = match item {
                            auto_val::Value::Obj(o) => o.get_str_of("id").to_string(),
                            auto_val::Value::Str(s) => s.to_string(),
                            auto_val::Value::String(s) => s.to_string(),
                            auto_val::Value::StrSlice(s) => s.to_string(),
                            _ => continue,
                        };
                        if !id.is_empty() {
                            out.push(serde_json::json!({ "value": id, "label": id }));
                        }
                    }
                }
            }
        }
    }
    serde_json::Value::Array(out)
}

/// `GET /api/enums/self/:module_id/models/:provider` → 指定 provider 块内
/// `models` 清单。
pub fn enum_self_models_json(module_id: &str, provider: &str) -> Result<serde_json::Value, String> {
    let (content, root, _file) = read_file_module(module_id)?;
    let node = project::parse_root(&content, &root).map_err(|e| e.to_string())?;
    Ok(enum_models_for_provider(&node, provider))
}

/// `GET /api/health`。
pub fn health_json() -> serde_json::Value {
    serde_json::json!({ "ok": true })
}

/// `POST /api/action/test-daemon`:解析 ai-daemon.at 的默认 provider,向 aaid
/// `:17654/v1/config/test` 发真实 10-token 测试。返回 (HTTP 状态, 响应体)
/// ——与旧 daemon 的代理语义一致(aaid 离线 → (503, {error})。
/// 传输用 std TcpStream 裸 HTTP(localhost 小 JSON,无 chunked;同步可用性
/// 使桥闭包与 axum handler 共用同一实现,免 tokio 运行时嵌套)。
pub fn test_daemon_proxy() -> Result<(u16, serde_json::Value), String> {
    let (content, root, _file) = read_file_module("ai-daemon")?;
    let node = project::parse_root(&content, &root).map_err(|e| e.to_string())?;
    let aaid_addr = aaid_listen_addr(&node);
    let provider_name = node.get_prop_of("default_provider").as_str().to_string();
    let model = node.get_prop_of("default_model").as_str().to_string();

    let provider_node = node
        .kids_iter()
        .find_map(|(_, k)| match k {
            auto_val::Kid::Node(c) if c.name.as_str() == provider_name => Some(c.as_ref()),
            _ => None,
        })
        .ok_or_else(|| format!("provider '{provider_name}' not found in config"))?;
    let kind = provider_node.get_prop_of("kind").as_str().to_string();
    let base_url = provider_node.get_prop_of("base_url").as_str().to_string();
    let api_key = provider_node.get_prop_of("api_key").as_str().to_string();
    if base_url.is_empty() {
        return Err("provider has no base_url".to_string());
    }

    let body = serde_json::json!({
        "kind": kind,
        "base_url": base_url,
        "api_key": api_key,
        "model": model,
    })
    .to_string();

    match local_http_post_json(&aaid_addr, "/v1/config/test", &body) {
        Ok((status, text)) => {
            let parsed: serde_json::Value =
                serde_json::from_str(&text).unwrap_or(serde_json::json!(null));
            Ok((status, parsed))
        }
        Err(_) => Ok((
            503,
            serde_json::json!({ "error": format!("AI Daemon (aaid) offline on {aaid_addr}") }),
        )),
    }
}

/// 从 daemon 配置解析 aaid 监听地址(listen_addr 的端口段;缺省 17654;
/// 恒拨 127.0.0.1——移植自旧 daemon aaid_listen_addr)。
fn aaid_listen_addr(node: &auto_val::Node) -> String {
    let listen = node.get_prop_of("listen_addr");
    let port = listen
        .as_str()
        .rsplit(':')
        .next()
        .filter(|p| !p.is_empty() && p.chars().all(|c| c.is_ascii_digit()))
        .unwrap_or("17654");
    format!("127.0.0.1:{port}")
}

/// 极简同步 HTTP/1.1 POST JSON(localhost 面向 aaid/axum:小响应带
/// Content-Length)。返回 (状态码, 响应体文本)。
fn local_http_post_json(addr: &str, path: &str, body: &str) -> Result<(u16, String), String> {
    use std::io::{Read, Write};
    let mut stream = std::net::TcpStream::connect(addr).map_err(|e| e.to_string())?;
    stream
        .set_read_timeout(Some(std::time::Duration::from_secs(20)))
        .map_err(|e| e.to_string())?;
    let req = format!(
        "POST {path} HTTP/1.1\r\nHost: {addr}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    );
    stream.write_all(req.as_bytes()).map_err(|e| e.to_string())?;
    let mut buf = Vec::new();
    stream.read_to_end(&mut buf).map_err(|e| e.to_string())?;
    let text = String::from_utf8_lossy(&buf).to_string();
    let status: u16 = text
        .split_whitespace()
        .nth(1)
        .and_then(|s| s.parse().ok())
        .ok_or_else(|| "bad HTTP status line".to_string())?;
    let body_text = match text.split("\r\n\r\n").nth(1) {
        Some(b) => b.to_string(),
        None => String::new(),
    };
    Ok((status, body_text))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// OS-015 AC-04:models 枚举双形态——字符串数组(实机 parity 形态,
    /// 此前被漏收致端点返回 [])与 `[{id}]` 对象数组(css-era 声明形态)。
    #[test]
    fn enum_models_for_provider_accepts_string_and_object_items() {
        let src = r#"client {
    default_provider : zhipu

    zhipu {
        models : ["glm-5.3", "glm-5.3-flash"]
    }

    local {
        models : ["ornith"]
    }
}"#;
        let node = project::parse_root(src, "client").expect("parse ok");
        let arr = enum_models_for_provider(&node, "zhipu")
            .as_array()
            .expect("array")
            .clone();
        assert_eq!(arr.len(), 2, "string-array models all enumerated");
        assert_eq!(arr[0]["value"], "glm-5.3");
        assert_eq!(arr[1]["label"], "glm-5.3-flash");
        // provider 块不串扰
        assert_eq!(
            enum_models_for_provider(&node, "local").as_array().unwrap().len(),
            1
        );

        let src_obj = r#"client {
    zhipu {
        models : [{ id : "glm-5.2", tier : max }]
    }
}"#;
        let node_obj = project::parse_root(src_obj, "client").expect("parse ok");
        let arr_obj = enum_models_for_provider(&node_obj, "zhipu");
        assert_eq!(arr_obj[0]["value"], "glm-5.2", "object-array id form");
    }

    /// T4:/api/modules 形状——内置模块数与旧 daemon 同名字段(Plan 540 desktop 注册后 8)。
    #[test]
    fn modules_json_shape_matches_legacy_daemon() {
        let v = modules_json();
        let arr = v.as_array().expect("modules endpoint returns an array");
        // merged_registry = baseline + machine-local modules.d drop-ins, so
        // only assert the baseline floor + first-party membership (Plan 540
        // desktop registration) — drop-in count is machine-dependent.
        assert!(
            arr.len() >= 8,
            "at least the 8 baseline modules, got {}",
            arr.len()
        );
        let ids: Vec<&str> = arr.iter().filter_map(|m| m["id"].as_str()).collect();
        assert!(ids.contains(&"desktop"), "desktop module registered");
        // Plan 551 T3:desktop standalone 首位 + 插件自定义 UI 声明投影。
        assert_eq!(arr[0]["id"], "desktop", "desktop 升基线首位（侧栏 Overview 后第 2）");
        assert_eq!(arr[0]["view"], "desktop_page", "模块级 view 投影");
        assert_eq!(
            arr[0]["widgets"]["cfg_wallpaper"], "wallpaper_picker",
            "字段级 widgets 投影为对象映射"
        );
        assert_eq!(arr[0]["widgets"]["cfg_wallpapers_dir"], "dir_picker");
        let first = &arr[0];
        for key in ["id", "kind", "name", "icon", "description", "group", "format"] {
            assert!(first.get(key).is_some(), "missing field: {key}");
        }
        let ids: Vec<&str> = arr
            .iter()
            .filter_map(|e| e.get("id").and_then(|v| v.as_str()))
            .collect();
        for expected in ["ai-daemon", "auto-musk", "roles", "skills", "ai-client", "modes", "musk-harness-roles"] {
            assert!(ids.contains(&expected), "missing module id: {expected}");
        }
        // skills 声明 frontmatter-md(驱动前端 read_only 判定)
        let skills = arr.iter().find(|e| e["id"] == "skills").unwrap();
        assert_eq!(skills["format"], "frontmatter-md");
    }

    /// T5:config get → put → get 回环,值与 meta 同旧 daemon 契约
    /// (读写真机 ~/.config/autoos/ai-daemon.at,.bak 备份先行)。
    #[test]
    fn config_get_put_roundtrip() {
        // GET:形如 {value:{...}, meta:{file,root}}
        let got = get_config_json("ai-daemon").expect("ai-daemon readable");
        assert!(got["value"].is_object(), "value is the body object");
        assert_eq!(got["meta"]["file"], "ai-daemon.at");
        assert_eq!(got["meta"]["root"], "daemon");

        // PUT:回写同一 value(全量 merge 语义)——成功返回 ok+file
        let put = put_config_json("ai-daemon", &got["value"]).expect("put ok");
        assert_eq!(put["ok"], true);
        assert_eq!(put["file"], "ai-daemon.at");

        // GET:回环一致
        let got2 = get_config_json("ai-daemon").expect("readable after put");
        assert_eq!(got2["value"], got["value"], "roundtrip preserves the body");
    }

    /// T5:put 的 .bak 备份确实产生且非空。
    #[test]
    fn put_creates_bak() {
        let bak = config_root().unwrap().join("ai-daemon.at.bak");
        let before = std::fs::read_to_string(&bak).ok();
        let got = get_config_json("ai-daemon").unwrap();
        let _ = put_config_json("ai-daemon", &got["value"]).unwrap();
        let after = std::fs::read_to_string(&bak).expect(".bak written");
        assert!(!after.is_empty());
        if let Some(b) = before {
            // 内容未变时 .bak 应与之前内容一致(幂等)
            assert_eq!(after, b);
        }
    }

    /// PLAN-020:隔离的临时配置根(不碰真机 ~/.config/autoos)。
    fn temp_root(tag: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "os020-{tag}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).expect("temp root");
        dir
    }

    /// PLAN-020 ①:缺文件时 GET 回落到内嵌默认体,meta.default 标明来源。
    #[test]
    fn missing_file_get_returns_embedded_default() {
        let root = temp_root("get");
        for (id, root_name, file) in [
            ("desktop", "desktop", "apps/desktop/config.at"),
            ("autoterm", "autoterm", "apps/autoterm/config.at"),
            ("ai-daemon", "daemon", "ai-daemon.at"),
            ("ai-client", "client", "ai-client.at"),
            ("auto-musk", "musk", "apps/musk/config.at"),
        ] {
            let got = get_config_json_at(&root, id).unwrap_or_else(|e| panic!("{id}: {e}"));
            assert_eq!(got["meta"]["file"], file, "{id} meta.file");
            assert_eq!(got["meta"]["root"], root_name, "{id} meta.root");
            assert_eq!(got["meta"]["default"], true, "{id} flagged as default");
            assert!(got["value"].is_object(), "{id} value is an object");
        }
        // 默认体只是空根:不落任何盘上文件。
        assert!(!root.join("apps/desktop/config.at").exists(), "GET never writes");
    }

    /// PLAN-020 ②:缺文件时 PUT 以默认体为底合并,建父目录落盘,复读为写入值。
    #[test]
    fn missing_file_put_creates_parent_dirs_and_persists() {
        let root = temp_root("put");
        let merged = serde_json::json!({ "dock_position": "top", "transparency": "low" });
        let put = put_config_json_at(&root, "desktop", &merged).expect("put on missing file");
        assert_eq!(put["ok"], true);
        assert_eq!(put["file"], "apps/desktop/config.at");

        let on_disk = root.join("apps/desktop/config.at");
        assert!(on_disk.is_file(), "parent dirs created on first save");
        let got = get_config_json_at(&root, "desktop").expect("read back");
        assert_eq!(got["value"]["dock_position"], "top");
        assert_eq!(got["value"]["transparency"], "low");
        assert!(got["meta"].get("default").is_none(), "now a real file");

        // 再读到的就是盘上内容(逐字节),不再回落。
        let disk = std::fs::read_to_string(&on_disk).unwrap();
        assert!(disk.contains("top") && disk.contains("low"), "{disk}");
    }

    /// PLAN-020 ③:已有文件不被默认体触碰。
    #[test]
    fn existing_file_is_untouched_by_defaults() {
        let root = temp_root("existing");
        std::fs::create_dir_all(root.join("apps/autoterm")).unwrap();
        let original = "autoterm {
    cols : 132
}
";
        std::fs::write(root.join("apps/autoterm/config.at"), original).unwrap();

        let got = get_config_json_at(&root, "autoterm").unwrap();
        assert_eq!(got["value"]["cols"], 132);
        assert!(got["meta"].get("default").is_none(), "existing file is not a default");

        put_config_json_at(&root, "autoterm", &serde_json::json!({ "cols": 132, "rows": 40 }))
            .expect("put on existing file");
        let got2 = get_config_json_at(&root, "autoterm").unwrap();
        assert_eq!(got2["value"]["cols"], 132, "existing keys preserved on merge");
        assert_eq!(got2["value"]["rows"], 40);
        assert_eq!(
            std::fs::read_to_string(root.join("apps/autoterm/config.at.bak")).unwrap(),
            original,
            ".bak holds the pre-existing file, not a default"
        );
    }

    /// PLAN-020 ④:集合模块不是单文件;未登记模块仍报错。
    #[test]
    fn non_file_and_unregistered_modules_keep_their_errors() {
        let root = temp_root("errors");
        let err = get_config_json_at(&root, "roles").unwrap_err();
        assert!(err.contains("is a collection"), "{err}");
        let err = get_config_json_at(&root, "os020-not-registered").unwrap_err();
        assert!(err.contains("not registered"), "{err}");
    }

    /// PLAN-020 ⑤:登记了但没有模板的 drop-in 单文件模块,缺文件仍是读错误,不回落。
    #[test]
    fn dropin_without_template_does_not_fall_back() {
        let root = temp_root("dropin");
        std::fs::create_dir_all(root.join("modules.d")).unwrap();
        std::fs::write(
            root.join("modules.d/os020.at"),
            "module { kind : file id : \"os020-extra\" file : \"extra/config.at\" root : \"extra\" }",
        )
        .unwrap();
        let err = get_config_json_at(&root, "os020-extra").unwrap_err();
        assert!(err.contains("could not read extra/config.at"), "{err}");
    }
}
