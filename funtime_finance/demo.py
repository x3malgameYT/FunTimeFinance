from datetime import datetime, timedelta
from .engine import Ledger
from .logs import DEMO_PATTERN

def seed_demo(db):
    if db.setting('demo_seeded', False):
        return
    ledger = Ledger(db, 1)
    if ledger.events():
        db.set_setting('demo_seeded', True)
        return
    sugar = ledger.item('Сахар')
    dust = ledger.item('Светопыль')
    rods = ledger.item('Огненные стержни')
    powder = ledger.item('Огненный порошок')
    wart = ledger.item('Адский нарост')
    bottle = ledger.item('Стеклянные бутылочки')
    potion = ledger.item('Зелье скорости II', 1)
    ledger.item('Бутылочки опыта', 64)
    ledger.item('Зелье силы II', 1)
    ledger.item('Шалкер', 1)
    start = (datetime.now() - timedelta(days=7, hours=3)).replace(minute=0, second=0, microsecond=0)
    def post(day, kind, p, minute=0):
        return ledger.post(kind, p, (start+timedelta(days=day,minutes=minute)).isoformat(), comment='Демонстрационные данные')
    for item, qty, amount in [(sugar,3456,2200000),(dust,1728,2600000),(rods,1728,4200000),(wart,1728,1400000),(bottle,3456,900000)]:
        post(0, 'purchase', dict(item=item,qty=qty,amount=amount))
    post(0, 'farm', dict(item=powder,qty=512,amount=0))
    post(0, 'xp_buy', dict(bottles=64,points=315,amount=4000000))
    recipe = ledger.save_recipe('Скорость II · демонстрационный рецепт', dict(item=potion,qty=3,ingredients=[dict(item=sugar,qty=1),dict(item=wart,qty=1),dict(item=dust,qty=1),dict(item=bottle,qty=3),dict(item=powder,qty=1)],xp=12,extra=400,price=38000))
    ledger.save_recipe('Огненный порошок', dict(item=powder,qty=2,ingredients=[dict(item=rods,qty=1)],xp=0,extra=0,price=4000))
    for day in range(1,8):
        p = ledger.production_plan(recipe, 20)
        payload = {k:p[k] for k in ('item','qty','ingredients','xp_used','extra')}
        payload['amount'] = p['extra']
        post(day,'production',payload)
        post(day,'sale',dict(item=potion,qty=48,amount=1824000+day*45000),45)
        post(day,'sale',dict(item=sugar,qty=64,amount=85000+day*2000),90)
        if day%2:
            post(day,'purchase',dict(item=sugar,qty=128,amount=90000+day*1000),120)
    post(7,'purchase',dict(item=ledger.item('Шалкер',1),qty=None,amount=5000000,unresolved=True,label='Шалкер · неизвестное содержимое'),135)
    with db.conn:
        db.conn.execute('INSERT INTO patterns(name,expression,kind,enabled) VALUES(?,?,?,0)', ('ДЕМО · вымышленный формат, не FunTime',DEMO_PATTERN,'auto'))
    db.set_setting('demo_seeded', True)
