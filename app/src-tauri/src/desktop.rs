//! Yarbis en segundo plano: icono en la bandeja del sistema, cerrar la ventana la
//! oculta (el motor sigue atendiendo al movil, Telegram y las tareas) e inicio con
//! el sistema. Solo "Salir de Yarbis" (bandeja) detiene el motor.

use std::path::PathBuf;
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, Runtime};
use tauri_plugin_autostart::ManagerExt;

/// Argumento con el que arranca el inicio automatico: directo a la bandeja.
pub const HIDDEN_ARG: &str = "--hidden";

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default, rename_all = "camelCase")]
pub struct Prefs {
    /// Cerrar la ventana la oculta en lugar de salir.
    pub background_on_close: bool,
}

impl Default for Prefs {
    fn default() -> Self {
        Self {
            background_on_close: true,
        }
    }
}

impl Prefs {
    pub fn parse(text: &str) -> Self {
        serde_json::from_str(text).unwrap_or_default()
    }
}

/// Lo que ve la UI: las preferencias y si el inicio con el sistema esta activo.
#[derive(Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct DesktopPrefs {
    pub background_on_close: bool,
    pub start_with_system: bool,
    /// false si el sistema no tiene bandeja (algunos escritorios Linux).
    pub tray_available: bool,
}

#[derive(Default)]
pub struct DesktopState {
    prefs: Mutex<Prefs>,
    path: Mutex<Option<PathBuf>>,
    tray: Mutex<bool>,
}

impl DesktopState {
    pub fn background_on_close(&self) -> bool {
        let tray = *self.tray.lock().unwrap();
        tray && self.prefs.lock().unwrap().background_on_close
    }
}

pub fn started_hidden(args: impl IntoIterator<Item = String>) -> bool {
    args.into_iter().any(|a| a == HIDDEN_ARG)
}

pub fn show_main<R: Runtime>(app: &AppHandle<R>) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

pub fn setup<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<()> {
    let state = app.state::<DesktopState>();
    if let Ok(dir) = app.path().app_config_dir() {
        let path = dir.join("desktop.json");
        let prefs = std::fs::read_to_string(&path)
            .map(|t| Prefs::parse(&t))
            .unwrap_or_default();
        *state.prefs.lock().unwrap() = prefs;
        *state.path.lock().unwrap() = Some(path);
    }

    let open = MenuItem::with_id(app, "open", "Abrir Yarbis", true, None::<&str>)?;
    let new = MenuItem::with_id(app, "new", "Nueva conversacion", true, None::<&str>)?;
    let separator = PredefinedMenuItem::separator(app)?;
    let quit = MenuItem::with_id(app, "quit", "Salir de Yarbis", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &new, &separator, &quit])?;
    let mut tray = TrayIconBuilder::with_id("main")
        .tooltip("Yarbis")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => show_main(app),
            "new" => {
                show_main(app);
                let _ = app.emit("tray-new-conversation", ());
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_main(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    // Sin bandeja (p. ej. GNOME sin AppIndicator) cerrar la ventana sale, como antes:
    // si no, Yarbis quedaria vivo sin forma de volver a abrirlo.
    let available = tray.build(app).is_ok();
    *state.tray.lock().unwrap() = available;
    Ok(())
}

fn current<R: Runtime>(app: &AppHandle<R>) -> DesktopPrefs {
    let state = app.state::<DesktopState>();
    let prefs = state.prefs.lock().unwrap().clone();
    let tray_available = *state.tray.lock().unwrap();
    DesktopPrefs {
        background_on_close: prefs.background_on_close,
        start_with_system: app.autolaunch().is_enabled().unwrap_or(false),
        tray_available,
    }
}

#[tauri::command]
pub fn get_desktop_prefs(app: AppHandle) -> DesktopPrefs {
    current(&app)
}

#[tauri::command]
pub fn set_desktop_prefs(app: AppHandle, prefs: DesktopPrefs) -> Result<DesktopPrefs, String> {
    let state = app.state::<DesktopState>();
    {
        let mut stored = state.prefs.lock().unwrap();
        stored.background_on_close = prefs.background_on_close;
        if let Some(path) = state.path.lock().unwrap().as_ref() {
            if let Some(dir) = path.parent() {
                std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
            }
            let text = serde_json::to_string_pretty(&*stored).map_err(|e| e.to_string())?;
            std::fs::write(path, text).map_err(|e| e.to_string())?;
        }
    }
    let autolaunch = app.autolaunch();
    let enabled = autolaunch.is_enabled().unwrap_or(false);
    if prefs.start_with_system && !enabled {
        autolaunch
            .enable()
            .map_err(|e| format!("No pude activar el inicio con el sistema: {e}"))?;
    } else if !prefs.start_with_system && enabled {
        autolaunch
            .disable()
            .map_err(|e| format!("No pude desactivar el inicio con el sistema: {e}"))?;
    }
    Ok(current(&app))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn prefs_default_keeps_running_in_background() {
        assert!(Prefs::default().background_on_close);
        assert_eq!(Prefs::parse(""), Prefs::default());
        assert_eq!(Prefs::parse("{}"), Prefs::default());
        assert!(!Prefs::parse(r#"{"backgroundOnClose": false}"#).background_on_close);
    }

    #[test]
    fn hidden_flag_only_from_autostart() {
        assert!(started_hidden([
            "yarbis".to_string(),
            HIDDEN_ARG.to_string()
        ]));
        assert!(!started_hidden(["yarbis".to_string()]));
    }
}
