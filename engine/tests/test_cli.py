from pathlib import Path

from typer.testing import CliRunner

from yarbis import __version__
from yarbis.cli.main import app

runner = CliRunner()


def test_version_command_prints_version():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_doctor_runs(tmp_path: Path):
    result = runner.invoke(app, ["doctor", "--home", str(tmp_path)])
    assert result.exit_code == 0
    assert "Python" in result.output


def test_config_mode_and_show(tmp_path: Path):
    assert runner.invoke(app, ["config", "mode", "auto", "--home", str(tmp_path)]).exit_code == 0
    shown = runner.invoke(app, ["config", "show", "--home", str(tmp_path)])
    assert shown.exit_code == 0
    assert '"mode": "auto"' in shown.output


def test_config_provider_updates_and_rejects_unknown(tmp_path: Path):
    ok = runner.invoke(
        app,
        ["config", "provider", "puter", "--base-url", "https://w.test", "--default", "--home", str(tmp_path)],
    )
    assert ok.exit_code == 0
    shown = runner.invoke(app, ["config", "show", "--home", str(tmp_path)])
    assert '"default_provider": "puter"' in shown.output
    bad = runner.invoke(app, ["config", "provider", "nope", "--home", str(tmp_path)])
    assert bad.exit_code != 0


def test_chat_with_fake_provider(tmp_path: Path):
    result = runner.invoke(
        app,
        ["chat", "--fake", "--home", str(tmp_path), "--workspace", str(tmp_path)],
        input="hola yarbis\n/salir\n",
    )
    assert result.exit_code == 0, result.output
    assert "eco: hola yarbis" in result.output
