import os
import sys
from pathlib import Path

def set_autostart(enabled):
    """User-level OS autostart, no administrator rights necessary."""
    if not getattr(sys, 'frozen', False):
        raise ValueError('Автозапуск доступен в собранном приложении. Сначала используйте готовую сборку')
    executable = str(Path(sys.executable).resolve())
    if sys.platform == 'win32':
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run', 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, 'FunTimeFinance', 0, winreg.REG_SZ, f'"{executable}" --tray')
            else:
                try:
                    winreg.DeleteValue(key, 'FunTimeFinance')
                except FileNotFoundError:
                    pass
    elif sys.platform.startswith('linux'):
        path = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'autostart/funtime-finance.desktop'
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'[Desktop Entry]\nType=Application\nName=FunTime Finance\nExec="{executable}" --tray\nTerminal=false\n', encoding='utf-8')
        else:
            path.unlink(missing_ok=True)
    else:
        raise ValueError('Автозапуск поддерживается на Windows и Linux')
