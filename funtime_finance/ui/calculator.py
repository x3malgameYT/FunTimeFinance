from PySide6.QtWidgets import QLineEdit
from .dialogs import FormDialog
from .widgets import combo,spin,label
from ..money import decimal,fmt,purchase_calculator

class CalculatorDialog(FormDialog):
    def __init__(self,ledger,parent=None):
        super().__init__('Калькулятор выгодной закупки',parent)
        self.resize(600,640)
        self.price=QLineEdit('38000')
        self.count=spin(64)
        self.stack=combo([('64 предмета',64),('16 предметов',16),('1 предмет',1)])
        self.units=combo([('Предметы',1),('Стаки',2),('Шалкеры',3)])
        self.other=QLineEdit('0')
        self.xp=QLineEdit('0')
        self.ingredients=QLineEdit('0')
        self.ingredient_qty=spin(64)
        self.bottles=spin(64)
        self.margin=QLineEdit('25')
        self.profit=QLineEdit('0')
        for title,w in [('Цена продажи одного продукта',self.price),('Количество продукции',self.count),('Единица количества',self.units),('Размер стака продукции',self.stack),('Текущая стоимость ингредиентов партии',self.ingredients),('Число закупаемых ингредиентов, шт.',self.ingredient_qty),('Прочие расходы всей партии',self.other),('Стоимость опыта всей партии',self.xp),('Бутылочек опыта в закупке',self.bottles),('Желаемая маржа, %',self.margin),('Желаемая прибыль партии',self.profit)]:self.form.addRow(title,w)
        self.output=label('')
        self.output.setWordWrap(True)
        self.layout.addWidget(self.output)
        self.layout.addWidget(label('Бюджет ингредиентов учитывает заданные расходы на опыт.\nБюджет опыта учитывает заданную стоимость ингредиентов.\nПересчитывайте оба бюджета после изменения одной из закупок.','muted'))
        for w in (self.price,self.other,self.xp,self.ingredients,self.margin,self.profit):w.textChanged.connect(self.calculate)
        for w in (self.units,self.stack):w.currentIndexChanged.connect(self.calculate)
        self.count.valueChanged.connect(self.calculate)
        self.ingredient_qty.valueChanged.connect(self.calculate)
        self.bottles.valueChanged.connect(self.calculate)
        self.buttons(self.accept)
        self.calculate()

    def calculate(self,*args):
        try:
            multiplier={1:1,2:self.stack.currentData(),3:27*self.stack.currentData()}[self.units.currentData()]
            qty=self.count.value()*multiplier
            other,xp,ingredients=decimal(self.other.text()),decimal(self.xp.text()),decimal(self.ingredients.text())
            if ingredients<0 or xp<0:raise ValueError('Стоимость закупки не может быть отрицательной')
            r=purchase_calculator(self.price.text(),qty,other+xp,self.margin.text(),self.profit.text())
            max_xp=r['max_purchase']+xp-ingredients
            total=other+xp+ingredients
            min_price=(total+max(decimal(self.profit.text()),ZERO))/qty
            margin=decimal(self.margin.text())
            min_price=max(min_price,total/(qty*(1-margin/100)))
            unit_budget=r['max_purchase']/self.ingredient_qty.value()
            stack=self.stack.currentData()
            self.output.setText(f'Продукция: {fmt(qty)} шт. · Выручка: {fmt(r["revenue"])}\nМаксимум закупки ингредиентов: {fmt(r["max_purchase"])}\nЗа ингредиент: {fmt(unit_budget)} · За стак ×{stack}: {fmt(unit_budget*stack)}\nЗа шалкер ×{stack*27}: {fmt(unit_budget*stack*27)}\nМаксимум опыта: {fmt(max_xp)} · За бутылочку: {fmt(max_xp/self.bottles.value())}\nТочка безубыточности: {fmt(total/qty)} / продукт\nМинимальная цена продажи для цели: {fmt(min_price)}\nПрибыль при текущих закупках: {fmt(r["revenue"]-total)}\nПрибыль при предельном бюджете: {fmt(r["target_profit"])}'+ ('\nЦель недостижима: текущие расходы превышают допустимый бюджет.' if r['max_purchase']<0 or max_xp<0 else ''))
            self.error.clear()
        except Exception as exc:self.error.setText(str(exc))

from ..money import ZERO
