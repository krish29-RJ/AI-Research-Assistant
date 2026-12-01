# PyInstaller one-folder bundle for the local FastAPI backend.
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

# Runtime modules loaded through import strings or optional format paths.
hiddenimports = []
binaries = []
datas = [
    (str(ROOT / "ui" / "index.html"), "ui"),
    (str(ROOT / "examples" / "sample.pdf"), "examples"),
]

for package in (
    "uvicorn",
    "fastapi",
    "pydantic",
    "pypdf",
    "reportlab",
    "multipart",
    "psutil",
    "certifi",
):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

hiddenimports += collect_submodules("uvicorn")
hiddenimports += [
    "api.server",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "multipart.multipart",
]
hiddenimports = sorted(set(hiddenimports))

a = Analysis(
    [str(ROOT / "runtime" / "backend_entry.py")],
    pathex=[str(ROOT), str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "test", "unittest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ai-research-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ai-research-backend",
)
