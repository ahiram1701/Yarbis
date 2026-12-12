use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Condvar, Mutex};
use std::time::Duration;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager};

const STARTUP_TIMEOUT: Duration = Duration::from_secs(90);

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct EngineConnection {
    base_url: String,
    token: String,
}

#[derive(Deserialize)]
struct Announcement {
    port: u16,
    token: String,
}

#[derive(Default)]
pub struct EngineState {
    connection: Mutex<Option<Result<EngineConnection, String>>>,
    ready: Condvar,
    child: Mutex<Option<Child>>,
}

impl EngineState {
    fn publish(&self, result: Result<EngineConnection, String>) {
        *self.connection.lock().unwrap() = Some(result);
        self.ready.notify_all();
    }

    fn wait(&self) -> Result<EngineConnection, String> {
        let guard = self.connection.lock().unwrap();
        let (guard, timeout) = self
            .ready
            .wait_timeout_while(guard, STARTUP_TIMEOUT, |c| c.is_none())
            .unwrap();
        if timeout.timed_out() {
            return Err("El motor no arranco a tiempo".into());
        }
        guard.clone().expect("conexion publicada")
    }

    pub fn stop(&self) {
        if let Some(mut child) = self.child.lock().unwrap().take() {
            // En macOS/Linux el motor tiene su propio grupo de procesos: se cierra
            // entero (servidores MCP, navegador...), como hace el Job en Windows.
            #[cfg(unix)]
            if let Ok(pid) = i32::try_from(child.id()) {
                // SAFETY: kill(2) con un pid negativo = el grupo de procesos del motor.
                unsafe { libc::kill(-pid, libc::SIGTERM) };
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

/// Comando de la UI: espera a que el motor anuncie puerto y token.
#[tauri::command]
pub async fn engine_connection(app: AppHandle) -> Result<EngineConnection, String> {
    tauri::async_runtime::spawn_blocking(move || app.state::<EngineState>().wait())
        .await
        .map_err(|e| e.to_string())?
}

pub fn start(app: AppHandle) {
    std::thread::spawn(move || {
        let state = app.state::<EngineState>();
        let result = spawn_engine(&app).and_then(|mut child| {
            let stdout = child.stdout.take().ok_or("sin stdout del motor")?;
            *state.child.lock().unwrap() = Some(child);
            read_announcement(stdout)
        });
        state.publish(result);
    });
}

fn read_announcement(stdout: std::process::ChildStdout) -> Result<EngineConnection, String> {
    let mut reader = BufReader::new(stdout);
    let mut line = String::new();
    reader.read_line(&mut line).map_err(|e| format!("leyendo el motor: {e}"))?;
    let announcement: Announcement = serde_json::from_str(line.trim())
        .map_err(|e| format!("anuncio del motor invalido ({e}): {line}"))?;
    // Seguir drenando stdout para que el motor nunca se bloquee escribiendo.
    std::thread::spawn(move || for _ in reader.lines() {});
    Ok(EngineConnection {
        base_url: format!("http://127.0.0.1:{}", announcement.port),
        token: announcement.token,
    })
}

fn bundled_python(app: &AppHandle) -> Option<PathBuf> {
    let dir = app.path().resource_dir().ok()?.join("engine");
    let python = if cfg!(windows) { dir.join("python.exe") } else { dir.join("bin").join("python3") };
    python.exists().then_some(python)
}

fn spawn_engine(app: &AppHandle) -> Result<Child, String> {
    let mut command = if let Some(python) = bundled_python(app) {
        let mut c = Command::new(python);
        c.args(["-I", "-m", "yarbis", "serve", "--port", "0"]);
        c
    } else if cfg!(debug_assertions) {
        // `tauri dev`: motor del repo con uv.
        let engine_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../engine");
        let mut c = Command::new("uv");
        c.arg("run").arg("--project").arg(engine_dir).args(["yarbis", "serve", "--port", "0"]);
        c
    } else {
        return Err("No encuentro el motor empaquetado".into());
    };
    command.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::inherit());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        command.process_group(0);
    }
    let child = command.spawn().map_err(|e| format!("no pude lanzar el motor: {e}"))?;
    #[cfg(windows)]
    if let Err(e) = job::kill_on_close(&child) {
        eprintln!("aviso: sin Job Object para el motor: {e}");
    }
    Ok(child)
}

#[cfg(windows)]
mod job {
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;

    use windows_sys::Win32::Foundation::HANDLE;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    /// El handle del job se deja abierto a proposito: se cierra al morir la app,
    /// y entonces Windows mata el motor y todos sus descendientes.
    pub fn kill_on_close(child: &Child) -> Result<(), String> {
        unsafe {
            let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if job.is_null() {
                return Err("CreateJobObjectW fallo".into());
            }
            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            let ok = SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                &info as *const _ as *const core::ffi::c_void,
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            if ok == 0 {
                return Err("SetInformationJobObject fallo".into());
            }
            if AssignProcessToJobObject(job, child.as_raw_handle() as HANDLE) == 0 {
                return Err("AssignProcessToJobObject fallo".into());
            }
        }
        Ok(())
    }
}
