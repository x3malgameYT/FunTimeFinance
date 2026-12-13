"""Create UI previews in an isolated development database; never opens user data."""
import os
import sys
if sys.platform!='win32':
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from funtime_finance.db import Database
from funtime_finance.demo import seed_demo
from funtime_finance.ui.window import MainWindow

app=QApplication([])
app.setStyle('Fusion')
with tempfile.TemporaryDirectory() as directory:
    db=Database(Path(directory)/'preview.db')
    seed_demo(db)
    window=MainWindow(db)
    window.resize(1540,1060)
    window.show()
    target=Path(__file__).resolve().parents[1]/'screenshots'
    target.mkdir(exist_ok=True)
    for i,name in enumerate(('dashboard','operations','inventory','production','recipes','analytics','settings')):
        window.navigate(i)
        QTest.qWait(200)
        window.grab().save(str(target/f'{name}.png'))
    db.set_setting('theme','light')
    window.apply_theme()
    window.navigate(0)
    QTest.qWait(200)
    window.grab().save(str(target/'dashboard-light.png'))
    window.exit()
    db.close()
print('Previews saved to screenshots/')
