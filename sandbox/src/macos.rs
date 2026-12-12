//! macOS: Seatbelt (`sandbox_init`, el mismo mecanismo que `sandbox-exec`) aplicado
//! a este proceso antes de `exec`; el programa lo hereda y no puede quitarlo.
//!
//! El perfil parte de lo permitido por defecto (dyld y los frameworks del sistema
//! necesitan muchos servicios) y cierra lo que importa: leer datos del usuario,
//! escribir fuera de las rutas permitidas, la red y crear procesos.

use std::ffi::{c_char, c_int, CStr, CString, OsString};
use std::os::unix::process::CommandExt;
use std::path::Path;
use std::process::Command;

use crate::policy::Policy;

extern "C" {
    fn sandbox_init(profile: *const c_char, flags: u64, errorbuf: *mut *mut c_char) -> c_int;
    fn sandbox_free_error(errorbuf: *mut c_char);
}

/// Datos del usuario y temporales de otros procesos.
const PRIVATE_READ: &[&str] = &["/Users", "/Volumes", "/private/var/folders", "/private/tmp", "/Library/Keychains"];

fn quote(path: &Path) -> String {
    let text = path.to_string_lossy().replace('\\', "\\\\").replace('"', "\\\"");
    format!("\"{text}\"")
}

fn subpaths<'a>(paths: impl IntoIterator<Item = &'a Path>) -> String {
    paths.into_iter().map(|p| format!(" (subpath {})", quote(p))).collect()
}

pub fn profile(policy: &Policy) -> String {
    let mut sb = String::from("(version 1)\n(allow default)\n");
    sb += &format!("(deny file-read*{})\n", subpaths(PRIVATE_READ.iter().map(Path::new)));
    let readable: Vec<&Path> =
        policy.exec.iter().chain(&policy.read).chain(&policy.write).map(|p| p.as_path()).collect();
    if !readable.is_empty() {
        sb += &format!("(allow file-read*{})\n", subpaths(readable));
    }
    sb += "(deny file-write*)\n(allow file-write* (literal \"/dev/null\") (literal \"/dev/dtracehelper\"))\n";
    if !policy.write.is_empty() {
        sb += &format!("(allow file-write*{})\n", subpaths(policy.write.iter().map(|p| p.as_path())));
    }
    if !policy.network {
        sb += "(deny network*)\n";
    }
    if !policy.allows_subprocess() {
        sb += "(deny process-fork)\n";
    }
    // Sin Apple Events: no puede manejar otras apps.
    sb += "(deny appleevent-send)\n";
    sb
}

pub fn probe() -> String {
    serde_json::json!({
        "backend": "seatbelt",
        "available": true,
        "fs": true,
        "network": true,
    })
    .to_string()
}

pub fn run(policy: &Policy, command: &[OsString]) -> Result<u8, String> {
    if policy.memory_mb > 0 {
        let bytes = policy.memory_mb.saturating_mul(1024 * 1024);
        let limit = libc::rlimit { rlim_cur: bytes, rlim_max: bytes };
        // macOS no siempre respeta RLIMIT_AS; es un limite de mejor esfuerzo.
        // SAFETY: puntero a un rlimit valido.
        unsafe { libc::setrlimit(libc::RLIMIT_AS, &limit) };
    }
    let text = CString::new(profile(policy)).map_err(|_| "perfil con NUL")?;
    let mut error: *mut c_char = std::ptr::null_mut();
    // SAFETY: perfil terminado en NUL; errorbuf se libera con sandbox_free_error.
    let status = unsafe { sandbox_init(text.as_ptr(), 0, &mut error) };
    if status != 0 {
        let message = if error.is_null() {
            "desconocido".to_string()
        } else {
            // SAFETY: sandbox_init devuelve una cadena C valida en errorbuf.
            let msg = unsafe { CStr::from_ptr(error) }.to_string_lossy().into_owned();
            unsafe { sandbox_free_error(error) };
            msg
        };
        return Err(format!("sandbox_init fallo: {message}"));
    }
    let program = Path::new(&command[0]);
    let err = Command::new(program).args(&command[1..]).exec();
    Err(format!("no pude ejecutar {}: {err}", program.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn profile_closes_what_matters() {
        let policy = Policy::from_json("{\"max_processes\": 1}").unwrap();
        let sb = profile(&policy);
        assert!(sb.contains("(deny network*)"));
        assert!(sb.contains("(deny process-fork)"));
        assert!(sb.contains("(deny file-write*)"));
        assert!(sb.contains("(subpath \"/Users\")"));
    }

    #[test]
    fn quotes_paths() {
        assert_eq!(quote(Path::new("/a \"b\"")), "\"/a \\\"b\\\"\"");
    }
}
