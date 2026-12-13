import json
from datetime import datetime
from PySide6.QtCore import Qt,QDateTime,QEvent
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLineEdit,QCheckBox,QDateTimeEdit,
    QDialogButtonBox,QPlainTextEdit,QLabel,QMessageBox,QTableWidgetItem,QHBoxLayout,QTabWidget,QWidget)
from .widgets import label,button,row,spin,combo,item_combo,table,fill_table,selected
from ..engine import KINDS
from ..money import decimal,fmt,positive_int
from ..logs import validate_pattern,parse_line

class FormDialog(QDialog):
    def __init__(self,title,parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(520)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(24,24,24,24)
        self.layout.setSpacing(16)
        self.layout.addWidget(label(title,'section'))
        self.form = QFormLayout()
        self.form.setSpacing(12)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.layout.addLayout(self.form)
        self.error = label('')
        self.error.setStyleSheet('color:#F87171')
        self.error.setWordWrap(True)
        self.layout.addWidget(self.error)

    def buttons(self,callback=None):
        box = QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Save).setText('Сохранить')
        box.button(QDialogButtonBox.Cancel).setText('Отмена')
        box.accepted.connect(lambda:self.attempt(callback or self.accept))
        box.rejected.connect(self.reject)
        self.layout.addWidget(box)
        return box

    def attempt(self,callback):
        try:
            callback()
        except (ValueError,KeyError,TypeError,StopIteration,OverflowError) as exc:
            self.error.setText(str(exc) or 'Проверьте введённые данные')
        except Exception as exc:
            self.error.setText(f'Не удалось сохранить: {exc}')

class ItemDialog(FormDialog):
    def __init__(self,ledger,parent=None):
        super().__init__('Новый ресурс',parent)
        self.name = QLineEdit()
        self.stack = combo([('64 предмета',64),('16 предметов',16),('1 предмет',1)])
        self.form.addRow('Название',self.name)
        self.form.addRow('Размер стака',self.stack)
        self.result_id = None
        def save():
            self.result_id = ledger.item(self.name.text(),self.stack.currentData())
            self.accept()
        self.buttons(save)

class OperationDialog(FormDialog):
    def __init__(self,ledger,event=None,parent=None,default_kind=None,default_item=None):
        super().__init__('Изменить операцию' if event else 'Новая операция',parent)
        self.ledger,self.event = ledger,event
        self.kind = combo([(v,k) for k,v in KINDS.items() if k not in ('production','xp_buy')])
        self.item = item_combo(ledger,default_item)
        self.qty = spin()
        self.amount = QLineEdit('0')
        self.date = QDateTimeEdit(QDateTime.currentDateTime())
        self.date.setDisplayFormat('dd.MM.yyyy HH:mm:ss')
        self.date.setCalendarPopup(True)
        self.comment = QLineEdit()
        self.pending = QCheckBox('Неизвестное содержимое / количество')
        self.category = QLineEdit('Прочее')
        self.form.addRow('Тип',self.kind)
        self.form.addRow('Предмет',self.item)
        self.form.addRow('Количество / новый остаток',self.qty)
        self.qty.setMinimum(0)
        self.form.addRow('Общая сумма / стоимость остатка',self.amount)
        self.form.addRow('Дата и время',self.date)
        self.form.addRow('Категория расходов',self.category)
        self.form.addRow('Комментарий',self.comment)
        self.form.addRow('',self.pending)
        note = label('Инвентаризация задаёт новый остаток и его стоимость без движения денег.\nСобственная ферма добавляет ресурсы с нулевой себестоимостью.\nИзменение старой записи пересчитает зависимые операции.','muted')
        note.setWordWrap(True)
        self.layout.addWidget(note)
        if default_kind:
            self.kind.setCurrentIndex(self.kind.findData(default_kind))
        if event:
            p = event['payload']
            if p.get('lines'):
                raise ValueError('Смешанную операцию уточняйте кнопкой «Содержимое»')
            self.kind.setCurrentIndex(self.kind.findData(event['kind']))
            self.item.setCurrentIndex(self.item.findData(p.get('item')))
            self.qty.setValue(p.get('qty') or 0)
            self.amount.setText(str(event['amount']))
            self.date.setDateTime(QDateTime.fromString(event['occurred'],'yyyy-MM-ddTHH:mm:ss'))
            self.comment.setText(event['comment'])
            self.pending.setChecked(p.get('unresolved',False))
            self.category.setText(p.get('category','Прочее'))
        self.kind.currentIndexChanged.connect(self.update_fields)
        self.pending.toggled.connect(self.update_fields)
        self.update_fields()
        self.buttons(self.save)

    def update_fields(self):
        k = self.kind.currentData()
        has_item = k in ('purchase','sale','farm','adjust')
        self.pending.setEnabled(k in ('purchase','sale'))
        self.item.setEnabled(has_item)
        self.qty.setEnabled(has_item and not (self.pending.isEnabled() and self.pending.isChecked()))
        self.category.setEnabled(k == 'expense')

    def save(self):
        kind = self.kind.currentData()
        p = {'item':self.item.currentData(),'qty':self.qty.value(),'amount':str(decimal(self.amount.text())),
             'category':self.category.text(),'label':self.category.text() if kind in ('expense','income') else self.item.currentText(),
             'unresolved':self.pending.isChecked() and self.pending.isEnabled()}
        if kind == 'farm':
            p['amount'] = '0'
        date = self.date.dateTime().toString('yyyy-MM-ddTHH:mm:ss')
        if self.event:
            self.ledger.edit(self.event['id'],kind,p,date,self.comment.text())
        else:
            self.ledger.post(kind,p,date,self.comment.text())
        self.accept()

class LinesEditor(QWidget):
    def __init__(self,ledger,lines=None,parent=None):
        super().__init__(parent)
        self.ledger = ledger
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0,0,0,0)
        self.table = table(['Предмет','Количество'])
        self.table.setSortingEnabled(False)
        self.table.setMinimumHeight(150)
        self.layout.addWidget(self.table)
        self.layout.addLayout(row(button('+ Строка',self.add),button('Удалить строку',self.remove),None))
        for line in lines or []:
            self.add(line)

    def add(self,line=None):
        line = line if isinstance(line,dict) else {}
        i = self.table.rowCount()
        self.table.insertRow(i)
        self.table.setCellWidget(i,0,item_combo(self.ledger,line.get('item')))
        self.table.setCellWidget(i,1,spin(line.get('qty',1)))
        for column in (0,1):
            widget=self.table.cellWidget(i,column)
            widget.installEventFilter(self)
            for child in widget.findChildren(QWidget):child.installEventFilter(self)
        self.table.setCurrentCell(i,0)

    def eventFilter(self,obj,event):
        if event.type() in (QEvent.FocusIn,QEvent.MouseButtonPress):
            for i in range(self.table.rowCount()):
                for column in (0,1):
                    widget=self.table.cellWidget(i,column)
                    if widget is obj or widget.isAncestorOf(obj):
                        self.table.setCurrentCell(i,column)
                        return False
        return super().eventFilter(obj,event)

    def remove(self):
        i = self.table.currentRow()
        if i >= 0:
            self.table.removeRow(i)

    def values(self):
        lines = []
        for i in range(self.table.rowCount()):
            item = self.table.cellWidget(i,0).currentData()
            qty = self.table.cellWidget(i,1).value()
            if item is None:
                raise ValueError('Сначала добавьте ресурсы на складе')
            existing = next((r for r in lines if r['item'] == item),None)
            if existing:
                existing['qty'] += qty
            else:
                lines.append(dict(item=item,qty=qty))
        if not lines:
            raise ValueError('Добавьте содержимое')
        return lines

class ResolveDialog(FormDialog):
    def __init__(self,ledger,event,parent=None):
        super().__init__('Уточнить содержимое шалкера',parent)
        self.resize(590,560)
        self.ledger,self.event = ledger,event
        self.layout.insertWidget(1,label(f'{KINDS[event["kind"]]} на {fmt(event["amount"])} монет','muted'))
        self.lines = LinesEditor(ledger,event['payload'].get('lines'))
        if not self.lines.table.rowCount():
            self.lines.add()
        self.layout.addWidget(self.lines)
        quick = combo([(name,name) for name in ['Сахар','Светопыль','Огненные стержни','Огненный порошок','Адский нарост','Бутылочки опыта','Стеклянные бутылочки','Зелья','Другой предмет']])
        def choose():
            name = quick.currentData()
            if name == 'Другой предмет':
                dlg = ItemDialog(ledger,self)
                if not dlg.exec():
                    return
                item = dlg.result_id
            else:
                item = ledger.item(name,1 if name == 'Зелья' else 64)
            index = self.lines.table.currentRow()
            if index < 0:
                index = 0
            self.lines.table.setCellWidget(index,0,item_combo(ledger,item))
        def full():
            index = max(0,self.lines.table.currentRow())
            if not self.lines.table.rowCount():
                self.lines.add()
            item = self.lines.table.cellWidget(index,0).currentData()
            stack = next(r['stack'] for r in ledger.items() if r['id'] == item)
            self.lines.table.cellWidget(index,1).setValue(27*stack)
        self.layout.addLayout(row(quick,button('Выбрать',choose)))
        self.layout.addLayout(row(button('Полный шалкер',full),None,button('Пропустить',self.reject)))
        note = label('Смешанное содержимое: добавьте несколько строк. Общая стоимость\nраспределяется пропорционально количеству предметов.','muted')
        note.setWordWrap(True)
        self.layout.addWidget(note)
        self.buttons(self.save)

    def save(self):
        self.ledger.resolve(self.event['id'],self.lines.values())
        self.accept()

class RecipeDialog(FormDialog):
    def __init__(self,ledger,recipe=None,parent=None,copy=False):
        super().__init__('Рецепт производства',parent)
        self.resize(650,720)
        self.ledger,self.recipe = ledger,recipe
        self.copy = copy
        p = recipe['payload'] if recipe else {}
        self.name = QLineEdit((recipe['name'] + (' · копия' if copy else '')) if recipe else '')
        self.item = item_combo(ledger,p.get('item'))
        self.qty = spin(p.get('qty',3))
        self.xp = QLineEdit(str(p.get('xp',0)))
        self.extra = QLineEdit(str(p.get('extra',0)))
        self.price = QLineEdit(str(p.get('price',0)))
        for title,w in [('Название',self.name),('Продукция',self.item),('Выход за партию',self.qty),('Фактический опыт за партию',self.xp),('Дополнительные расходы',self.extra),('Цена продажи за предмет',self.price)]:
            self.form.addRow(title,w)
        self.layout.addWidget(label('Ингредиенты и топливо на одну партию','muted'))
        self.lines = LinesEditor(ledger,p.get('ingredients'))
        self.layout.addWidget(self.lines)
        note = label('Для нескольких этапов создайте отдельные рецепты. Продукция\nпредыдущего этапа становится ингредиентом следующего.\nУровни Minecraft не переводятся в опыт автоматически.','muted')
        self.layout.addWidget(note)
        self.buttons(self.save)

    def save(self):
        p = dict(item=self.item.currentData(),qty=self.qty.value(),xp=self.xp.text(),extra=self.extra.text(),price=self.price.text(),ingredients=self.lines.values())
        self.ledger.save_recipe(self.name.text(),p,self.recipe['id'] if self.recipe and not self.copy else None)
        self.accept()

class XPDialog(FormDialog):
    def __init__(self,ledger,parent=None):
        super().__init__('Закупка бутылочек опыта',parent)
        self.bottles = spin(64)
        self.amount = QLineEdit('4000000')
        self.points = QLineEdit('315')
        self.form.addRow('Количество бутылочек',self.bottles)
        self.form.addRow('Стоимость всей закупки',self.amount)
        self.form.addRow('Фактических единиц опыта в бутылочке',self.points)
        note = label('315 — пример количества XP для достижения 15 уровня с нуля\nв стандартной механике. Для FunTime укажите фактическое значение.\nЕдиница учёта должна быть одинаковой во всех партиях.','muted')
        note.setWordWrap(True)
        self.layout.addWidget(note)
        def save():
            ledger.post('xp_buy',dict(bottles=self.bottles.value(),amount=self.amount.text(),points=self.points.text(),label='Бутылочки опыта'))
            self.accept()
        self.buttons(save)

class PatternDialog(FormDialog):
    def __init__(self,db,pattern=None,parent=None):
        super().__init__('Шаблон распознавания',parent)
        self.resize(720,580)
        self.db,self.pattern = db,pattern
        self.name = QLineEdit(pattern['name'] if pattern else '')
        self.kind = combo([('Покупка','purchase'),('Продажа','sale'),('Демо: BUY/SELL','auto')])
        self.expression = QPlainTextEdit(pattern['expression'] if pattern else r'ПРИМЕР (?P<item>.+?) x(?P<qty>\d+) = (?P<amount>[\d ]+)')
        self.expression.setMaximumHeight(110)
        self.enabled = QCheckBox('Использовать шаблон')
        if pattern:
            self.kind.setCurrentIndex(self.kind.findData(pattern['kind']))
            self.enabled.setChecked(bool(pattern['enabled']))
        self.form.addRow('Название',self.name)
        self.form.addRow('Тип',self.kind)
        self.form.addRow('',self.enabled)
        self.layout.addWidget(label('Python regex: группы item, amount; необязательные qty и date (ISO).','muted'))
        self.layout.addWidget(self.expression)
        self.sample = QLineEdit()
        self.sample.setPlaceholderText('Вставьте строку лога для проверки')
        self.layout.addWidget(self.sample)
        self.result_label = label('')
        self.result_label.setWordWrap(True)
        self.layout.addLayout(row(button('Проверить',lambda:self.attempt(self.test)),None))
        self.layout.addWidget(self.result_label)
        self.layout.addWidget(label('Готовые правила FunTime основаны на присланных строках лога.\nДля других сообщений используйте проверенные строки и простые выражения.','muted'))
        self.buttons(self.save)

    def test(self):
        pattern = dict(expression=self.expression.toPlainText(),kind=self.kind.currentData(),enabled=True)
        result = parse_line(self.sample.text(),[pattern])
        self.result_label.setText(json.dumps(result,ensure_ascii=False,indent=2) if result else 'Совпадение не найдено')

    def save(self):
        validate_pattern(self.expression.toPlainText())
        if not self.name.text().strip():
            raise ValueError('Введите название шаблона')
        values = (self.name.text(),self.expression.toPlainText(),self.kind.currentData(),int(self.enabled.isChecked()))
        with self.db.conn:
            if self.pattern:
                self.db.conn.execute('UPDATE patterns SET name=?,expression=?,kind=?,enabled=? WHERE id=?',values+(self.pattern['id'],))
            else:
                self.db.conn.execute('INSERT INTO patterns(name,expression,kind,enabled) VALUES(?,?,?,?)',values)
        self.accept()
