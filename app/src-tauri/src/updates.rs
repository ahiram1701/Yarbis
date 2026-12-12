//! Auto-actualizacion firmada por canales.
//!
//! Cada canal tiene su `latest-<canal>.json` en el release fijo `app-updates`,
//! que mantiene el workflow `app-release.yml`. La firma (minisign) se verifica
//! con la clave publica de tauri.conf.json antes de instalar.

use serde::Serialize;
use tauri::AppHandle;
use tauri_plugin_updater::UpdaterExt;

const UPDATES_BASE: &str = "https://github.com/ahiram1701/Yarbis/releases/download/app-updates";

#[derive(Serialize)]
pub struct UpdateInfo {
    version: String,
    notes: Option<String>,
}

fn endpoint(channel: &str) -> Result<tauri::Url, String> {
    let channel = match channel {
        "stable" | "beta" | "alpha" => channel,
        other => return Err(format!("canal desconocido: {other}")),
    };
    format!("{UPDATES_BASE}/latest-{channel}.json").parse().map_err(|e| format!("{e}"))
}

fn updater(app: &AppHandle, channel: &str) -> Result<tauri_plugin_updater::Updater, String> {
    app.updater_builder()
        .endpoints(vec![endpoint(channel)?])
        .map_err(|e| e.to_string())?
        .build()
        .map_err(|e| e.to_string())
}

#[tauri::command]
pub fn app_version(app: AppHandle) -> String {
    app.package_info().version.to_string()
}

#[tauri::command]
pub async fn check_update(app: AppHandle, channel: String) -> Result<Option<UpdateInfo>, String> {
    let update = updater(&app, &channel)?.check().await.map_err(|e| e.to_string())?;
    Ok(update.map(|u| UpdateInfo { version: u.version, notes: u.body }))
}

/// La UI solo llama aqui cuando el motor esta inactivo (`/api/health` idle).
#[tauri::command]
pub async fn install_update(app: AppHandle, channel: String) -> Result<bool, String> {
    let Some(update) = updater(&app, &channel)?.check().await.map_err(|e| e.to_string())? else {
        return Ok(false);
    };
    update
        .download_and_install(|_, _| {}, || {})
        .await
        .map_err(|e| e.to_string())?;
    app.restart();
}
