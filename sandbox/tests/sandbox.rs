//! Pruebas reales del aislamiento: lanzan Python dentro del sandbox e intentan escapar.
//!
//! Python se toma de `YARBIS_TEST_PYTHON` (o `python3`/`python` del PATH). Si no hay,
//! las pruebas se saltan con un aviso: en CI siempre se define.

use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

const SANDBOX: &str = env!("CARGO_BIN_EXE_yarbis-sandbox");

fn python() -> Option<PathBuf> {
    let candidates: Vec<String> = match std::env::var("YARBIS_TEST_PYTHON") {
        Ok(p) => vec![p],
        Err(_) => vec!["python3".into(), "python".into()],
    };
    candidates.into_iter().find_map(|candidate| {
        // El interprete real (no un lanzador de venv) y su prefijo.
        let out = Command::new(&candidate)
            .args(["-c", "import sys; print(getattr(sys, '_base_executable', sys.executable))"])
            .output()
            .ok()?;
        out.status.success().then(|| PathBuf::from(String::from_utf8_lossy(&out.stdout).trim()))
    })
}

fn prefix_of(python: &Path) -> Vec<PathBuf> {
    let out = Command::new(python)
        .args(["-c", "import sys; print(sys.base_prefix); print(sys.prefix)"])
        .output()
        .expect("python");
    let mut paths: Vec<PathBuf> = String::from_utf8_lossy(&out.stdout).lines().map(PathBuf::from).collect();
    paths.push(python.parent().unwrap().to_path_buf());
    paths
}

struct Scratch(PathBuf);

impl Scratch {
    fn new(tag: &str) -> Self {
        let dir = std::env::temp_dir().join(format!("yarbis-sandbox-test-{tag}-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        Self(std::fs::canonicalize(dir).unwrap())
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn run(python: &Path, policy: serde_json::Value, code: &str) -> Output {
    // Como el motor: cwd en una carpeta escribible (si no, un `python` hijo sin -I
    // mete el cwd en sys.path y falla al no poder leerlo).
    let cwd = policy["write"][0].as_str().map(PathBuf::from).unwrap_or_else(std::env::temp_dir);
    Command::new(SANDBOX)
        .current_dir(cwd)
        .arg("--policy")
        .arg(policy.to_string())
        .arg("--")
        .arg(python)
        .args(["-I", "-c", code])
        .output()
        .expect("yarbis-sandbox")
}

macro_rules! need_python {
    () => {
        match python() {
            Some(p) => p,
            None => {
                eprintln!("sin Python: prueba saltada (define YARBIS_TEST_PYTHON)");
                return;
            }
        }
    };
}

fn base_policy(python: &Path, scratch: &Scratch) -> serde_json::Value {
    serde_json::json!({
        "exec": prefix_of(python),
        "write": [scratch.0],
        "max_processes": 1,
        "memory_mb": 1024,
    })
}

fn py_str(path: &Path) -> String {
    format!("{:?}", path.to_string_lossy())
}

#[test]
fn probe_reports_os_isolation() {
    let out = Command::new(SANDBOX).arg("--probe").output().unwrap();
    assert!(out.status.success());
    let probe: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert!(probe["backend"].is_string());
    assert_eq!(probe["available"], true, "el sandbox nativo deberia estar disponible: {probe}");
}

#[test]
fn allowed_work_runs_and_exit_code_propagates() {
    let python = need_python!();
    let scratch = Scratch::new("ok");
    let target = scratch.0.join("out.txt");
    let code = format!(
        "import sys, threading\nopen({}, 'w').write('hola')\nt = threading.Thread(target=print)\nt.start(); t.join()\nprint('listo')\nsys.exit(7)",
        py_str(&target)
    );
    let out = run(&python, base_policy(&python, &scratch), &code);
    assert_eq!(out.status.code(), Some(7), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    assert!(String::from_utf8_lossy(&out.stdout).contains("listo"));
    assert_eq!(std::fs::read_to_string(target).unwrap(), "hola");
}

#[test]
fn cannot_read_or_write_outside_the_policy() {
    let python = need_python!();
    let scratch = Scratch::new("fs");
    let outside = Scratch::new("outside");
    let secret = outside.0.join("secreto.txt");
    std::fs::write(&secret, "no deberias verme").unwrap();
    let code = format!(
        "import sys\nfails = 0\ntry:\n    open({secret}).read()\nexcept OSError:\n    fails += 1\ntry:\n    open({target}, 'w').write('x')\nexcept OSError:\n    fails += 1\nsys.exit(0 if fails == 2 else 1)",
        secret = py_str(&secret),
        target = py_str(&outside.0.join("nuevo.txt")),
    );
    let out = run(&python, base_policy(&python, &scratch), &code);
    assert_eq!(out.status.code(), Some(0), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    assert!(!outside.0.join("nuevo.txt").exists());
}

#[test]
fn read_paths_are_readable_but_not_writable() {
    let python = need_python!();
    let scratch = Scratch::new("ro");
    let shared = Scratch::new("shared");
    let file = shared.0.join("dato.txt");
    std::fs::write(&file, "42").unwrap();
    let mut policy = base_policy(&python, &scratch);
    policy["read"] = serde_json::json!([shared.0]);
    let code = format!(
        "import sys\nassert open({f}).read() == '42'\ntry:\n    open({f}, 'w').write('x')\nexcept OSError:\n    sys.exit(0)\nsys.exit(1)",
        f = py_str(&file)
    );
    let out = run(&python, policy, &code);
    assert_eq!(out.status.code(), Some(0), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    assert_eq!(std::fs::read_to_string(file).unwrap(), "42");
}

#[test]
fn no_network_unless_requested() {
    let python = need_python!();
    let scratch = Scratch::new("net");
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = listener.local_addr().unwrap().port();
    let code = format!(
        "import socket, sys\ntry:\n    socket.create_connection(('127.0.0.1', {port}), timeout=5)\nexcept OSError:\n    sys.exit(0)\nsys.exit(1)"
    );
    let out = run(&python, base_policy(&python, &scratch), &code);
    assert_eq!(out.status.code(), Some(0), "stderr: {}", String::from_utf8_lossy(&out.stderr));
}

#[test]
fn no_subprocesses_unless_requested() {
    let python = need_python!();
    let scratch = Scratch::new("proc");
    let code = "import subprocess, sys\ntry:\n    subprocess.run([sys.executable, '-c', 'pass'], check=True)\nexcept (OSError, subprocess.SubprocessError):\n    sys.exit(0)\nsys.exit(1)";
    let out = run(&python, base_policy(&python, &scratch), code);
    assert_eq!(out.status.code(), Some(0), "stderr: {}", String::from_utf8_lossy(&out.stderr));

    let mut policy = base_policy(&python, &scratch);
    policy["max_processes"] = serde_json::json!(0);
    let allowed = "import subprocess, sys\nsubprocess.run([sys.executable, '-c', 'pass'], check=True)";
    let out = run(&python, policy, allowed);
    assert_eq!(out.status.code(), Some(0), "stderr: {}", String::from_utf8_lossy(&out.stderr));
}

#[test]
fn invalid_policy_fails_closed() {
    let out = Command::new(SANDBOX).args(["--policy", "{\"bogus\": 1}", "--", "true"]).output().unwrap();
    assert_eq!(out.status.code(), Some(125));
}

#[test]
fn works_with_the_minimal_environment_of_the_engine() {
    let python = need_python!();
    let scratch = Scratch::new("env");
    let mut command = Command::new(SANDBOX);
    command.env_clear();
    for key in ["SYSTEMROOT", "WINDIR", "PATH"] {
        if let Some(value) = std::env::var_os(key) {
            command.env(key, value);
        }
    }
    let out = command
        .env("HOME", &scratch.0)
        .env("USERPROFILE", &scratch.0)
        .env("TEMP", &scratch.0)
        .env("TMP", &scratch.0)
        .arg("--policy")
        .arg(base_policy(&python, &scratch).to_string())
        .arg("--")
        .arg(&python)
        .args(["-I", "-c", "print('ok')"])
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(0), "stderr: {}", String::from_utf8_lossy(&out.stderr));
}
