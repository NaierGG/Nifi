"""Package metadata and import smoke tests."""

from __future__ import annotations

import tomllib
from pathlib import Path

from scripts.release_notes import current_changelog

import stock_screener


def test_package_import_exposes_version() -> None:
    assert stock_screener.__version__ == "1.4.0"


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
    assert '"nifi.exe"' in builder
    assert "--workpath" in builder
    assert "Compress-Archive" in builder
    assert "--demo" in builder


def test_metadata_support_matrix_and_license_decision_are_explicit() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert project["project"]["requires-python"] == ">=3.12,<3.13"
    assert "Development Status :: 3 - Alpha" in project["project"]["classifiers"]
    assert project["project"]["license"] == "LicenseRef-License-Pending"
    assert project["project"]["license-files"] == ["LICENSE_PENDING.md"]
    assert Path("LICENSE_PENDING.md").is_file()


def test_release_notes_select_latest_version_not_empty_unreleased(tmp_path: Path) -> None:
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [1.4.0] - 2026-07-29\n\n- Shipped.\n\n"
        "## [1.3.0]\n\n- Older.\n",
        encoding="utf-8",
    )

    assert current_changelog(changelog) == "## [1.4.0] - 2026-07-29\n\n- Shipped."
