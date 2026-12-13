import json
from pathlib import Path
from datetime import datetime
from PySide6.QtWidgets import (QLineEdit,QCheckBox,QFileDialog,QInputDialog,QMessageBox,
    QFormLayout,QScrollArea,QWidget,QVBoxLayout)
from .pages import Page
from .widgets import label,button,row,card,combo,table,fill_table,selected
from .dialogs import PatternDialog
from ..logs import discover_logs,parse_line
from ..money import fmt
from .. import __version__
from ..platform import set_autostart

class Settings(Page):
    def __init__(self,window):
        super().__init__(window,'Настройки','Локальные данные, профили и подключение Minecraft.')
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        container=QWidget()
        container.setObjectName('page')
        layout=QVBoxLayout(container)
        layout.setContentsMargins(0,0,8,0)
        layout.setSpacing(18)
        scroll.setWidget(container)
        self.layout.addWidget(scroll)
        frame,box=card('Внешний вид и поведение')
        form=QFormLayout()
        self.theme=combo([('Тёмная','dark'),('Светлая','light')])
        self.numbers=combo([('1 490 000','full'),('1,49 млн','short'),('1,49kk','kk')])
        self.tray=QCheckBox('Сворачивать в системный трей при закрытии')
        self.notifications=QCheckBox('Показывать уведомления и карточки уточнения')
        self.autostart=QCheckBox('Запускать вместе с системой')
        self.theme.setCurrentIndex(self.theme.findData(window.db.setting('theme','dark')))
        self.numbers.setCurrentIndex(self.numbers.findData(window.db.setting('number_format','full')))
        self.tray.setChecked(window.db.setting('tray',True))
        self.notifications.setChecked(window.db.setting('notifications',True))
        self.autostart.setChecked(window.db.setting('autostart',False))
        form.addRow('Язык',label('Русский'))
        form.addRow('Тема',self.theme)
        form.addRow('Формат чисел',self.numbers)
        for w in (self.tray,self.notifications,self.autostart):form.addRow('',w)
        box.addLayout(form)
        box.addLayout(row(None,button('Сохранить настройки',lambda:self.run(self.save),True)))
        layout.addWidget(frame)
        frame,box=card('Обновления приложения')
        box.addWidget(label(f'Установлена версия {__version__}. Проверка и загрузка запускаются вручную.','muted'))
        box.addLayout(row(button('Проверить обновления',self.open_updates,True),None))
        layout.addWidget(frame)
        frame,box=card('Источник данных · только latest.log')
        self.mode=label('','muted')
        self.mode.setWordWrap(True)
        box.addWidget(self.mode)
        self.path=QLineEdit(window.db.setting(f'log_path:{window.ledger.profile}',''))
        self.path.setPlaceholderText('Путь к локальному latest.log')
        box.addLayout(row(self.path,button('Выбрать',lambda:self.run(self.browse_log)),button('Найти',lambda:self.run(self.find_log))))
        self.permission=QCheckBox('У меня есть разрешение администрации FunTime на чтение локального лога')
        self.permission.setChecked(window.db.setting('admin_permission',False))
        box.addWidget(self.permission)
        box.addLayout(row(button('Подключить лог',lambda:self.run(self.connect_log),True),button('Отключить',self.disconnect_log),None,button('Демо-событие',lambda:self.run(window.demo_event))))
        box.addWidget(label('Покупки и продажи FunTime распознаются по подтверждённым примерам.\nВыставление и перевыставление не считаются сделками. Новые форматы\nможно добавить ниже. Подключение требует разрешения администрации.','muted'))
        box.addLayout(row(button('Проверить строку без подключения',lambda:self.run(self.test_log_line)),None))
        layout.addWidget(frame)
        frame,box=card('Шаблоны распознавания')
        self.patterns=table(['Название','Тип','Включён'])
        self.patterns.setMinimumHeight(160)
        box.addWidget(self.patterns)
        box.addLayout(row(button('Создать',lambda:self.run(self.new_pattern)),button('Изменить / проверить',lambda:self.run(self.edit_pattern)),button('Удалить',lambda:self.run(self.delete_pattern)),None))
        layout.addWidget(frame)
        frame,box=card('Профили и резервные копии')
        box.addWidget(label('Каждая анархия имеет отдельные операции, склад, рецепты и остаток опыта.','muted'))
        box.addLayout(row(button('Новый профиль',lambda:self.run(self.new_profile)),button('Копия SQLite',lambda:self.run(self.backup)),button('Экспорт JSON',lambda:self.run(self.export_data)),button('Импорт JSON',lambda:self.run(self.import_data))))
        self.data_path=label(str(window.db.path),'muted')
        self.data_path.setTextInteractionFlags(self.data_path.textInteractionFlags() | __import__('PySide6.QtCore',fromlist=['Qt']).Qt.TextSelectableByMouse)
        self.data_path.setWordWrap(True)
        box.addWidget(self.data_path)
        box.addWidget(label('Перед первым запуском в каждый день автоматически создаётся копия базы.\nИмпорт создаёт новый профиль. Существующие данные не заменяются.','muted'))
        reset=button('Сбросить текущий профиль…',lambda:self.run(self.reset))
        reset.setObjectName('danger')
        box.addLayout(row(reset,None,label(f'FunTime Finance {__version__} · Local edition','muted')))
        layout.addWidget(frame)
        layout.addStretch()

    def refresh(self):
        db=self.window.db
        self.path.setText(db.setting(f'log_path:{self.ledger.profile}',''))
        demo=db.conn.execute('SELECT demo FROM profiles WHERE id=?',(self.ledger.profile,)).fetchone()[0]
        self.mode.setText('Демонстрационный профиль. Реальные логи отключены.' if demo else ('Ошибка чтения: '+self.window._log_error if self.window._log_error else 'Отслеживание активно: '+str(self.window.tailer.path) if self.window.tailer else 'Ручной учёт. Отслеживание лога отключено.'))
        fill_table(self.patterns,[(p['id'],[p['name'],p['kind'],'Да' if p['enabled'] else 'Нет']) for p in db.rows('SELECT * FROM patterns')])

    def open_updates(self):
        from .updates import UpdateDialog
        dialog=UpdateDialog(self.window)
        try:dialog.exec()
        finally:dialog.deleteLater()

    def save(self):
        db=self.window.db
        if self.autostart.isChecked()!=db.setting('autostart',False):
            set_autostart(self.autostart.isChecked())
            db.set_setting('autostart',self.autostart.isChecked())
        for key,value in [('theme',self.theme.currentData()),('number_format',self.numbers.currentData()),('tray',self.tray.isChecked()),('notifications',self.notifications.isChecked())]:db.set_setting(key,value)
        self.window.apply_theme()
        self.window.changed('Настройки сохранены')

    def browse_log(self):
        path,_=QFileDialog.getOpenFileName(self,'Выберите latest.log','','latest.log (latest.log)')
        if path:self.path.setText(path)

    def find_log(self):
        paths=discover_logs()
        if not paths:raise ValueError('Файл не найден. Выберите latest.log вручную')
        path,ok=QInputDialog.getItem(self,'Найденные логи','Локальный файл',paths,0,False)
        if ok:self.path.setText(path)

    def connect_log(self):
        if not self.permission.isChecked():raise ValueError('Подключение доступно только после разрешения администрации FunTime')
        if self.window.db.conn.execute('SELECT demo FROM profiles WHERE id=?',(self.ledger.profile,)).fetchone()[0]:
            raise ValueError('Создайте или выберите рабочий профиль. Демо изолировано от реального учёта')
        path=Path(self.path.text())
        if not path.is_file() or path.name.lower()!='latest.log':raise ValueError('Выберите существующий локальный файл latest.log')
        if not self.window.db.rows('SELECT * FROM patterns WHERE enabled=1'):
            raise ValueError('Сначала создайте и включите проверенный шаблон распознавания')
        self.window.db.set_setting('admin_permission',True)
        self.window.db.set_setting(f'log_path:{self.ledger.profile}',str(path.resolve()))
        self.window.connect_log(path)
        self.refresh()
        self.window.toast('Лог подключён. Ожидание новых строк')

    def disconnect_log(self):
        self.window.disconnect_log()
        self.window.toast('Отслеживание отключено')
        self.refresh()

    def new_pattern(self):
        if PatternDialog(self.window.db,parent=self).exec():self.refresh()

    def test_log_line(self):
        text,ok=QInputDialog.getMultiLineText(self,'Проверка распознавания','Вставьте одну строку из чата latest.log.\nФайлы не открываются, операция не сохраняется:')
        if not ok or not text.strip():return
        parsed=parse_line(text.strip(),self.window.db.rows('SELECT * FROM patterns WHERE enabled=1'))
        if parsed is None:
            QMessageBox.information(self,'Распознавание','Сделка не обнаружена. Выставление и перевыставление товара не учитываются. Для другого формата добавьте шаблон.')
            return
        kind='Покупка' if parsed['kind']=='purchase' else 'Продажа'
        QMessageBox.information(self,'Распознано без сохранения',f'{kind}\nПредмет: {parsed["item_name"]}\nКоличество: {parsed["qty"] or "неизвестно"}\nОбщая сумма: {fmt(parsed["amount"])}\nСодержимое: {"нужно уточнить" if parsed["unresolved"] else "известно"}')

    def edit_pattern(self):
        key=selected(self.patterns)
        if key is None:raise ValueError('Выберите шаблон')
        pattern=self.window.db.rows('SELECT * FROM patterns WHERE id=?',(key,))[0]
        if PatternDialog(self.window.db,pattern,self).exec():self.refresh()

    def delete_pattern(self):
        key=selected(self.patterns)
        if key is None:raise ValueError('Выберите шаблон')
        if QMessageBox.question(self,'Шаблон','Удалить шаблон?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            with self.window.db.conn:self.window.db.conn.execute('DELETE FROM patterns WHERE id=?',(key,))
            self.refresh()

    def new_profile(self):
        name,ok=QInputDialog.getText(self,'Новый профиль','Название анархии / профиля')
        if not ok:return
        if not name.strip():raise ValueError('Введите название')
        with self.window.db.conn:
            key=self.window.db.conn.execute('INSERT INTO profiles(name) VALUES(?)',(name.strip(),)).lastrowid
        self.window.reload_profiles(key)
        self.window.changed('Рабочий профиль создан')

    def backup(self):
        path=self.window.save_file('Резервная копия',f'finance-{datetime.now():%Y%m%d-%H%M%S}.db','SQLite (*.db)')
        if path:self.window.db.backup(path);self.window.toast('Резервная копия создана')

    def export_data(self):
        path=self.window.save_file('Экспорт профиля',f'funtime-{datetime.now():%Y%m%d-%H%M%S}.json','JSON (*.json)')
        if path:self.ledger.export_data(path);self.window.toast('Профиль экспортирован')

    def import_data(self):
        path,_=QFileDialog.getOpenFileName(self,'Импорт профиля','','JSON (*.json)')
        if not path:return
        name,ok=QInputDialog.getText(self,'Импорт в новый профиль','Название нового профиля')
        if not ok:return
        if not name.strip():raise ValueError('Введите название')
        key=self.ledger.import_data(path,name.strip())
        self.window.reload_profiles(key)
        self.window.changed('Данные импортированы в новый профиль')

    def reset(self):
        value,ok=QInputDialog.getText(self,'Сброс профиля','Все операции, рецепты, ресурсы и опыт текущего профиля будут удалены.\nДля подтверждения введите СБРОС')
        if not ok or value!='СБРОС':return
        backup=self.window.db.path.parent/f'before-reset-{datetime.now():%Y%m%d-%H%M%S-%f}.db'
        self.window.db.backup(backup)
        self.window.disconnect_log()
        with self.window.db.transaction() as c:
            for name in ('stock','events','recipes','items','log_cursors'):
                c.execute(f'DELETE FROM {name} WHERE profile=?',(self.ledger.profile,))
            c.execute('DELETE FROM settings WHERE key=?',(f'xp:{self.ledger.profile}',))
        self.window.changed('Профиль очищен. Резервная копия сохранена')
