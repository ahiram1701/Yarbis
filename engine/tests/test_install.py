"""Version real del motor y limpieza de metadatos viejos de la instalacion."""

from __future__ import annotations

from pathlib import Path

from yarbis import __version__
from yarbis.__about__ import __version__ as about
from yarbis.install import bundled_site_packages, prune_stale_dist_info


def test_version_comes_from_about():
    assert __version__ == about


def test_prune_keeps_only_the_current_dist_info(tmp_path: Path):
    for name in (
        "yarbis-2.1.1.dist-info",
        "yarbis-2.17.0.dist-info",
        "yarbis-2.18.0.dist-info",
        "otra-1.0.dist-info",
    ):
        (tmp_path / name).mkdir()
    (tmp_path / "yarbis").mkdir()
    removed = prune_stale_dist_info(tmp_path, "2.18.0")
    assert sorted(p.name for p in removed) == ["yarbis-2.1.1.dist-info", "yarbis-2.17.0.dist-info"]
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "otra-1.0.dist-info",
        "yarbis",
        "yarbis-2.18.0.dist-info",
    ]


def test_prune_does_nothing_without_the_current_metadata(tmp_path: Path):
    (tmp_path / "yarbis-2.1.1.dist-info").mkdir()
    assert prune_stale_dist_info(tmp_path, "9.9.9") == []
    assert (tmp_path / "yarbis-2.1.1.dist-info").exists()


def test_development_venv_is_not_bundled():
    assert bundled_site_packages() is None  # .venv no esta junto a yarbis-app.exe
