//! Yarbis en segundo plano: icono en la bandeja del sistema, cerrar la ventana la
//! oculta (el motor sigue atendiendo al movil, Telegram y las tareas) e inicio con
//! el sistema. Solo "Salir de Yarbis" (bandeja) detiene el motor.

use std::path::PathBuf;
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::image::Image;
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
    /// Atajo global que abre la ventana rapida ("" = desactivado).
    pub quick_shortcut: String,
}

pub const DEFAULT_QUICK_SHORTCUT: &str = "Alt+Space";

impl Default for Prefs {
    fn default() -> Self {
        Self {
            background_on_close: true,
            quick_shortcut: DEFAULT_QUICK_SHORTCUT.into(),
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
    /// Atajo de la ventana rapida; si no viene, no se toca.
    #[serde(default)]
    pub quick_shortcut: Option<String>,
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

/// Ventana rapida (atajo global): pequena, encima de todo; el atajo la abre o la oculta.
pub fn toggle_quick<R: Runtime>(app: &AppHandle<R>) {
    if let Some(window) = app.get_webview_window("quick") {
        if window.is_visible().unwrap_or(false) && window.is_focused().unwrap_or(false) {
            let _ = window.hide();
        } else {
            let _ = window.show();
            let _ = window.unminimize();
            let _ = window.set_focus();
        }
        return;
    }
    let _ = tauri::WebviewWindowBuilder::new(
        app,
        "quick",
        tauri::WebviewUrl::App("index.html?quick=1".into()),
    )
    .title("Yarbis")
    // Los mismos argumentos que la ventana principal (tauri.conf.json): WebView2 exige que
    // coincidan para compartir carpeta de datos. Sonar sin toque previo: «Oye Yarbis».
    .additional_browser_args(BROWSER_ARGS)
    .inner_size(680.0, 480.0)
    .min_inner_size(420.0, 320.0)
    .always_on_top(true)
    .skip_taskbar(true)
    .center()
    .focused(true)
    .build();
}

/// Burbuja de «Oye Yarbis» con la ventana cerrada: pequena, sin marco ni fondo, encima de
/// todo, abajo a la derecha. No roba el foco (sigues con lo que estabas haciendo).
const BUBBLE_W: f64 = 460.0;
const BUBBLE_H: f64 = 120.0;

/// Asincrono a proposito: en Windows crear una ventana desde un comando sincrono se
/// bloquea (WebView2 espera al hilo principal, que espera al comando). Asi pasaba: la
/// burbuja quedaba vacia, la principal dejaba de escuchar y «Salir» no respondia.
#[tauri::command]
pub async fn show_voice_bubble(app: AppHandle) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("bubble") {
        // Ya abierta (otra frase): que se vea, la conversacion sigue en ella.
        let _ = window.show();
        return Ok(());
    }
    let mut builder = tauri::WebviewWindowBuilder::new(
        &app,
        "bubble",
        tauri::WebviewUrl::App("index.html?bubble=1".into()),
    )
    .title("Yarbis")
    .additional_browser_args(BROWSER_ARGS)
    .inner_size(BUBBLE_W, BUBBLE_H)
    .resizable(false)
    .decorations(false)
    .shadow(false)
    .always_on_top(true)
    .skip_taskbar(true)
    .focused(false);
    // En macOS el fondo transparente pide la API privada: alli queda con fondo.
    #[cfg(not(target_os = "macos"))]
    {
        builder = builder.transparent(true);
    }
    if let Ok(Some(monitor)) = app.primary_monitor() {
        let area = monitor.work_area();
        let scale = monitor.scale_factor();
        let x = (area.position.x as f64 + area.size.width as f64) / scale - BUBBLE_W - 16.0;
        let y = (area.position.y as f64 + area.size.height as f64) / scale - BUBBLE_H - 8.0;
        builder = builder.position(x, y);
    }
    builder.build().map(|_| ()).map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn close_voice_bubble(app: AppHandle) {
    close_bubble(&app);
}

fn close_bubble(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("bubble") {
        let _ = window.close();
    }
}

/// Igual que `additionalBrowserArgs` de la ventana principal en tauri.conf.json.
const BROWSER_ARGS: &str =
    "--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection --autoplay-policy=no-user-gesture-required";

/// Registra el atajo global (sustituye al anterior). Vacio = ninguno.
pub fn apply_shortcut<R: Runtime>(app: &AppHandle<R>, accelerator: &str) -> Result<(), String> {
    use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};

    let shortcuts = app.global_shortcut();
    let _ = shortcuts.unregister_all();
    let accelerator = accelerator.trim();
    if accelerator.is_empty() {
        return Ok(());
    }
    let shortcut: Shortcut = accelerator
        .parse()
        .map_err(|e| format!("Atajo no valido ({accelerator}): {e}"))?;
    shortcuts
        .on_shortcut(shortcut, |app, _shortcut, event| {
            if event.state() == ShortcutState::Pressed {
                toggle_quick(app);
            }
        })
        .map_err(|e| {
            format!("No pude registrar el atajo {accelerator} (quiza lo usa otra app): {e}")
        })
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
    let shortcut = state.prefs.lock().unwrap().quick_shortcut.clone();
    if let Err(error) = apply_shortcut(app, &shortcut) {
        eprintln!("{error}");
    }

    let open = MenuItem::with_id(app, "open", "Abrir Yarbis", true, None::<&str>)?;
    let new = MenuItem::with_id(app, "new", "Nueva conversacion", true, None::<&str>)?;
    let updates = MenuItem::with_id(app, "updates", "Buscar actualizaciones", true, None::<&str>)?;
    let separator = PredefinedMenuItem::separator(app)?;
    let quit = MenuItem::with_id(app, "quit", "Salir de Yarbis", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &new, &updates, &separator, &quit])?;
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
            "updates" => {
                let _ = app.emit("tray-check-updates", ());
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
    // Icono elegido en Ajustes → Apariencia (antes de que haya UI: arranque con --hidden).
    if let Some(saved) = icon_file(app).and_then(|p| std::fs::read(p).ok()) {
        if apply_icon(app, Some(&saved)).is_err() {
            let _ = apply_icon(app, None);
        }
    }
    Ok(())
}

const PNG_SIGNATURE: &[u8] = b"\x89PNG\r\n\x1a\n";
const MAX_ICON_BYTES: usize = 1024 * 1024;

/// Solo PNG razonables: lo demas se rechaza antes de tocar la ventana o el disco.
pub fn is_icon_png(bytes: &[u8]) -> bool {
    bytes.len() <= MAX_ICON_BYTES && bytes.starts_with(PNG_SIGNATURE)
}

fn icon_file<R: Runtime>(app: &AppHandle<R>) -> Option<PathBuf> {
    app.path()
        .app_config_dir()
        .ok()
        .map(|d| d.join("app-icon.png"))
}

/// Pone el icono en la ventana (y la barra de tareas) y en la bandeja; `None` = el del instalador.
fn apply_icon<R: Runtime>(app: &AppHandle<R>, png: Option<&[u8]>) -> Result<(), String> {
    let image = match png {
        Some(bytes) => Image::from_bytes(bytes)
            .map_err(|e| format!("Icono no valido: {e}"))?
            .to_owned(),
        None => match app.default_window_icon() {
            Some(icon) => icon.clone().to_owned(),
            None => return Ok(()),
        },
    };
    if let Some(window) = app.get_webview_window("main") {
        window.set_icon(image.clone()).map_err(|e| e.to_string())?;
    }
    if let Some(tray) = app.tray_by_id("main") {
        tray.set_icon(Some(image)).map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub fn set_app_icon(app: AppHandle, png: Option<Vec<u8>>) -> Result<(), String> {
    match png {
        Some(bytes) => {
            if !is_icon_png(&bytes) {
                return Err("El icono debe ser un PNG de hasta 1 MB".into());
            }
            apply_icon(&app, Some(&bytes))?;
            if let Some(path) = icon_file(&app) {
                if let Some(dir) = path.parent() {
                    std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
                }
                std::fs::write(path, &bytes).map_err(|e| e.to_string())?;
            }
        }
        None => {
            apply_icon(&app, None)?;
            if let Some(path) = icon_file(&app) {
                let _ = std::fs::remove_file(path);
            }
        }
    }
    Ok(())
}

fn current<R: Runtime>(app: &AppHandle<R>) -> DesktopPrefs {
    let state = app.state::<DesktopState>();
    let prefs = state.prefs.lock().unwrap().clone();
    let tray_available = *state.tray.lock().unwrap();
    DesktopPrefs {
        background_on_close: prefs.background_on_close,
        quick_shortcut: Some(prefs.quick_shortcut),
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
    let new_shortcut = prefs.quick_shortcut.as_deref().map(str::trim);
    if let Some(wanted) = new_shortcut {
        if state.prefs.lock().unwrap().quick_shortcut != wanted {
            apply_shortcut(&app, wanted)?;
        }
    }
    {
        let mut stored = state.prefs.lock().unwrap();
        stored.background_on_close = prefs.background_on_close;
        if let Some(wanted) = new_shortcut {
            stored.quick_shortcut = wanted.to_string();
        }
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

/// Desde la ventana rapida: abre la conversacion en la principal y oculta la rapida.
#[tauri::command]
pub fn open_in_main(app: AppHandle, conversation_id: String) {
    show_main(&app);
    let _ = app.emit_to("main", "open-conversation", conversation_id);
    if let Some(quick) = app.get_webview_window("quick") {
        let _ = quick.hide();
    }
    close_bubble(&app);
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
        // Preferencias de antes del atajo: se queda el atajo por defecto.
        assert_eq!(
            Prefs::parse(r#"{"backgroundOnClose": true}"#).quick_shortcut,
            DEFAULT_QUICK_SHORTCUT
        );
    }

    #[test]
    fn only_small_pngs_become_the_icon() {
        let mut png = PNG_SIGNATURE.to_vec();
        png.extend_from_slice(&[0; 64]);
        assert!(is_icon_png(&png));
        assert!(!is_icon_png(b"<svg/>"));
        assert!(!is_icon_png(b"\xff\xd8\xff\xe0 jpeg"));
        let mut huge = PNG_SIGNATURE.to_vec();
        huge.resize(MAX_ICON_BYTES + 1, 0);
        assert!(!is_icon_png(&huge));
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
