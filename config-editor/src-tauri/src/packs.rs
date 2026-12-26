//! Packs: one `.mcmpack` file that sets a pedal up for a partner's software —
//! a config per pedal model plus an optional background image (#244). Built by
//! `tools/make-pack.py`; installed from the editor's Install Pack….

use crate::agent::{backups_dir, write_backup};
use crate::commands::{
    validate_config_json, validate_device_path, verify_device_connected, write_sync, ConfigError,
};
use crate::config::DeviceType;
use base64::{engine::general_purpose::STANDARD, Engine};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::fs;
use std::path::Path;
use tauri::command;

const PACK_VERSION: u32 = 1;
const BACKGROUND_FILE: &str = "background.bmp"; // read by firmware/dev/code.py

#[derive(Deserialize)]
struct Pack {
    mcm_pack: u32,
    name: String,
    /// Base64 of an uncompressed indexed BMP.
    background: Option<String>,
    configs: Vec<Value>,
}

#[derive(Debug, Serialize)]
pub struct PackInfo {
    pub name: String,
    pub devices: Vec<DeviceType>,
}

fn config_device(config: &Value) -> Option<DeviceType> {
    config.get("device").and_then(Value::as_str).and_then(DeviceType::from_name)
}

/// Parse a pack and check every part of it, so a bad pack fails here and never
/// halfway through an install.
fn read_pack(path: &Path) -> Result<(Pack, Option<Vec<u8>>), ConfigError> {
    let pack: Pack = serde_json::from_str(&fs::read_to_string(path)?)
        .map_err(|e| ConfigError::msg(format!("Not a valid pack: {e}")))?;
    if pack.mcm_pack != PACK_VERSION {
        return Err(ConfigError::msg("This pack needs a newer Config Editor"));
    }
    for config in &pack.configs {
        validate_config_json(&config.to_string())?;
    }
    let background = match &pack.background {
        Some(b64) => {
            let bytes = STANDARD
                .decode(b64)
                .map_err(|e| ConfigError::msg(format!("The pack's background image is damaged: {e}")))?;
            if !bytes.starts_with(b"BM") {
                return Err(ConfigError::msg("The pack's background image isn't a BMP file"));
            }
            Some(bytes)
        }
        None => None,
    };
    Ok((pack, background))
}

/// Back up the pedal's config, then write the pack's image and its config for
/// `device`. A pack without an image removes the previous pack's image.
fn install_pack_to(pack: &Path, device_root: &Path, device: DeviceType, backups: &Path) -> Result<(), ConfigError> {
    let (pack, background) = read_pack(pack)?;
    let mut config = pack
        .configs
        .into_iter()
        .find(|c| config_device(c) == Some(device))
        .ok_or_else(|| ConfigError::msg(format!("{} has no layout for this pedal model", pack.name)))?;

    let config_path = device_root.join("config.json");
    if let Ok(previous) = fs::read_to_string(&config_path) {
        write_backup(backups, &config_path, &previous)?;
        // Keep the pedal's own drive name: the editor finds a renamed pedal by it.
        let name = serde_json::from_str::<Value>(&previous).ok().and_then(|p| p.get("usb_drive_name").cloned());
        if let Some(name) = name {
            config["usb_drive_name"] = name;
        }
    }

    let image_path = device_root.join(BACKGROUND_FILE);
    match background {
        Some(bytes) => {
            if let Err(e) = write_sync(&image_path, &bytes) {
                let _ = fs::remove_file(&image_path); // e.g. drive full: no half image
                return Err(e.into());
            }
        }
        None if image_path.exists() => fs::remove_file(&image_path)?,
        None => {}
    }
    write_sync(&config_path, serde_json::to_string_pretty(&config)?.as_bytes())?;
    Ok(())
}

#[command]
pub fn open_pack(path: String) -> Result<PackInfo, ConfigError> {
    let (pack, _) = read_pack(Path::new(&path))?;
    Ok(PackInfo { name: pack.name, devices: pack.configs.iter().filter_map(config_device).collect() })
}

#[command]
pub fn install_pack(path: String, device_path: String, device: DeviceType) -> Result<(), ConfigError> {
    validate_device_path(&device_path)?;
    let root = Path::new(&device_path);
    verify_device_connected(root)?;
    install_pack_to(Path::new(&path), root, device, &backups_dir()?)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn config(device: &str, buttons: usize) -> Value {
        let buttons: Vec<Value> =
            (0..buttons).map(|i| json!({ "label": format!("P{i}"), "cc": 20 + i, "color": "green" })).collect();
        json!({ "device": device, "pages": [{ "buttons": buttons }] })
    }

    fn write_pack(dir: &Path, pack: Value) -> std::path::PathBuf {
        let path = dir.join("test.mcmpack");
        fs::write(&path, pack.to_string()).unwrap();
        path
    }

    fn pack_json(background: Option<&[u8]>) -> Value {
        json!({
            "mcm_pack": 1, "name": "Test",
            "background": background.map(|b| STANDARD.encode(b)),
            "configs": [config("mini6", 6), config("nano4", 4)],
        })
    }

    fn read_json(path: &Path) -> Value {
        serde_json::from_str(&fs::read_to_string(path).unwrap()).unwrap()
    }

    #[test]
    fn installs_the_matching_layout_and_image_and_backs_up() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("MYPEDAL");
        fs::create_dir(&root).unwrap();
        let mut old = config("nano4", 4);
        old["usb_drive_name"] = json!("MYPEDAL");
        fs::write(root.join("config.json"), old.to_string()).unwrap();
        let pack = write_pack(dir.path(), pack_json(Some(b"BMimage")));
        let backups = dir.path().join("backups");

        install_pack_to(&pack, &root, DeviceType::Nano4, &backups).unwrap();

        let new = read_json(&root.join("config.json"));
        assert_eq!(new["device"], "nano4");
        assert_eq!(new["pages"][0]["buttons"][0]["label"], "P0");
        assert_eq!(new["usb_drive_name"], "MYPEDAL");
        assert_eq!(fs::read(root.join(BACKGROUND_FILE)).unwrap(), b"BMimage");
        let backup = fs::read_dir(&backups).unwrap().next().unwrap().unwrap().path();
        assert_eq!(read_json(&backup), old);
    }

    #[test]
    fn a_pack_without_an_image_removes_the_old_one() {
        let dir = tempfile::tempdir().unwrap();
        fs::write(dir.path().join(BACKGROUND_FILE), "BMold").unwrap();
        let pack = write_pack(dir.path(), pack_json(None));
        install_pack_to(&pack, dir.path(), DeviceType::Mini6, &dir.path().join("backups")).unwrap();
        assert!(!dir.path().join(BACKGROUND_FILE).exists());
    }

    #[test]
    fn bad_packs_never_touch_the_pedal() {
        let dir = tempfile::tempdir().unwrap();
        let config_path = dir.path().join("config.json");
        fs::write(&config_path, "original").unwrap();

        let mut newer = pack_json(None);
        newer["mcm_pack"] = json!(2);
        let mut wrong_buttons = pack_json(None);
        wrong_buttons["configs"][0] = config("mini6", 5);
        let mut not_base64 = pack_json(None);
        not_base64["background"] = json!("%%%");

        for bad in [newer, wrong_buttons, not_base64, pack_json(Some(b"\x89PNG")), json!({ "device": "mini6" })] {
            let pack = write_pack(dir.path(), bad);
            assert!(install_pack_to(&pack, dir.path(), DeviceType::Mini6, &dir.path().join("backups")).is_err());
        }
        // A good pack with no layout for this model.
        let pack = write_pack(dir.path(), pack_json(None));
        assert!(install_pack_to(&pack, dir.path(), DeviceType::Std10, &dir.path().join("backups")).is_err());

        assert_eq!(fs::read_to_string(&config_path).unwrap(), "original");
        assert!(!dir.path().join(BACKGROUND_FILE).exists());
    }

    #[test]
    fn the_shipped_visibox_pack_installs_on_every_model_it_lists() {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../packs/visibox/visibox.mcmpack");
        let info = open_pack(path.to_string_lossy().to_string()).unwrap();
        assert_eq!(info.name, "Visibox");
        assert_eq!(info.devices.len(), 3);
        for device in info.devices {
            let pedal = tempfile::tempdir().unwrap();
            install_pack_to(&path, pedal.path(), device, pedal.path()).unwrap();
            assert_eq!(config_device(&read_json(&pedal.path().join("config.json"))), Some(device));
            assert!(pedal.path().join(BACKGROUND_FILE).exists());
        }
    }
}
