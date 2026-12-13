"""Transactional event ledger. Decimal costs, inventory and XP are replayable.

Event ID is posting order; occurred is a reporting date. Backdated entries do
not silently revalue previously posted sales. Editing earlier postings performs
an explicit atomic recalculation and may fail if a later production lacks stock.
"""
import csv
import json
from datetime import datetime, timedelta
from decimal import Decimal
from collections import defaultdict
from .money import decimal, money, positive_int, ZERO

KINDS = {'purchase': 'Покупка', 'sale': 'Продажа', 'farm': 'Собственная ферма',
         'adjust': 'Инвентаризация', 'expense': 'Расход', 'income': 'Доход',
         'production': 'Производство', 'xp_buy': 'Покупка опыта'}

def now():
    return datetime.now().isoformat(timespec='seconds')

def dumps(value):
    return json.dumps(value, ensure_ascii=False, default=str)

class Ledger:
    def __init__(self, db, profile=1):
        self.db, self.profile = db, profile

    def items(self):
        return self.db.rows('SELECT * FROM items WHERE profile=? ORDER BY name', (self.profile,))

    def item(self, name, stack=64):
        name = name.strip()
        if not name or len(name) > 160:
            raise ValueError('Введите название предмета (до 160 символов)')
        if int(stack) not in range(1, 65):
            raise ValueError('Размер стака от 1 до 64')
        with self.db.conn:
            self.db.conn.execute('INSERT OR IGNORE INTO items(profile,name,stack) VALUES(?,?,?)', (self.profile, name, stack))
        return self.db.conn.execute('SELECT id FROM items WHERE profile=? AND name=?', (self.profile, name)).fetchone()[0]

    def events(self):
        rows = self.db.rows('SELECT * FROM events WHERE profile=? ORDER BY occurred DESC,id DESC', (self.profile,))
        names = {r['id']: r['name'] for r in self.items()}
        for r in rows:
            r['payload'] = json.loads(r['payload'])
            p = r['payload']
            r['item_name'] = names.get(p.get('item'), p.get('label', '—'))
            r['amount'] = decimal(p.get('amount', 0))
            r['cost'] = decimal(r['cost']) if r['cost'] is not None else None
            r['profit'] = r['amount'] - r['cost'] if r['kind'] == 'sale' and r['cost'] is not None else None
        return rows

    def stock(self):
        rows = self.db.rows('''SELECT i.id,i.name,i.stack,COALESCE(s.qty,0) qty,
            COALESCE(s.value,'0') value,s.last_price FROM items i
            LEFT JOIN stock s ON s.item=i.id AND s.profile=i.profile
            WHERE i.profile=? ORDER BY i.name''', (self.profile,))
        for r in rows:
            r['value'] = decimal(r['value'])
            r['average'] = r['value'] / r['qty'] if r['qty'] else ZERO
        return rows

    def _validate(self, kind, p):
        if kind not in KINDS:
            raise ValueError('Неизвестный тип операции')
        p = json.loads(dumps(p))
        p['amount'] = str(money(p.get('amount', 0)))
        if decimal(p['amount']) < 0:
            raise ValueError('Сумма не может быть отрицательной')
        if kind in ('purchase', 'sale', 'farm', 'adjust') and not p.get('unresolved'):
            p['qty'] = positive_int(p.get('qty', 0)) if kind != 'adjust' or decimal(p.get('qty', 0)) != 0 else 0
            if not self.db.conn.execute('SELECT 1 FROM items WHERE profile=? AND id=?', (self.profile, p.get('item'))).fetchone():
                raise ValueError('Выберите предмет текущего профиля')
        if p.get('lines'):
            allowed = {r['id'] for r in self.items()}
            for line in p['lines']:
                if int(line['item']) not in allowed:
                    raise ValueError('Предмет другого профиля')
                line['qty'] = positive_int(line['qty'])
            if kind not in ('purchase', 'sale'):
                raise ValueError('Смешанные строки доступны для покупок и продаж')
        if kind == 'xp_buy':
            p['bottles'] = positive_int(p['bottles'])
            if decimal(p['points']) <= 0:
                raise ValueError('Количество фактических единиц опыта должно быть положительным')
        if kind == 'production':
            allowed = {r['id'] for r in self.items()}
            if p.get('item') not in allowed:
                raise ValueError('Выберите готовую продукцию текущего профиля')
            p['qty'] = positive_int(p.get('qty', 0))
            if not p.get('ingredients'):
                raise ValueError('Укажите ингредиенты')
            for line in p['ingredients']:
                if line['item'] not in allowed or line['item'] == p['item']:
                    raise ValueError('Некорректный ингредиент')
                line['qty'] = positive_int(line['qty'])
            for key in ('xp_used','extra'):
                p[key] = str(money(p.get(key,0)))
                if decimal(p[key]) < 0:
                    raise ValueError('Расходы и опыт не могут быть отрицательными')
            if decimal(p['amount']) != decimal(p['extra']):
                raise ValueError('Денежные расходы производства должны совпадать с дополнительными расходами')
        return p

    def post(self, kind, payload, occurred=None, comment='', source=None):
        p = self._validate(kind, payload)
        timestamp = occurred or now()
        datetime.fromisoformat(timestamp)
        with self.db.transaction() as c:
            if source and c.execute('SELECT id FROM events WHERE profile=? AND source=?', (self.profile, source)).fetchone():
                return None
            cur = c.execute('INSERT INTO events(profile,kind,occurred,payload,status,source,comment) VALUES(?,?,?,?,?,?,?)',
                            (self.profile, kind, timestamp, dumps(p), 'pending' if p.get('unresolved') else 'ok', source, comment))
            self._replay(c)
            return cur.lastrowid

    def edit(self, event_id, kind, payload, occurred, comment=''):
        p = self._validate(kind, payload)
        datetime.fromisoformat(occurred)
        row = self.db.conn.execute('SELECT kind FROM events WHERE id=? AND profile=?', (event_id, self.profile)).fetchone()
        if not row:
            raise ValueError('Операция не найдена')
        if row[0] == 'production':
            raise ValueError('Для производства используйте отмену партии')
        with self.db.transaction() as c:
            c.execute('UPDATE events SET kind=?,payload=?,occurred=?,comment=? WHERE id=? AND profile=?',
                      (kind, dumps(p), occurred, comment, event_id, self.profile))
            self._replay(c)

    def resolve(self, event_id, lines):
        event = next(r for r in self.events() if r['id'] == event_id)
        p = dict(event['payload'])
        p.update(unresolved=False, lines=lines, item=lines[0]['item'], qty=sum(positive_int(x['qty']) for x in lines))
        self.edit(event_id, event['kind'], p, event['occurred'], event['comment'])

    def delete(self, event_id):
        with self.db.transaction() as c:
            row = c.execute('SELECT * FROM events WHERE profile=? AND id=?', (self.profile, event_id)).fetchone()
            if not row:
                raise ValueError('Операция не найдена')
            if row['kind'] == 'production':
                p = json.loads(row['payload'])
                output = p['item']
                for later in c.execute('SELECT payload FROM events WHERE profile=? AND id>?', (self.profile, event_id)):
                    q = json.loads(later[0])
                    used = {q.get('item')} | {x['item'] for x in q.get('ingredients', [])} | {x['item'] for x in q.get('lines', [])}
                    if output in used:
                        raise ValueError('Продукция использована позже. Сначала отмените зависимые операции')
            c.execute('DELETE FROM events WHERE profile=? AND id=?', (self.profile, event_id))
            self._replay(c)

    def _replay(self, c):
        stock = defaultdict(lambda: [0, ZERO, None])
        xp_qty, xp_value = ZERO, ZERO
        allowed = {r[0] for r in c.execute('SELECT id FROM items WHERE profile=?', (self.profile,))}
        def add(item, qty, value, price=None):
            if item not in allowed:
                raise ValueError('Предмет не принадлежит текущему профилю')
            s = stock[item]
            s[0] += qty
            s[1] += value
            if price is not None:
                s[2] = price
        def consume(item, qty, strict=False):
            s = stock[item]
            if strict and s[0] < qty:
                raise ValueError('Недостаточно ингредиентов. Изменение отменено')
            available = min(s[0], qty)
            cost = s[1] if available == s[0] else money(s[1] * available / s[0]) if s[0] else ZERO
            s[0] -= available
            s[1] -= cost
            return cost if available == qty else None
        for r in c.execute('SELECT * FROM events WHERE profile=? ORDER BY id', (self.profile,)).fetchall():
            p, kind = json.loads(r['payload']), r['kind']
            amount, cost, status = decimal(p.get('amount', 0)), None, 'ok'
            if p.get('unresolved'):
                status = 'pending'
            elif kind in ('purchase', 'farm', 'sale'):
                lines = p.get('lines') or [{'item': p['item'], 'qty': p['qty']}]
                total_qty = sum(x['qty'] for x in lines)
                remaining = amount
                costs = []
                for index, line in enumerate(lines):
                    item, qty = int(line['item']), positive_int(line['qty'])
                    if kind == 'sale':
                        costs.append(consume(item, qty))
                    else:
                        portion = remaining if index == len(lines)-1 else money(amount * qty / total_qty)
                        remaining -= portion
                        value = portion if kind == 'purchase' else ZERO
                        add(item, qty, value, money(value / qty))
                if kind == 'sale':
                    cost = sum(costs, ZERO) if all(x is not None for x in costs) else None
                    status = 'unknown_cost' if cost is None else 'ok'
            elif kind == 'adjust':
                item, qty = int(p['item']), int(p['qty'])
                stock[item] = [qty, amount, money(amount / qty) if qty else ZERO]
                if not qty and amount:
                    raise ValueError('Стоимость нулевого остатка должна быть нулевой')
            elif kind == 'xp_buy':
                xp_qty += decimal(p['points']) * p['bottles']
                xp_value += amount
            elif kind == 'production':
                cost = ZERO
                for line in p['ingredients']:
                    cost += consume(int(line['item']), positive_int(line['qty']), True)
                points = decimal(p.get('xp_used', 0))
                if points > xp_qty:
                    raise ValueError('Недостаточно опыта в учёте')
                xp_cost = xp_value if points == xp_qty else money(xp_value * points / xp_qty) if xp_qty else ZERO
                xp_qty -= points
                xp_value -= xp_cost
                cost += xp_cost + decimal(p.get('extra', 0))
                add(int(p['item']), positive_int(p['qty']), cost)
            c.execute('UPDATE events SET cost=?,status=? WHERE id=?', (str(money(cost)) if cost is not None else None, status, r['id']))
        c.execute('DELETE FROM stock WHERE profile=?', (self.profile,))
        c.executemany('INSERT INTO stock VALUES(?,?,?,?,?)', [(self.profile, item, s[0], str(money(s[1])), str(s[2]) if s[2] is not None else None) for item, s in stock.items()])
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (f'xp:{self.profile}', dumps({'qty': str(xp_qty), 'value': str(xp_value)})))

    def recipes(self):
        rows = self.db.rows('SELECT * FROM recipes WHERE profile=? ORDER BY name', (self.profile,))
        for r in rows:
            r['payload'] = json.loads(r['payload'])
        return rows

    def save_recipe(self, name, payload, recipe_id=None):
        if not name.strip():
            raise ValueError('Введите название рецепта')
        payload = json.loads(dumps(payload))
        allowed = {r['id'] for r in self.items()}
        if payload.get('item') not in allowed:
            raise ValueError('Выберите готовую продукцию')
        payload['qty'] = positive_int(payload['qty'])
        if not payload.get('ingredients'):
            raise ValueError('Добавьте хотя бы один ингредиент')
        seen = set()
        for line in payload['ingredients']:
            if line['item'] not in allowed or line['item'] == payload['item'] or line['item'] in seen:
                raise ValueError('Ингредиенты должны быть уникальными и отличаться от готового продукта')
            line['qty'] = positive_int(line['qty'])
            seen.add(line['item'])
        for key in ('xp', 'extra', 'price'):
            payload[key] = str(money(payload.get(key, 0)))
            if decimal(payload[key]) < 0:
                raise ValueError('Расходы и цены должны быть неотрицательными')
        with self.db.conn:
            if recipe_id:
                self.db.conn.execute('UPDATE recipes SET name=?,payload=? WHERE profile=? AND id=?', (name.strip(), dumps(payload), self.profile, recipe_id))
                return recipe_id
            return self.db.conn.execute('INSERT INTO recipes(profile,name,payload) VALUES(?,?,?)', (self.profile, name.strip(), dumps(payload))).lastrowid

    def production_plan(self, recipe_id, batches, xp_used=None):
        recipe = next((r for r in self.recipes() if r['id'] == recipe_id), None)
        if not recipe:
            raise ValueError('Рецепт не найден')
        p = recipe['payload']
        batches = positive_int(batches)
        inventory = {r['id']: r for r in self.stock()}
        lines, cost, maximum = [], ZERO, 1000000000
        for ingredient in p['ingredients']:
            s = inventory[ingredient['item']]
            needed = ingredient['qty'] * batches
            maximum = min(maximum, s['qty'] // ingredient['qty'])
            cost += money(s['average'] * needed)
            lines.append({'item': s['id'], 'name': s['name'], 'qty': needed, 'available': s['qty'], 'missing': max(0, needed - s['qty'])})
        xp = self.db.setting(f'xp:{self.profile}', {'qty': '0', 'value': '0'})
        points = decimal(p.get('xp', 0)) * batches if xp_used is None else decimal(xp_used)
        if points < 0:
            raise ValueError('Расход опыта не может быть отрицательным')
        balance = decimal(xp['qty'])
        xp_cost = decimal(xp['value']) * points / balance if balance else ZERO
        if decimal(p.get('xp', 0)):
            maximum = min(maximum, int(balance / decimal(p['xp'])))
        extra = decimal(p.get('extra', 0)) * batches
        cost = money(cost + money(xp_cost) + extra)
        qty = p['qty'] * batches
        revenue = money(decimal(p.get('price', 0)) * qty)
        return {'item': p['item'], 'qty': qty, 'ingredients': lines, 'xp_used': str(points), 'extra': str(extra),
                'cost': cost, 'unit_cost': money(cost / qty), 'revenue': revenue, 'profit': revenue - cost,
                'margin': (revenue-cost) / revenue * 100 if revenue else None,
                'roi': (revenue-cost) / cost * 100 if cost else None,
                'max_output': maximum * p['qty'], 'xp_missing': max(ZERO, points-balance)}

    def produce(self, recipe_id, batches, xp_used=None):
        plan = self.production_plan(recipe_id, batches, xp_used)
        if any(r['missing'] for r in plan['ingredients']) or plan['xp_missing']:
            raise ValueError('Не хватает ресурсов или опыта')
        p = {k: plan[k] for k in ('item', 'qty', 'ingredients', 'xp_used', 'extra')}
        p['amount'] = plan['extra']  # XP and ingredients were paid at purchase.
        p['recipe_id'] = recipe_id
        return self.post('production', p)

    def summary(self, start=None, end=None):
        events = [r for r in self.events() if (start is None or r['occurred'] >= start) and (end is None or r['occurred'] < end)]
        revenue, expenses, gross, overhead = ZERO, ZERO, ZERO, ZERO
        count, unknown = 0, 0
        for r in events:
            kind, amount = r['kind'], r['amount']
            if kind in ('sale', 'income'):
                revenue += amount
            if kind in ('purchase', 'expense', 'xp_buy', 'production'):
                expenses += amount
            if kind == 'expense':
                overhead += amount
            if kind == 'sale':
                count += 1
                if r['cost'] is None:
                    unknown += 1
                else:
                    gross += amount - r['cost']
            if kind == 'income':
                gross += amount
        all_balance = sum((r['amount'] if r['kind'] in ('sale', 'income') else -r['amount'] if r['kind'] in ('purchase', 'expense', 'xp_buy', 'production') else ZERO for r in self.events()), ZERO)
        elapsed = max(1, (datetime.fromisoformat(end) if end else datetime.now()) .timestamp() - (datetime.fromisoformat(start).timestamp() if start else min((datetime.fromisoformat(r['occurred']).timestamp() for r in events), default=datetime.now().timestamp()))) / 3600
        profit = None if unknown else gross-overhead
        known_cost = sum((r['cost'] for r in events if r['kind'] == 'sale' and r['cost'] is not None), ZERO) + overhead
        return {'balance': all_balance, 'revenue': revenue, 'expenses': expenses, 'profit': profit,
                'hourly': profit / decimal(str(elapsed)) if profit is not None else None, 'sales': count,
                'stock_value': sum((r['value'] for r in self.stock()), ZERO),
                'roi': profit / known_cost * 100 if profit is not None and known_cost else None,
                'unknown': unknown, 'cash_flow': revenue-expenses}

    def export_csv(self, path, rows=None):
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f, delimiter=';')
            writer.writerow(['ID', 'Дата', 'Предмет', 'Количество', 'Цена/ед.', 'Сумма', 'Тип', 'Себестоимость', 'Прибыль', 'Статус', 'Комментарий'])
            for r in rows if rows is not None else self.events():
                qty = r['payload'].get('qty', '')
                safe = lambda v: "'" + str(v) if str(v).startswith(('=', '+', '-', '@')) else v
                writer.writerow([r['id'], r['occurred'], safe(r['item_name']), qty, str(r['amount']/qty) if qty else '', str(r['amount']), KINDS[r['kind']], str(r['cost']) if r['cost'] is not None else '', str(r['profit']) if r['profit'] is not None else '', r['status'], safe(r['comment'])])

    def export_data(self, path):
        data = {'format': 'funtime-finance', 'version': 1, 'items': self.items(), 'events': self.db.rows('SELECT * FROM events WHERE profile=? ORDER BY id', (self.profile,)), 'recipes': self.recipes()}
        with open(path, 'x', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def import_data(self, path, name):
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        if data.get('format') != 'funtime-finance' or data.get('version') != 1:
            raise ValueError('Неподдерживаемый формат экспорта')
        # Always import into a NEW profile, leaving all existing data intact.
        with self.db.transaction() as c:
            profile = c.execute('INSERT INTO profiles(name) VALUES(?)', (name,)).lastrowid
            mapping = {}
            for item in data['items']:
                stack = positive_int(item['stack'])
                if stack > 64:
                    raise ValueError('Неверный размер стака')
                mapping[item['id']] = c.execute('INSERT INTO items(profile,name,stack) VALUES(?,?,?)', (profile, item['name'], stack)).lastrowid
            def remap(p):
                p = dict(p)
                if 'item' in p:
                    p['item'] = mapping[p['item']]
                for key in ('lines', 'ingredients'):
                    if key in p:
                        p[key] = [dict(line, item=mapping[line['item']]) for line in p[key]]
                return p
            target = Ledger(self.db, profile)
            for r in data['events']:
                p = remap(json.loads(r['payload']))
                p = target._validate(r['kind'], p)
                datetime.fromisoformat(r['occurred'])
                c.execute('INSERT INTO events(profile,kind,occurred,payload,status,source,comment) VALUES(?,?,?,?,?,?,?)', (profile,r['kind'],r['occurred'],dumps(p),'ok',r.get('source'),r.get('comment','')))
            for r in data['recipes']:
                c.execute('INSERT INTO recipes(profile,name,payload) VALUES(?,?,?)', (profile,r['name'],dumps(remap(r['payload']))))
            target._replay(c)
            return profile
