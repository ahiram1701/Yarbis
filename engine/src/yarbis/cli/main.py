"""CLI de Yarbis (`yarbis ...`)."""

from __future__ import annotations

import asyncio
import getpass
import platform
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from yarbis import __version__
from yarbis.config import yarbis_home
from yarbis.permissions import Mode
from yarbis.runtime import Runtime
from yarbis.secrets import KeyringSecretStore, SecretStoreError

app = typer.Typer(
    name="yarbis",
    help="Yarbis 2.0: agente personal con herramientas, subagentes y forja.",
    no_args_is_help=True,
    add_completion=False,
)
config_app = typer.Typer(help="Ver y cambiar ajustes.", no_args_is_help=True)
secret_app = typer.Typer(help="Secretos en el almacen del sistema (keyring).", no_args_is_help=True)
app.add_typer(config_app, name="config")
app.add_typer(secret_app, name="secret")
console = Console()

HomeOption = Annotated[
    Path | None, typer.Option("--home", help="Carpeta de datos (por defecto $YARBIS_HOME).")
]


@app.command()
def version() -> None:
    """Muestra la version del motor."""
    console.print(f"yarbis {__version__}")


@app.command()
def doctor(home: HomeOption = None) -> None:
    """Diagnostico del entorno."""
    table = Table(title="Yarbis doctor", show_header=True)
    table.add_column("Comprobacion")
    table.add_column("Estado")
    table.add_row("Version", __version__)
    table.add_row("Python", f"{platform.python_version()} ({sys.executable})")
    table.add_row("Sistema", f"{platform.system()} {platform.release()}")
    table.add_row("Datos", str(home or yarbis_home()))
    console.print(table)


@app.command()
def chat(
    provider: Annotated[
        str | None, typer.Option(help="Id del proveedor (ollama, ollama-cloud, puter)")
    ] = None,
    model: Annotated[str | None, typer.Option(help="Modelo a usar")] = None,
    mode: Annotated[Mode | None, typer.Option(help="Modo de permisos")] = None,
    workspace: Annotated[Path | None, typer.Option(help="Carpeta de trabajo")] = None,
    fake: Annotated[bool, typer.Option("--fake", help="Proveedor falso (pruebas)")] = False,
    home: HomeOption = None,
) -> None:
    """Conversa con Yarbis en el terminal."""
    from yarbis.cli.chat import chat_loop

    asyncio.run(
        chat_loop(
            provider=provider,
            model=model,
            mode=mode,
            workspace=workspace.resolve() if workspace else None,
            fake=fake,
            home=home,
        )
    )


@app.command()
def serve(
    port: Annotated[int, typer.Option(help="Puerto (0 = libre)")] = 0,
    token: Annotated[
        str | None, typer.Option(envvar="YARBIS_TOKEN", help="Token fijo (por defecto aleatorio)")
    ] = None,
    fake_provider: Annotated[bool, typer.Option("--fake-provider", help="Proveedor falso (e2e)")] = False,
    workspace: Annotated[Path | None, typer.Option(help="Carpeta de trabajo")] = None,
    origin: Annotated[list[str] | None, typer.Option(help="Origin adicional permitido")] = None,
    home: HomeOption = None,
) -> None:
    """Arranca la API local; la primera linea de stdout es {"port":..,"token":..}."""
    from yarbis.api.server import serve as run_server

    asyncio.run(
        run_server(
            port=port,
            home=home,
            token=token,
            fake_provider=fake_provider,
            workspace=workspace.resolve() if workspace else None,
            extra_origins=origin,
        )
    )


@app.command("import-legacy")
def import_legacy_cmd(
    state: Annotated[Path, typer.Argument(help="state.json de Yarbis 0.x")] = Path("state.json"),
    force: Annotated[bool, typer.Option(help="Importar aunque ya se importara")] = False,
    home: HomeOption = None,
) -> None:
    """Importa perfil, notas, tareas, historial y proveedores de Yarbis 0.x."""
    from yarbis.legacy_import import import_legacy

    if not state.is_file():
        console.print(f"[red]No existe {state}[/red]")
        raise typer.Exit(1)

    async def action(runtime: Runtime) -> None:
        report = await import_legacy(runtime, state, force=force)
        if report.skipped:
            console.print("Ese state.json ya se importo (usa --force para repetir).")
            return
        console.print(f"Recuerdos: {report.memories} · mensajes: {report.messages}")
        if report.providers:
            console.print(f"Proveedores actualizados: {', '.join(report.providers)}")
        if report.secrets:
            console.print(f"Claves movidas al keyring: {', '.join(report.secrets)}")
        for warning in report.warnings:
            console.print(f"[yellow]{warning}[/yellow]")

    asyncio.run(_with_runtime(home, action))


@app.command()
def openapi() -> None:
    """Imprime el esquema OpenAPI (para generar los tipos de la UI)."""
    import tempfile

    from yarbis.api.app import create_app, openapi_json
    from yarbis.secrets import MemorySecretStore

    async def action() -> None:
        # Carpeta temporal: generar el esquema no debe tocar los datos del usuario.
        with tempfile.TemporaryDirectory(prefix="yarbis-schema-") as tmp:
            runtime = await Runtime.create(Path(tmp), secrets=MemorySecretStore())
            try:
                app_for_schema = create_app(runtime, token="schema-only")  # noqa: S106 - no se sirve
                sys.stdout.write(openapi_json(app_for_schema) + "\n")
            finally:
                await runtime.close()

    asyncio.run(action())


# ---------------------------------------------------------------------- config


async def _with_runtime(home: Path | None, action):  # type: ignore[no-untyped-def]
    runtime = await Runtime.create(home)
    try:
        return await action(runtime)
    finally:
        await runtime.close()


@config_app.command("show")
def config_show(home: HomeOption = None) -> None:
    """Muestra los ajustes actuales."""

    async def action(runtime: Runtime) -> None:
        console.print_json(runtime.settings.model_dump_json())

    asyncio.run(_with_runtime(home, action))


@config_app.command("provider")
def config_provider(
    provider_id: Annotated[str, typer.Argument(help="Id del proveedor")],
    base_url: Annotated[str | None, typer.Option(help="URL base (Ollama /v1 o Worker de Puter)")] = None,
    model: Annotated[str | None, typer.Option(help="Modelo por defecto")] = None,
    default: Annotated[bool, typer.Option("--default", help="Usarlo por defecto")] = False,
    home: HomeOption = None,
) -> None:
    """Configura un proveedor existente."""

    async def action(runtime: Runtime) -> None:
        settings = runtime.settings.model_copy(deep=True)
        try:
            provider = settings.provider(provider_id)
        except KeyError as exc:
            raise typer.BadParameter(str(exc)) from exc
        if base_url is not None:
            provider.base_url = base_url
        if model is not None:
            provider.default_model = model
        if default:
            settings.default_provider = provider_id
            settings.default_model = ""
        await runtime.save_settings(settings)
        console.print(f"Proveedor [bold]{provider_id}[/] actualizado.")

    asyncio.run(_with_runtime(home, action))


@config_app.command("mode")
def config_mode(mode: Annotated[Mode, typer.Argument()], home: HomeOption = None) -> None:
    """Cambia el modo de permisos por defecto."""

    async def action(runtime: Runtime) -> None:
        settings = runtime.settings.model_copy(deep=True)
        settings.permissions.mode = mode
        await runtime.save_settings(settings)
        console.print(f"Modo de permisos: [bold]{mode}[/]")

    asyncio.run(_with_runtime(home, action))


@config_app.command("workspace")
def config_workspace(path: Annotated[Path, typer.Argument()], home: HomeOption = None) -> None:
    """Cambia la carpeta de trabajo por defecto."""

    async def action(runtime: Runtime) -> None:
        settings = runtime.settings.model_copy(deep=True)
        settings.workspace = str(path.resolve())
        await runtime.save_settings(settings)
        console.print(f"Workspace: [bold]{settings.workspace}[/]")

    asyncio.run(_with_runtime(home, action))


# ---------------------------------------------------------------------- secret


@secret_app.command("set")
def secret_set(name: Annotated[str, typer.Argument(help="p. ej. puter-worker-secret")]) -> None:
    """Guarda un secreto (se pide sin eco)."""
    value = getpass.getpass(f"Valor de {name}: ")
    if not value:
        raise typer.Exit(1)
    try:
        KeyringSecretStore().set(name, value)
    except SecretStoreError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(1) from exc
    console.print(f"Secreto [bold]{name}[/] guardado.")


@secret_app.command("delete")
def secret_delete(name: str) -> None:
    """Borra un secreto."""
    KeyringSecretStore().delete(name)
    console.print(f"Secreto [bold]{name}[/] borrado.")
