//! Envoltorio de escritorio de Yarbis (ADR 0002).
//!
//! Arranca el motor Python (`python -I -m yarbis serve --port 0`), lee de su
//! primera linea de stdout el puerto y el token, y se los da a la UI con el
//! comando `engine_connection`. En Windows el motor va dentro de un Job Object
//! con KILL_ON_JOB_CLOSE: si la app muere, el motor (y sus hijos) tambien.

mod engine;
mod updates;

use engine::EngineState;
use tauri::Manager;

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .manage(EngineState::default())
        .setup(|app| {
            engine::start(app.handle().clone());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            engine::engine_connection,
            updates::check_update,
            updates::install_update,
            updates::app_version,
        ])
        .build(tauri::generate_context!())
        .expect("no pude construir la app")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                app.state::<EngineState>().stop();
            }
        });
}
