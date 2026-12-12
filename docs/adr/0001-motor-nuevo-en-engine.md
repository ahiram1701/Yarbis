# ADR 0001: El motor 2.0 vive en `engine/` y el Yarbis actual se queda en la raiz

- Estado: aceptado (2026-12-12)

## Contexto
El plan de Yarbis 2.0 preveia mover el codigo actual a `legacy/` y crear `src/yarbis`
en la raiz. Pero las instalaciones v0.2.x se auto-actualizan con `git` y su
host de servicio y sus scripts (`yarbis_service.py`, `scripts/update.ps1`,
`scripts/check.ps1`, `updater.py`) se invocan por ruta relativa a la raiz.
Moverlos rompe a esos usuarios en mitad de una actualizacion: el `update.ps1`
que se esta ejecutando invoca un `check.ps1` que ya no existe.

## Decision
- El codigo actual se queda en la raiz sin cambios de ubicacion hasta F9,
  cuando se elimina entero.
- El motor nuevo es un proyecto independiente en `engine/` (`pyproject.toml`
  propio, uv, Python 3.13, layout `src/yarbis`).
- La UI (React + Tauri) vive en `app/`.
- Cada proyecto tiene su propio lint/test en CI (jobs `windows`/`linux` para
  el actual, `engine` para el nuevo). El ruff de la raiz excluye `engine/` y `app/`.

## Consecuencias
- Las actualizaciones v0.2.x siguen funcionando mientras se construye la 2.0.
- En F9 `engine/` se promociona (o se mantiene como subproyecto) y se borra
  el codigo de la raiz junto con `service_host/`.
