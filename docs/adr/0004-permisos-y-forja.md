# ADR 0004: Permisos por niveles y forja de herramientas en cuarentena

- Estado: aceptado (2026-12-12)

## Decision
- Cada herramienta declara un riesgo: `read`, `write`, `execute`, `external`,
  `critical`.
- Modos de sesion: `plan` (solo lectura), `ask` (pregunta todo lo que no es
  lectura), `accept_edits` (acepta escrituras dentro del workspace),
  `auto` (acepta todo salvo `external`/`critical`), `proactive` (como `plan`
  + notificar; lo demas queda aparcado para aprobacion).
- Reglas `allow`/`ask`/`deny` con patron sobre la herramienta y su argumento
  principal, p. ej. `shell(git status*)`, `edit_file(src/**)`. `deny` gana.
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
  sandbox) -> `approved` (el usuario, en Ajustes) -> `revoked`. Solo las
  aprobadas se registran como `forged_<nombre>`, con riesgo derivado de sus
  capacidades (subprocess=execute, red=external, escritura=write, si no read),
  asi que pasan por la politica de permisos como cualquier otra.
- Aislamiento por capas:
  1. SO: bubblewrap en Linux (si funciona de verdad: se sondea); Job Object en
     Windows (memoria, 1 proceso, KILL_ON_JOB_CLOSE); rlimits en otros POSIX.
  2. Proceso: `python -I` con el interprete base, entorno minimo, cwd temporal,
     timeout duro.
  3. Audit hook PEP 578 en el runner: rutas de lectura/escritura, red, procesos
     y ctypes segun el manifiesto.
- **Pendiente y conocido**: el binario Rust `yarbis-sandbox` con AppContainer
  (Windows) y Seatbelt (macOS) no esta hecho. En Windows la capa 3 es defensa en
  profundidad, no una frontera: codigo hostil y habil podria saltarse el audit
  hook. Por eso la aprobacion humana es obligatoria y la UI muestra el backend
  (`os_isolation: false`).
