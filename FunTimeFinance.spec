# Build on the target OS: python -m PyInstaller --noconfirm FunTimeFinance.spec
from pathlib import Path
root = Path(SPECPATH)
a = Analysis([str(root/'run.py')], pathex=[str(root)],
    binaries=[], datas=[(str(root/'funtime_finance/assets'),'funtime_finance/assets')],
    hiddenimports=['PySide6.QtSvg','regex'], hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtWebEngineQuick',
              'PySide6.QtQml','PySide6.QtQuick','PySide6.QtMultimedia','PySide6.QtPdf','tkinter','matplotlib','scipy','pandas'],
    noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz,a.scripts,[],exclude_binaries=True,name='FunTimeFinance',debug=False,
    bootloader_ignore_signals=False,strip=False,upx=False,console=False,
    icon=str(root/'funtime_finance/assets/logo.ico') if __import__('sys').platform=='win32' else None)
coll = COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='FunTimeFinance')
