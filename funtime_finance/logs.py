"""Read-only local text log ingestion. No Minecraft process / network access."""
import hashlib
import json
import os
import re
import regex
from functools import lru_cache
from datetime import datetime, timedelta
from pathlib import Path
from .money import decimal, positive_int

COLOR = re.compile(r'§[0-9a-fk-orx]|\x1b\[[0-9;]*m', re.I)
DEMO_PATTERN = r'\[DEMO (?P<kind>BUY|SELL)\] (?P<item>.+?) x(?P<qty>\d+) = (?P<amount>[\d .,\u00a0]+(?:kk|k|млн|тыс)?)'

# Verified against messages pasted by the user from Pulse latest.log.
# Anchor the server prefix to avoid treating player chat and auction listings
# as completed trades. Optional backslashes tolerate Markdown-pasted samples.
FUNTIME_PREFIX = (r'^(?:\[\d{2}:\d{2}:\d{2}\] \[Render thread/INFO\]\\?: '
                  r'\[System\] \[CHAT\] )?\[☃\] ')
FUNTIME_AMOUNT = r'(?P<currency>\$)(?P<amount>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,4})?)'
FUNTIME_FIELDS = r'(?P<item>[^\r\n]+?) x(?P<qty>\d+) за ' + FUNTIME_AMOUNT
FUNTIME_PATTERNS = (
    {'name': 'FunTime · покупка (подтверждённый пример)', 'kind': 'purchase', 'enabled': 1,
     'expression': FUNTIME_PREFIX + 'Вы успешно купили ' + FUNTIME_FIELDS + r'![ \t]*\\?\s*$'},
    {'name': 'FunTime · продажа (подтверждённый пример)', 'kind': 'sale', 'enabled': 1,
     'expression': FUNTIME_PREFIX + 'У Вас купили ' + FUNTIME_FIELDS + r' на /ah[ \t]*\\?\s*$'},
)

def install_funtime_patterns(db):
    """Add verified presets once, retaining user edits/deletions and settings.

    Enabling a recognition rule does NOT connect to any file or grant permission.
    """
    key = 'builtin_funtime_patterns:1'
    if db.setting(key, False):
        return
    with db.transaction() as c:
        for p in FUNTIME_PATTERNS:
            if not c.execute('SELECT 1 FROM patterns WHERE name=?', (p['name'],)).fetchone():
                c.execute('INSERT INTO patterns(name,expression,kind,enabled) VALUES(?,?,?,?)',
                          (p['name'],p['expression'],p['kind'],p['enabled']))
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key,'true'))

def clean(text):
    return COLOR.sub('', text)

@lru_cache(maxsize=128)
def validate_pattern(expression):
    if len(expression) > 1200:
        raise ValueError('Шаблон слишком длинный')
    try:
        compiled = regex.compile(expression)
    except regex.error as exc:
        raise ValueError(f'Ошибка шаблона: {exc}') from exc
    if not {'item', 'amount'} <= set(compiled.groupindex):
        raise ValueError('Нужны именованные группы (?P<item>...) и (?P<amount>...)')
    return compiled

def parse_line(line, patterns, date=None):
    line = clean(line[:16384])
    for pattern in patterns:
        if not pattern.get('enabled', True):
            continue
        try:
            match = validate_pattern(pattern['expression']).search(line, timeout=0.025)
        except TimeoutError as exc:
            raise ValueError('Шаблон слишком сложный: превышено время разбора (25 мс)') from exc
        if not match:
            continue
        groups = match.groupdict()
        kind = pattern['kind']
        if kind == 'auto':
            kind = {'BUY': 'purchase', 'SELL': 'sale'}.get(groups.get('kind'))
        if kind not in ('purchase', 'sale'):
            continue
        amount_text = groups['amount']
        # In the observed dollar format commas separate thousands. A single
        # comma in manual Russian input retains its existing decimal meaning.
        if groups.get('currency') == '$' and re.fullmatch(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?', amount_text):
            amount_text = amount_text.replace(',','')
        amount = decimal(amount_text)
        if amount < 0:
            raise ValueError('Отрицательная сумма в логе')
        qty = positive_int(groups['qty']) if groups.get('qty') else None
        item = groups['item'].strip()
        unknown = qty is None or 'шалкер' in item.lower() or 'shulker' in item.lower()
        timestamp = groups.get('date') or date or datetime.now().isoformat(timespec='seconds')
        datetime.fromisoformat(timestamp)
        return {'kind': kind, 'item_name': item, 'qty': qty, 'amount': str(amount), 'unresolved': unknown, 'occurred': timestamp}
    return None

def discover_logs(home=None, roaming=None):
    home = Path(home) if home is not None else Path.home()
    roaming = Path(roaming) if roaming is not None else Path(os.environ.get('APPDATA', home))
    roots = [roaming / '.minecraft', home / '.minecraft',
             home / '.local/share/PrismLauncher/instances', home / '.var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher/instances',
             roaming / 'PrismLauncher/instances', home / '.lunarclient/offline/multiver/logs',
             roaming / '.pulse/game/instances', home / '.pulse/game/instances']
    found = []
    for root in roots:
        if root.exists():
            for pattern in ('logs/latest.log', '*/logs/latest.log', '*/.minecraft/logs/latest.log', '*/minecraft/logs/latest.log', 'latest.log'):
                found.extend(str(p) for p in root.glob(pattern) if p.is_file())
    return sorted(set(found),key=lambda path: Path(path).stat().st_mtime,reverse=True)

class LogTailer:
    """Durable cursor + identity/generation + byte offset provides idempotency.

    Cursor and posted events commit together, including unmatched lines. Rotation
    and truncation start a new generation; an unchanged replay uses source keys.
    Bytes without a newline are retained for the next poll. Read budget: 256 KiB.
    """
    def __init__(self, ledger, path):
        self.ledger = ledger
        if str(path).startswith(('\\\\','//')):
            raise ValueError('Сетевые пути не поддерживаются: выберите локальный latest.log')
        self.path = Path(path).resolve()
        if str(self.path).startswith(('\\\\','//')):
            raise ValueError('Файл должен находиться на локальном диске')
        if self.path.name.lower() != 'latest.log':
            raise ValueError('Разрешён только локальный текстовый файл latest.log')

    def poll(self, patterns):
        db, profile = self.ledger.db, self.ledger.profile
        key = str(self.path)
        st = self.path.stat()
        identity = f'{st.st_dev}:{st.st_ino}'
        row = db.conn.execute('SELECT payload FROM log_cursors WHERE profile=? AND path=?', (profile, key)).fetchone()
        state = json.loads(row[0]) if row else {'offset': st.st_size, 'generation': 0, 'identity': identity}
        with self.path.open('rb') as f:
            if row is None and state['offset']:
                f.seek(state['offset']-1)
                state['discard'] = f.read(1) != b'\n'
            anchor_len = min(state['offset'], 128)
            f.seek(max(0, state['offset']-anchor_len))
            anchor = hashlib.sha256(f.read(anchor_len)).hexdigest()
            changed = state.get('anchor') is not None and anchor != state['anchor']
            if state['identity'] != identity or st.st_size < state['offset'] or changed:
                state.update(offset=0, generation=state['generation']+1, identity=identity)
                for field in ('last_time','date','discard'):
                    state.pop(field,None)
            f.seek(state['offset'])
            chunk = f.read(262144)
            boundary = chunk.rfind(b'\n')
            complete = chunk[:boundary+1] if boundary >= 0 else b''
            offset = state['offset']
            events = []
            current_date = datetime.fromtimestamp(st.st_mtime).date()
            with db.transaction() as c:
                for raw in complete.splitlines(keepends=True):
                    source = hashlib.sha256(f'{key}|{identity}|{state["generation"]}|{offset}|'.encode() + raw).hexdigest()
                    offset += len(raw)
                    if state.pop('discard',False):
                        continue
                    line = raw.decode('utf-8', errors='replace')
                    time_match = re.search(r'\[(\d{2}:\d{2}:\d{2})\]', line)
                    stamp = datetime.combine(current_date, datetime.min.time())
                    if time_match:
                        h, m, s = map(int, time_match[1].split(':'))
                        stamp = stamp.replace(hour=h, minute=m, second=s)
                        if state.get('last_time') and time_match[1] < state['last_time']:
                            current_date = datetime.fromisoformat(state.get('date', str(current_date))).date() + timedelta(days=1)
                            stamp = stamp.replace(year=current_date.year, month=current_date.month, day=current_date.day)
                        elif state.get('date'):
                            current_date = datetime.fromisoformat(state['date']).date()
                            stamp = stamp.replace(year=current_date.year, month=current_date.month, day=current_date.day)
                        state.update(last_time=time_match[1], date=str(current_date))
                    parsed = parse_line(line, patterns, stamp.isoformat(timespec='seconds'))
                    if parsed and not c.execute('SELECT 1 FROM events WHERE profile=? AND source=?', (profile, source)).fetchone():
                        # Avoid helper transactions: the whole poll is atomic.
                        name = parsed.pop('item_name')
                        c.execute('INSERT OR IGNORE INTO items(profile,name) VALUES(?,?)', (profile, name))
                        item = c.execute('SELECT id FROM items WHERE profile=? AND name=?', (profile, name)).fetchone()[0]
                        kind, occurred = parsed.pop('kind'), parsed.pop('occurred')
                        parsed.update(item=item, label=name)
                        cur = c.execute('INSERT INTO events(profile,kind,occurred,payload,status,source) VALUES(?,?,?,?,?,?)', (profile, kind, occurred, json.dumps(parsed,ensure_ascii=False), 'pending' if parsed['unresolved'] else 'ok', source))
                        events.append(cur.lastrowid)
                if boundary < 0 and len(chunk) == 262144:
                    offset += len(chunk)
                    state['discard'] = True
                state['offset'] = offset
                f.seek(max(0, offset-min(offset,128)))
                state['anchor'] = hashlib.sha256(f.read(min(offset,128))).hexdigest()
                c.execute('INSERT OR REPLACE INTO log_cursors VALUES(?,?,?)', (profile, key, json.dumps(state)))
                if events:
                    self.ledger._replay(c)
            return events
