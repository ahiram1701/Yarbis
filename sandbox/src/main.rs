//! `yarbis-sandbox`: ejecuta un comando aislado por el sistema operativo (ADR 0004).
//!
//! Uso:
//!   yarbis-sandbox --probe
//!   yarbis-sandbox --policy '<json>' -- <programa> [args...]
//!
//! - Windows: AppContainer (sin acceso al perfil del usuario ni a la red salvo que
//!   se pida) + Job Object (memoria, procesos, muerte al cerrar).
//! - Linux: Landlock (sistema de archivos) + seccomp (red y procesos) + rlimits.
//! - macOS: Seatbelt (`sandbox_init`) + rlimits.
//!
//! stdin/stdout/stderr pasan tal cual al proceso aislado y se devuelve su codigo
//! de salida. Si el aislamiento no se puede aplicar sale con 125 y NO ejecuta nada.

mod policy;

#[cfg(target_os = "linux")]
mod linux;
#[cfg(target_os = "macos")]
mod macos;
#[cfg(windows)]
mod windows;

#[cfg(target_os = "linux")]
use linux as platform;
#[cfg(target_os = "macos")]
use macos as platform;
#[cfg(windows)]
use windows as platform;

use std::ffi::OsString;
use std::process::ExitCode;

use policy::Policy;

/// Codigo de salida cuando el sandbox no se pudo aplicar (como `env` o `chroot`).
pub const EXIT_SANDBOX_FAILED: u8 = 125;

enum Mode {
    Probe,
    Run { policy: Policy, command: Vec<OsString> },
}

fn parse(args: Vec<OsString>) -> Result<Mode, String> {
    let mut iter = args.into_iter();
    let mut policy = None;
    while let Some(arg) = iter.next() {
        match arg.to_str() {
            Some("--probe") => return Ok(Mode::Probe),
            Some("--policy") => {
                let raw = iter.next().ok_or("--policy necesita un JSON")?;
                let raw = raw.into_string().map_err(|_| "--policy no es UTF-8")?;
                policy = Some(Policy::from_json(&raw)?);
            }
            Some("--") => {
                let command: Vec<OsString> = iter.collect();
                if command.is_empty() {
                    return Err("falta el comando despues de --".into());
                }
                return Ok(Mode::Run { policy: policy.ok_or("falta --policy")?, command });
            }
            _ => return Err(format!("argumento desconocido: {}", arg.to_string_lossy())),
        }
    }
    Err("uso: yarbis-sandbox --probe | --policy <json> -- <comando...>".into())
}

fn main() -> ExitCode {
    match parse(std::env::args_os().skip(1).collect()) {
        Ok(Mode::Probe) => {
            println!("{}", platform::probe());
            ExitCode::SUCCESS
        }
        Ok(Mode::Run { policy, command }) => match platform::run(&policy, &command) {
            Ok(code) => ExitCode::from(code),
            Err(err) => {
                eprintln!("yarbis-sandbox: {err}");
                ExitCode::from(EXIT_SANDBOX_FAILED)
            }
        },
        Err(err) => {
            eprintln!("yarbis-sandbox: {err}");
            ExitCode::from(EXIT_SANDBOX_FAILED)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(list: &[&str]) -> Vec<OsString> {
        list.iter().map(OsString::from).collect()
    }

    #[test]
    fn parses_probe() {
        assert!(matches!(parse(args(&["--probe"])), Ok(Mode::Probe)));
    }

    #[test]
    fn parses_run() {
        let mode = parse(args(&["--policy", "{\"network\":true}", "--", "python", "-c", "1"])).unwrap();
        match mode {
            Mode::Run { policy, command } => {
                assert!(policy.network);
                assert_eq!(command, args(&["python", "-c", "1"]));
            }
            Mode::Probe => panic!("esperaba Run"),
        }
    }

    #[test]
    fn rejects_missing_policy_or_command() {
        assert!(parse(args(&["--", "python"])).is_err());
        assert!(parse(args(&["--policy", "{}", "--"])).is_err());
        assert!(parse(args(&["--policy", "{\"nope\":1}", "--", "x"])).is_err());
        assert!(parse(args(&[])).is_err());
    }
}
