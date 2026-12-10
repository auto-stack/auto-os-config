use auto_host_runtime::host_runtime::backend_abi::BackendRegistry;
use auto_host_runtime::state_file::{atomic_write, with_lock, LOCK_TIMEOUT};
use serde_json::{json, Map, Value};
use std::io::ErrorKind;
use std::path::{Path, PathBuf};
use std::sync::Arc;

#[derive(Clone, Copy)]
struct Preference {
    key: &'static str,
    default: &'static str,
    allowed: &'static [&'static str],
}

const ACCENT: Preference = Preference {
    key: "accent",
    default: "indigo",
    allowed: &["indigo", "coral", "ocean", "sage", "amber"],
};

const MODE: Preference = Preference {
    key: "mode",
    default: "dark",
    allowed: &["light", "dark"],
};

pub(crate) fn register(registry: &dyn BackendRegistry) {
    for (load, save, argument, preference) in [
        ("loadAccent", "saveAccent", "name", ACCENT),
        ("loadMode", "saveMode", "mode", MODE),
    ] {
        registry.host_call(load, Arc::new(move |_| Ok(preference.load().to_string())));
        registry.host_call(
            save,
            Arc::new(move |payload| {
                let args: Value =
                    serde_json::from_str(payload).map_err(|error| error.to_string())?;
                let saved = args[argument]
                    .as_str()
                    .is_some_and(|value| preference.save(value));
                Ok(json!(saved).to_string())
            }),
        );
    }
}

impl Preference {
    fn load(self) -> Value {
        let stored = state_path()
            .and_then(|path| read_state(&path).ok())
            .and_then(|object| object.get(self.key).cloned());
        json!(stored
            .as_ref()
            .and_then(Value::as_str)
            .filter(|value| self.allowed.contains(value))
            .unwrap_or(self.default))
    }

    fn save(self, value: &str) -> bool {
        if !self.allowed.contains(&value) {
            return false;
        }
        let Some(path) = state_path() else {
            return false;
        };
        with_lock(&path, LOCK_TIMEOUT, || {
            let mut object = read_state(&path)?;
            object.insert(self.key.to_owned(), json!(value));
            let content = serde_json::to_vec(&object).map_err(|error| error.to_string())?;
            atomic_write(&path, &content).map_err(|error| error.to_string())
        })
        .into_inner()
        .is_ok()
    }
}

fn state_path() -> Option<PathBuf> {
    if let Some(path) = std::env::var_os("AUTOOS_UI_STATE_PATH").filter(|path| !path.is_empty()) {
        return Some(PathBuf::from(path));
    }
    dirs::data_local_dir().map(|dir| dir.join("autoos-ui.json"))
}

fn read_state(path: &Path) -> Result<Map<String, Value>, String> {
    match std::fs::read_to_string(path) {
        Ok(text) => serde_json::from_str(&text).map_err(|error| error.to_string()),
        Err(error) if error.kind() == ErrorKind::NotFound => Ok(Map::new()),
        Err(error) => Err(error.to_string()),
    }
}
