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
