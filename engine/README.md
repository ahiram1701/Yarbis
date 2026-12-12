# Motor de Yarbis 2.0

Paquete `yarbis` (Python 3.13, gestionado con [uv](https://docs.astral.sh/uv/)).
Decisiones de diseño en
[docs/adr](../docs/adr/).

```powershell
cd engine
uv sync                 # crea .venv con Python 3.13 y dependencias
uv run yarbis doctor
uv run pytest           # tests
uv run ruff check .     # lint
uv run ruff format .    # formato
uv run pyright          # tipos
```
