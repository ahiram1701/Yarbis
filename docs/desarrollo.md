# Desarrollo

## Estructura
| Carpeta | Qué hay |
|---|---|
| `engine/` | Motor (`yarbis`): Python 3.13 con uv, FastAPI, SQLAlchemy y Alembic. CLI `yarbis`. |
| `engine/gateway/puter_worker.js` | Pasarela de Puter (Cloudflare Worker) que usa el proveedor `puter`. |
| `app/` | Interfaz React 19 + Vite + Tailwind v4. Tipos de la API generados desde OpenAPI. |
| `app/src-tauri/` | App de escritorio Tauri v2: arranca el motor empaquetado y gestiona las actualizaciones. |
| `sandbox/` | `yarbis-sandbox` (Rust): aísla las herramientas forjadas con AppContainer (Windows), Landlock + seccomp (Linux) o Seatbelt (macOS). |
| `app/scripts/bundle_engine.py` | Empaqueta python-build-standalone 3.13, el motor (con los extras `browser` y `computer`) y la interfaz web. |
| `docs/adr/` | Decisiones de arquitectura. |

## Motor
```powershell
cd engine
uv sync
uv run yarbis doctor
uv run pytest
uv run ruff check . ; uv run ruff format --check .
uv run pyright
```

## Sandbox de la forja
```powershell
cd sandbox
cargo clippy --all-targets -- -D warnings
$env:YARBIS_TEST_PYTHON = (cd ../engine; uv run python -c "import sys; print(sys._base_executable)")
cargo test            # lanza Python dentro del sandbox e intenta escapar
```
El motor busca el binario en `$YARBIS_SANDBOX`, junto al Python empaquetado o en el `PATH`. Si no lo encuentra, usa bubblewrap o los límites de proceso. Para probar la forja con él:
```powershell
$env:YARBIS_SANDBOX = "$PWD\target\debug\yarbis-sandbox.exe"
cd ../engine; uv run pytest tests/test_forge.py
```

## App
```powershell
cd app
pnpm install
pnpm run gen:api      # regenera src/api/schema.d.ts (el CI comprueba que esta al dia)
pnpm dev              # interfaz contra un motor: ?engine=http://127.0.0.1:PUERTO&token=TOKEN
pnpm test             # vitest
pnpm e2e              # Playwright contra `yarbis serve --fake-provider`
pnpm tauri dev        # app de escritorio con el motor del repo (uv)
```

## Versiones y releases
- **Commits**: [Conventional Commits](https://www.conventionalcommits.org/). Todo entra por PR con el CI en verde; los merges son squash.
- **Estables**: [release-please](https://github.com/googleapis/release-please) mantiene un PR de release.
  - El PR sube la versión a la vez en `engine/src/yarbis/__about__.py`, `app/package.json`, `tauri.conf.json` y `Cargo.toml`.
  - Al fusionarlo se crean el tag `vX.Y.Z` y el release. Después `app-release.yml` compila y firma los instaladores de Windows (NSIS), macOS (dmg y `.app.tar.gz`) y Linux (AppImage y deb), y publica un `latest.json` con las tres plataformas, el SBOM (SPDX) y los `SHA256SUMS`.
- **Prereleases**: tag a mano `app-vX.Y.Z-alpha.N` o `app-vX.Y.Z-beta.N`.
- **Canales del updater**: el release fijo `app-updates` guarda `latest-<canal>.json` (alpha, beta, stable). La app verifica la firma del updater (minisign) antes de instalar.

## Pendiente
- **Firma Authenticode (Windows) y notarización (macOS)**: hacen falta certificados de pago. Hasta tenerlos, SmartScreen y Gatekeeper pueden avisar en la primera instalación. La firma del updater ya garantiza la integridad de las actualizaciones.
- **macOS Intel**: no hay build (ver ADR 0002).
