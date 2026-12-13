from datetime import datetime,timedelta
from collections import defaultdict
from decimal import Decimal
from PySide6.QtCore import Qt,QDateTime
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLineEdit,QDateTimeEdit,
    QMessageBox,QTabWidget,QFormLayout,QScrollArea,QLabel)
from .widgets import label,button,row,card,Metric,table,fill_table,selected,spin,combo,item_combo
from .dialogs import OperationDialog,ItemDialog,RecipeDialog,ResolveDialog,XPDialog
from .charts import FinanceChart,PriceChart
from ..engine import KINDS
from ..money import fmt,decimal,purchase_calculator,ZERO

STATUS = {'ok':'Учтено','pending':'Уточнить','unknown_cost':'Себестоимость неизвестна'}

class Page(QWidget):
    def __init__(self,window,title,subtitle):
        super().__init__()
        self.setObjectName('page')
        self.window = window
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(28,24,28,24)
        self.layout.setSpacing(20)
        heading = QVBoxLayout()
        heading.setSpacing(5)
        heading.addWidget(label(title,'title'))
        heading.addWidget(label(subtitle,'muted'))
        self.heading = QHBoxLayout()
        self.heading.addLayout(heading)
        self.heading.addStretch()
        self.layout.addLayout(self.heading)

    @property
    def ledger(self):
        return self.window.ledger

    def refresh(self):
        pass

    def run(self,callback):
        self.window.run(callback)

    def money(self,value):
        return fmt(value,self.ledger.db.setting('number_format','full'))

    def operation(self,kind=None,item=None,event=None):
        dialog = OperationDialog(self.ledger,event,self,kind,item)
        if dialog.exec():
            self.window.changed('Операция сохранена')

    def add_item(self):
        if ItemDialog(self.ledger,self).exec():
            self.window.changed('Ресурс добавлен')

def event_rows(events, money=fmt):
    rows=[]
    for e in events:
        qty = e['payload'].get('qty')
        unit = e['amount']/qty if qty else None
        color = '#34D399' if e['kind'] in ('sale','income') else '#F87171' if e['kind'] in ('purchase','expense','xp_buy') else '#9299A8'
        rows.append((e['id'],[(datetime.fromisoformat(e['occurred']).strftime('%d.%m.%y %H:%M'),datetime.fromisoformat(e['occurred']).timestamp(),None),e['item_name'],
            (str(qty) if qty is not None else '—',qty,None),(money(unit),unit,None),(money(e['amount']),e['amount'],color),KINDS[e['kind']],
            (money(e['cost']),e['cost'],None),(money(e['profit']),e['profit'],'#34D399' if e['profit'] is not None and e['profit'] >= 0 else '#F87171' if e['profit'] is not None else None),STATUS[e['status']]]))
    return rows

class Dashboard(Page):
    def __init__(self,window):
        super().__init__(window,'Обзор финансов','Каждая сделка под контролем. Все данные — на вашем устройстве.')
        self.heading.addWidget(button('Добавить операцию',lambda:self.run(self.operation),True,'plus'))
        self.period = combo([(v,i) for i,v in enumerate(['Час','Сегодня','Вчера','Неделя','Месяц','Всё время','Свой период'])])
        self.period.setCurrentIndex(3)
        self.start = QDateTimeEdit(QDateTime.currentDateTime().addDays(-7))
        self.end = QDateTimeEdit(QDateTime.currentDateTime())
        for w in (self.start,self.end):
            w.setDisplayFormat('dd.MM.yy HH:mm')
            w.setCalendarPopup(True)
            w.hide()
            w.dateTimeChanged.connect(self.refresh)
        self.period.currentIndexChanged.connect(self.refresh)
        self.period_row = row(label('ПЕРИОД','eyebrow'),self.period,self.start,self.end,None)
        self.layout.addLayout(self.period_row)
        grid=QGridLayout()
        grid.setSpacing(12)
        self.metrics={}
        specs=[('balance','Расчётный баланс','За всё время · от нуля',None),('revenue','Выручка','Поступления за период','#34D399'),('expenses','Расходы','Денежные выплаты за период','#F87171'),('profit','Прибыль','Выручка − себестоимость − расходы','#34D399'),('hourly','Прибыль в час','На календарный час периода',None),('sales','Продажи','Количество сделок',None),('stock_value','Стоимость склада','Текущий остаток · по себестоимости',None),('roi','Рентабельность','Прибыль / себестоимость продаж',None)]
        for i,(key,title,subtitle,color) in enumerate(specs):
            metric=Metric(title,subtitle,color)
            metric.setMinimumWidth(180)
            self.metrics[key]=metric
            grid.addWidget(metric,i//4,i%4)
        self.layout.addLayout(grid)
        frame,layout=card()
        layout.addLayout(row(label('Движение финансов','section'),None,label('Наведение · масштабирование колесом','muted')))
        self.chart=FinanceChart()
        layout.addWidget(self.chart)
        self.layout.addWidget(frame,2)
        frame,layout=card()
        layout.addLayout(row(label('Последние операции','section'),None,button('Все операции →',lambda:window.navigate(1))))
        self.recent=table(['Дата','Предмет','Кол-во','Цена/ед.','Сумма','Тип','Себест.','Прибыль','Статус'])
        self.recent.setMinimumHeight(180)
        self.recent.doubleClicked.connect(lambda:self.run(lambda:window.open_event(selected(self.recent))))
        layout.addWidget(self.recent)
        self.layout.addWidget(frame,1)

    def range(self):
        now=datetime.now()
        today=now.replace(hour=0,minute=0,second=0,microsecond=0)
        i=self.period.currentIndex()
        starts=[now-timedelta(hours=1),today,today-timedelta(days=1),now-timedelta(days=7),now-timedelta(days=30),None,None]
        start=starts[i]
        end=today if i==2 else now
        if i==6:
            start=self.start.dateTime().toPython()
            end=self.end.dateTime().toPython()
        return start.isoformat(timespec='seconds') if start else None,end.isoformat(timespec='seconds')

    def refresh(self,*args):
        self.start.setVisible(self.period.currentIndex()==6)
        self.end.setVisible(self.period.currentIndex()==6)
        start,end=self.range()
        if start and start>=end:
            return
        summary=self.ledger.summary(start,end)
        for key,metric in self.metrics.items():
            value=summary[key]
            metric.value.setText(str(value) if key=='sales' else self.money(value)+(' %' if key=='roi' and value is not None else ''))
        events=[e for e in self.ledger.events() if (not start or e['occurred']>=start) and e['occurred']<end]
        self.chart.set_events(events)
        fill_table(self.recent,event_rows(self.ledger.events()[:6],self.money))

class Operations(Page):
    def __init__(self,window):
        super().__init__(window,'Операции','История сделок, себестоимость и неразобранные покупки.')
        self.heading.addWidget(button('Добавить операцию',lambda:self.run(self.operation),True,'plus'))
        self.search=QLineEdit()
        self.search.setPlaceholderText('Поиск по предмету и комментарию…')
        self.kind=combo([('Все типы',None)]+[(v,k) for k,v in KINDS.items()])
        self.status=combo([('Все статусы',None)]+[(v,k) for k,v in STATUS.items()])
        self.from_date=QDateTimeEdit(QDateTime.currentDateTime().addYears(-10))
        self.to_date=QDateTimeEdit(QDateTime.currentDateTime().addYears(1))
        for w in (self.from_date,self.to_date):
            w.setDisplayFormat('dd.MM.yy HH:mm')
            w.setCalendarPopup(True)
            w.dateTimeChanged.connect(self.refresh)
        self.layout.addLayout(row(self.search,self.kind,self.status,button('CSV',lambda:self.run(self.export),name='download')))
        self.layout.addLayout(row(label('С','muted'),self.from_date,label('по','muted'),self.to_date,None))
        for w in (self.kind,self.status):w.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        self.table=table(['Дата и время','Предмет','Кол-во','Цена за ед.','Сумма','Тип','Себестоимость','Прибыль','Статус'])
        self.table.doubleClicked.connect(lambda:self.run(lambda:window.open_event(selected(self.table))))
        self.layout.addWidget(self.table,1)
        self.layout.addLayout(row(button('Редактировать',lambda:self.run(lambda:window.open_event(selected(self.table)))),button('Содержимое',lambda:self.run(self.resolve)),button('Удалить / отменить',lambda:self.run(self.delete)),None))
        self.note=label('','muted')
        self.layout.addWidget(self.note)
        self.filtered=[]

    def refresh(self,*args):
        text=self.search.text().casefold()
        start=self.from_date.dateTime().toString('yyyy-MM-ddTHH:mm:ss')
        end=self.to_date.dateTime().toString('yyyy-MM-ddTHH:mm:ss')
        self.filtered=[e for e in self.ledger.events() if (not text or text in (e['item_name']+' '+e['comment']).casefold()) and (not self.kind.currentData() or e['kind']==self.kind.currentData()) and (not self.status.currentData() or e['status']==self.status.currentData()) and start<=e['occurred']<=end]
        fill_table(self.table,event_rows(self.filtered,self.money))
        pending=sum(e['status']=='pending' for e in self.ledger.events())
        self.note.setText(f'Показано: {len(self.filtered)} · Неразобранных: {pending} · Себестоимость фиксируется в порядке регистрации операций')

    def resolve(self):
        key=selected(self.table)
        if key is None:raise ValueError('Выберите операцию')
        event=next(e for e in self.ledger.events() if e['id']==key)
        if event['kind'] not in ('purchase','sale'):raise ValueError('Содержимое уточняется для покупки или продажи')
        if ResolveDialog(self.ledger,event,self).exec():self.window.changed('Содержимое сохранено')

    def delete(self):
        key=selected(self.table)
        if key is None:raise ValueError('Выберите операцию')
        if QMessageBox.question(self,'Удаление','Удалить выбранную операцию и пересчитать зависимые остатки?\nЭто действие необратимо.',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.ledger.delete(key)
            self.window.changed('Операция отменена')

    def export(self):
        path=self.window.save_file('Экспорт операций','operations.csv','CSV (*.csv)')
        if path:
            self.ledger.export_csv(path,self.filtered)
            self.window.toast('CSV сохранён')

class Inventory(Page):
    def __init__(self,window):
        super().__init__(window,'Склад','Внутренний учёт ресурсов по средневзвешенной себестоимости.')
        self.heading.addWidget(button('Новый ресурс',lambda:self.run(self.add_item),True,'plus'))
        self.search=QLineEdit()
        self.search.setPlaceholderText('Найти ресурс…')
        self.search.textChanged.connect(self.refresh)
        buy = button('Закупка',lambda:self.run(lambda:self.operation('purchase',selected(self.table))))
        farm = button('Своя ферма',lambda:self.run(lambda:self.operation('farm',selected(self.table))))
        self.layout.addLayout(row(self.search,buy,farm))
        self.table=table(['Ресурс','Остаток','Стаки','Шалкеры','Средняя цена','Последняя цена','Стоимость'])
        self.table.itemSelectionChanged.connect(self.history)
        self.layout.addWidget(self.table,2)
        adjust = button('Инвентаризация',lambda:self.run(lambda:self.operation('adjust',selected(self.table))))
        self.layout.addLayout(row(adjust,None,label('Стаки и шалкеры зависят от размера стака предмета','muted')))
        frame,layout=card('История выбранного ресурса')
        self.history_table=table(['Дата','Действие','Количество','Сумма','Комментарий'])
        layout.addWidget(self.history_table)
        self.layout.addWidget(frame,1)

    def refresh(self,*args):
        rows=[]
        for s in self.ledger.stock():
            if self.search.text().casefold() not in s['name'].casefold():continue
            qty=s['qty']
            rows.append((s['id'],[s['name'],(str(qty),qty,None),(f'{qty//s["stack"]} + {qty%s["stack"]}',qty,None),(fmt(Decimal(qty)/(s['stack']*27)),qty,None),(self.money(s['average']),s['average'],None),(self.money(s['last_price']),decimal(s['last_price']) if s['last_price'] else None,None),(self.money(s['value']),s['value'],None)]))
        fill_table(self.table,rows)
        self.history()

    def history(self):
        key=selected(self.table)
        rows=[]
        for e in self.ledger.events():
            p=e['payload']
            if key is not None and (p.get('item')==key or any(l['item']==key for l in p.get('ingredients',[])+p.get('lines',[]))):
                qty=p.get('qty') if p.get('item')==key else next(l['qty'] for l in p.get('ingredients',[])+p.get('lines',[]) if l['item']==key)
                rows.append((e['id'],[e['occurred'].replace('T',' '),KINDS[e['kind']],str(qty or '—'),self.money(e['amount']),e['comment']]))
        fill_table(self.history_table,rows)

class Recipes(Page):
    def __init__(self,window):
        super().__init__(window,'Рецепты','Свои рецепты, топливо и цепочки производства.')
        self.heading.addWidget(button('Создать рецепт',lambda:self.run(self.create),True,'plus'))
        self.table=table(['Рецепт','Продукция','Выход','Ингредиенты','Опыт','Доп. расходы','Цена продажи'])
        self.table.doubleClicked.connect(lambda:self.run(self.edit))
        self.layout.addWidget(self.table,1)
        self.layout.addLayout(row(button('Изменить',lambda:self.run(self.edit)),button('Копировать',lambda:self.run(lambda:self.edit(True))),button('Удалить',lambda:self.run(self.delete)),None,button('Новый ресурс',lambda:self.run(self.add_item))))
        note=label('Многоэтапное производство: произведите базовый продукт по первому рецепту,\nзатем используйте его как ингредиент усиления или совмещения. Топливо добавляется отдельной строкой ингредиентов.','muted')
        self.layout.addWidget(note)

    def refresh(self):
        names={r['id']:r['name'] for r in self.ledger.items()}
        rows=[]
        for r in self.ledger.recipes():
            p=r['payload']
            ingredients=', '.join(f'{names[l["item"]]} ×{l["qty"]}' for l in p['ingredients'])
            rows.append((r['id'],[r['name'],names[p['item']],str(p['qty']),ingredients,p.get('xp','0'),self.money(p.get('extra',0)),self.money(p.get('price',0))]))
        fill_table(self.table,rows)

    def create(self):
        if RecipeDialog(self.ledger,parent=self).exec():self.window.changed('Рецепт создан')

    def edit(self,copy=False):
        key=selected(self.table)
        if key is None:raise ValueError('Выберите рецепт')
        recipe=next(r for r in self.ledger.recipes() if r['id']==key)
        if RecipeDialog(self.ledger,recipe,self,copy).exec():self.window.changed('Рецепт сохранён')

    def delete(self):
        key=selected(self.table)
        if key is None:raise ValueError('Выберите рецепт')
        if QMessageBox.question(self,'Удаление','Удалить рецепт? История производства сохранится.',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            with self.ledger.db.conn:self.ledger.db.conn.execute('DELETE FROM recipes WHERE profile=? AND id=?',(self.ledger.profile,key))
            self.window.changed('Рецепт удалён')

class Production(Page):
    def __init__(self,window):
        super().__init__(window,'Производство','Рассчитайте партию и превратите ресурсы в готовую продукцию.')
        self.recipe=combo([])
        self.batches=spin(1)
        self.xp=QLineEdit()
        self.xp.setPlaceholderText('По рецепту')
        self.layout.addLayout(row(label('Рецепт','muted'),self.recipe,label('Партий','muted'),self.batches,label('Фактический расход XP','muted'),self.xp))
        self.recipe.currentIndexChanged.connect(self.preview)
        self.batches.valueChanged.connect(self.preview)
        self.xp.textChanged.connect(self.preview)
        grid=QGridLayout()
        self.metrics={}
        for i,(key,title) in enumerate([('qty','Выход продукции'),('cost','Стоимость партии'),('unit_cost','Себестоимость / ед.'),('revenue','Плановая выручка'),('profit','Ожидаемая прибыль'),('margin','Маржа, %'),('roi','Рентабельность, %'),('max_output','Максимальный выход')]):
            metric=Metric(title,'Расчёт выбранной партии','#34D399' if key=='profit' else None)
            grid.addWidget(metric,i//4,i%4)
            self.metrics[key]=metric
        self.layout.addLayout(grid)
        self.table=table(['Ингредиент / топливо','Нужно','Доступно','Не хватает'])
        self.layout.addWidget(self.table,1)
        self.info=label('','muted')
        self.info.setWordWrap(True)
        self.layout.addWidget(self.info)
        self.confirm=button('Произвести партию',lambda:self.run(self.produce),True,'production')
        self.layout.addLayout(row(button('Купить опыт',lambda:self.run(self.buy_xp)),button('Калькулятор закупки',lambda:self.run(self.calculator)),None,self.confirm))
        self.layout.addWidget(label('Ошибка в партии? Выберите производство в «Операциях» и нажмите «Удалить / отменить».','muted'))

    def refresh(self):
        current=self.recipe.currentData()
        self.recipe.blockSignals(True)
        self.recipe.clear()
        for r in self.ledger.recipes():self.recipe.addItem(r['name'],r['id'])
        if current:self.recipe.setCurrentIndex(max(0,self.recipe.findData(current)))
        self.recipe.blockSignals(False)
        self.preview()

    def preview(self,*args):
        try:
            plan=self.ledger.production_plan(self.recipe.currentData(),self.batches.value(),self.xp.text() or None)
            for key,w in self.metrics.items():w.value.setText(self.money(plan[key]))
            fill_table(self.table,[(r['item'],[r['name'],str(r['qty']),str(r['available']),(str(r['missing']),r['missing'],'#F87171' if r['missing'] else '#34D399')]) for r in plan['ingredients']])
            balance=self.ledger.db.setting(f'xp:{self.ledger.profile}',{'qty':'0','value':'0'})
            self.info.setText(f'Опыт в учёте: {fmt(balance["qty"])} · Стоимость остатка XP: {self.money(balance["value"])}\nРасход на партию: {fmt(plan["xp_used"])} · Не хватает XP: {fmt(plan["xp_missing"])}. Уровни не считаются линейно.')
            self.confirm.setEnabled(not any(r['missing'] for r in plan['ingredients']) and not plan['xp_missing'])
        except Exception as exc:
            self.info.setText(str(exc))
            self.confirm.setEnabled(False)
            fill_table(self.table,[])
            for w in self.metrics.values():w.value.setText('—')

    def produce(self):
        self.ledger.produce(self.recipe.currentData(),self.batches.value(),self.xp.text() or None)
        self.window.changed('Партия произведена. Остатки обновлены')

    def buy_xp(self):
        if XPDialog(self.ledger,self).exec():self.window.changed('Опыт добавлен в учёт')

    def calculator(self):
        from .calculator import CalculatorDialog
        CalculatorDialog(self.ledger,self).exec()

class Analytics(Page):
    def __init__(self,window):
        super().__init__(window,'Аналитика','Денежный поток и фактическая прибыль — разные показатели.')
        self.period=combo([('Сегодня',1),('7 дней',7),('30 дней',30),('Всё время',0)])
        self.period.setCurrentIndex(1)
        self.period.currentIndexChanged.connect(self.refresh)
        self.heading.addWidget(self.period)
        self.chart=FinanceChart()
        self.layout.addWidget(self.chart,1)
        self.tabs=QTabWidget()
        self.tables={}
        specs=[('products','Товары',['Предмет','Продано, шт.','Выручка','Известная прибыль','Неизв. сделок']),('hours','Часы',['Час','Продажи','Выручка']),('days','Дни',['День','Выручка','Расходы','Денежный поток','Прибыль']),('prices','Закупки',['Дата','Предмет','Количество','Цена за ед.']),('expenses','Категории',['Категория','Выплаты']),('production','Производство',['Продукт','Партий','Выпуск','Себестоимость'])]
        for key,title,headers in specs:
            self.tables[key]=table(headers)
            self.tabs.addTab(self.tables[key],title)
        price_page=QWidget()
        price_layout=QVBoxLayout(price_page)
        self.price_item=combo([])
        self.price_chart=PriceChart()
        self.price_events=[]
        self.price_item.currentIndexChanged.connect(lambda:self.price_chart.set_prices(self.price_events,self.price_item.currentData()))
        price_layout.addLayout(row(label('Ресурс','muted'),self.price_item,None))
        price_layout.addWidget(self.price_chart)
        self.tabs.addTab(price_page,'Динамика цен')
        self.layout.addWidget(self.tabs,1)
        self.info=label('','muted')
        self.layout.addWidget(self.info)

    def refresh(self,*args):
        days=self.period.currentData()
        cutoff=(datetime.now()-timedelta(days=days)).isoformat() if days else ''
        if days==1:cutoff=datetime.now().replace(hour=0,minute=0,second=0,microsecond=0).isoformat()
        events=[e for e in self.ledger.events() if e['occurred']>=cutoff]
        self.price_events=events
        current=self.price_item.currentData()
        self.price_item.blockSignals(True)
        self.price_item.clear()
        for resource in self.ledger.items():self.price_item.addItem(resource['name'],resource['id'])
        if current:self.price_item.setCurrentIndex(max(0,self.price_item.findData(current)))
        self.price_item.blockSignals(False)
        self.price_chart.set_prices(events,self.price_item.currentData())
        self.chart.set_events(events)
        products=defaultdict(lambda:[0,ZERO,ZERO,0])
        hours=defaultdict(lambda:[0,ZERO])
        dates=defaultdict(lambda:[ZERO,ZERO,ZERO,False])
        categories=defaultdict(lambda:ZERO)
        production=defaultdict(lambda:[0,0,ZERO])
        prices=[]
        for e in events:
            p=e['payload']; kind=e['kind']; amount=e['amount']; dt=datetime.fromisoformat(e['occurred']); day=dt.strftime('%Y-%m-%d')
            d=dates[day]
            if kind in ('sale','income'):d[0]+=amount
            if kind in ('purchase','xp_buy','expense','production'):
                d[1]+=amount
                category={'purchase':'Ресурсы','xp_buy':'Опыт','production':'Производство'}.get(kind,p.get('category','Прочее'))
                categories[category]+=amount
            if kind=='sale':
                v=products[e['item_name']]
                v[0]+=p.get('qty') or 0;v[1]+=amount
                if e['profit'] is not None:v[2]+=e['profit'];d[2]+=e['profit']
                else:v[3]+=1;d[3]=True
                hours[dt.hour][0]+=1;hours[dt.hour][1]+=amount
            if kind=='income':d[2]+=amount
            if kind=='expense':d[2]-=amount
            if kind=='purchase' and p.get('qty'):
                prices.append((e['id'],[dt.strftime('%d.%m %H:%M'),e['item_name'],str(p['qty']),(self.money(amount/p['qty']),amount/p['qty'],None)]))
            if kind=='production':
                v=production[e['item_name']];v[0]+=1;v[1]+=p['qty'];v[2]+=e['cost'] or ZERO
        fill_table(self.tables['products'],[(k,[k,(str(v[0]),v[0],None),(self.money(v[1]),v[1],None),(self.money(v[2]) if not v[3] else '—',v[2] if not v[3] else None,'#34D399'),str(v[3])]) for k,v in sorted(products.items(),key=lambda r:r[1][2],reverse=True)])
        fill_table(self.tables['hours'],[(k,[f'{k:02}:00',str(v[0]),self.money(v[1])]) for k,v in sorted(hours.items())])
        fill_table(self.tables['days'],[(k,[k,self.money(v[0]),self.money(v[1]),self.money(v[0]-v[1]),'—' if v[3] else self.money(v[2])]) for k,v in sorted(dates.items())])
        fill_table(self.tables['prices'],prices)
        fill_table(self.tables['expenses'],[(k,[k,self.money(v)]) for k,v in categories.items()])
        fill_table(self.tables['production'],[(k,[k,str(v[0]),str(v[1]),self.money(v[2])]) for k,v in production.items()])
        summary=self.ledger.summary(cutoff or None)
        self.info.setText(f'Средняя прибыль в час: {self.money(summary["hourly"])} · Денежный поток: {self.money(summary["cash_flow"])} · Продаж с неизвестной себестоимостью: {summary["unknown"]}')
