//! Envoltorio de escritorio de Yarbis (ADR 0002).
//!
//! Arranca el motor Python (`python -I -m yarbis serve --port 0`), lee de su
//! primera linea de stdout el puerto y el token, y se los da a la UI con el
//! comando `engine_connection`. En Windows el motor va dentro de un Job Object
//! con KILL_ON_JOB_CLOSE: si la app muere, el motor (y sus hijos) tambien.

mod desktop;
mod engine;
mod updates;

use desktop::DesktopState;
use engine::EngineState;
use tauri::{Emitter, Manager};

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            // Abrir Yarbis otra vez (acceso directo, menu inicio) muestra la ventana,
            // tambien si estaba oculta en la bandeja.
            desktop::show_main(app);
        }))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_autostart::init(
            tauri_plugin_autostart::MacosLauncher::LaunchAgent,
            Some(vec![desktop::HIDDEN_ARG]),
        ))
        .manage(EngineState::default())
        .manage(DesktopState::default())
        .setup(|app| {
            engine::start(app.handle().clone());
            desktop::setup(app.handle())?;
            // La ventana nace oculta (tauri.conf.json): asi el inicio automatico va
            // directo a la bandeja sin parpadeo.
            if !desktop::started_hidden(std::env::args()) {
                desktop::show_main(app.handle());
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // La burbuja de voz se cerro: la principal vuelve a esperar «Yarbis».
            if let tauri::WindowEvent::Destroyed = event {
                if window.label() == "bubble" {
                    let _ = window.app_handle().emit_to("main", "voice-bubble-closed", ());
                }
            }
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "main" && window.state::<DesktopState>().background_on_close()
                {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            engine::engine_connection,
            updates::check_update,
            updates::install_update,
            updates::app_version,
            desktop::get_desktop_prefs,
            desktop::set_desktop_prefs,
            desktop::set_app_icon,
            desktop::open_in_main,
            desktop::show_voice_bubble,
            desktop::close_voice_bubble,
        ])
        .build(tauri::generate_context!())
        .expect("no pude construir la app")
        .run(|app, event| match event {
            tauri::RunEvent::Exit => app.state::<EngineState>().stop(),
            // macOS: clic en el Dock con la ventana oculta.
            #[cfg(target_os = "macos")]
            tauri::RunEvent::Reopen { .. } => desktop::show_main(app),
            _ => {}
        });
}
