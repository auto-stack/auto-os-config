//! auto-os-config-back-server — 形态 b 的 vue 模式 HTTP 服务面(Plan 011 T1 POC)。
//!
//! auto-ai-daemon / 旧 backend/ daemon 同款形态:axum main 起服务,端点在
//! Rust 侧实现(vue 模式 = 前端 api.ts → HTTP;POC 端点族 /api/hello、
//! /api/config-probe,T3 加 /api/system-info)。CORS 全开(与旧 daemon 一致,
//! 本机开发面)。
//!
//! 端口:POC 用 AUTOOS_BACK_PORT(默认 17901,scratch 段,不撞旧 daemon
//! :17701);端口策略沿用/定案在 T8。

use auto_os_config_back::{collection, core, system_info_json};
use axum::extract::Path;
use axum::routing::{delete, get, post, put};
use axum::{Json, Router};
use tower_http::cors::CorsLayer;

async fn hello() -> Json<serde_json::Value> {
    Json(serde_json::json!("poc-hello"))
}

async fn config_probe() -> Json<serde_json::Value> {
    Json(serde_json::json!(auto_os_config_back::config_probe_public()))
}

/// T3:GET /api/system-info — 与 cdylib 桥共享同一实现(单实现双传输)。
async fn system_info() -> Json<serde_json::Value> {
    Json(system_info_json())
}

/// T4:GET /api/modules — merged registry(core::modules_json,与旧 daemon
/// ModuleEntry 同字段)。
async fn modules() -> Json<serde_json::Value> {
    Json(core::modules_json())
}

/// T5:GET /api/config/:module_id → {value, meta:{file, root}}。
async fn get_config(
    Path(module_id): Path<String>,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    core::get_config_json(&module_id)
        .map(Json)
        .map_err(|e| config_error(&e))
}

/// 请求体 JSON 提取器,不要求 `Content-Type`。原生轨设置应用的 `http.put`
/// 不带该头,axum `Json` 以 415 拒绝,新用户点任何设置项都是 `Save failed`
/// (PLAN-020 T-05,OS-109 C07-A 第二层)。本地回环 API 按内容判定:体不是
/// JSON 才 400。带头的请求行为不变。
struct AnyJson(serde_json::Value);

#[axum::async_trait]
impl<S: Send + Sync> axum::extract::FromRequest<S> for AnyJson {
    type Rejection = (axum::http::StatusCode, Json<serde_json::Value>);

    async fn from_request(
        req: axum::extract::Request,
        state: &S,
    ) -> Result<Self, Self::Rejection> {
        let bytes = axum::body::Bytes::from_request(req, state)
            .await
            .map_err(|e| {
                (
                    axum::http::StatusCode::BAD_REQUEST,
                    Json(serde_json::json!({ "error": e.to_string() })),
                )
            })?;
        serde_json::from_slice(&bytes).map(AnyJson).map_err(|e| {
            let msg = format!("Failed to parse the request body as JSON: {e}");
            (axum::http::StatusCode::BAD_REQUEST, Json(serde_json::json!({ "error": msg })))
        })
    }
}

/// T5:PUT /api/config/:module_id(body {value})→ {ok, file, note}。
async fn put_config(
    Path(module_id): Path<String>,
    AnyJson(body): AnyJson,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    let value = body.get("value").cloned().unwrap_or(serde_json::Value::Null);
    core::put_config_json(&module_id, &value)
        .map(Json)
        .map_err(|e| config_error(&e))
}

/// T5:DELETE /api/config/:module_id/blocks/:name → {ok, file, note}。
async fn delete_block(
    Path((module_id, name)): Path<(String, String)>,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    core::delete_block_json(&module_id, &name)
        .map(Json)
        .map_err(|e| config_error(&e))
}

// ── T7:enums + action + health ──────────────────────────────────────────────

/// GET /api/enums/tiers。
async fn enum_tiers() -> Json<serde_json::Value> {
    Json(core::enum_tiers_json())
}

/// GET /api/enums/dir/:kind。
async fn enum_dir(
    Path(kind): Path<String>,
) -> Json<serde_json::Value> {
    Json(core::enum_dir_json(&kind))
}

/// GET /api/enums/self/:module_id/providers。
async fn enum_self_providers(
    Path(module_id): Path<String>,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    core::enum_self_providers_json(&module_id)
        .map(Json)
        .map_err(|e| (axum::http::StatusCode::BAD_REQUEST, Json(serde_json::json!({ "error": e }))))
}

/// GET /api/enums/self/:module_id/models/:provider。
async fn enum_self_models(
    Path((module_id, provider)): Path<(String, String)>,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    core::enum_self_models_json(&module_id, &provider)
        .map(Json)
        .map_err(|e| (axum::http::StatusCode::BAD_REQUEST, Json(serde_json::json!({ "error": e }))))
}

/// auto-lang Plan 551 T5:POST /api/action/list-dir —— body { path } →
/// 图片文件枚举(wallpaper_picker 数据源;只读+图片后缀过滤,见 core)。
async fn action_list_dir(
    AnyJson(payload): AnyJson,
) -> Json<serde_json::Value> {
    let path = payload["path"].as_str().unwrap_or("");
    Json(core::list_dir_json(path))
}

/// POST /api/action/test-daemon(aaid 代理;离线 → 503)。
async fn action_test_daemon() -> (axum::http::StatusCode, Json<serde_json::Value>) {
    match core::test_daemon_proxy() {
        Ok((status, body)) => (
            axum::http::StatusCode::from_u16(status).unwrap_or(axum::http::StatusCode::INTERNAL_SERVER_ERROR),
            Json(body),
        ),
        Err(e) => (
            axum::http::StatusCode::BAD_REQUEST,
            Json(serde_json::json!({ "error": e })),
        ),
    }
}

/// GET /api/health。
async fn health() -> Json<serde_json::Value> {
    Json(core::health_json())
}

// ── T6:collection CRUD(Shape B)─────────────────────────────────────────────

/// CollectionError → 旧 daemon 同款 HTTP 映射(体 {error})。
fn collection_error(e: &collection::CollectionError) -> (axum::http::StatusCode, Json<serde_json::Value>) {
    (
        axum::http::StatusCode::from_u16(e.status()).unwrap_or(axum::http::StatusCode::INTERNAL_SERVER_ERROR),
        Json(serde_json::json!({ "error": e.to_string() })),
    )
}

/// GET /api/collection/:module_id → [{name, description}]。
async fn list_collection(
    Path(module_id): Path<String>,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    collection::list_collection_json(&module_id)
        .map(Json)
        .map_err(|e| collection_error(&e))
}

/// GET /api/collection/:module_id/:name。
async fn get_entity(
    Path((module_id, name)): Path<(String, String)>,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    collection::get_entity_json(&module_id, &name)
        .map(Json)
        .map_err(|e| collection_error(&e))
}

/// POST /api/collection/:module_id(body {name})。
async fn create_entity(
    Path(module_id): Path<String>,
    AnyJson(body): AnyJson,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    let name = body["name"].as_str().unwrap_or_default().to_string();
    collection::create_entity_json(&module_id, &name)
        .map(Json)
        .map_err(|e| collection_error(&e))
}

/// PUT /api/collection/:module_id/:name(body {value, sidecar?})。
async fn put_entity(
    Path((module_id, name)): Path<(String, String)>,
    AnyJson(body): AnyJson,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    let value = body.get("value").cloned().unwrap_or(serde_json::Value::Null);
    let sidecar = body["sidecar"].as_str().map(|s| s.to_string());
    collection::put_entity_json(&module_id, &name, &value, sidecar.as_deref())
        .map(Json)
        .map_err(|e| collection_error(&e))
}

/// DELETE /api/collection/:module_id/:name。
async fn delete_entity(
    Path((module_id, name)): Path<(String, String)>,
) -> Result<Json<serde_json::Value>, (axum::http::StatusCode, Json<serde_json::Value>)> {
    collection::delete_entity_json(&module_id, &name)
        .map(Json)
        .map_err(|e| collection_error(&e))
}

/// 旧 daemon 错误映射:not found → 404,其余 → 400(响应体 {error})。
fn config_error(msg: &str) -> (axum::http::StatusCode, Json<serde_json::Value>) {
    let status = if msg.contains("not registered")
        || msg.contains("could not read")
        || msg.contains("not found")
    {
        axum::http::StatusCode::NOT_FOUND
    } else {
        axum::http::StatusCode::BAD_REQUEST
    };
    (status, Json(serde_json::json!({ "error": msg })))
}

#[tokio::main]
async fn main() {
    let port: u16 = std::env::var("AUTOOS_BACK_PORT")
        .ok()
        .and_then(|v| v.trim().parse().ok())
        .unwrap_or(17901);
    let addr = format!("127.0.0.1:{port}");
    let app = app();

    // Plan 551 D7：boot 自检——registry 模块数与 id 一行（2026-09-04 实机
    // 排障经验：运行中二进制落后于源码时此前无任何可见线索）。
    let reg_ids: Vec<String> = auto_os_config_back::core::modules_json()
        .as_array()
        .map(|a| {
            a.iter()
                .filter_map(|m| m["id"].as_str().map(|s| s.to_string()))
                .collect()
        })
        .unwrap_or_default();
    println!("[registry] {} modules: {}", reg_ids.len(), reg_ids.join(", "));
    println!("auto-os-config-back-server on http://{addr}");
    let listener = tokio::net::TcpListener::bind(&addr).await.unwrap();
    axum::serve(listener, app).await.unwrap();
}

/// 路由表(单测与 main 共用)。
fn app() -> Router {
    let cors = CorsLayer::new()
        .allow_origin(tower_http::cors::Any)
        .allow_methods(tower_http::cors::Any)
        .allow_headers(tower_http::cors::Any);

    Router::new()
        .route("/api/hello", get(hello))
        .route("/api/config-probe", get(config_probe))
        .route("/api/system-info", get(system_info))
        .route("/api/modules", get(modules))
        .route("/api/config/:module_id", get(get_config).put(put_config))
        .route(
            "/api/config/:module_id/blocks/:name",
            delete(delete_block),
        )
        .route(
            "/api/collection/:module_id",
            get(list_collection).post(create_entity),
        )
        .route(
            "/api/collection/:module_id/:name",
            get(get_entity).put(put_entity).delete(delete_entity),
        )
        .route("/api/enums/tiers", get(enum_tiers))
        .route("/api/enums/dir/:kind", get(enum_dir))
        .route("/api/enums/self/:module_id/providers", get(enum_self_providers))
        .route("/api/enums/self/:module_id/models/:provider", get(enum_self_models))
        .route("/api/action/test-daemon", post(action_test_daemon))
        .route("/api/action/list-dir", post(action_list_dir))
        .route("/api/health", get(health))
        .layer(cors)
}

#[cfg(test)]
mod tests {
    /// PLAN-020 T-05:带体端点不要求 `Content-Type`(原生轨设置应用的
    /// `http.put` 不带该头)。用未登记模块做靶子:请求体被解析才会走到
    /// "not registered" 404,此前是 415;不落任何盘上文件。
    #[tokio::test]
    async fn put_without_content_type_is_parsed_as_json() {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        tokio::spawn(async move { axum::serve(listener, super::app()).await.unwrap() });

        async fn send(addr: std::net::SocketAddr, head: String, body: String) -> String {
            use tokio::io::{AsyncReadExt, AsyncWriteExt};
            let mut s = tokio::net::TcpStream::connect(addr).await.unwrap();
            let req = format!(
                "{head}\r\nhost: 127.0.0.1\r\nconnection: close\r\ncontent-length: {}\r\n\r\n{body}",
                body.len()
            );
            s.write_all(req.as_bytes()).await.unwrap();
            let mut buf = String::new();
            s.read_to_string(&mut buf).await.unwrap();
            buf
        }
        let head = "PUT /api/config/os020-not-registered HTTP/1.1";
        let bare = send(addr, head.to_string(), "{\"value\":{}}".to_string()).await;
        assert!(bare.starts_with("HTTP/1.1 404"), "no content-type must be parsed: {bare}");
        assert!(bare.contains("not registered"), "{bare}");
        let typed = send(
            addr,
            format!("{head}\r\ncontent-type: application/json"),
            "{\"value\":{}}".to_string(),
        )
        .await;
        assert!(typed.starts_with("HTTP/1.1 404"), "typed request unchanged: {typed}");
        let bad = send(addr, head.to_string(), "{oops".to_string()).await;
        assert!(bad.starts_with("HTTP/1.1 400") && bad.contains("Failed to parse"), "{bad}");
    }
}
