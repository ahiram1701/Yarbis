# ADR 0002: Empaquetado de escritorio: Tauri v2 + motor Python como sidecar

- Estado: aceptado (2026-12-12); spike de F0

## Contexto
La app de escritorio es React servida por Tauri v2. El motor es Python 3.13
(`engine/`). Hay que distribuirlos juntos sin exigir Python instalado y con
auto-actualizacion firmada.

## Opciones evaluadas
| Opcion | Pros | Contras |
|---|---|---|
| PyInstaller/Nuitka -> un binario sidecar | un solo exe | arranque lento (onefile), falsos positivos de antivirus, plugins nativos fragiles |
| **python-build-standalone + venv relocalizable como recurso** | Python oficial completo, `uv` instala wheels, actualizable por partes | ~60-90 MB extra |
| Servicio Python aparte | simple | dos instaladores, versiones desacopladas |

## Decision
- En el build se descarga python-build-standalone 3.13 (`uv python install`),
  se crea un venv con `uv pip install engine/` y se copia como recurso de Tauri
  (`resources/engine/`).
- Tauri arranca `python -I -m yarbis serve --port 0 --token-stdout`. El motor
  imprime en stdout una linea JSON `{"port":N,"token":"..."}`; Tauri la lee y
  la pasa al frontend. En Windows el proceso hijo se asigna a un Job Object con
  `KILL_ON_JOB_CLOSE` (sin huerfanos); en Unix, grupo de procesos.
- El motor escucha solo en 127.0.0.1, exige el token en cada peticion y valida
  `Host`/`Origin`.
- En desarrollo (`tauri dev`) se usa `uv run yarbis serve` del arbol.
- Auto-actualizacion: `tauri-plugin-updater` con `latest.json` firmado
  (`TAURI_SIGNING_PRIVATE_KEY`) publicado por `release.yml` via `tauri-action`.
  El instalador incluye el motor, asi que una sola actualizacion lleva ambos.

## Consecuencias
- Dependencias pesadas opcionales (Playwright, whisper) no se empaquetan: se
  instalan bajo demanda en el venv del usuario.
- El modo headless (`yarbis serve` sin UI, servicio de usuario) reutiliza el
  mismo motor y se actualiza con `yarbis update`.

## Implementacion (F2)

- `app/scripts/bundle_engine.py` descarga python-build-standalone 3.13
  (`install_only`), verifica el SHA256 contra el `SHA256SUMS` del release, lo
  extrae en `app/src-tauri/resources/engine/`, instala el motor con
  `uv pip install --python` y poda Tcl/Tk, tests e IDLE. No hay venv: el
  interprete standalone ya es relocalizable y se ejecuta con `-I`.
- `src-tauri/src/engine.rs` lanza `python -I -m yarbis serve --port 0`, lee la
  primera linea de stdout (`{"port","token"}`), sigue drenando stdout y mete el
  proceso en un Job Object con `KILL_ON_JOB_CLOSE`. En `tauri dev` usa
  `uv run --project engine`.
- La UI pide la conexion con el comando `engine_connection`. En el navegador
  (desarrollo/e2e) se pasa `?engine=...&token=...`, que se guarda en
  sessionStorage y se borra de la URL.
- **Updater por canales:** las releases de la app usan tags `app-vX.Y.Z[-alpha.N|-beta.N]`,
  que el updater legacy ignora. `app-release.yml` publica el instalador NSIS
  firmado (minisign; clave en los secretos `TAURI_SIGNING_PRIVATE_KEY*`) y copia
  `latest.json` como `latest-<canal>.json` en el release fijo `app-updates`.
  Una alfa va al canal alpha; una beta, a alpha y beta; una estable, a los tres.
  La app solo instala con el motor inactivo (`/api/health` → `idle`).
- **Multiplataforma (2.1):** `app-release.yml` tiene tres jobs.
  - `prepare`: crea el release.
  - `build`: una matriz que compila `yarbis-sandbox` y empaqueta el motor con el
    python-build-standalone del target. Luego ejecuta `tauri-action` con
    `--bundles` y `uploadUpdaterJson: false` (tauri-action v1).

    | Sistema | Runner | Bundles |
    |---|---|---|
    | Windows | windows-latest | NSIS |
    | macOS arm64 | macos-latest | app + dmg, con firma ad hoc (`signingIdentity: "-"`), sin notarizar |
    | Linux x86_64 | ubuntu-22.04, por la glibc | AppImage + deb |
  - `publish`: genera un unico `latest.json` con las tres plataformas
    (`app/scripts/updater_manifest.py`, a partir de las `.sig`), el SBOM, los
    `SHA256SUMS` y los canales. Si cada build fusionara el manifiesto, los jobs
    en paralelo se pisarian.
  - En Linux el updater solo actualiza el AppImage; el `.deb` se actualiza a mano.
  - En macOS y Linux el motor arranca en su propio grupo de procesos y la app
    cierra el grupo entero al salir, el equivalente al Job Object de Windows.
  - No se publica para macOS Intel: los runners son ARM y el Python empaquetado
    tendria que compilarse en cruzado.
- **Compilacion:** el CI compila Tauri en Windows con MSVC, y en macOS y Linux sin bundle. En local hace falta MSVC
  Build Tools (la toolchain GNU necesita ademas `dlltool` de MinGW).
