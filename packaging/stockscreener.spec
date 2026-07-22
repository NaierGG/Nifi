"""PyInstaller one-folder build definition for the Windows CLI."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

project_root = Path(SPECPATH).parent

analysis = Analysis(
    [str(project_root / "src" / "stock_screener" / "__main__.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=collect_data_files("stock_screener", includes=["resources/*.txt"]),
    hiddenimports=collect_submodules("keyring.backends"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
python_archive = PYZ(analysis.pure)

executable = EXE(
    python_archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="stockscreener",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

bundle = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="stockscreener",
)
