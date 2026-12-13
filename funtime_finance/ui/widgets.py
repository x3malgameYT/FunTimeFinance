from PySide6.QtCore import Qt,Property,QPropertyAnimation,QEasingCurve,QRectF
from PySide6.QtWidgets import (QWidget,QFrame,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
    QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QComboBox,QSpinBox,QLineEdit)
from PySide6.QtGui import QColor,QPainter,QPen
from .theme import icon

class NavigationButton(QPushButton):
    """Paint only this small control during short, interruptible transitions."""
    def __init__(self,text,icon_name,callback=None,parent=None):
        super().__init__(text,parent)
        self.setObjectName('nav')
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(44)
        self.setFocusPolicy(Qt.StrongFocus)
        self._hover=0.0
        self._selection=0.0
        self._light=False
        self._icons=(icon(icon_name,'#9299A8'),icon(icon_name,'#A5B4FC'))
        self.hover_animation=QPropertyAnimation(self,b'hoverProgress',self)
        self.selection_animation=QPropertyAnimation(self,b'selectionProgress',self)
        for animation in (self.hover_animation,self.selection_animation):
            animation.setDuration(170)
            animation.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._select)
        if callback:self.clicked.connect(callback)

    @Property(float)
    def hoverProgress(self):return self._hover

    @hoverProgress.setter
    def hoverProgress(self,value):
        self._hover=float(value)
        self.update()

    @Property(float)
    def selectionProgress(self):return self._selection

    @selectionProgress.setter
    def selectionProgress(self,value):
        self._selection=float(value)
        self.update()

    def _animate(self,animation,start,end):
        animation.stop()
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.start()

    def _select(self,checked):
        self._animate(self.selection_animation,self._selection,1.0 if checked else 0.0)

    def nextCheckState(self):
        # A navigation item stays selected when clicked again; another page
        # clears it explicitly. Preserve this behavior for Space/Enter too.
        if not self.isChecked():self.setChecked(True)

    def enterEvent(self,event):
        self._animate(self.hover_animation,self._hover,1.0)
        super().enterEvent(event)

    def leaveEvent(self,event):
        self._animate(self.hover_animation,self._hover,0.0)
        super().leaveEvent(event)

    def hideEvent(self,event):
        for animation in (self.hover_animation,self.selection_animation):animation.stop()
        self._hover=0.0
        self._selection=1.0 if self.isChecked() else 0.0
        super().hideEvent(event)

    def set_light(self,light):
        self._light=bool(light)
        self.update()

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        selected,hover=self._selection,self._hover
        rect=QRectF(self.rect()).adjusted(1,1,-1,-1)
        background=QColor('#6366F1')
        background.setAlpha(round(39*selected+hover*(22-10*selected)+(10 if self.isDown() else 0)))
        painter.setPen(Qt.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(rect,8,8)
        if selected>0:
            accent=QColor('#818CF8')
            accent.setAlpha(round(255*selected))
            painter.setBrush(accent)
            painter.drawRoundedRect(QRectF(2,13,3,18),1.5,1.5)
        if self.hasFocus():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor('#818CF8'),1))
            painter.drawRoundedRect(rect.adjusted(.5,.5,-.5,-.5),8,8)
        blend=max(selected,hover*.7)
        base=QColor('#68738A' if self._light else '#9299A8')
        target=QColor('#4F46E5' if self._light else '#C7D2FE')
        color=QColor(*(round(base.getRgb()[i]*(1-blend)+target.getRgb()[i]*blend) for i in range(3)))
        for index,opacity in ((0,1-blend),(1,blend)):
            painter.setOpacity(opacity)
            painter.drawPixmap(17,11,self._icons[index].pixmap(22,22))
        painter.setOpacity(1)
        painter.setPen(color)
        painter.drawText(QRectF(51,0,self.width()-62,self.height()),Qt.AlignLeft|Qt.AlignVCenter,self.text())

def label(text, style=None):
    w = QLabel(text)
    if style:
        w.setObjectName(style)
    return w

def button(text, callback=None, primary=False, name=None):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if primary:
        b.setObjectName('primary')
    if name:
        b.setIcon(icon(name, '#FFFFFF' if primary else '#9299A8'))
    if callback:
        b.clicked.connect(callback)
    return b

def card(title=None):
    frame = QFrame()
    frame.setObjectName('card')
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20,18,20,18)
    layout.setSpacing(14)
    if title:
        layout.addWidget(label(title,'section'))
    return frame, layout

def row(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(10)
    for w in widgets:
        if w is None:
            layout.addStretch()
        else:
            layout.addWidget(w)
    return layout

def spin(value=1, maximum=1000000000, minimum=1):
    w = QSpinBox()
    w.setRange(minimum,maximum)
    w.setValue(value)
    return w

def combo(options):
    w = QComboBox()
    for text, data in options:
        w.addItem(text,data)
    return w

class NumberItem(QTableWidgetItem):
    def __lt__(self, other):
        a,b = self.data(Qt.UserRole+1),other.data(Qt.UserRole+1)
        if a is not None and b is not None:
            return a < b
        return self.text() < other.text()

def table(headers):
    w = QTableWidget(0,len(headers))
    w.setHorizontalHeaderLabels(headers)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(43)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    w.horizontalHeader().setStretchLastSection(True)
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setSelectionMode(QAbstractItemView.SingleSelection)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.setShowGrid(False)
    w.setSortingEnabled(True)
    return w

def fill_table(w, rows):
    w.setSortingEnabled(False)
    w.setRowCount(len(rows))
    for i,(key,values) in enumerate(rows):
        for j,value in enumerate(values):
            text, number, color = value if isinstance(value,tuple) else (str(value),None,None)
            cell = NumberItem(str(text))
            cell.setData(Qt.UserRole,key)
            cell.setData(Qt.UserRole+1,number)
            if color:
                cell.setForeground(QColor(color))
            w.setItem(i,j,cell)
    w.setSortingEnabled(True)

def selected(w):
    return w.item(w.currentRow(),0).data(Qt.UserRole) if w.currentRow() >= 0 and w.item(w.currentRow(),0) else None

def item_combo(ledger, current=None):
    w = combo([(r['name'],r['id']) for r in ledger.items()])
    if current:
        w.setCurrentIndex(w.findData(current))
    return w

class Metric(QFrame):
    def __init__(self,title,subtitle,color=None):
        super().__init__()
        self.setObjectName('card')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18,16,18,16)
        layout.setSpacing(9)
        layout.addWidget(label(title,'muted'))
        self.value = label('—','value')
        if color:
            self.value.setStyleSheet(f'color:{color};')
        layout.addWidget(self.value)
        layout.addWidget(label(subtitle,'eyebrow'))
