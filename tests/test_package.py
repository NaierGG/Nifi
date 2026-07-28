"""Package metadata and import smoke tests."""

from __future__ import annotations

import tomllib
from pathlib import Path

import stock_screener


def test_package_import_exposes_version() -> None:
    assert stock_screener.__version__ == "1.3.0"


def test_console_entry_point_is_declared() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert project["project"]["scripts"]["nifi"] == "stock_screener.main:main"
    assert project["project"]["scripts"]["stockscreener"] == "stock_screener.main:main"


def test_standalone_builder_is_optional() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert "pyinstaller>=6.11,<7" in project["project"]["optional-dependencies"]["standalone"]
    assert "pyinstaller" not in " ".join(project["project"]["dependencies"]).casefold()


def test_primary_standalone_recipe_builds_nifi_without_upx() -> None:
    spec = Path("packaging/nifi.spec").read_text(encoding="utf-8")
    builder = Path("scripts/build_windows.ps1").read_text(encoding="utf-8")

    assert spec.count('name="nifi"') == 2
    assert spec.count("upx=False") == 2
    assert r"packaging\nifi.spec" in builder
    assert r"dist\nifi\nifi.exe" in builder
