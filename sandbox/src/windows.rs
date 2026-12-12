//! Windows: AppContainer + Job Object.
//!
//! Un proceso en AppContainer solo puede abrir objetos cuya DACL conceda acceso al
//! SID del contenedor (o a "ALL APPLICATION PACKAGES", como System32): no ve el
//! perfil del usuario ni otras carpetas. La red requiere la capacidad
//! `internetClient`, que solo se da si la politica la pide. El Job Object limita
//! memoria y numero de procesos, y mata todo si yarbis-sandbox muere.

use std::ffi::{OsStr, OsString};
use std::os::windows::ffi::{OsStrExt, OsStringExt};

use windows_sys::Win32::System::Com::CoTaskMemFree;
use windows_sys::Win32::UI::Shell::{FOLDERID_LocalAppData, FOLDERID_Profile, SHGetKnownFolderPath, KF_FLAG_DEFAULT};
use std::path::Path;
use std::ptr::{null, null_mut};

use windows_sys::Win32::Foundation::{
    CloseHandle, GetLastError, LocalFree, SetHandleInformation, ERROR_SUCCESS, HANDLE, HANDLE_FLAG_INHERIT,
    INVALID_HANDLE_VALUE, WAIT_OBJECT_0,
};
use windows_sys::Win32::Security::Authorization::{
    GetNamedSecurityInfoW, SetEntriesInAclW, SetNamedSecurityInfoW, EXPLICIT_ACCESS_W, GRANT_ACCESS,
    NO_MULTIPLE_TRUSTEE, SE_FILE_OBJECT, TRUSTEE_IS_SID, TRUSTEE_IS_WELL_KNOWN_GROUP, TRUSTEE_W,
};
use windows_sys::Win32::Security::Isolation::{
    CreateAppContainerProfile, DeriveAppContainerSidFromAppContainerName,
};
use windows_sys::Win32::Security::{
    CreateWellKnownSid, EqualSid, FreeSid, GetAce, WinCapabilityInternetClientSid, ACCESS_ALLOWED_ACE, ACE_HEADER,
    ACL, DACL_SECURITY_INFORMATION, NO_INHERITANCE, PSECURITY_DESCRIPTOR, PSID, SECURITY_CAPABILITIES,
    SECURITY_MAX_SID_SIZE, SID_AND_ATTRIBUTES, SUB_CONTAINERS_AND_OBJECTS_INHERIT,
};
use windows_sys::Win32::Storage::FileSystem::{FILE_ALL_ACCESS, FILE_GENERIC_EXECUTE, FILE_GENERIC_READ};
use windows_sys::Win32::System::Console::{GetStdHandle, STD_ERROR_HANDLE, STD_INPUT_HANDLE, STD_OUTPUT_HANDLE};
use windows_sys::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_ACTIVE_PROCESS, JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION,
    JOB_OBJECT_LIMIT_JOB_MEMORY, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
};
use windows_sys::Win32::System::Threading::{
    CreateMutexW, CreateProcessW, DeleteProcThreadAttributeList, ReleaseMutex, GetExitCodeProcess, InitializeProcThreadAttributeList,
    ResumeThread, TerminateProcess, UpdateProcThreadAttribute, WaitForSingleObject, CREATE_NO_WINDOW,
    CREATE_SUSPENDED, CREATE_UNICODE_ENVIRONMENT, EXTENDED_STARTUPINFO_PRESENT, INFINITE,
    LPPROC_THREAD_ATTRIBUTE_LIST, PROCESS_INFORMATION, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
    PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, STARTF_USESTDHANDLES, STARTUPINFOEXW,
};

use crate::policy::Policy;

const PROFILE_NAME: &str = "Yarbis.Forge";
const HRESULT_ALREADY_EXISTS: i32 = 0x800700B7_u32 as i32;
const ACCESS_ALLOWED_ACE_TYPE: u8 = 0;
const SE_GROUP_ENABLED: u32 = 0x4;
const READ_EXEC: u32 = FILE_GENERIC_READ | FILE_GENERIC_EXECUTE;

fn wide(text: impl AsRef<OsStr>) -> Vec<u16> {
    text.as_ref().encode_wide().chain(Some(0)).collect()
}

/// SID del AppContainer de la forja (se crea la primera vez).
struct ContainerSid(PSID);

impl ContainerSid {
    fn get() -> Result<Self, String> {
        let name = wide(PROFILE_NAME);
        let display = wide("Yarbis - herramientas forjadas");
        let mut sid: PSID = null_mut();
        // Crear el perfil a la vez desde dos procesos (herramientas en paralelo)
        // devuelve E_UNEXPECTED: se serializa con un mutex con nombre.
        let lock = wide(r"Local\Yarbis.Forge.Profile");
        let mutex = Handle(unsafe { CreateMutexW(null(), 0, lock.as_ptr()) });
        if !mutex.0.is_null() {
            unsafe { WaitForSingleObject(mutex.0, 30_000) };
        }
        let hr = unsafe {
            CreateAppContainerProfile(name.as_ptr(), display.as_ptr(), display.as_ptr(), null(), 0, &mut sid)
        };
        if !mutex.0.is_null() {
            unsafe { ReleaseMutex(mutex.0) };
        }
        if hr == HRESULT_ALREADY_EXISTS {
            let hr = unsafe { DeriveAppContainerSidFromAppContainerName(name.as_ptr(), &mut sid) };
            if hr < 0 {
                return Err(format!("DeriveAppContainerSidFromAppContainerName fallo (0x{hr:08X})"));
            }
        } else if hr < 0 {
            return Err(format!("CreateAppContainerProfile fallo (0x{hr:08X})"));
        }
        Ok(Self(sid))
    }
}

impl Drop for ContainerSid {
    fn drop(&mut self) {
        unsafe { FreeSid(self.0) };
    }
}

/// Concede `mask` al contenedor sobre `path` (heredable si es carpeta), salvo que
/// ya lo tenga: propagar una ACL por una carpeta grande (el Python empaquetado)
/// tarda segundos, asi que solo se hace la primera vez.
fn grant(path: &Path, sid: PSID, mask: u32) -> Result<(), String> {
    let name = wide(path);
    let mut dacl: *mut ACL = null_mut();
    let mut descriptor: PSECURITY_DESCRIPTOR = null_mut();
    let status = unsafe {
        GetNamedSecurityInfoW(
            name.as_ptr(),
            SE_FILE_OBJECT,
            DACL_SECURITY_INFORMATION,
            null_mut(),
            null_mut(),
            &mut dacl,
            null_mut(),
            &mut descriptor,
        )
    };
    if status != ERROR_SUCCESS {
        return Err(format!("no pude leer la ACL de {} ({status})", path.display()));
    }
    let result = (|| {
        if !dacl.is_null() && already_granted(dacl, sid, mask) {
            return Ok(());
        }
        let access = EXPLICIT_ACCESS_W {
            grfAccessPermissions: mask,
            grfAccessMode: GRANT_ACCESS,
            grfInheritance: if path.is_dir() { SUB_CONTAINERS_AND_OBJECTS_INHERIT } else { NO_INHERITANCE },
            Trustee: TRUSTEE_W {
                pMultipleTrustee: null_mut(),
                MultipleTrusteeOperation: NO_MULTIPLE_TRUSTEE,
                TrusteeForm: TRUSTEE_IS_SID,
                TrusteeType: TRUSTEE_IS_WELL_KNOWN_GROUP,
                ptstrName: sid as *mut u16,
            },
        };
        let mut new_dacl: *mut ACL = null_mut();
        let status = unsafe { SetEntriesInAclW(1, &access, dacl, &mut new_dacl) };
        if status != ERROR_SUCCESS {
            return Err(format!("SetEntriesInAclW fallo ({status})"));
        }
        let status = unsafe {
            SetNamedSecurityInfoW(
                name.as_ptr(),
                SE_FILE_OBJECT,
                DACL_SECURITY_INFORMATION,
                null_mut(),
                null_mut(),
                new_dacl,
                null_mut(),
            )
        };
        unsafe { LocalFree(new_dacl as _) };
        if status != ERROR_SUCCESS {
            return Err(format!("no pude conceder acceso a {} ({status})", path.display()));
        }
        Ok(())
    })();
    unsafe { LocalFree(descriptor as _) };
    result
}

fn already_granted(dacl: *mut ACL, sid: PSID, mask: u32) -> bool {
    let count = unsafe { (*dacl).AceCount };
    (0..u32::from(count)).any(|index| unsafe {
        let mut ace: *mut core::ffi::c_void = null_mut();
        if GetAce(dacl, index, &mut ace) == 0 {
            return false;
        }
        let header = &*(ace as *const ACE_HEADER);
        if header.AceType != ACCESS_ALLOWED_ACE_TYPE {
            return false;
        }
        let allowed = &*(ace as *const ACCESS_ALLOWED_ACE);
        let ace_sid = &allowed.SidStart as *const u32 as PSID;
        EqualSid(ace_sid, sid) != 0 && allowed.Mask & mask == mask
    })
}

/// Linea de comandos con las reglas de comillas de `CommandLineToArgvW`.
fn command_line(command: &[OsString]) -> Vec<u16> {
    let mut line: Vec<u16> = Vec::new();
    for (i, arg) in command.iter().enumerate() {
        if i > 0 {
            line.push(u16::from(b' '));
        }
        let units: Vec<u16> = arg.encode_wide().collect();
        let needs_quotes = units.is_empty()
            || units.iter().any(|&c| c == u16::from(b' ') || c == u16::from(b'\t') || c == u16::from(b'"'));
        if !needs_quotes {
            line.extend(&units);
            continue;
        }
        line.push(u16::from(b'"'));
        let mut backslashes = 0;
        for &c in &units {
            if c == u16::from(b'\\') {
                backslashes += 1;
            } else if c == u16::from(b'"') {
                line.extend(std::iter::repeat(u16::from(b'\\')).take(backslashes * 2 + 1));
                line.push(c);
                backslashes = 0;
            } else {
                line.extend(std::iter::repeat(u16::from(b'\\')).take(backslashes));
                line.push(c);
                backslashes = 0;
            }
        }
        line.extend(std::iter::repeat(u16::from(b'\\')).take(backslashes * 2));
        line.push(u16::from(b'"'));
    }
    line.push(0);
    line
}

struct Handle(HANDLE);

impl Drop for Handle {
    fn drop(&mut self) {
        if !self.0.is_null() && self.0 != INVALID_HANDLE_VALUE {
            unsafe { CloseHandle(self.0) };
        }
    }
}

fn job_for(policy: &Policy) -> Result<Handle, String> {
    let job = Handle(unsafe { CreateJobObjectW(null(), null()) });
    if job.0.is_null() {
        return Err("CreateJobObjectW fallo".into());
    }
    let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = unsafe { std::mem::zeroed() };
    let mut flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION;
    if policy.memory_mb > 0 {
        flags |= JOB_OBJECT_LIMIT_JOB_MEMORY;
        info.JobMemoryLimit = usize::try_from(policy.memory_mb.saturating_mul(1024 * 1024)).unwrap_or(usize::MAX);
    }
    if policy.max_processes > 0 {
        flags |= JOB_OBJECT_LIMIT_ACTIVE_PROCESS;
        info.BasicLimitInformation.ActiveProcessLimit = policy.max_processes;
    }
    info.BasicLimitInformation.LimitFlags = flags;
    let ok = unsafe {
        SetInformationJobObject(
            job.0,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const core::ffi::c_void,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        )
    };
    if ok == 0 {
        return Err(format!("SetInformationJobObject fallo ({})", unsafe { GetLastError() }));
    }
    Ok(job)
}

fn known_folder(id: &windows_sys::core::GUID) -> Option<OsString> {
    let mut path: windows_sys::core::PWSTR = null_mut();
    let hr = unsafe { SHGetKnownFolderPath(id, KF_FLAG_DEFAULT as u32, null_mut(), &mut path) };
    let value = (hr >= 0 && !path.is_null()).then(|| {
        let len = (0..).take_while(|&i| unsafe { *path.add(i) } != 0).count();
        OsString::from_wide(unsafe { std::slice::from_raw_parts(path, len) })
    });
    unsafe { CoTaskMemFree(path as *const core::ffi::c_void) };
    value
}

/// CreateProcess redirige LOCALAPPDATA/TEMP del hijo a la carpeta del AppContainer
/// y para eso lee USERPROFILE y LOCALAPPDATA del entorno: si faltan o apuntan a otra
/// carpeta falla con ERROR_ENVVAR_NOT_FOUND. El motor lanza con un entorno minimo
/// (y HOME/USERPROFILE en la carpeta temporal), asi que se restauran los reales. El
/// proceso aislado ve esas rutas pero no puede leerlas.
fn ensure_profile_environment() {
    for (name, id) in [("USERPROFILE", &FOLDERID_Profile), ("LOCALAPPDATA", &FOLDERID_LocalAppData)] {
        if let Some(real) = known_folder(id) {
            if std::env::var_os(name).as_ref() != Some(&real) {
                std::env::set_var(name, real);
            }
        }
    }
}

/// Handles de stdio heredables y sin repetir (HANDLE_LIST no admite duplicados).
fn std_handles() -> ([HANDLE; 3], Vec<HANDLE>) {
    let handles = [STD_INPUT_HANDLE, STD_OUTPUT_HANDLE, STD_ERROR_HANDLE].map(|which| unsafe { GetStdHandle(which) });
    let mut unique: Vec<HANDLE> = Vec::new();
    for &handle in &handles {
        if handle.is_null() || handle == INVALID_HANDLE_VALUE || unique.contains(&handle) {
            continue;
        }
        if unsafe { SetHandleInformation(handle, HANDLE_FLAG_INHERIT, HANDLE_FLAG_INHERIT) } != 0 {
            unique.push(handle);
        }
    }
    (handles, unique)
}

pub fn probe() -> String {
    let available = ContainerSid::get().is_ok();
    serde_json::json!({
        "backend": "appcontainer",
        "available": available,
        "fs": available,
        "network": available,
    })
    .to_string()
}

pub fn run(policy: &Policy, command: &[OsString]) -> Result<u8, String> {
    ensure_profile_environment();
    let sid = ContainerSid::get()?;
    for path in &policy.exec {
        grant(path, sid.0, READ_EXEC)?;
    }
    for path in &policy.read {
        grant(path, sid.0, READ_EXEC)?;
    }
    for path in &policy.write {
        grant(path, sid.0, FILE_ALL_ACCESS)?;
    }

    // Capacidad internetClient solo si la politica pide red.
    let mut capability_sid = [0u8; SECURITY_MAX_SID_SIZE as usize];
    let mut capabilities: Vec<SID_AND_ATTRIBUTES> = Vec::new();
    if policy.network {
        let mut size = capability_sid.len() as u32;
        let ok = unsafe {
            CreateWellKnownSid(
                WinCapabilityInternetClientSid,
                null_mut(),
                capability_sid.as_mut_ptr() as PSID,
                &mut size,
            )
        };
        if ok == 0 {
            return Err("CreateWellKnownSid(internetClient) fallo".into());
        }
        capabilities.push(SID_AND_ATTRIBUTES {
            Sid: capability_sid.as_mut_ptr() as PSID,
            Attributes: SE_GROUP_ENABLED,
        });
    }
    let security = SECURITY_CAPABILITIES {
        AppContainerSid: sid.0,
        Capabilities: if capabilities.is_empty() { null_mut() } else { capabilities.as_mut_ptr() },
        CapabilityCount: capabilities.len() as u32,
        Reserved: 0,
    };

    let (stdio, inherit) = std_handles();
    let mut size = 0usize;
    unsafe { InitializeProcThreadAttributeList(null_mut(), 2, 0, &mut size) };
    let mut buffer = vec![0u8; size];
    let attributes = buffer.as_mut_ptr() as LPPROC_THREAD_ATTRIBUTE_LIST;
    if unsafe { InitializeProcThreadAttributeList(attributes, 2, 0, &mut size) } == 0 {
        return Err("InitializeProcThreadAttributeList fallo".into());
    }
    let result = (|| {
        let ok = unsafe {
            UpdateProcThreadAttribute(
                attributes,
                0,
                PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES as usize,
                &security as *const _ as *const core::ffi::c_void,
                std::mem::size_of::<SECURITY_CAPABILITIES>(),
                null_mut(),
                null(),
            )
        };
        if ok == 0 {
            return Err(format!("UpdateProcThreadAttribute(capabilities) fallo ({})", unsafe { GetLastError() }));
        }
        if !inherit.is_empty() {
            let ok = unsafe {
                UpdateProcThreadAttribute(
                    attributes,
                    0,
                    PROC_THREAD_ATTRIBUTE_HANDLE_LIST as usize,
                    inherit.as_ptr() as *const core::ffi::c_void,
                    std::mem::size_of_val(inherit.as_slice()),
                    null_mut(),
                    null(),
                )
            };
            if ok == 0 {
                return Err(format!("UpdateProcThreadAttribute(handles) fallo ({})", unsafe { GetLastError() }));
            }
        }

        let mut startup: STARTUPINFOEXW = unsafe { std::mem::zeroed() };
        startup.StartupInfo.cb = std::mem::size_of::<STARTUPINFOEXW>() as u32;
        startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
        startup.StartupInfo.hStdInput = stdio[0];
        startup.StartupInfo.hStdOutput = stdio[1];
        startup.StartupInfo.hStdError = stdio[2];
        startup.lpAttributeList = attributes;

        let job = job_for(policy)?;
        let mut line = command_line(command);
        let mut info: PROCESS_INFORMATION = unsafe { std::mem::zeroed() };
        let ok = unsafe {
            CreateProcessW(
                null(),
                line.as_mut_ptr(),
                null(),
                null(),
                i32::from(!inherit.is_empty()),
                EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT,
                null(),
                null(),
                &startup.StartupInfo,
                &mut info,
            )
        };
        if ok == 0 {
            return Err(format!(
                "no pude lanzar {} en el AppContainer ({})",
                command[0].to_string_lossy(),
                unsafe { GetLastError() }
            ));
        }
        let process = Handle(info.hProcess);
        let thread = Handle(info.hThread);
        // Dentro del job ANTES de ejecutar una sola instruccion.
        if unsafe { AssignProcessToJobObject(job.0, process.0) } == 0 {
            unsafe { TerminateProcess(process.0, 1) };
            return Err(format!("AssignProcessToJobObject fallo ({})", unsafe { GetLastError() }));
        }
        unsafe { ResumeThread(thread.0) };
        drop(thread);
        if unsafe { WaitForSingleObject(process.0, INFINITE) } != WAIT_OBJECT_0 {
            return Err("WaitForSingleObject fallo".into());
        }
        let mut code = 0u32;
        unsafe { GetExitCodeProcess(process.0, &mut code) };
        drop(job);
        // Codigos de Windows (p. ej. 0xC0000409) no caben en u8: 1 generico.
        Ok(u8::try_from(code).unwrap_or(1))
    })();
    unsafe { DeleteProcThreadAttributeList(attributes) };
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    fn line(args: &[&str]) -> String {
        let args: Vec<OsString> = args.iter().map(OsString::from).collect();
        let wide = command_line(&args);
        String::from_utf16(&wide[..wide.len() - 1]).unwrap()
    }

    #[test]
    fn quotes_like_command_line_to_argv() {
        assert_eq!(line(&["python", "-c", "print(1)"]), "python -c print(1)");
        assert_eq!(line(&[r"C:\Program Files\py.exe", ""]), r#""C:\Program Files\py.exe" """#);
        assert_eq!(line(&[r#"a "b""#]), r#""a \"b\"""#);
        assert_eq!(line(&[r"dir with space\"]), r#""dir with space\\""#);
    }
}
