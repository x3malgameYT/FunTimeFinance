"""Disposable Windows-runner integration test; never run on a real installation.

Tests install, Start menu and Desktop shortcuts, installed binary startup,
uninstall registration, removal, and preservation of existing user data.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from funtime_finance import __version__
from scripts.build_installer import UNINSTALL_KEY

def test_installer(installer):
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_OS')!='Windows':
        raise RuntimeError('Installer integration test is restricted to a disposable GitHub Windows runner')
    import winreg
    data=Path(os.environ['LOCALAPPDATA'])/'FunTimeFinance'
    if data.exists():raise RuntimeError('User data already exists; refusing to touch it')
    data.mkdir()
    sentinel=data/'finance.db'
    expected=b'Installer QA: existing user data must survive installation and removal.'
    sentinel.write_bytes(expected)
    backups=data/'backups'
    backups.mkdir()
    (backups/'keep.db').write_bytes(b'backup sentinel')
    # DisableProgramGroupPage=yes intentionally ignores /GROUP. Verify the
    # actual default folder used by the shipped installer.
    group='FunTime Finance'
    menu=Path(os.environ['APPDATA'])/'Microsoft/Windows/Start Menu/Programs'/group
    if menu.exists():raise RuntimeError('Start menu folder already exists; refusing to overwrite it')
    desktop=Path(os.environ['USERPROFILE'])/'Desktop/FunTime Finance.lnk'
    if desktop.exists():raise RuntimeError('Desktop shortcut already exists; refusing to overwrite it')
    with tempfile.TemporaryDirectory(prefix='funtime-installer-') as directory:
        directory=Path(directory).resolve()
        destination=directory/'Installed app with spaces'
        result=subprocess.run([str(Path(installer).resolve()),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',f'/DIR={destination}','/TASKS=desktopicon',f'/LOG={directory / "setup.log"}'],timeout=180)
        if result.returncode!=0:raise RuntimeError(f'Installer failed with exit code {result.returncode}')
        executable=destination/'versions'/__version__/'FunTimeFinance.exe'
        assert executable.is_file(),'Installed executable missing'
        assert (menu/'FunTime Finance.lnk').is_file(),'Start menu shortcut missing'
        assert desktop.is_file(),'Desktop shortcut missing'
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,UNINSTALL_KEY,0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as key:
            assert winreg.QueryValueEx(key,'DisplayVersion')[0]==__version__
            assert Path(winreg.QueryValueEx(key,'InstallLocation')[0]).resolve()==destination
        assert sentinel.read_bytes()==expected
        assert (backups/'keep.db').read_bytes()==b'backup sentinel'
        startup=subprocess.STARTUPINFO()
        startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow=0
        process=subprocess.run([str(executable),'--smoke-test','--data-dir',str(directory/'isolated test data')],timeout=60,startupinfo=startup,creationflags=subprocess.CREATE_NO_WINDOW)
        assert process.returncode==0,'Installed binary smoke test failed'
        # Simulate autorun after this installed copy used the app updater. No other
        # application's entry may be replaced, even on the disposable runner.
        run_key=r'Software\Microsoft\Windows\CurrentVersion\Run'
        updated_executable=data/'app-versions/retained-qa-update/FunTimeFinance/FunTimeFinance.exe'
        updated_executable.parent.mkdir(parents=True)
        updated_executable.write_bytes(b'retained update cache')
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,run_key) as key:
            try:
                winreg.QueryValueEx(key,'FunTimeFinance')
            except FileNotFoundError:pass
            else:raise RuntimeError('Existing autorun entry found; test will not overwrite it')
            winreg.SetValueEx(key,'FunTimeFinance',0,winreg.REG_SZ,f'"{updated_executable}" --tray')
        uninstaller=destination/'unins000.exe'
        process=subprocess.run([str(uninstaller),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',f'/LOG={directory / "uninstall.log"}'],timeout=180)
        assert process.returncode==0,'Uninstaller failed'
        assert not executable.exists(),'Program files were not removed'
        assert not (menu/'FunTime Finance.lnk').exists(),'Start menu shortcut was not removed'
        assert not desktop.exists(),'Desktop shortcut was not removed'
        try:winreg.OpenKey(winreg.HKEY_CURRENT_USER,UNINSTALL_KEY)
        except FileNotFoundError:pass
        else:raise AssertionError('Uninstall registration still exists')
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,run_key) as key:
            try:winreg.QueryValueEx(key,'FunTimeFinance')
            except FileNotFoundError:pass
            else:raise AssertionError('Owned autorun entry was not removed')
        assert sentinel.read_bytes()==expected,'Uninstall changed user data'
        assert (backups/'keep.db').read_bytes()==b'backup sentinel','Uninstall removed backups'
        assert updated_executable.read_bytes()==b'retained update cache','Uninstall removed shared update cache'
    print('Installer integration: install, shortcuts, app startup, uninstall, autorun cleanup, data and backup preservation OK')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--installer',type=Path,required=True)
    args=parser.parse_args()
    test_installer(args.installer)
