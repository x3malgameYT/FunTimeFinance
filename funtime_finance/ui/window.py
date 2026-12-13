import logging
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import Qt,QTimer,QPropertyAnimation,QEasingCurve,Signal,QThread
from PySide6.QtGui import QIcon,QAction,QCloseEvent
from PySide6.QtWidgets import (QMainWindow,QWidget,QHBoxLayout,QVBoxLayout,QStackedWidget,QLabel,
    QSystemTrayIcon,QMenu,QFileDialog,QMessageBox,QFrame,QPushButton,QApplication,QGraphicsOpacityEffect,QScrollArea,QLayout)
from .theme import stylesheet,icon,ASSETS
from .widgets import label,button,row,combo,spin,NavigationButton
from .pages import Dashboard,Operations,Inventory,Production,Recipes,Analytics
from .settings import Settings
from .dialogs import ResolveDialog,OperationDialog
from ..engine import Ledger
from ..logs import LogTailer,parse_line,DEMO_PATTERN
from ..money import fmt
from .. import __version__

class ShulkerPopup(QFrame):
    openRequested=Signal(int)
    def __init__(self,event,ledger,parent=None):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName('card')
        self.setStyleSheet(stylesheet(False))
        self.setFixedWidth(390)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,18)
        layout.addWidget(label('НУЖНО УТОЧНЕНИЕ','eyebrow'))
        kind='Куплен' if event['kind']=='purchase' else 'Продан'
        layout.addWidget(label(f'{kind} шалкер за {fmt(event["amount"])}','section'))
        layout.addWidget(label('Укажите содержимое для точного учёта.','muted'))
        self.quick=combo([(n,n) for n in ['Сахар','Светопыль','Огненные стержни','Огненный порошок','Адский нарост','Бутылочки опыта','Стеклянные бутылочки','Зелья','Другой предмет']])
        self.qty=spin(1728)
        layout.addWidget(self.quick)
        layout.addLayout(row(label('Количество','muted'),self.qty))
        def full():
            name=self.quick.currentText()
            known=next((r for r in ledger.items() if r['name']==name),None)
            self.qty.setValue(27*(known['stack'] if known else 1 if name=='Зелья' else 64))
        def save():
            if self.quick.currentText()=='Другой предмет':
                self.openRequested.emit(event['id'])
                return
            try:
                name=self.quick.currentText()
                item=ledger.item(name,1 if name=='Зелья' else 64)
                ledger.resolve(event['id'],[dict(item=item,qty=self.qty.value())])
                if parent:parent.changed('Содержимое сохранено')
                self.close()
            except Exception as exc:
                self.error.setText(str(exc))
        layout.addLayout(row(button('Полный шалкер',full),button('Смешанный…',lambda:self.openRequested.emit(event['id']))))
        layout.addLayout(row(button('Сохранить',save,True),button('Пропустить',self.close)))
        self.error=label('')
        self.error.setWordWrap(True)
        self.error.setStyleSheet('color:#F87171')
        layout.addWidget(self.error)
        self.adjustSize()
        screen=QApplication.primaryScreen().availableGeometry()
        self.move(screen.right()-self.width()-20,screen.bottom()-self.height()-20)
        QTimer.singleShot(20000,self.close)

class MainWindow(QMainWindow):
    def __init__(self,db):
        super().__init__()
        self.db=db
        self.ledger=Ledger(db,1)
        self.tailer=None
        self._log_error=None
        self._navigation_index=None
        self.animation=None
        self.popup=None
        self.exiting=False
        self._exit_requested=False
        self.setWindowTitle('FunTime Finance')
        self.setWindowIcon(QIcon(str(ASSETS/'logo.svg')))
        self.resize(1480,1000)
        self.setMinimumSize(1140,790)
        root=QWidget()
        self.setCentralWidget(root)
        outer=QHBoxLayout(root)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        sidebar=QWidget()
        sidebar.setObjectName('sidebar')
        sidebar.setFixedWidth(225)
        side=QVBoxLayout(sidebar)
        side.setContentsMargins(16,25,16,18)
        side.setSpacing(7)
        logo=QLabel()
        logo.setPixmap(QIcon(str(ASSETS/'logo.svg')).pixmap(38,38))
        brand=QVBoxLayout()
        brand.addWidget(label('FunTime','brand'))
        brand.addWidget(label('FINANCE','eyebrow'))
        brandrow=QHBoxLayout()
        brandrow.addWidget(logo)
        brandrow.addLayout(brand)
        brandrow.addStretch()
        side.addLayout(brandrow)
        side.addSpacing(25)
        side.addWidget(label('ПРОСТРАНСТВО','eyebrow'))
        self.profile=combo([])
        side.addWidget(self.profile)
        side.addSpacing(22)
        side.addWidget(label('УПРАВЛЕНИЕ','eyebrow'))
        self.nav=[]
        titles=['Главная','Операции','Склад','Производство','Рецепты','Аналитика','Настройки']
        icons=['home','operations','stock','production','recipes','analytics','settings']
        for index,(title,name) in enumerate(zip(titles,icons)):
            b=NavigationButton(title,name,lambda checked=False,i=index:self.navigate(i))
            side.addWidget(b)
            self.nav.append(b)
        side.addStretch()
        self.profile_badge=label('ДЕМО-РЕЖИМ','badge')
        side.addWidget(self.profile_badge)
        side.addSpacing(10)
        side.addWidget(label('●  Локальное хранилище','muted'))
        side.addWidget(label(f'Версия {__version__}','eyebrow'))
        outer.addWidget(sidebar)
        content=QVBoxLayout()
        content.setContentsMargins(0,0,0,0)
        content.setSpacing(0)
        top=QWidget()
        top.setFixedHeight(53)
        top_layout=QHBoxLayout(top)
        top_layout.setContentsMargins(28,0,28,0)
        self.breadcrumb=label('Пространство  /  Главная','muted')
        top_layout.addWidget(self.breadcrumb)
        top_layout.addStretch()
        self.pending_button=button('Неразобранные: 0',self.pending)
        top_layout.addWidget(self.pending_button)
        self.log_status=label('●  Лог отключён')
        top_layout.addWidget(self.log_status)
        content.addWidget(top)
        self.stack=QStackedWidget()
        self.pages=[Dashboard(self),Operations(self),Inventory(self),Production(self),Recipes(self),Analytics(self),Settings(self)]
        for p in self.pages:
            p.layout.setSizeConstraint(QLayout.SetMinimumSize)
            scroll=QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(p)
            self.stack.addWidget(scroll)
        content.addWidget(self.stack,1)
        self.notice=label('')
        self.notice.setContentsMargins(28,8,28,10)
        self.notice.setStyleSheet('color:#34D399;background:rgba(52,211,153,16);')
        self.notice.hide()
        content.addWidget(self.notice)
        outer.addLayout(content,1)
        self.tray=QSystemTrayIcon(self.windowIcon(),self)
        self.tray.setToolTip('FunTime Finance')
        menu=QMenu()
        menu.addAction('Открыть FunTime Finance',self.restore)
        menu.addAction('Неразобранные операции',self.pending)
        menu.addSeparator()
        menu.addAction('Выйти',self.exit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason:self.restore() if reason==QSystemTrayIcon.DoubleClick else None)
        self.tray.messageClicked.connect(self.pending)
        if QSystemTrayIcon.isSystemTrayAvailable():self.tray.show()
        self.timer=QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.profile.currentIndexChanged.connect(self.switch_profile)
        self.reload_profiles(db.setting('current_profile',1))
        self.apply_theme()
        self.navigate(0)

    def reload_profiles(self,current=None):
        self.profile.blockSignals(True)
        self.profile.clear()
        for p in self.db.rows('SELECT * FROM profiles ORDER BY id'):self.profile.addItem(p['name'],p['id'])
        self.profile.setCurrentIndex(max(0,self.profile.findData(current or self.ledger.profile)))
        self.profile.blockSignals(False)
        self.switch_profile()

    def switch_profile(self,*args):
        key=self.profile.currentData()
        if key is None:return
        self.tailer=None
        self._log_error=None
        if self.popup:self.popup.close();self.popup=None
        self.ledger=Ledger(self.db,key)
        self.db.set_setting('current_profile',key)
        demo=self.db.conn.execute('SELECT demo FROM profiles WHERE id=?',(key,)).fetchone()[0]
        self.profile_badge.setText('ДЕМО-РЕЖИМ' if demo else 'ЛОКАЛЬНЫЙ ПРОФИЛЬ')
        self.pages[self.stack.currentIndex()].refresh()
        self.update_pending()
        self.update_log_status()

    def navigate(self,index):
        if self._navigation_index==index:return
        previous=self._navigation_index
        self._navigation_index=index
        if self.animation is not None:
            self.animation.stop()
            self.animation.deleteLater()
            self.animation=None
        self.stack.setGraphicsEffect(None)
        self.stack.setCurrentIndex(index)
        for i,b in enumerate(self.nav):b.setChecked(i==index)
        self.breadcrumb.setText('Пространство  /  '+self.nav[index].text())
        self.pages[index].refresh()
        if previous is None or not self.isVisible():return
        effect=QGraphicsOpacityEffect(self.stack)
        effect.setOpacity(.88)
        self.stack.setGraphicsEffect(effect)
        self.animation=QPropertyAnimation(effect,b'opacity',self)
        self.animation.setDuration(190)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.setStartValue(0.88)
        self.animation.setEndValue(1)
        def finish():
            if self.stack.graphicsEffect() is effect:self.stack.setGraphicsEffect(None)
        self.animation.finished.connect(finish)
        self.animation.start()

    def apply_theme(self):
        light=self.db.setting('theme','dark')=='light'
        QApplication.instance().setStyleSheet(stylesheet(light))
        for nav in self.nav:nav.set_light(light)
        background='#FFFFFF' if self.db.setting('theme','dark')=='light' else '#191D26'
        for page in self.pages:
            if hasattr(page,'chart'):page.chart.setBackground(background)
            if hasattr(page,'price_chart'):page.price_chart.setBackground(background)
        self.update_log_status()

    def update_log_status(self):
        demo=self.db.conn.execute('SELECT demo FROM profiles WHERE id=?',(self.ledger.profile,)).fetchone()[0]
        if self._log_error:
            text,color,tooltip='●  Ошибка лога','#F87171',self._log_error
        elif self.tailer is not None:
            text,color,tooltip='●  Лог активен','#34D399',f'Чтение новых строк раз в секунду: {self.tailer.path}\nСтатус относится к файлу, а не к подключению к серверу.'
        elif demo:
            text,color,tooltip='●  Демо-режим','#A5B4FC','Демонстрационные данные. Реальный лог не подключён.'
        else:
            text,color,tooltip='●  Лог отключён','#9299A8','Подключите latest.log в настройках для автоматического учёта.\nВсе данные хранятся локально; интернет приложению не требуется.'
        self.log_status.setText(text)
        self.log_status.setStyleSheet(f'color:{color};font-weight:500;')
        self.log_status.setToolTip(tooltip)

    def disconnect_log(self,error=None):
        self.tailer=None
        self._log_error=error
        self.update_log_status()
        if self.stack.currentIndex()==6:self.pages[6].refresh()

    def run(self,callback):
        try:callback()
        except Exception as exc:
            logging.exception('UI action failed')
            QMessageBox.warning(self,'Не удалось выполнить действие',str(exc))

    def changed(self,message=None):
        self.pages[self.stack.currentIndex()].refresh()
        self.update_pending()
        if message:self.toast(message)

    def update_pending(self):
        count=self.db.conn.execute("SELECT COUNT(*) FROM events WHERE profile=? AND status='pending'",(self.ledger.profile,)).fetchone()[0]
        self.pending_button.setText(f'Неразобранные: {count}')

    def toast(self,message):
        self.notice.setText(message)
        self.notice.show()
        QTimer.singleShot(6500,self.notice.hide)

    def restore(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def pending(self):
        self.restore()
        self.pages[1].search.clear()
        self.pages[1].kind.setCurrentIndex(0)
        self.pages[1].status.setCurrentIndex(self.pages[1].status.findData('pending'))
        self.navigate(1)

    def open_event(self,key):
        if key is None:raise ValueError('Выберите операцию')
        event=next(e for e in self.ledger.events() if e['id']==key)
        if event['kind']=='production':
            QMessageBox.information(self,'Партия производства',f'Себестоимость партии: {fmt(event["cost"])}\nКоличество: {event["payload"]["qty"]}\nДля отмены используйте «Удалить / отменить» в операциях.')
            return
        if event['kind']=='xp_buy':
            QMessageBox.information(self,'Закупка опыта',f'Бутылочек: {event["payload"]["bottles"]}\nОпыт в бутылочке: {event["payload"]["points"]}\nСтоимость: {fmt(event["amount"])}\nДля исправления удалите запись и зарегистрируйте новую закупку.')
            return
        dialog=ResolveDialog(self.ledger,event,self) if event['status']=='pending' or event['payload'].get('lines') else OperationDialog(self.ledger,event,self)
        if dialog.exec():self.changed('Операция сохранена')

    def notify(self,key):
        event=next(e for e in self.ledger.events() if e['id']==key)
        if event['status']!='pending' or not self.db.setting('notifications',True):return
        text=f'{"Куплен" if event["kind"]=="purchase" else "Продан"} шалкер за {fmt(event["amount"])}. Укажите содержимое.'
        if self.tray.isVisible():self.tray.showMessage('FunTime Finance · уточнение',text,QSystemTrayIcon.Information,10000)
        if self.popup:self.popup.close()
        self.popup=ShulkerPopup(event,self.ledger,self)
        self.popup.openRequested.connect(self.resolve_notification)
        self.popup.show()

    def resolve_notification(self,key):
        if self.popup:self.popup.close()
        self.restore()  # User explicitly clicked; only now take focus.
        self.run(lambda:self.open_event(key))

    def connect_log(self,path):
        if not self.db.setting('admin_permission',False):
            raise ValueError('Подключение доступно только после разрешения администрации FunTime')
        if self.db.conn.execute('SELECT demo FROM profiles WHERE id=?',(self.ledger.profile,)).fetchone()[0]:
            raise ValueError('Реальный лог подключается только к рабочему профилю')
        try:
            tailer=LogTailer(self.ledger,path)
            ids=tailer.poll(self.db.rows('SELECT * FROM patterns WHERE enabled=1'))
        except Exception as exc:
            self.disconnect_log(str(exc))
            raise
        self.tailer=tailer
        self._log_error=None
        self.update_log_status()
        if ids:
            self.changed()
            for key in ids:self.notify(key)

    def poll(self):
        if not self.tailer:return
        try:
            ids=self.tailer.poll(self.db.rows('SELECT * FROM patterns WHERE enabled=1'))
            if ids:
                self.changed()
                for key in ids:self.notify(key)
        except Exception as exc:
            self.disconnect_log(str(exc))
            logging.exception('Log watcher stopped')
            self.toast('Отслеживание остановлено: '+str(exc))

    def demo_event(self):
        demo=self.db.conn.execute('SELECT demo FROM profiles WHERE id=?',(self.ledger.profile,)).fetchone()[0]
        if not demo:raise ValueError('Переключитесь в демонстрационный профиль')
        p=parse_line('[DEMO BUY] Шалкер x1 = 5 000 000',[dict(expression=DEMO_PATTERN,kind='auto')])
        item=self.ledger.item(p.pop('item_name'),1)
        kind,stamp=p.pop('kind'),p.pop('occurred')
        p['item']=item
        key=self.ledger.post(kind,p,stamp,comment='Демо · вымышленный формат')
        self.changed('Демонстрационная покупка обнаружена')
        self.notify(key)

    def save_file(self,title,name,filter):
        path,_=QFileDialog.getSaveFileName(self,title,name,filter)
        return path

    def closeEvent(self,event):
        if not self.exiting and self.db.setting('tray',True) and self.tray.isVisible():
            event.ignore()
            self.hide()
        else:
            if self._cancel_update_jobs():
                event.ignore()
                return
            self.timer.stop()
            if self.popup:self.popup.close()
            self.tray.hide()
            event.accept()

    def exit(self):
        if self._cancel_update_jobs():return
        self.exiting=True
        self.close()
        QApplication.instance().quit()

    def _cancel_update_jobs(self):
        jobs=[job for job in self.findChildren(QThread) if job.isRunning()]
        if not jobs:return False
        self._exit_requested=True
        for job in jobs:job.requestInterruption()
        self.toast('Завершение операции обновления перед выходом…')
        return True
