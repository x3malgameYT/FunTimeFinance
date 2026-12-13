from pathlib import Path
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
PATHS = {
 'home':'<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
 'operations':'<path d="M4 7h16m-4-4 4 4-4 4M20 17H4m4-4-4 4 4 4"/>',
 'stock':'<path d="m3 7 9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10M7 5l10 4"/>',
 'production':'<path d="M9 3h6M10 3v6l-6 10a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2L14 9V3M7 15h10"/>',
 'recipes':'<path d="M5 3h14v18l-7-4-7 4zM9 7h6M9 11h6"/>',
 'analytics':'<path d="M4 3v18h17M8 16v-5m5 5V6m5 10V9"/>',
 'settings':'<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="10" cy="18" r="2"/>',
 'plus':'<path d="M12 5v14M5 12h14"/>',
 'download':'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
 'search':'<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',
 'arrow':'<path d="m6 16 12-8M8 8h10v10"/>',
}

def icon(name, color='#9299A8'):
    body = PATHS.get(name, PATHS['home'])
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    pixmap = QPixmap(24,24)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(pixmap)

def stylesheet(light=False):
    bg, side, card, border, text, muted = ('#F3F5FA','#FFFFFF','#FFFFFF','#DDE1EB','#182032','#68738A') if light else ('#0D0F14','#12151C','#191D26','#282D38','#F4F5F7','#9299A8')
    return f'''
    QWidget {{ color:{text}; font-family:"Segoe UI", "Inter", "Noto Sans", sans-serif; font-size:13px; }}
    QMainWindow, QDialog {{ background:{bg}; }}
    QWidget#page {{background:{bg};}}
    QWidget#sidebar {{background:{side};border-right:1px solid {border};}}
    QFrame#card {{background:{card};border:1px solid {border};border-radius:12px;}}
    QLabel {{background:transparent;border:none;}}
    QLabel#muted {{color:{muted};}}
    QLabel#eyebrow {{color:{muted};font-size:11px;font-weight:600;}}
    QLabel#title {{font-size:27px;font-weight:700;}}
    QLabel#value {{font-size:26px;font-weight:650;}}
    QLabel#section {{font-size:16px;font-weight:600;}}
    QLabel#brand {{font-size:18px;font-weight:700;}}
    QLabel#badge {{color:#A5B4FC;background:rgba(99,102,241,34);border:1px solid rgba(99,102,241,85);border-radius:6px;padding:5px 9px;font-size:11px;}}
    QPushButton {{background:{card};border:1px solid {border};border-radius:7px;padding:9px 14px;font-weight:500;}}
    QPushButton:hover {{border-color:#6366F1;background:rgba(99,102,241,34);}}
    QPushButton:pressed {{background:rgba(99,102,241,68);}}
    QPushButton:disabled {{color:{muted};}}
    QPushButton#primary {{background:#6366F1;border-color:#6366F1;color:white;}}
    QPushButton#primary:hover {{background:#7477FA;border-color:#818CF8;}}
    QPushButton#primary:pressed {{background:#5558D9;}}
    QPushButton:focus {{border-color:#818CF8;}}
    QPushButton#danger {{color:#F87171;}}
    QPushButton#nav {{text-align:left;background:transparent;border:0;border-radius:7px;padding:12px 17px;color:{muted};font-size:14px;}}
    QPushButton#nav:checked {{background:rgba(99,102,241,37);color:#A5B4FC;}}
    QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox,QDateTimeEdit,QPlainTextEdit {{background:{side};border:1px solid {border};border-radius:6px;padding:8px;selection-background-color:#6366F1;}}
    QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus {{border-color:#6366F1;}}
    QComboBox::drop-down {{border:none;width:23px;}}
    QComboBox QAbstractItemView {{background:{card};selection-background-color:#6366F1;}}
    QTableWidget {{background:{card};alternate-background-color:{side};border:0;gridline-color:{border};selection-background-color:rgba(99,102,241,48);selection-color:{text};outline:0;}}
    QTableWidget::item {{padding:8px;border-bottom:1px solid {border};}}
    QTableWidget::item:hover {{background:rgba(99,102,241,20);}}
    QHeaderView::section {{background:{card};color:{muted};border:0;border-bottom:1px solid {border};padding:10px;text-align:left;font-size:11px;}}
    QScrollArea,QStackedWidget {{border:0;background:transparent;}}
    QScrollBar:vertical {{background:transparent;width:7px;margin:0;}}
    QScrollBar::handle:vertical {{background:{border};border-radius:3px;min-height:24px;}}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
    QScrollBar:horizontal {{background:transparent;height:7px;margin:0;}}
    QScrollBar::handle:horizontal {{background:{border};border-radius:3px;min-width:24px;}}
    QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {{width:0;}}
    QCheckBox {{spacing:8px;padding:4px;}}
    QCheckBox::indicator {{width:16px;height:16px;border:1px solid {border};border-radius:4px;background:{side};}}
    QCheckBox::indicator:checked {{background:#6366F1;border-color:#818CF8;}}
    QToolTip {{background:{card};color:{text};border:1px solid {border};padding:6px;}}
    QMenu {{background:{card};border:1px solid {border};padding:5px;}}
    QMenu::item {{padding:8px 18px;}}
    QMenu::item:selected {{background:#6366F1;}}
    QTabWidget::pane {{border:1px solid {border};border-radius:6px;}}
    QTabBar::tab {{background:{side};padding:9px 16px;}}
    QTabBar::tab:selected {{color:#A5B4FC;border-bottom:2px solid #6366F1;}}
    '''
