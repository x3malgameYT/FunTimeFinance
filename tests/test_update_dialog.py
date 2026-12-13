import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtTest import QTest
from tests.test_ui import APP
from funtime_finance.db import Database
from funtime_finance.demo import seed_demo
from funtime_finance.ui.window import MainWindow
from funtime_finance.ui.updates import UpdateDialog
from funtime_finance.updates import InstalledUpdate,release_from_metadata
from tests.test_updates import metadata

class UpdateDialogTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Database(Path(self.temp.name)/'finance.db')
        seed_demo(self.db)
        self.window=MainWindow(self.db)
        self.window.show()
        self.dialog=UpdateDialog(self.window)
        self.dialog.show()
        APP.processEvents()

    def wait_worker(self):
        deadline=time.monotonic()+5
        while self.dialog._worker is not None and time.monotonic()<deadline:QTest.qWait(10)
        self.assertIsNone(self.dialog._worker)

    def tearDown(self):
        self.dialog.reject()
        self.wait_worker()
        self.window.exit()
        APP.processEvents()
        self.dialog.deleteLater()
        self.window.deleteLater()
        self.db.close()
        self.temp.cleanup()

    def test_opening_updates_never_starts_a_network_request(self):
        with patch('funtime_finance.ui.updates.check_latest') as check:
            APP.processEvents()
        check.assert_not_called()
        self.assertIsNone(self.dialog._worker)
        self.assertTrue(self.dialog.check_button.isEnabled())
        self.assertFalse(self.dialog.install_button.isEnabled())

    def test_check_and_download_states_do_not_block_ui(self):
        release=release_from_metadata(metadata(),'1.1.0','windows-x64')
        with patch('funtime_finance.ui.updates.check_latest',return_value=release):
            self.dialog.check()
            self.wait_worker()
        self.assertIn('1.2.0',self.dialog.status.text())
        self.assertTrue(self.dialog.install_button.isEnabled())
        installed=InstalledUpdate('1.2.0',Path(self.temp.name)/'not executed.exe','a'*64)
        def download(release,data_dir,progress,cancel):
            progress(50)
            progress(100)
            return installed
        with patch('funtime_finance.ui.updates.download_and_prepare',side_effect=download):
            self.dialog.install()
            self.wait_worker()
        self.assertEqual(self.dialog._installed,installed)
        self.assertIn('перезапустить',self.dialog.install_button.text())
        self.assertEqual(self.db.rows('SELECT * FROM log_cursors'),[])

    def test_cancel_waits_until_worker_is_finished(self):
        gate=threading.Event()
        with patch('funtime_finance.ui.updates.check_latest',side_effect=lambda current:gate.wait(1)):
            self.dialog.check()
            self.dialog.reject()
            self.assertTrue(self.dialog.isVisible())
            gate.set()
            self.wait_worker()
        self.assertFalse(self.dialog.isVisible())

    def test_app_exit_cancels_worker_before_destroying_window(self):
        gate=threading.Event()
        with patch('funtime_finance.ui.updates.check_latest',side_effect=lambda current:gate.wait(1)):
            self.dialog.check()
            self.window.exit()
            self.assertTrue(self.window._exit_requested)
            self.assertFalse(self.window.exiting)
            gate.set()
            self.wait_worker()
            QTest.qWait(30)
        self.assertTrue(self.window.exiting)

if __name__=='__main__':unittest.main()
