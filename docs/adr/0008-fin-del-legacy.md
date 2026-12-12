# ADR 0008: fin del legacy y release 2.0

- Estado: aceptado
- Fecha: 2026-12-12

## Contexto
Hasta F8 el Yarbis 0.x vivía en la raíz del repo y seguía publicándose: release-please creaba los tags `vX.Y.Z` y su auto-actualizador hacía checkout de esos tags. La 2.0 se publicaba aparte, con tags `app-v*`.

## Decisiones
- **Se borra el legacy:** código de la raíz, `tests/`, `scripts/`, `service_host/` (.NET), `release.yml` y la documentación antigua. Se conserva `puter_worker.js`, que pasa a `engine/gateway/`, porque el proveedor Puter lo usa.
- **Una sola versión.** release-please (tipo `simple`) sube a la vez el motor (`__about__.py`, con versión dinámica en hatch para que `uv.lock` no cambie), `package.json`, `tauri.conf.json` y `Cargo.toml`.
- **El primer release es la `v2.0.0`** (`release-as`). El auto-actualizador de la 0.2.x:
  - ve un salto de versión mayor y solo avisa, con el enlace al release;
  - nunca hace checkout de un árbol sin legacy.

  Por eso **no** se puede publicar ninguna `v0.x` después de este cambio. Hay que quitar `release-as` tras publicar la 2.0.0.
- **`release-please.yml` llama a `app-release.yml`** (`workflow_call`), porque los tags que crea con `GITHUB_TOKEN` no disparan workflows. `app-release.yml` acepta `vX.Y.Z` (estables) y `app-vX.Y.Z-*` (prereleases manuales).
- **Cadena de suministro:** SBOM SPDX (anchore/syft) y `SHA256SUMS` en cada release; las actualizaciones ya iban firmadas (minisign del updater de Tauri).
  - **Authenticode** queda pendiente hasta tener un certificado.
- **Extras opcionales:** el instalador incluye `browser` (Playwright sin navegadores: usa Edge o Chrome del sistema) y `computer` (mss, pynput, pillow).
  - Ocupan poco comparado con el runtime de Python, y así no hace falta instalar nada en tiempo de ejecución, que necesitaría pip/uv dentro de la app.
- **Importar la 0.x desde la app:** se añade `POST /api/import-legacy` y una sección en Ajustes. Así quien migra no necesita la CLI.
- **Protección de `main`:** los checks obligatorios pasan de los jobs del legacy a `Engine (ubuntu-latest)`, `Engine (windows-latest)`, `App (UI + e2e)` y `Tauri (Windows build)`.
