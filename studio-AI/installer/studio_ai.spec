# PyInstaller build specification for Studio AI 1.0 (Karimov Production)
block_cipher = None

a = Analysis(
    ['../src/wedding_editor/__main__.py'],
    pathex=['../src'],
    binaries=[],
    datas=[
        ('../configs/creative_profiles.yaml', 'configs'),
        ('../premiere-extension', 'premiere-extension'),
    ],
    hiddenimports=[
        'wedding_editor.cli',
        'wedding_editor.gui',
        'wedding_editor.gui_theme',
        'wedding_editor.gui_services',
        'wedding_editor.licensing',
        'wedding_editor.core.profile_translations',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['backend', 'cloud', 'web'],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='StudioAI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name='StudioAI',
)
