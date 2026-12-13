import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication,QDialog,QDialogButtonBox,QPushButton
from PySide6.QtCore import Qt,QAbstractAnimation,QPoint,QEvent
from PySide6.QtTest import QTest
from funtime_finance.db import Database
from funtime_finance.demo import seed_demo
from funtime_finance.ui.window import MainWindow
from funtime_finance.ui.dialogs import (OperationDialog,RecipeDialog,ResolveDialog,ItemDialog,XPDialog,PatternDialog)
from funtime_finance.ui.calculator import CalculatorDialog

APP=QApplication.instance() or QApplication([])

class UITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Database(Path(self.temp.name)/'test.db')
        seed_demo(self.db)
        self.window=MainWindow(self.db)
        self.window.show()
        APP.processEvents()

    def tearDown(self):
        self.window.exit()
        APP.processEvents()
        self.window.deleteLater()
        self.db.close()
        self.temp.cleanup()

    def click_save(self,dialog):
        dialog.show()
        APP.processEvents()
        box=dialog.findChild(QDialogButtonBox)
        QTest.mouseClick(box.button(QDialogButtonBox.Save),Qt.LeftButton)
        APP.processEvents()
        self.assertEqual(dialog.error.text(),'')
        self.assertEqual(dialog.result(),QDialog.DialogCode.Accepted)

    def test_all_navigation_buttons_open_pages(self):
        for i,b in enumerate(self.window.nav):
            QTest.mouseClick(b,Qt.LeftButton)
            self.assertEqual(self.window.stack.currentIndex(),i)

    def test_item_operation_and_edit(self):
        item=ItemDialog(self.window.ledger,self.window)
        item.name.setText('Тестовый ресурс')
        item.stack.setCurrentIndex(item.stack.findData(16))
        self.click_save(item)
        dialog=OperationDialog(self.window.ledger,parent=self.window,default_kind='purchase',default_item=item.result_id)
        dialog.qty.setValue(32)
        dialog.amount.setText('2 000')
        dialog.comment.setText('тест')
        self.click_save(dialog)
        event=next(e for e in self.window.ledger.events() if e['comment']=='тест')
        self.assertEqual(event['amount'],2000)
        edited=OperationDialog(self.window.ledger,event,self.window)
        edited.amount.setText('3000')
        self.click_save(edited)
        self.assertEqual(next(e for e in self.window.ledger.events() if e['id']==event['id'])['amount'],3000)

    def test_invalid_operation_stays_open(self):
        dialog=OperationDialog(self.window.ledger,parent=self.window)
        dialog.amount.setText('не число')
        dialog.show()
        QTest.mouseClick(dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save),Qt.LeftButton)
        self.assertNotEqual(dialog.error.text(),'')
        self.assertTrue(dialog.isVisible())
        dialog.reject()

    def test_shulker_full_16_stack_and_mixed(self):
        item=self.window.ledger.item('Жемчуг',16)
        event=next(e for e in self.window.ledger.events() if e['status']=='pending')
        dialog=ResolveDialog(self.window.ledger,event,self.window)
        item_combo=dialog.lines.table.cellWidget(0,0)
        item_combo.setCurrentIndex(item_combo.findData(item))
        full=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Полный шалкер')
        QTest.mouseClick(full,Qt.LeftButton)
        self.assertEqual(dialog.lines.table.cellWidget(0,1).value(),432)
        dialog.lines.add(dict(item=self.window.ledger.item('Тестовое зелье',1),qty=27))
        QTest.mouseClick(dialog.lines.table.cellWidget(0,1),Qt.LeftButton)
        self.assertEqual(dialog.lines.table.currentRow(),0)
        dialog.lines.add(dict(item=item,qty=1))
        dialog.lines.remove()
        self.assertEqual(dialog.lines.table.rowCount(),2)
        self.click_save(dialog)
        self.assertEqual(next(r for r in self.window.ledger.events() if r['id']==event['id'])['status'],'ok')

    def test_recipe_copy_xp_and_calculator(self):
        ledger=self.window.ledger
        original=ledger.recipes()[0]
        dialog=RecipeDialog(ledger,original,self.window,True)
        self.click_save(dialog)
        self.assertEqual(len(ledger.recipes()),3)
        xp=XPDialog(ledger,self.window)
        self.click_save(xp)
        calculator=CalculatorDialog(ledger,self.window)
        calculator.ingredients.setText('500000')
        calculator.xp.setText('100000')
        calculator.calculate()
        self.assertEqual(calculator.error.text(),'')
        self.assertIn('Минимальная цена',calculator.output.text())

    def test_pattern_editor_validation_and_test(self):
        pattern=PatternDialog(self.db,parent=self.window)
        pattern.name.setText('Тест')
        pattern.expression.setPlainText(r'Покупка (?P<item>.+) x(?P<qty>\d+) за (?P<amount>[\d ]+)')
        pattern.sample.setText('Покупка Сахар x64 за 1000')
        pattern.test()
        self.assertIn('Сахар',pattern.result_label.text())
        self.click_save(pattern)

    def test_theme_and_profile_isolation(self):
        self.db.set_setting('theme','light')
        self.window.apply_theme()
        for page in self.window.pages:page.refresh()
        with self.db.conn:key=self.db.conn.execute("INSERT INTO profiles(name) VALUES('Рабочий')").lastrowid
        self.window.reload_profiles(key)
        self.assertEqual(self.window.ledger.events(),[])
        self.assertIsNone(self.window.tailer)
        self.assertEqual(self.window.profile_badge.text(),'ЛОКАЛЬНЫЙ ПРОФИЛЬ')

    def test_notification_does_not_activate_main_window(self):
        self.window.hide()
        self.window.demo_event()
        APP.processEvents()
        self.assertFalse(self.window.isVisible())
        self.assertIsNotNone(self.window.popup)
        self.assertTrue(self.window.popup.testAttribute(Qt.WA_ShowWithoutActivating))

    def test_pasted_funtime_preview_never_saves_or_connects(self):
        from unittest.mock import patch
        sample=(Path(__file__).parent/'fixtures/funtime-chat.txt').read_text(encoding='utf-8').splitlines()[0]
        count=len(self.window.ledger.events())
        with patch('funtime_finance.ui.settings.QInputDialog.getMultiLineText',return_value=(sample,True)),patch('funtime_finance.ui.settings.QMessageBox.information') as info:
            self.window.pages[6].test_log_line()
        message=info.call_args.args[2]
        self.assertIn('Тестовое зелье',message)
        self.assertIn('1 200 000',message)
        self.assertEqual(len(self.window.ledger.events()),count)
        self.assertIsNone(self.window.tailer)
        self.assertFalse(self.db.setting('admin_permission',False))
        self.assertEqual(self.db.rows('SELECT * FROM log_cursors'),[])

    def test_connection_without_permission_is_rejected_before_file_access(self):
        with self.assertRaisesRegex(ValueError,'разрешения администрации'):
            self.window.connect_log(Path(self.temp.name)/'latest.log')
        self.assertIsNone(self.window.tailer)

    def working_profile(self):
        with self.db.conn:
            key=self.db.conn.execute("INSERT INTO profiles(name) VALUES('Тест подключения')").lastrowid
        self.window.reload_profiles(key)
        self.db.set_setting('admin_permission',True)
        return key

    def test_connection_badge_tracks_connect_disconnect_failure_and_profile(self):
        self.assertIn('Демо-режим',self.window.log_status.text())
        self.working_profile()
        self.assertIn('Лог отключён',self.window.log_status.text())
        path=Path(self.temp.name)/'latest.log'
        path.write_text('',encoding='utf-8')
        self.window.connect_log(path)
        self.assertIn('Лог активен',self.window.log_status.text())
        self.assertIn(str(path.resolve()),self.window.log_status.toolTip())
        self.window.pages[6].disconnect_log()
        self.assertIn('Лог отключён',self.window.log_status.text())
        self.window.connect_log(path)
        self.window.navigate(6)
        path.unlink()
        with self.assertLogs(level='ERROR'):self.window.poll()
        self.assertIsNone(self.window.tailer)
        self.assertIn('Ошибка лога',self.window.log_status.text())
        self.assertIn('Ошибка чтения',self.window.pages[6].mode.text())
        path.write_text('',encoding='utf-8')
        self.window.connect_log(path)
        self.assertIn('Лог активен',self.window.log_status.text())
        self.window.reload_profiles(1)
        self.assertIn('Демо-режим',self.window.log_status.text())
        self.assertIsNone(self.window.tailer)

    def test_failed_initial_connection_never_shows_active(self):
        self.working_profile()
        with self.assertRaises(FileNotFoundError):
            self.window.connect_log(Path(self.temp.name)/'latest.log')
        self.assertIsNone(self.window.tailer)
        self.assertIn('Ошибка лога',self.window.log_status.text())

    def test_hover_is_smooth_and_does_not_change_selection(self):
        nav=self.window.nav[1]
        # Offscreen Windows may not deliver native cursor transitions. Dispatch
        # the Qt events directly so animation checks do not depend on focus.
        APP.sendEvent(nav,QEvent(QEvent.Leave))
        QTest.qWait(220)
        APP.sendEvent(nav,QEvent(QEvent.Enter))
        QTest.qWait(70)
        self.assertGreater(nav.hoverProgress,0)
        self.assertLess(nav.hoverProgress,1)
        self.assertEqual(self.window.stack.currentIndex(),0)
        QTest.qWait(180)
        self.assertAlmostEqual(nav.hoverProgress,1)
        APP.sendEvent(nav,QEvent(QEvent.Leave))
        QTest.qWait(220)
        self.assertAlmostEqual(nav.hoverProgress,0)
        self.assertEqual(nav.hover_animation.state(),QAbstractAnimation.Stopped)

    def test_rapid_navigation_finishes_without_persistent_page_effect(self):
        for index in (1,2,5,6,0):
            QTest.mouseClick(self.window.nav[index],Qt.LeftButton)
        QTest.qWait(300)
        self.assertEqual(self.window.stack.currentIndex(),0)
        self.assertEqual(sum(nav.isChecked() for nav in self.window.nav),1)
        self.assertIsNone(self.window.stack.graphicsEffect())
        self.assertEqual(self.window.animation.state(),QAbstractAnimation.Stopped)
        QTest.mouseClick(self.window.nav[0],Qt.LeftButton)
        self.assertIsNone(self.window.stack.graphicsEffect())
        self.assertTrue(self.window.nav[0].isChecked())
        self.assertEqual(sum(nav.isChecked() for nav in self.window.nav),1)

if __name__=='__main__':unittest.main()
