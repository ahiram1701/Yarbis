# ADR 0004: Permisos por niveles y forja de herramientas en cuarentena

- Estado: aceptado (2026-12-12)

## Decision
- Cada herramienta declara un riesgo: `read`, `write`, `execute`, `external`,
  `critical`.
- Modos de sesion: `plan` (solo lectura), `ask` (pregunta todo lo que no es
  lectura), `accept_edits` (acepta escrituras dentro del workspace),
  `auto` (acepta todo salvo `external`/`critical`), `proactive` (como `plan`
  + notificar; lo demas queda aparcado para aprobacion), `full` (todo
  permitido, tambien `external`/`critical`; las herramientas de archivos
  siguen limitadas al workspace por `WorkspaceGuard`;
  solo lo frenan las reglas `deny`/`ask`; los seguimientos y
  tareas lo respetan, y con cualquier otro modo salvo `plan` se fuerzan a
  `proactive`; tambien aprueba solas las herramientas forjadas que pasan sus
  tests. Cambio de 2027-01-02, a peticion del usuario: se acepta que actue sin
  nadie delante).
- Reglas `allow`/`ask`/`deny` con patron sobre la herramienta y su argumento
  principal, p. ej. `shell(git status*)`, `edit_file(src/**)`. `deny` gana.
- «Permitir siempre» guarda la regla exacta, salvo en herramientas con sujeto
  URL, donde vale para todo el sitio (`web_fetch(https://dominio/*)`).
- `WorkspaceGuard` resuelve rutas reales (symlinks, `..`, UNC, `\\?\`, ADS) y
  rechaza todo lo que salga de las raices permitidas.
- Toda decision y ejecucion queda en un `audit_log` append-only encadenado por
  hash.
- Herramientas forjadas por el agente: ciclo
  `draft -> testing -> quarantined -> approved -> deprecated/revoked`. Se
  ejecutan siempre fuera del proceso (JSON-RPC por stdio) dentro del sandbox
  `yarbis-sandbox`; en cuarentena piden permiso en cada llamada. Una version
  aprobada es inmutable: cualquier cambio crea una version nueva en cuarentena.
- Subagentes: su conjunto de herramientas es la interseccion con el del padre
  y nunca escalan permisos.

## Implementacion de la forja (F7)
- `engine/src/yarbis/forge/`: `ForgeStore` (versiones inmutables en
  `<home>/forge/<nombre>/v<N>/`), `static_check` (AST: imports y llamadas
  prohibidos segun las capacidades declaradas), `runner.py` (proceso hijo solo
  con stdlib) y `sandbox.py`.
- Ciclo real: `draft` (no pasa checks/tests) -> `quarantined` (tests OK en el
  sandbox) -> `approved` (el usuario, en Ajustes, o el modo `full`) -> `revoked`. Solo las
  aprobadas se registran como `forged_<nombre>`, con riesgo derivado de sus
  capacidades (subprocess=execute, red=external, escritura=write, si no read),
  asi que pasan por la politica de permisos como cualquier otra.
- Aislamiento por capas:
  1. SO: el binario Rust `yarbis-sandbox` (`sandbox/`, ver abajo). Si no esta
     (motor instalado con pip, desarrollo sin compilar): bubblewrap en Linux (si
     funciona de verdad: se sondea); Job Object en Windows (memoria, 1 proceso,
     KILL_ON_JOB_CLOSE); rlimits en otros POSIX.
  2. Proceso: `python -I` con el interprete base, entorno minimo, cwd temporal,
     timeout duro.
  3. Audit hook PEP 578 en el runner: rutas de lectura/escritura, red, procesos
     y ctypes segun el manifiesto.
- Sin el binario, en Windows y macOS la capa 3 es defensa en profundidad, no
  una frontera: codigo hostil y habil podria saltarse el audit hook. La UI lo
  indica (`os_isolation: false`) y la aprobacion humana sigue siendo obligatoria
  en todos los casos.

## `yarbis-sandbox` (2.1)
- Binario Rust independiente (`sandbox/`), que se distribuye junto al Python
  empaquetado. El motor lo sondea con `--probe` y lo invoca como
  `yarbis-sandbox --policy <json> -- python -I runner.py <herramienta>`. La
  politica concede lectura y ejecucion al interprete, el runner y la
  herramienta; lectura a `read`; escritura a `write` y a la carpeta temporal.
  Tambien fija la red, la memoria y el numero de procesos.
- **Falla cerrado**: si no puede aplicar el aislamiento, sale con el codigo 125
  sin ejecutar nada y el motor lo convierte en `SandboxError`.
- **Windows**: perfil AppContainer `Yarbis.Forge` (sin capacidades; con
  `internetClient` solo si hay red) mas un Job Object (memoria,
  `ActiveProcessLimit`, KILL_ON_JOB_CLOSE). El proceso nace suspendido y entra
  en el job antes de ejecutar nada. Las rutas se conceden con ACEs heredables
  para el SID del contenedor. Se escriben una sola vez, porque propagarlas por
  el Python empaquetado tarda segundos. Esos ACEs persisten, pero solo dan
  acceso a ese contenedor. Windows exige `USERPROFILE` y `LOCALAPPDATA` reales
  para crear el proceso, asi que el binario los restaura.
- **Linux**: Landlock (ABI >= 1; desde v4 tambien corta TCP). Solo se puede leer
  `/usr`, `/lib*`, `/etc`, `/opt`, `/proc/self` y las rutas de la politica.
  seccomp limita `socket()` a AF_UNIX y bloquea `io_uring` si no hay red. Sin
  subprocesos, bloquea `fork`, `vfork` y `clone` sin CLONE_THREAD (los hilos
  siguen funcionando); `clone3` devuelve ENOSYS para que glibc use `clone`.
  Sin Landlock en el kernel, el probe dice `available: false` y se usa
  bubblewrap.
- **macOS**: Seatbelt (`sandbox_init`), con un perfil que permite lo necesario
  para dyld y niega:
  - leer `/Users`, `/Volumes` y temporales ajenos (salvo las rutas de la
    politica);
  - escribir fuera de `write`;
  - la red, `process-fork` y los Apple Events.
- Pruebas: `sandbox/tests/sandbox.rs` intenta escapar en los tres sistemas
  (CI `Sandbox (os)`), y `tests/test_forge.py` se ejecuta con el binario.
