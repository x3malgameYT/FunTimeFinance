from datetime import datetime
from collections import defaultdict
import pyqtgraph as pg
from PySide6.QtCore import Qt
from ..money import fmt

class MoneyAxis(pg.AxisItem):
    def tickStrings(self,values,scale,spacing):
        return [fmt(str(value),'short') if abs(value)>=1000000 else fmt(str(value/1000))+' тыс' if abs(value)>=1000 else fmt(str(value)) for value in values]

class FinanceChart(pg.PlotWidget):
    def __init__(self,parent=None):
        self.axis = pg.DateAxisItem(orientation='bottom')
        super().__init__(parent,axisItems={'bottom':self.axis,'left':MoneyAxis(orientation='left')})
        self.setMinimumHeight(230)
        self.setBackground('#191D26')
        self.showGrid(x=False,y=True,alpha=0.12)
        self.setMenuEnabled(False)
        self.setMouseEnabled(x=True,y=False)
        self.hideButtons()
        self.getPlotItem().setContentsMargins(0,0,10,0)
        for side in ('left','bottom'):
            axis = self.getAxis(side)
            axis.setPen(pg.mkPen('#282D38'))
            axis.setTextPen(pg.mkPen('#9299A8'))
        self.getAxis('left').enableAutoSIPrefix(False)
        self.getAxis('left').setWidth(90)
        self.addLegend(offset=(10,8),labelTextColor='#9299A8')
        self.cross = pg.InfiniteLine(angle=90,movable=False,pen=pg.mkPen('#6366F1',style=Qt.DashLine))
        self.proxy = pg.SignalProxy(self.scene().sigMouseMoved,rateLimit=30,slot=self.hover)
        self.samples = []
        self.setMinimumHeight(245)

    def set_events(self,events):
        self.clear()
        self.getPlotItem().legend.clear()
        buckets = defaultdict(lambda:[0.,0.,0.,False])
        if events:
            dates = [datetime.fromisoformat(r['occurred']) for r in events]
            hourly = (max(dates)-min(dates)).total_seconds() < 172800
        else:
            hourly = False
        for r in events:
            dt = datetime.fromisoformat(r['occurred'])
            dt = dt.replace(minute=0,second=0,microsecond=0) if hourly else dt.replace(hour=0,minute=0,second=0,microsecond=0)
            b = buckets[dt.timestamp()]
            if r['kind'] in ('sale','income'):
                b[0] += float(r['amount'])
            if r['kind'] in ('purchase','expense','xp_buy','production'):
                b[1] += float(r['amount'])
            if r['kind'] == 'sale':
                if r['profit'] is None:
                    b[3] = True
                else:
                    b[2] += float(r['profit'])
            if r['kind'] == 'income':
                b[2] += float(r['amount'])
            if r['kind'] == 'expense':
                b[2] -= float(r['amount'])
        x = sorted(buckets)
        if len(x) == 1:
            buckets[x[0]-3600] = [0.,0.,0.,False]
            x = sorted(buckets)
        self.samples = [(t,buckets[t]) for t in x]
        for index,name,color in [(0,'Выручка','#34D399'),(1,'Расходы','#F87171'),(2,'Прибыль','#818CF8')]:
            y = [float('nan') if index == 2 and buckets[t][3] else buckets[t][index] for t in x]
            self.plot(x,y,pen=pg.mkPen(color,width=2),symbol='o',symbolSize=4,symbolBrush=color,symbolPen=None,name=name,connect='finite')
        self.addItem(self.cross,ignoreBounds=True)
        self.enableAutoRange()

    def hover(self,event):
        pos = event[0]
        if self.sceneBoundingRect().contains(pos) and self.samples:
            value = self.plotItem.vb.mapSceneToView(pos).x()
            stamp,values = min(self.samples,key=lambda r:abs(r[0]-value))
            self.cross.setPos(stamp)
            self.setToolTip(f'{datetime.fromtimestamp(stamp):%d.%m %H:%M}\nВыручка: {fmt(str(values[0]))}\nРасходы: {fmt(str(values[1]))}\nПрибыль: {"неизвестна" if values[3] else fmt(str(values[2]))}')

class PriceChart(pg.PlotWidget):
    def __init__(self,parent=None):
        super().__init__(parent,axisItems={'bottom':pg.DateAxisItem(orientation='bottom'),'left':MoneyAxis(orientation='left')})
        self.setBackground('#191D26')
        self.setMinimumHeight(230)
        self.showGrid(y=True,alpha=0.12)
        self.setMenuEnabled(False)
        self.getAxis('left').enableAutoSIPrefix(False)
        self.getAxis('left').setWidth(90)
        for side in ('left','bottom'):
            self.getAxis(side).setTextPen('#9299A8')
            self.getAxis(side).setPen('#282D38')

    def set_prices(self,events,item):
        self.clear()
        points=[]
        for e in events:
            if e['kind']=='purchase' and not e['payload'].get('unresolved'):
                lines=e['payload'].get('lines') or [e['payload']]
                total=sum(line['qty'] for line in lines)
                if any(line['item']==item for line in lines):
                    points.append((datetime.fromisoformat(e['occurred']).timestamp(),float(e['amount']/total)))
        points.sort()
        self.plot([p[0] for p in points],[p[1] for p in points],pen=pg.mkPen('#818CF8',width=2),symbol='o',symbolBrush='#818CF8',symbolSize=6)
        self.enableAutoRange()
