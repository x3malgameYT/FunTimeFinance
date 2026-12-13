"""Manual, cancellable release checks and downloads outside the GUI thread."""
from datetime import datetime
from PySide6.QtCore import QThread,Signal,QTimer,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog,QVBoxLayout,QPlainTextEdit,QProgressBar,QMessageBox
from .widgets import label,button,row
from .. import __version__
from ..updates import (check_latest,download_and_prepare,launch_installed,
                       RELEASES_URL,UpdateCancelled)

class UpdateJob(QThread):
    succeeded=Signal(object)
    failed=Signal(str)
    progress=Signal(int)

    def __init__(self,release=None,data_dir=None,parent=None):
        super().__init__(parent)
        self.release=release
        self.data_dir=data_dir

    def run(self):
        try:
            if self.release is None:
                result=check_latest(__version__)
                if self.isInterruptionRequested():raise UpdateCancelled('Проверка отменена')
            else:
                result=download_and_prepare(self.release,self.data_dir,self.progress.emit,self.isInterruptionRequested)
            self.succeeded.emit(result)
        except Exception as exc:self.failed.emit(str(exc))

class UpdateDialog(QDialog):
    def __init__(self,window):
        super().__init__(window)
        self.window=window
        self._worker=None
        self._closing=False
        self._release=None
        self._installed=None
        self.setWindowTitle('Обновления FunTime Finance')
        self.resize(600,470)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(24,24,24,24)
        layout.setSpacing(16)
        layout.addWidget(label('Обновления приложения','section'))
        layout.addWidget(label(f'Текущая версия: {__version__}','muted'))
        self.status=label('Проверка выполняется только по нажатию кнопки.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.notes=QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setPlaceholderText('Описание новой версии появится после проверки.')
        layout.addWidget(self.notes,1)
        self.bar=QProgressBar()
        self.bar.setRange(0,100)
        self.bar.hide()
        layout.addWidget(self.bar)
        layout.addWidget(label('Загрузка — только из GitHub Releases проекта. Проверяется SHA-256.\nБаза и настройки сохраняются отдельно; перед перезапуском создаётся копия.','muted'))
        self.check_button=button('Проверить',self.check)
        self.install_button=button('Скачать обновление',self.install,True)
        self.install_button.setEnabled(False)
        self.close_button=button('Закрыть',self.reject)
        layout.addLayout(row(self.check_button,self.install_button,self.close_button))
        layout.addWidget(button('Открыть страницу релизов',lambda:QDesktopServices.openUrl(QUrl(RELEASES_URL))))

    def _start(self,job):
        self._worker=job
        self.check_button.setEnabled(False)
        self.install_button.setEnabled(False)
        self.close_button.setText('Отменить')
        job.progress.connect(self.bar.setValue)
        job.failed.connect(self._failed)
        job.succeeded.connect(self._result)
        job.finished.connect(self._finished)
        job.finished.connect(job.deleteLater)
        job.start()

    def check(self):
        if self._worker is not None:return
        self._release=None
        self._installed=None
        self.notes.clear()
        self.install_button.setText('Скачать обновление')
        self.status.setText('Проверка последнего стабильного релиза на GitHub…')
        self.bar.setRange(0,0)
        self.bar.show()
        self._start(UpdateJob(parent=self))

    def _result(self,result):
        if self._closing:return
        if self._worker.release is None:
            self._release=result
            if result is None:
                self.status.setText('Установлена последняя опубликованная версия.')
            else:
                self.status.setText(f'Доступна версия {result.version}. Загрузка: {result.size/1024/1024:.1f} МБ.')
                self.notes.setPlainText(result.notes or 'Описание релиза не указано.')
        else:
            self._installed=result
            self.status.setText(f'Версия {result.version} скачана и проверена. Можно установить и перезапустить приложение.')
            self.install_button.setText('Установить и перезапустить')

    def _failed(self,message):
        if not self._closing:self.status.setText(message)

    def _finished(self):
        self._worker=None
        self.bar.hide()
        self.check_button.setEnabled(True)
        self.install_button.setEnabled(self._release is not None)
        self.close_button.setText('Закрыть')
        if self._closing:QDialog.reject(self)
        if self.window._exit_requested:QTimer.singleShot(0,self.window.exit)

    def install(self):
        if self._worker is not None or self._release is None:return
        if self._installed is None:
            self.status.setText('Загрузка и проверка обновления…')
            self.bar.setRange(0,100)
            self.bar.setValue(0)
            self.bar.show()
            self._start(UpdateJob(self._release,self.window.db.path.parent,self))
            return
        import sys
        if not getattr(sys,'frozen',False):
            self.status.setText('Автоматический перезапуск доступен в готовой сборке. В режиме разработки обновите исходники через Git.')
            return
        if QMessageBox.question(self,'Установить обновление',f'Установить версию {self._installed.version} и перезапустить приложение?\nБаза и настройки будут сохранены. Перед обновлением создаётся резервная копия.',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        try:
            backup_dir=self.window.db.path.parent/'backups'
            backup_dir.mkdir(exist_ok=True)
            backup=backup_dir/f'before-update-{self._installed.version}-{datetime.now():%Y%m%d-%H%M%S-%f}.db'
            self.window.db.backup(backup)
            resume=str(self.window.tailer.path) if self.window.tailer is not None else None
            launch_installed(self._installed,self.window.db.path.parent,resume)
        except Exception as exc:
            self.status.setText(f'Установка не запущена: {exc}')
            return
        QDialog.accept(self)
        self.window.exit()

    def reject(self):
        if self._worker is not None:
            self._closing=True
            self._worker.requestInterruption()
            self.status.setText('Отмена операции…')
            return
        super().reject()

    def closeEvent(self,event):
        if self._worker is not None:
            self.reject()
            event.ignore()
        else:super().closeEvent(event)
