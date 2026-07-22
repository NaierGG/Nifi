"""Package metadata and import smoke tests."""

from __future__ import annotations

import tomllib
from pathlib import Path

import stock_screener


def test_package_import_exposes_version() -> None:
    assert stock_screener.__version__ == "1.0.0"


def test_console_entry_point_is_declared() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert project["project"]["scripts"]["stockscreener"] == "stock_screener.main:main"


def test_standalone_builder_is_optional() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert "pyinstaller>=6.11,<7" in project["project"]["optional-dependencies"]["standalone"]
    assert "pyinstaller" not in " ".join(project["project"]["dependencies"]).casefold()
