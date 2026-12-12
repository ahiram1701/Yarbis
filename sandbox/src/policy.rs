//! Politica de aislamiento que manda el motor (forge/sandbox.py).

use std::path::PathBuf;

use serde::Deserialize;

#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Policy {
    /// Acceso a la red (cualquier host; el audit hook del runner filtra por host).
    pub network: bool,
    /// Rutas de solo lectura (archivos o carpetas, recursivo).
    pub read: Vec<PathBuf>,
    /// Rutas de lectura y ejecucion (el interprete y sus librerias).
    pub exec: Vec<PathBuf>,
    /// Rutas de lectura y escritura.
    pub write: Vec<PathBuf>,
    /// Limite de memoria en MB (0 = sin limite).
    pub memory_mb: u64,
    /// Procesos permitidos en total (1 = no puede lanzar otros; 0 = sin limite).
    pub max_processes: u32,
}

impl Policy {
    pub fn from_json(raw: &str) -> Result<Self, String> {
        let mut policy: Policy = serde_json::from_str(raw).map_err(|e| format!("politica invalida: {e}"))?;
        for list in [&mut policy.read, &mut policy.exec, &mut policy.write] {
            // Rutas que no existen no se pueden conceder (y en Windows/Landlock fallarian).
            list.retain(|p| p.exists());
            for path in list.iter_mut() {
                if !path.is_absolute() {
                    return Err(format!("ruta relativa en la politica: {}", path.display()));
                }
                if let Ok(real) = std::fs::canonicalize(&*path) {
                    *path = strip_verbatim(real);
                }
            }
        }
        Ok(policy)
    }

    /// Puede lanzar subprocesos.
    #[allow(dead_code)]
    pub fn allows_subprocess(&self) -> bool {
        self.max_processes != 1
    }
}

/// `canonicalize` en Windows devuelve `\\?\C:\...`; las APIs de ACL lo aceptan, pero
/// Python y los mensajes de error se leen mejor sin el prefijo.
fn strip_verbatim(path: PathBuf) -> PathBuf {
    #[cfg(windows)]
    {
        let text = path.to_string_lossy();
        if let Some(rest) = text.strip_prefix(r"\\?\") {
            if !rest.starts_with("UNC\\") {
                return PathBuf::from(rest);
            }
        }
    }
    path
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn defaults_are_closed() {
        let policy = Policy::from_json("{}").unwrap();
        assert!(!policy.network);
        assert!(policy.write.is_empty());
        assert_eq!(policy.max_processes, 0);
    }

    #[test]
    fn drops_missing_paths_and_canonicalizes() {
        let tmp = std::env::temp_dir();
        let raw = serde_json::json!({
            "read": [tmp, tmp.join("no-existe-yarbis-sandbox")],
            "max_processes": 1,
        });
        let policy = Policy::from_json(&raw.to_string()).unwrap();
        assert_eq!(policy.read.len(), 1);
        assert!(!policy.read[0].to_string_lossy().starts_with(r"\\?\"));
        assert!(!policy.allows_subprocess());
    }

    #[test]
    fn rejects_unknown_fields() {
        assert!(Policy::from_json("{\"netwrk\": true}").is_err());
    }
}
