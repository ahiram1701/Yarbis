//! Linux: Landlock + seccomp + rlimits, aplicados a este mismo proceso antes de
//! `exec` (el programa hereda las restricciones y no puede quitarlas).
//!
//! - Landlock: solo se puede leer el sistema base, el interprete y las rutas de la
//!   politica; solo se puede escribir en las rutas `write`. Desde ABI v4 tambien
//!   corta TCP si no hay red.
//! - seccomp: sin red, `socket()` solo admite AF_UNIX (corta UDP, raw, netlink...).
//!   Sin subprocesos, `fork`/`vfork`/`clone` sin CLONE_THREAD fallan (los hilos si).

use std::collections::BTreeMap;
use std::ffi::OsString;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::Command;

use landlock::{
    path_beneath_rules, Access, AccessFs, AccessNet, CompatLevel, Compatible, Ruleset, RulesetAttr,
    RulesetCreatedAttr, RulesetStatus, ABI,
};
use seccompiler::{
    BpfProgram, SeccompAction, SeccompCmpArgLen, SeccompCmpOp, SeccompCondition, SeccompFilter, SeccompRule,
    TargetArch,
};

use crate::policy::Policy;

/// Sistema base legible (no incluye /home, /root, /tmp, /run ni /proc de otros).
const SYSTEM_READ: &[&str] = &[
    "/usr", "/lib", "/lib64", "/lib32", "/bin", "/sbin", "/etc", "/opt", "/proc/self", "/dev/urandom", "/dev/random",
    "/dev/zero", "/sys/devices/system/cpu",
];
const SYSTEM_WRITE: &[&str] = &["/dev/null"];
const LANDLOCK_CREATE_RULESET_VERSION: u32 = 1;

fn landlock_abi() -> i64 {
    // SAFETY: con attr nulo y size 0 la llamada solo consulta la version del ABI.
    unsafe {
        libc::syscall(
            libc::SYS_landlock_create_ruleset,
            std::ptr::null::<libc::c_void>(),
            0usize,
            LANDLOCK_CREATE_RULESET_VERSION,
        )
    }
}

pub fn probe() -> String {
    let abi = landlock_abi();
    let available = abi >= 1;
    serde_json::json!({
        "backend": "landlock",
        "available": available,
        "abi": abi.max(0),
        "fs": available,
        "network": available,
    })
    .to_string()
}

fn existing(paths: impl IntoIterator<Item = PathBuf>) -> Vec<PathBuf> {
    paths.into_iter().filter(|p| p.exists()).collect()
}

fn apply_landlock(policy: &Policy) -> Result<(), String> {
    let err = |e: landlock::RulesetError| format!("landlock: {e}");
    let abi = ABI::V4;
    let mut ruleset = Ruleset::default()
        .set_compatibility(CompatLevel::BestEffort)
        .handle_access(AccessFs::from_all(abi))
        .map_err(err)?;
    if !policy.network {
        ruleset = ruleset.handle_access(AccessNet::from_all(abi)).map_err(err)?;
    }
    let read = existing(
        SYSTEM_READ
            .iter()
            .map(PathBuf::from)
            .chain(policy.exec.iter().cloned())
            .chain(policy.read.iter().cloned()),
    );
    let write = existing(SYSTEM_WRITE.iter().map(PathBuf::from).chain(policy.write.iter().cloned()));
    let status = ruleset
        .create()
        .map_err(err)?
        .add_rules(path_beneath_rules(&read, AccessFs::from_read(abi)))
        .map_err(err)?
        .add_rules(path_beneath_rules(&write, AccessFs::from_all(abi)))
        .map_err(err)?
        .restrict_self()
        .map_err(err)?;
    if status.ruleset == RulesetStatus::NotEnforced {
        return Err("el kernel no aplica Landlock".into());
    }
    Ok(())
}

fn filter(rules: BTreeMap<i64, Vec<SeccompRule>>, errno: i32) -> Result<BpfProgram, String> {
    let arch = TargetArch::try_from(std::env::consts::ARCH).map_err(|e| format!("seccomp: {e}"))?;
    let filter = SeccompFilter::new(rules, SeccompAction::Allow, SeccompAction::Errno(errno as u32), arch)
        .map_err(|e| format!("seccomp: {e}"))?;
    filter.try_into().map_err(|e: seccompiler::BackendError| format!("seccomp: {e}"))
}

fn apply_seccomp(policy: &Policy) -> Result<(), String> {
    let cond = |index, op, value| {
        SeccompCondition::new(index, SeccompCmpArgLen::Qword, op, value).map_err(|e| format!("seccomp: {e}"))
    };
    let rule = |conditions| SeccompRule::new(conditions).map_err(|e| format!("seccomp: {e}"));
    let mut denied: BTreeMap<i64, Vec<SeccompRule>> = BTreeMap::new();
    let mut unsupported: BTreeMap<i64, Vec<SeccompRule>> = BTreeMap::new();
    if !policy.network {
        denied.insert(
            libc::SYS_socket,
            vec![rule(vec![cond(0, SeccompCmpOp::Ne, libc::AF_UNIX as u64)?])?],
        );
        // io_uring permitiria operaciones de red sin pasar por socket()/connect().
        denied.insert(libc::SYS_io_uring_setup, vec![]);
    }
    if !policy.allows_subprocess() {
        denied.insert(
            libc::SYS_clone,
            vec![rule(vec![cond(0, SeccompCmpOp::MaskedEq(libc::CLONE_THREAD as u64), 0)?])?],
        );
        #[cfg(target_arch = "x86_64")]
        {
            denied.insert(libc::SYS_fork, vec![]);
            denied.insert(libc::SYS_vfork, vec![]);
        }
        // clone3 pasa los flags en un struct que seccomp no puede leer: ENOSYS hace
        // que glibc vuelva a clone(), que si se filtra (y los hilos siguen funcionando).
        unsupported.insert(libc::SYS_clone3, vec![]);
    }
    if denied.is_empty() && unsupported.is_empty() {
        return Ok(());
    }
    // seccomp exige no_new_privs (Landlock ya lo puso; repetirlo no hace dano).
    // SAFETY: prctl con argumentos constantes.
    if unsafe { libc::prctl(libc::PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) } != 0 {
        return Err("PR_SET_NO_NEW_PRIVS fallo".into());
    }
    for (rules, errno) in [(denied, libc::EPERM), (unsupported, libc::ENOSYS)] {
        if !rules.is_empty() {
            seccompiler::apply_filter(&filter(rules, errno)?).map_err(|e| format!("seccomp: {e}"))?;
        }
    }
    Ok(())
}

fn apply_rlimits(policy: &Policy) -> Result<(), String> {
    if policy.memory_mb > 0 {
        let bytes = policy.memory_mb.saturating_mul(1024 * 1024);
        let limit = libc::rlimit { rlim_cur: bytes, rlim_max: bytes };
        // SAFETY: puntero a un rlimit valido.
        if unsafe { libc::setrlimit(libc::RLIMIT_AS, &limit) } != 0 {
            return Err("setrlimit(RLIMIT_AS) fallo".into());
        }
    }
    Ok(())
}

pub fn run(policy: &Policy, command: &[OsString]) -> Result<u8, String> {
    if landlock_abi() < 1 {
        return Err("este kernel no tiene Landlock".into());
    }
    // Resolver el programa ANTES de cerrar el sistema de archivos.
    let program = Path::new(&command[0]);
    apply_rlimits(policy)?;
    apply_landlock(policy)?;
    apply_seccomp(policy)?;
    let err = Command::new(program).args(&command[1..]).exec();
    Err(format!("no pude ejecutar {}: {err}", program.display()))
}
