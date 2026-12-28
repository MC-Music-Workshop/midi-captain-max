//! Tools the MCM agent uses to configure a pedal from plain language (#230).
//!
//! One implementation, two front ends: the `mcm-mcp` stdio server (`mcm-mcp/` crate)
//! and the Config Editor's chat panel. Tool names, descriptions and input
//! schemas live in `config-editor/agent/tools.json` and the instructions in
//! `agent/prompt.md`, so both front ends hand the model the same thing.

use crate::commands::{
    adafruit_ports, open_device_serial, open_only_device_serial, read_until, soft_reboot, validate_config_json,
    validate_device_path, write_config_raw, ConfigError,
};
use crate::config::{migrate_to_pages, DeviceType};
use crate::config_files::{read_config_file, write_config_file};
use crate::device::{is_midi_captain_config, scan_devices};
use crate::installer::{bundled_firmware_version, detect_device_type, read_device_cp_version, read_version_file};
use crate::reflash::rpi_rp2_mount_path;
use serde_json::{json, Map, Value};
use serialport::SerialPort;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

pub const TOOLS_JSON: &str = include_str!("../../agent/tools.json");
pub const PROMPT: &str = include_str!("../../agent/prompt.md");
const SCHEMA_JSON: &str = include_str!("../../../config.schema.json");

/// The user guide, for `read_guide`: the same pages the docs site publishes.
const GUIDE: &[(&str, &str)] = &[
    ("configs", include_str!("../../../docs/user/configs.md")),
    ("hid", include_str!("../../../docs/user/hid.md")),
    ("inbound-midi", include_str!("../../../docs/user/inbound-midi.md")),
    ("installation", include_str!("../../../docs/user/installation.md")),
    ("keytimes", include_str!("../../../docs/user/keytimes.md")),
    ("led-styles", include_str!("../../../docs/user/led-styles.md")),
    ("midi-thru", include_str!("../../../docs/user/midi-thru.md")),
    ("multiple-messages", include_str!("../../../docs/user/multiple-messages.md")),
    ("page-control", include_str!("../../../docs/user/page-control.md")),
    ("troubleshooting", include_str!("../../../docs/user/troubleshooting.md")),
];

/// `code.py` has finished starting, or stopped with an error.
const BOOT_DONE: &[&str] = &["Running...", "Code done running"];

/// How long the firmware prints received MIDI after an "r" (`RX_LOG_SECONDS` in
/// `code.py`), so also the longest `watch_midi`.
const RX_LOG_SECONDS: u64 = 30;

/// Same cap as the editor's `PAGE_CAP` and `MidiCaptainConfig::validate`.
const PAGE_CAP: usize = 20;

fn schema() -> Value {
    serde_json::from_str(SCHEMA_JSON).expect("config.schema.json is valid JSON")
}

/// The whole config schema, or one of its `definitions`.
pub fn get_schema(definition: Option<&str>) -> Result<Value, ConfigError> {
    let mut schema = schema();
    let Some(name) = definition else { return Ok(schema) };
    let definitions = schema["definitions"].as_object_mut().expect("schema has definitions");
    definitions.remove(name).ok_or_else(|| {
        let names: Vec<&str> = definitions.keys().map(String::as_str).collect();
        ConfigError::msg(format!("No schema definition named '{name}'. Valid names: {}", names.join(", ")))
    })
}

/// `{"ok": true}`, or `{"ok": false, "errors": [...]}`.
///
/// Two passes. `config.schema.json` catches what the Rust validator doesn't:
/// ranges and patterns inside keytimes / "Also send" messages, and unknown
/// field names (serde drops those silently, and a misspelled field is the
/// likeliest mistake from a model). `MidiCaptainConfig::validate` then adds the
/// cross-field rules a schema can't express (button count per model, page
/// jump targets, ...).
pub fn validate(config: &Value) -> Value {
    let validator = jsonschema::validator_for(&schema()).expect("config.schema.json is a valid schema");
    let mut errors: Vec<String> = validator
        .iter_errors(config)
        .map(|e| {
            let path = e.instance_path().to_string();
            format!("{}: {e}", if path.is_empty() { "/" } else { path.as_str() })
        })
        .collect();
    if let Err(e) = validate_config_json(&config.to_string()) {
        errors.extend(e.details.unwrap_or_else(|| vec![e.message]));
    }
    if errors.is_empty() {
        json!({ "ok": true })
    } else {
        json!({ "ok": false, "errors": errors })
    }
}

/// Apply `apply_changes` arguments to a config in memory: `globals` sets (or,
/// with null, removes) top-level fields, each `pages` item replaces the page at
/// `index` or appends when `index` is the page count. Works on the raw JSON so
/// fields the Rust structs don't model survive (#215). Does not validate.
pub fn merge_changes(mut config: Value, pages: &[Value], globals: Option<&Map<String, Value>>) -> Result<Value, ConfigError> {
    let obj = config.as_object_mut().ok_or_else(|| ConfigError::msg("Config is not a JSON object"))?;

    if let Some(globals) = globals {
        let schema = schema();
        let known = schema["properties"].as_object().expect("schema has properties");
        for (key, value) in globals {
            if key == "pages" {
                return Err(ConfigError::msg("Change pages with `pages`, not `globals`"));
            }
            // An unknown top-level key would be written and silently ignored by the pedal.
            if !known.contains_key(key) {
                return Err(ConfigError::msg(format!("Unknown top-level field '{key}'")));
            }
            if value.is_null() {
                obj.remove(key);
            } else {
                obj.insert(key.clone(), value.clone());
            }
        }
    }

    let list = obj
        .get_mut("pages")
        .and_then(Value::as_array_mut)
        .ok_or_else(|| ConfigError::msg("Config has no `pages` array"))?;
    for change in pages {
        let index = change
            .get("index")
            .and_then(Value::as_u64)
            .ok_or_else(|| ConfigError::msg("Each `pages` item needs an integer `index`"))? as usize;
        let page = change
            .get("page")
            .filter(|p| p.is_object())
            .ok_or_else(|| ConfigError::msg("Each `pages` item needs a `page` object"))?
            .clone();
        if index < list.len() {
            list[index] = page;
        } else if index > list.len() {
            return Err(ConfigError::msg(format!(
                "Page index {index} is out of range: the config has {} pages (use index {} to append)",
                list.len(),
                list.len()
            )));
        } else if list.len() >= PAGE_CAP {
            return Err(ConfigError::msg(format!("A config holds at most {PAGE_CAP} pages")));
        } else {
            list.push(page);
        }
    }

    Ok(config)
}

/// What the pedal at `root` can tell us from its drive. `config_errors` is null
/// when its config.json is valid.
fn device_status(root: &Path) -> Value {
    let config_path = root.join("config.json");
    let config_errors = match read_config_file(&config_path).and_then(|s| Ok(serde_json::from_str::<Value>(&s)?)) {
        Ok(config) => validate(&config)["errors"].take(),
        Err(e) => json!([e.message]),
    };
    json!({
        "path": root,
        "model": detect_device_type(root),
        "firmware": read_version_file(root),
        "circuitpython": read_device_cp_version(root).map(|(major, minor, patch)| format!("{major}.{minor}.{patch}")),
        "config_errors": config_errors,
        "boot_out": fs::read_to_string(root.join("boot_out.txt")).ok(),
    })
}

/// Everything about connected pedals that can be read without touching them.
pub fn list_devices() -> Result<Value, ConfigError> {
    let devices: Vec<Value> = scan_devices()
        .into_iter()
        .map(|d| {
            let mut status = device_status(&d.path);
            status["name"] = json!(d.name);
            status
        })
        .collect();
    let without_drive = adafruit_ports()?.len().saturating_sub(devices.len());
    Ok(json!({
        "devices": devices,
        "connected_without_drive": without_drive,
        "bootloader_drive": rpi_rp2_mount_path(),
    }))
}

pub fn read_guide(page: Option<&str>) -> Result<Value, ConfigError> {
    GUIDE.iter().find(|(name, _)| Some(*name) == page).map(|(_, text)| json!(text)).ok_or_else(|| {
        let names: Vec<&str> = GUIDE.iter().map(|(name, _)| *name).collect();
        ConfigError::msg(format!("`page` must be one of: {}", names.join(", ")))
    })
}

/// The console of the pedal at drive path `target`, or of the only connected
/// one. A pedal in performance mode has no drive but still has a console.
fn open_pedal(target: Option<&str>) -> Result<Box<dyn SerialPort>, ConfigError> {
    if let Some(target) = target {
        validate_device_path(target)?;
        return open_device_serial(Path::new(target));
    }
    match scan_devices().as_slice() {
        [] => open_only_device_serial(),
        [device] => open_device_serial(&device.path),
        _ => Err(ConfigError::msg("More than one pedal is connected. Pass `target`: a path from list_devices.")),
    }
}

/// Console text as lines: no blanks, and at most the last 200.
fn console_lines(text: &str) -> Vec<&str> {
    let lines: Vec<&str> = text.lines().map(str::trim_end).filter(|l| !l.is_empty()).collect();
    lines[lines.len().saturating_sub(200)..].to_vec()
}

/// What the pedal prints for `seconds`: one line per message sent, and per
/// message received on firmware that answers the "r" (`poll_console` in `code.py`).
fn watch_midi<P: Read + Write + ?Sized>(port: &mut P, seconds: Option<u64>) -> Result<Value, ConfigError> {
    let seconds = seconds.unwrap_or(10).clamp(1, RX_LOG_SECONDS);
    port.write_all(b"r")?;
    let text = read_until(port, &[], Duration::from_secs(seconds));
    let (acks, lines): (Vec<&str>, Vec<&str>) = console_lines(&text).into_iter().partition(|l| l.starts_with("[RX LOG]"));
    Ok(json!({
        "seconds": seconds,
        "shows_received_midi": !acks.is_empty(),
        "lines": lines,
    }))
}

/// Restart the firmware and return what it printed while starting. `started` is
/// false when it stopped with an error or never got as far as its main loop.
fn restart_pedal(port: &mut dyn SerialPort) -> Result<Value, ConfigError> {
    let text = soft_reboot(port)?;
    // Drop what code.py printed on its way out: the Ctrl-C's own traceback.
    let mut log = text[text.find("soft reboot").unwrap_or(0)..].to_string();
    if !BOOT_DONE.iter().any(|m| log.contains(m)) {
        log.push_str(&read_until(port, BOOT_DONE, Duration::from_secs(20)));
    }
    Ok(json!({ "started": log.contains(BOOT_DONE[0]), "lines": console_lines(&log) }))
}

struct Target {
    /// The config JSON file itself.
    path: PathBuf,
    /// On a pedal's drive (device-scoped write: mount check + fsync) rather than a host file.
    on_device: bool,
}

fn resolve_target(target: Option<&str>) -> Result<Target, ConfigError> {
    let path = match target {
        Some(t) => {
            let p = PathBuf::from(t);
            if p.is_dir() { p.join("config.json") } else { p }
        }
        None => {
            let mut devices = scan_devices();
            match devices.len() {
                1 => devices.remove(0).config_path,
                0 => return Err(ConfigError::msg("No pedal is connected. Pass `target`: a pedal drive path or a saved config file.")),
                _ => return Err(ConfigError::msg("More than one pedal is connected. Pass `target`: a path from list_devices.")),
            }
        }
    };
    let on_device = validate_device_path(&path.to_string_lossy()).is_ok();
    Ok(Target { path, on_device })
}

/// What the model needs to know about a config before editing it.
fn summarize(config: &Value) -> Value {
    let device: DeviceType = serde_json::from_value(config["device"].clone()).unwrap_or_default();
    json!({
        "model": device,
        "buttons_per_page": device.button_count(),
        "page_count": config["pages"].as_array().map_or(0, Vec::len),
    })
}

fn describe(target: &Target, config: &Value) -> Value {
    let mut result = summarize(config);
    result["target"] = json!(target.path);
    result["on_device"] = json!(target.on_device);
    result
}

/// Read a config (legacy flat configs come back in the pages shape).
pub fn get_config(target: Option<&str>) -> Result<Value, ConfigError> {
    let target = resolve_target(target)?;
    let config: Value = serde_json::from_str(&read_config_file(&target.path)?)?;
    let mut result = describe(&target, &config);
    result["config"] = config;
    Ok(result)
}

fn backups_dir() -> Result<PathBuf, ConfigError> {
    Ok(dirs::document_dir()
        .ok_or_else(|| ConfigError::msg("Could not resolve Documents dir"))?
        .join("MIDICaptainMAX")
        .join("backups"))
}

/// Copy the config about to be replaced into `dir`; returns the copy's path.
fn write_backup(dir: &Path, config_path: &Path, contents: &str) -> Result<PathBuf, ConfigError> {
    // A pedal's file is always `config.json`, so name its backup after the drive.
    let stem = config_path.file_stem().and_then(|s| s.to_str()).unwrap_or("config");
    let label = if stem == "config" {
        config_path.parent().and_then(Path::file_name).and_then(|s| s.to_str()).unwrap_or(stem)
    } else {
        stem
    };
    let millis = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_millis());
    fs::create_dir_all(dir)?;
    let backup = dir.join(format!("{label}-{millis}.json"));
    fs::write(&backup, contents)?;
    Ok(backup)
}

/// Merge → validate → back up the previous config → write. Nothing is written
/// when the merged config is invalid; the errors come back as `ok: false`.
pub fn apply_changes(target: Option<&str>, pages: &[Value], globals: Option<&Map<String, Value>>) -> Result<Value, ConfigError> {
    apply_changes_with_backups(target, pages, globals, &backups_dir()?)
}

fn apply_changes_with_backups(
    target: Option<&str>,
    pages: &[Value],
    globals: Option<&Map<String, Value>>,
    backups: &Path,
) -> Result<Value, ConfigError> {
    let target = resolve_target(target)?;
    // A host file must already be a pedal config, so this can't overwrite an unrelated file.
    if !target.on_device && !is_midi_captain_config(&target.path) {
        return Err(ConfigError::msg(format!("{} is not a MIDI Captain config", target.path.display())));
    }

    let previous = fs::read_to_string(&target.path)?;
    let current = migrate_to_pages(serde_json::from_str(&previous)?);
    let merged = merge_changes(current, pages, globals)?;

    let checked = validate(&merged);
    if checked["ok"] != true {
        return Ok(checked);
    }

    let json = serde_json::to_string_pretty(&merged)?;
    let backup = write_backup(backups, &target.path, &previous)?;
    if target.on_device {
        write_config_raw(target.path.to_string_lossy().to_string(), json)?;
    } else {
        write_config_file(&target.path, &json)?;
    }

    let mut result = describe(&target, &merged);
    result["ok"] = json!(true);
    result["backup"] = json!(backup);
    if target.on_device {
        result["note"] = json!("Saved to the pedal. It loads the new config after a restart (power-cycle, or Restart Device in the Config Editor).");
    }
    Ok(result)
}

fn changes(args: &Map<String, Value>) -> (&[Value], Option<&Map<String, Value>>) {
    (
        args.get("pages").and_then(Value::as_array).map_or(&[], Vec::as_slice),
        args.get("globals").and_then(Value::as_object),
    )
}

fn config_arg(args: &Map<String, Value>) -> Result<&Value, ConfigError> {
    args.get("config").ok_or_else(|| ConfigError::msg("`config` is required"))
}

/// Run the tool `name` with JSON `args` (the shapes in `agent/tools.json`)
/// against a pedal or a config file: the MCP server's tools.
pub fn call_tool(name: &str, args: &Map<String, Value>) -> Result<Value, ConfigError> {
    let target = args.get("target").and_then(Value::as_str);
    match name {
        "list_devices" => list_devices(),
        "read_guide" => read_guide(args.get("page").and_then(Value::as_str)),
        "watch_midi" => watch_midi(&mut *open_pedal(target)?, args.get("seconds").and_then(Value::as_u64)),
        "restart_pedal" => restart_pedal(&mut *open_pedal(target)?),
        "get_schema" => get_schema(args.get("definition").and_then(Value::as_str)),
        "get_config" => get_config(target),
        "validate" => Ok(validate(config_arg(args)?)),
        "apply_changes" => {
            let (pages, globals) = changes(args);
            apply_changes(target, pages, globals)
        }
        _ => Err(ConfigError::msg(format!("Unknown tool '{name}'"))),
    }
}

/// The same tools inside the Config Editor, where the config is the open form
/// (`config`) rather than a file, and nothing is written. A valid `apply_changes`
/// returns the merged config as `config` for the editor to load as unsaved edits.
/// `get_config` with a `target` reads what is saved on that pedal, not a host file.
pub fn call_editor_tool(name: &str, args: &Map<String, Value>, config: Value) -> Result<Value, ConfigError> {
    if let Some(target) = args.get("target").and_then(Value::as_str) {
        if name == "get_config" {
            validate_device_path(target)?;
            return get_config(Some(target));
        }
    }
    match name {
        "get_config" => {
            let mut result = summarize(&config);
            result["config"] = config;
            Ok(result)
        }
        "apply_changes" => {
            let (pages, globals) = changes(args);
            let merged = merge_changes(config, pages, globals)?;
            let mut result = validate(&merged);
            if result["ok"] == true {
                result["config"] = merged;
            }
            Ok(result)
        }
        _ => call_tool(name, args),
    }
}

/// `spawn_blocking`: `watch_midi` and `restart_pedal` wait on the pedal for up
/// to 30 s, and a sync command would freeze the window for that long.
#[tauri::command]
pub async fn agent_tool(
    app: tauri::AppHandle,
    name: String,
    args: Map<String, Value>,
    config: Value,
) -> Result<Value, ConfigError> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut result = call_editor_tool(&name, &args, config)?;
        if name == "list_devices" {
            result["bundled_firmware"] = json!(bundled_firmware_version(&app)?);
        }
        Ok(result)
    })
    .await
    .map_err(|e| ConfigError::msg(e.to_string()))?
}

#[cfg(test)]
mod tests {
    use super::*;

    fn nano4() -> Value {
        serde_json::from_str(include_str!("../../../firmware/dev/config-nano4.json")).unwrap()
    }

    fn page(label: &str) -> Value {
        let mut page = nano4()["pages"][0].clone();
        page["buttons"][0]["label"] = json!(label);
        page
    }

    #[test]
    fn tool_definitions_match_the_dispatcher() {
        let tools: Vec<Value> = serde_json::from_str(TOOLS_JSON).unwrap();
        let names: Vec<&str> = tools.iter().map(|t| t["name"].as_str().unwrap()).collect();
        assert_eq!(names, [
            "list_devices", "watch_midi", "restart_pedal", "read_guide", "get_schema", "get_config", "validate", "apply_changes",
        ]);
        for tool in &tools {
            assert!(tool["description"].is_string() && tool["input_schema"]["type"] == "object", "{tool}");
        }
        let err = call_tool("nope", &Map::new()).unwrap_err();
        assert!(err.message.contains("Unknown tool"));
    }

    /// A page missing from `GUIDE` or from the tool's `enum` can't be read by the model.
    #[test]
    fn read_guide_offers_every_user_guide_page() {
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../docs/user");
        let mut pages: Vec<String> = fs::read_dir(dir)
            .unwrap()
            .flatten()
            .filter_map(|e| e.file_name().to_str()?.strip_suffix(".md").map(str::to_string))
            .filter(|name| name != "index" && name != "assistant")
            .collect();
        pages.sort();
        assert_eq!(GUIDE.iter().map(|(name, _)| *name).collect::<Vec<_>>(), pages);

        let tools: Vec<Value> = serde_json::from_str(TOOLS_JSON).unwrap();
        let tool = tools.iter().find(|t| t["name"] == "read_guide").unwrap();
        assert_eq!(tool["input_schema"]["properties"]["page"]["enum"], json!(pages));

        assert!(read_guide(Some("troubleshooting")).unwrap().as_str().unwrap().starts_with("# Troubleshooting"));
        assert!(read_guide(None).unwrap_err().message.contains("midi-thru"));
    }

    #[test]
    fn device_status_reports_versions_boot_log_and_config_errors() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        fs::write(root.join("config.json"), nano4().to_string()).unwrap();
        fs::write(root.join("VERSION.txt"), "v1.18.1\n").unwrap();
        fs::write(root.join("boot_out.txt"), "Adafruit CircuitPython 7.3.1 on 2022-06-22; Raspberry Pi Pico\n").unwrap();
        let status = device_status(root);
        assert_eq!(status["model"], "nano4");
        assert_eq!(status["firmware"], "v1.18.1");
        assert_eq!(status["circuitpython"], "7.3.1");
        assert_eq!(status["config_errors"], Value::Null);
        assert!(status["boot_out"].as_str().unwrap().contains("7.3.1"));

        fs::write(root.join("config.json"), "{ not json").unwrap();
        fs::remove_file(root.join("VERSION.txt")).unwrap();
        let status = device_status(root);
        assert_eq!(status["firmware"], Value::Null);
        assert_eq!(status["config_errors"].as_array().unwrap().len(), 1, "{status}");
    }

    /// A pseudo-terminal with a scripted pedal on the far end: each `(expect, reply)`
    /// waits for the byte, then prints the reply.
    #[cfg(unix)]
    fn fake_pedal(script: Vec<(u8, &'static str)>) -> (serialport::TTYPort, std::thread::JoinHandle<serialport::TTYPort>) {
        let (mut pedal, mut host) = serialport::TTYPort::pair().unwrap();
        pedal.set_timeout(Duration::from_secs(5)).unwrap();
        host.set_timeout(Duration::from_millis(50)).unwrap();
        let run = std::thread::spawn(move || {
            for (expect, reply) in script {
                let mut byte = [0u8; 1];
                pedal.read_exact(&mut byte).unwrap();
                assert_eq!(byte[0], expect);
                pedal.write_all(reply.as_bytes()).unwrap();
            }
            pedal // keep the port open until the test is done with it
        });
        (host, run)
    }

    #[test]
    #[cfg(unix)]
    fn watch_midi_returns_the_lines_and_whether_received_midi_is_shown() {
        let (mut host, run) = fake_pedal(vec![(
            b'r',
            "[RX LOG] on for 30 s\r\n[MIDI TX] Ch1 CC20=127 (switch 1, toggle)\r\n\r\n[MIDI RX USB] Ch1 CC20=0\r\n",
        )]);
        let result = watch_midi(&mut host, Some(1)).unwrap();
        assert_eq!(result["shows_received_midi"], true);
        assert_eq!(result["lines"], json!(["[MIDI TX] Ch1 CC20=127 (switch 1, toggle)", "[MIDI RX USB] Ch1 CC20=0"]));
        run.join().unwrap();

        // Firmware from before poll_console() ignores the "r".
        let (mut host, run) = fake_pedal(vec![(b'r', "[MIDI TX] Ch1 PC5 (switch 2)\r\n")]);
        assert_eq!(watch_midi(&mut host, Some(1)).unwrap()["shows_received_midi"], false);
        run.join().unwrap();
    }

    #[cfg(unix)]
    const STOPPING: &str = "Traceback (most recent call last):\r\nKeyboardInterrupt: \r\n\r\nCode done running.\r\n\r\nPress any key to enter the REPL. Use CTRL-D to reload.\r\n";

    #[test]
    #[cfg(unix)]
    fn restart_pedal_returns_the_startup_log_only() {
        let (mut host, run) = fake_pedal(vec![
            (3, STOPPING),
            (4, "\r\nsoft reboot\r\n\r\ncode.py output:\r\n[CONFIG WARN] active_page 9 out of range; using page 0\r\n\r\nRunning...\r\n"),
        ]);
        let result = restart_pedal(&mut host).unwrap();
        assert_eq!(result["started"], true, "{result}");
        let lines = result["lines"].to_string();
        assert!(lines.contains("CONFIG WARN") && !lines.contains("KeyboardInterrupt"), "{lines}");
        run.join().unwrap();
    }

    #[test]
    #[cfg(unix)]
    fn restart_pedal_reports_firmware_that_stops_while_starting() {
        let (mut host, run) = fake_pedal(vec![
            (3, STOPPING),
            (4, "\r\nsoft reboot\r\n\r\ncode.py output:\r\nTraceback (most recent call last):\r\nMemoryError: memory allocation failed\r\n\r\nCode done running.\r\n"),
        ]);
        let result = restart_pedal(&mut host).unwrap();
        assert_eq!(result["started"], false);
        assert!(result["lines"].to_string().contains("MemoryError"), "{result}");
        run.join().unwrap();
    }

    #[test]
    fn get_schema_returns_whole_schema_or_one_definition() {
        assert!(get_schema(None).unwrap()["definitions"]["ButtonConfig"].is_object());
        assert!(get_schema(Some("ButtonConfig")).unwrap()["properties"]["label"].is_object());
        let err = get_schema(Some("Nope")).unwrap_err();
        assert!(err.message.contains("KeytimesMessage"), "{}", err.message);
    }

    #[test]
    fn validate_reports_errors() {
        assert_eq!(validate(&nano4()), json!({ "ok": true }));
        let mut bad = nano4();
        bad["pages"][0]["buttons"].as_array_mut().unwrap().pop();
        let result = validate(&bad);
        assert_eq!(result["ok"], false);
        assert!(result["errors"][0].as_str().unwrap().contains("Page 1"), "{result}");
    }

    #[test]
    fn validate_catches_what_the_rust_validator_misses() {
        // A misspelled field and an out-of-range value inside an "Also send" message.
        let mut bad = nano4();
        bad["pages"][0]["buttons"][1]["cc_number"] = json!(52);
        bad["pages"][0]["buttons"][2]["messages_on"] = json!([{ "type": "cc", "cc": 20, "value": 200 }]);
        assert!(validate_config_json(&bad.to_string()).is_ok(), "Rust validator alone passes this");

        let errors = validate(&bad)["errors"].to_string();
        assert!(errors.contains("/pages/0/buttons/1") && errors.contains("cc_number"), "{errors}");
        assert!(errors.contains("/pages/0/buttons/2/messages_on/0"), "{errors}");
    }

    #[test]
    fn editor_apply_changes_returns_the_merged_config_without_writing() {
        let args = json!({ "pages": [{ "index": 0, "page": page("FS4") }], "target": "/ignored" });
        let result = call_editor_tool("apply_changes", args.as_object().unwrap(), nano4()).unwrap();
        assert_eq!(result["ok"], true, "{result}");
        assert_eq!(result["config"]["pages"][0]["buttons"][0]["label"], "FS4");

        let read = call_editor_tool("get_config", &Map::new(), nano4()).unwrap();
        assert_eq!(read["buttons_per_page"], 4);
        assert_eq!(read["config"], nano4());
        // `target` is for a pedal's saved config; the editor's assistant can't read other files.
        let args = json!({ "target": concat!(env!("CARGO_MANIFEST_DIR"), "/tauri.conf.json") });
        assert!(call_editor_tool("get_config", args.as_object().unwrap(), nano4()).is_err());

        let mut short = page("X");
        short["buttons"].as_array_mut().unwrap().pop();
        let args = json!({ "pages": [{ "index": 0, "page": short }] });
        let result = call_editor_tool("apply_changes", args.as_object().unwrap(), nano4()).unwrap();
        assert_eq!(result["ok"], false);
        assert!(result.get("config").is_none());
    }

    #[test]
    fn every_shipped_config_passes_the_agent_validator() {
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../firmware/dev");
        for entry in fs::read_dir(dir).unwrap().flatten() {
            let path = entry.path();
            if path.extension().is_some_and(|e| e == "json") {
                let config: Value = serde_json::from_str(&read_config_file(&path).unwrap()).unwrap();
                assert_eq!(validate(&config), json!({ "ok": true }), "{}", path.display());
            }
        }
    }

    #[test]
    fn merge_replaces_and_appends_pages_and_sets_globals() {
        let globals = json!({ "global_channel": 3, "usb_drive_name": null });
        let merged = merge_changes(
            nano4(),
            &[json!({ "index": 0, "page": page("ONE") }), json!({ "index": 1, "page": page("TWO") })],
            globals.as_object(),
        )
        .unwrap();
        assert_eq!(merged["pages"][0]["buttons"][0]["label"], "ONE");
        assert_eq!(merged["pages"][1]["buttons"][0]["label"], "TWO");
        assert_eq!(merged["global_channel"], 3);
        assert!(merged.get("usb_drive_name").is_none());
        assert_eq!(validate(&merged), json!({ "ok": true }));
    }

    #[test]
    fn merge_rejects_bad_indexes_page_cap_and_unknown_globals() {
        let err = merge_changes(nano4(), &[json!({ "index": 2, "page": page("X") })], None).unwrap_err();
        assert!(err.message.contains("out of range"));

        let mut full = nano4();
        full["pages"] = Value::Array(vec![page("P"); PAGE_CAP]);
        let err = merge_changes(full, &[json!({ "index": PAGE_CAP, "page": page("X") })], None).unwrap_err();
        assert!(err.message.contains("at most 20"));

        for globals in [json!({ "pages": [] }), json!({ "global_chanel": 1 })] {
            assert!(merge_changes(nano4(), &[], globals.as_object()).is_err(), "{globals}");
        }
    }

    #[test]
    fn apply_changes_writes_a_valid_change_and_backs_up_the_previous_file() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("mine.json");
        let original = serde_json::to_string_pretty(&nano4()).unwrap();
        fs::write(&path, &original).unwrap();
        let backups = dir.path().join("backups");

        let changed = page("FS4");
        let result = apply_changes_with_backups(
            path.to_str(),
            &[json!({ "index": 0, "page": changed })],
            None,
            &backups,
        )
        .unwrap();

        assert_eq!(result["ok"], true, "{result}");
        assert_eq!(result["model"], "nano4");
        assert_eq!(result["buttons_per_page"], 4);
        let written: Value = serde_json::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
        assert_eq!(written["pages"][0]["buttons"][0]["label"], "FS4");
        assert_eq!(fs::read_to_string(result["backup"].as_str().unwrap()).unwrap(), original);

        let read = get_config(path.to_str()).unwrap();
        assert_eq!(read["config"], written);
        assert_eq!(read["page_count"], 1);
    }

    #[test]
    fn apply_changes_leaves_the_file_alone_when_the_result_is_invalid() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("mine.json");
        let original = serde_json::to_string_pretty(&nano4()).unwrap();
        fs::write(&path, &original).unwrap();
        let backups = dir.path().join("backups");

        let mut short = page("X");
        short["buttons"].as_array_mut().unwrap().pop();
        let result =
            apply_changes_with_backups(path.to_str(), &[json!({ "index": 0, "page": short })], None, &backups).unwrap();

        assert_eq!(result["ok"], false);
        assert!(!result["errors"].as_array().unwrap().is_empty());
        assert_eq!(fs::read_to_string(&path).unwrap(), original);
        assert!(!backups.exists());
    }

    #[test]
    fn apply_changes_refuses_a_file_that_is_not_a_pedal_config() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("package.json");
        fs::write(&path, r#"{"name": "something-else", "pages": [{"buttons": []}]}"#).unwrap();
        let err = apply_changes_with_backups(path.to_str(), &[], None, &dir.path().join("backups")).unwrap_err();
        assert!(err.message.contains("not a MIDI Captain config"));
    }
}
