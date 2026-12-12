# PyInstaller one-file Windows build for Studio AI.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path.cwd().resolve()
datas = [
    (str(ROOT / "configs" / "creative_profiles.yaml"), "configs"),
    (str(ROOT / "configs" / "wedding_montage_scenario.yaml"), "configs"),
    (str(ROOT / "locales" / "uz.json"), "locales"),
    (str(ROOT / "locales" / "en.json"), "locales"),
    (str(ROOT / "locales" / "ru.json"), "locales"),
    (str(ROOT / "tools" / "ffmpeg" / "VERSION.lock"), "tools/ffmpeg"),
]
binaries = [
    (str(ROOT / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"), "tools/ffmpeg/bin"),
    (str(ROOT / "tools" / "ffmpeg" / "bin" / "ffprobe.exe"), "tools/ffmpeg/bin"),
]
hiddenimports = []
for package in ("cv2", "librosa", "soundfile", "scenedetect", "imagehash"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

a = Analysis(
    [str(ROOT / "distribution" / "desktop_entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "hypothesis", "ruff", "mypy"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="StudioAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
