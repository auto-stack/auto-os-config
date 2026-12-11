use crate::load_enum_payload;
use crate::project::{display_field, read_fragment};
use auto_host_runtime::host_runtime::backend_abi::BackendRegistry;
use serde_json::{json, Map, Value};
use std::sync::Arc;

pub(crate) fn register(registry: &dyn BackendRegistry) {
    type Projection = fn(&Value) -> Value;
    let routes: [(&str, Projection); 4] = [
        ("entryAt", |args| {
            json!(top_entry(args, &Value::Null).to_string())
        }),
        ("entryAtW", |args| {
            json!(top_entry(args, &read_fragment(args, "widgets_text")).to_string())
        }),
        ("subAt", |args| json!(nested_entry(args).to_string())),
        ("warmEnumsText", warm_enums),
    ];
    for (name, project) in routes {
        registry.host_call(
            name,
            Arc::new(move |payload| {
                let args = serde_json::from_str(payload).map_err(|error| error.to_string())?;
                Ok(project(&args).to_string())
            }),
        );
    }
}

fn top_entry(args: &Value, widgets: &Value) -> Value {
    let body = read_fragment(args, "body");
    let (key, field) = field_at(&body, &args["i"]);
    let provider = body["default_provider"].as_str().unwrap_or_default();
    let module = args["module_id"].as_str().unwrap_or_default();
    let spec = FieldSpec::infer(key, field, provider);
    let widget = widgets[key].as_str().unwrap_or_default();
    let mut entry = entry_fields(key, field, module, &spec);
    if !widget.is_empty() {
        entry["kind"] = json!(widget);
    }
    entry["widget"] = json!(widget);
    entry["ek"] = json!(spec.enum_kind);
    entry["ew"] = json!(spec.enum_dir);
    entry["ep"] = json!(spec.provider);
    entry["depth"] = json!(0);
    entry["is_provider"] = json!(spec.kind == "subform" && field.get("kind").is_some());
    entry["box_class"] = json!("field-row flex flex-row items-start gap-[12px] py-2");
    entry
}

fn nested_entry(args: &Value) -> Value {
    let body = read_fragment(args, "body");
    let head = args["head"].as_str().unwrap_or_default();
    let (key, field) = field_at(&body[head], &args["j"]);
    let module = args["module_id"].as_str().unwrap_or_default();
    let spec = FieldSpec::infer(key, field, head);
    let mut entry = entry_fields(key, field, module, &spec);
    entry["key"] = json!(format!("{head}.{key}"));
    entry["depth"] = json!(1);
    let mut class =
        String::from("subform-cont flex flex-row items-start gap-[12px] px-[14px] py-2");
    if let Some(index) = args["j"].as_u64() {
        if index == 0 {
            class.push_str(" first");
        }
        if body[head]
            .as_object()
            .is_some_and(|fields| index.checked_add(1) == Some(fields.len() as u64))
        {
            class.push_str(" last");
        }
    }
    entry["box_class"] = json!(class);
    entry
}

fn warm_enums(args: &Value) -> Value {
    let body = read_fragment(args, "body");
    let module = args["module_id"].as_str().unwrap_or_default();
    let provider = body["default_provider"].as_str().unwrap_or_default();
    if let Some(fields) = body.as_object() {
        for (key, field) in fields {
            entry_fields(key, field, module, &FieldSpec::infer(key, field, provider));
            if let Some(nested) = field.as_object() {
                for (nested_key, nested_field) in nested {
                    entry_fields(
                        nested_key,
                        nested_field,
                        module,
                        &FieldSpec::infer(nested_key, nested_field, key),
                    );
                }
            }
        }
    }
    json!(true)
}

fn entry_fields(key: &str, field: &Value, module: &str, spec: &FieldSpec<'_>) -> Value {
    let displayed = display_field(field);
    let items: Vec<_> = field
        .as_array()
        .into_iter()
        .flatten()
        .map(display_field)
        .collect();
    let options = spec.options(module);
    let has_current = options
        .iter()
        .any(|option| option["value"].as_str() == Some(displayed.as_str()));
    let checked: Vec<_> = options
        .iter()
        .map(|option| {
            option["value"]
                .as_str()
                .is_some_and(|value| items.iter().any(|item| item == value))
        })
        .collect();
    json!({
        "key": key, "kind": spec.kind, "label": label(key), "value": displayed,
        "frag": field.to_string(), "is_table": spec.kind == "table",
        "url": spec.url(module), "options": options, "has_current": has_current,
        "items": items, "ms_checked": checked, "is_on": displayed == "true",
        "t_cols": table_columns(field, module), "t_rows": [],
    })
}

fn field_at<'a>(object: &'a Value, index: &Value) -> (&'a str, &'a Value) {
    index
        .as_u64()
        .and_then(|index| usize::try_from(index).ok())
        .and_then(|index| object.as_object()?.iter().nth(index))
        .map_or(("", &Value::Null), |(name, value)| (name.as_str(), value))
}

fn label(key: &str) -> String {
    key.split('_')
        .filter_map(|part| {
            let mut chars = part.chars();
            Some(format!(
                "{}{}",
                chars.next()?.to_uppercase(),
                chars.as_str()
            ))
        })
        .collect::<Vec<_>>()
        .join(" ")
}

fn table_columns(field: &Value, module: &str) -> Vec<Value> {
    let mut columns = Map::new();
    for row in field
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_object)
    {
        for (name, value) in row {
            columns.entry(name.clone()).or_insert_with(|| {
                let spec = FieldSpec::infer(name, value, "");
                let kind = if matches!(spec.kind, "table" | "subform") {
                    "text"
                } else {
                    spec.kind
                };
                let options = load_enum_payload(&spec.url(module));
                json!({"name": name, "kind": kind, "options": options})
            });
        }
    }
    columns.into_iter().map(|(_, column)| column).collect()
}

struct FieldSpec<'a> {
    kind: &'static str,
    enum_kind: &'static str,
    enum_dir: &'a str,
    provider: &'a str,
}

impl<'a> FieldSpec<'a> {
    fn infer(key: &'a str, field: &Value, provider: &'a str) -> Self {
        let (kind, enum_kind, enum_dir, provider) = match field {
            Value::Array(values) if values.first().is_some_and(Value::is_object) => {
                ("table", "", "", "")
            }
            Value::Array(_) if matches!(key, "roles" | "skills" | "modes") => {
                ("multiselect", "dir", key, "")
            }
            Value::Array(_) => ("tags", "", "", ""),
            Value::Object(_) => ("subform", "", "", ""),
            Value::Bool(_) => ("toggle", "", "", ""),
            Value::Number(_) => ("number", "", "", ""),
            _ => match key {
                key if key
                    .to_ascii_lowercase()
                    .split('_')
                    .any(|part| matches!(part, "key" | "secret" | "token" | "password")) =>
                {
                    ("password", "", "", "")
                }
                "tier" | "model_tier" => ("select", "tiers", "", ""),
                "default_provider" => ("select", "self-providers", "", ""),
                "default_mode" => ("select", "dir", "modes", ""),
                "default_model" if !provider.is_empty() => ("select", "self-models", "", provider),
                _ => ("text", "", "", ""),
            },
        };
        Self {
            kind,
            enum_kind,
            enum_dir,
            provider,
        }
    }

    fn url(&self, module: &str) -> String {
        let path = match self.enum_kind {
            "tiers" => "/api/enums/tiers".to_owned(),
            "dir" => format!("/api/enums/dir/{}", self.enum_dir),
            "self-providers" => format!("/api/enums/self/{module}/providers"),
            "self-models" => format!("/api/enums/self/{module}/models/{}", self.provider),
            _ => return String::new(),
        };
        let daemon = std::env::var("AUTOOS_DAEMON")
            .ok()
            .filter(|url| !url.is_empty());
        format!(
            "{}{path}",
            daemon.as_deref().unwrap_or("http://127.0.0.1:17701")
        )
    }

    fn options(&self, module: &str) -> Vec<Value> {
        if self.kind == "select" {
            if let Value::Array(options) = load_enum_payload(&self.url(module)) {
                return options;
            }
        }
        Vec::new()
    }
}
