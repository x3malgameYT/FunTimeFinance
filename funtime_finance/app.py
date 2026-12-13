import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path
from .db import Database,data_directory
from .demo import seed_demo

def main():
    parser=argparse.ArgumentParser(description='FunTime Finance')
    parser.add_argument('--tray',action='store_true')
    parser.add_argument('--data-dir',type=Path)
    parser.add_argument('--smoke-test',action='store_true',help='Open every page and exit; isolated data recommended')
    parser.add_argument('--screenshot',type=Path)
    parser.add_argument('--wait-for-update',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--activate-update',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--resume-log',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    directory=args.data_dir or data_directory()
    directory.mkdir(parents=True,exist_ok=True)
    if getattr(sys,'frozen',False) and not args.activate_update and not args.smoke_test:
        from .updates import active_executable
        from . import __version__
        latest=active_executable(directory,__version__)
        if latest is not None:
            import subprocess
            options={'creationflags':subprocess.CREATE_NO_WINDOW} if sys.platform=='win32' else {'start_new_session':True}
            try:
                subprocess.Popen([str(latest),*sys.argv[1:]],cwd=latest.parent,**options)
                return 0
            except OSError:
                pass  # Keep the original starter usable if an installation was damaged.
    from logging.handlers import RotatingFileHandler
    logging.basicConfig(level=logging.INFO,handlers=[RotatingFileHandler(directory/'application.log',maxBytes=1000000,backupCount=2,encoding='utf-8')],format='%(asctime)s %(levelname)s %(message)s')
    from PySide6.QtCore import QLockFile,QTimer
    from PySide6.QtWidgets import QApplication,QMessageBox
    app=QApplication(sys.argv[:1])
    app.setApplicationName('FunTime Finance')
    app.setOrganizationName('FunTimeFinance')
    app.setStyle('Fusion')
    lock=QLockFile(str(directory/'application.lock'))
    if not lock.tryLock(15000 if args.wait_for_update else 0):
        QMessageBox.information(None,'FunTime Finance','Приложение уже запущено с этой базой данных. Откройте его из системного трея.')
        return 1
    db=None
    try:
        db=Database(directory/'finance.db')
        backup_dir=directory/'backups'
        backup_dir.mkdir(exist_ok=True)
        backup=backup_dir/f'finance-{datetime.now():%Y-%m-%d}.db'
        if not backup.exists():db.backup(backup)
        seed_demo(db)
        from .ui.window import MainWindow
        window=MainWindow(db)
        if args.activate_update and getattr(sys,'frozen',False):
            from .updates import activate_installation
            from . import __version__
            activate_installation(directory,sys.executable,__version__)
        if getattr(sys,'frozen',False) and not args.smoke_test and db.setting('autostart',False):
            try:
                from .platform import set_autostart
                set_autostart(True)
            except Exception:logging.exception('Could not update autostart path')
        if args.wait_for_update and args.resume_log and db.setting('admin_permission',False):
            saved=db.setting(f'log_path:{window.ledger.profile}')
            if saved and Path(saved).resolve()==args.resume_log.resolve():
                try:window.connect_log(args.resume_log)
                except Exception as exc:window.toast('Лог не подключён после обновления: '+str(exc))
        if not args.tray or not window.tray.isVisible():window.show()
        if args.smoke_test:
            for index in range(7):
                window.navigate(index)
                app.processEvents()
            window.navigate(0)
            def finish():
                if args.screenshot:
                    args.screenshot.parent.mkdir(parents=True,exist_ok=True)
                    window.grab().save(str(args.screenshot))
                window.exit()
            QTimer.singleShot(500,finish)
        result=app.exec()
        return result
    except Exception as exc:
        logging.exception('Startup failed')
        if args.smoke_test:raise
        QMessageBox.critical(None,'Ошибка запуска',f'{exc}\n\nЖурнал: {directory / "application.log"}')
        return 1
    finally:
        if db:db.close()
        lock.unlock()

if __name__=='__main__':
    raise SystemExit(main())
