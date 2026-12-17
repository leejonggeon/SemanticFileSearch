# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: GUI 실행 파일 + CLI 실행 파일을 하나의 폴더(onedir)로 묶는다.

사용: pyinstaller packaging/SemanticFileSearch.spec   (프로젝트 루트에서 실행)
"""

import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT))
from semantic_file_search import __version__  # noqa: E402

block_cipher = None

ICON = ROOT / "packaging" / "app.ico"

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ICON), ".")] if ICON.exists() else [],
    hiddenimports=["tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.messagebox"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "scipy", "pandas", "PIL", "IPython", "jupyter", "notebook", "pytest", "setuptools"],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe_gui = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SemanticFileSearch",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ICON) if ICON.exists() else None,
)
exe_cli = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="sfs-cli",
    debug=False,
    strip=False,
    upx=False,
    console=True,
    icon=str(ICON) if ICON.exists() else None,
)
coll = COLLECT(
    exe_gui,
    exe_cli,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="SemanticFileSearch",
)
