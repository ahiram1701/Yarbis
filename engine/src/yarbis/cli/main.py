"""CLI de Yarbis (`yarbis ...`)."""

from __future__ import annotations

import platform
import sys

import typer
from rich.console import Console
from rich.table import Table

from yarbis import __version__

app = typer.Typer(
    name="yarbis",
    help="Yarbis 2.0: agente personal con herramientas, subagentes y forja.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()


@app.command()
def version() -> None:
    """Muestra la version del motor."""
    console.print(f"yarbis {__version__}")


@app.command()
def doctor() -> None:
    """Diagnostico del entorno."""
    table = Table(title="Yarbis doctor", show_header=True)
    table.add_column("Comprobacion")
    table.add_column("Estado")
    table.add_row("Version", __version__)
    table.add_row("Python", f"{platform.python_version()} ({sys.executable})")
    table.add_row("Sistema", f"{platform.system()} {platform.release()}")
    console.print(table)
