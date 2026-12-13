import json
import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from contextlib import closing

SCHEMA = '''
CREATE TABLE IF NOT EXISTS profiles(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, demo INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, profile INTEGER NOT NULL REFERENCES profiles(id), name TEXT NOT NULL, stack INTEGER NOT NULL DEFAULT 64 CHECK(stack BETWEEN 1 AND 64), UNIQUE(profile,name));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, profile INTEGER NOT NULL REFERENCES profiles(id), kind TEXT NOT NULL, occurred TEXT NOT NULL, payload TEXT NOT NULL, cost TEXT, status TEXT NOT NULL, source TEXT, comment TEXT NOT NULL DEFAULT '', UNIQUE(profile,source));
CREATE TABLE IF NOT EXISTS stock(profile INTEGER NOT NULL, item INTEGER NOT NULL REFERENCES items(id), qty INTEGER NOT NULL, value TEXT NOT NULL, last_price TEXT, PRIMARY KEY(profile,item));
CREATE TABLE IF NOT EXISTS recipes(id INTEGER PRIMARY KEY, profile INTEGER NOT NULL REFERENCES profiles(id), name TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS patterns(id INTEGER PRIMARY KEY, name TEXT NOT NULL, expression TEXT NOT NULL, kind TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS log_cursors(profile INTEGER NOT NULL, path TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(profile,path));
CREATE INDEX IF NOT EXISTS events_profile_time ON events(profile,occurred);
'''

def data_directory():
    override = os.environ.get('FUNTIME_DATA_DIR')
    if override:
        return Path(override)
    if os.name == 'nt':
        return Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'FunTimeFinance'
    return Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'funtime-finance'

class Database:
    def __init__(self, path=None):
        self.path = Path(path) if path else data_directory() / 'finance.db'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA foreign_keys=ON')
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.execute('PRAGMA busy_timeout=5000')
        version = self.conn.execute('PRAGMA user_version').fetchone()[0]
        if version > 1:
            raise ValueError('База создана более новой версией приложения')
        if version < 1:
            self.conn.executescript('BEGIN;\n' + SCHEMA + '\nPRAGMA user_version=1; COMMIT;')
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO profiles(id,name,demo) VALUES(1,'Демонстрация',1)")
        from .logs import install_funtime_patterns
        install_funtime_patterns(self)

    @contextmanager
    def transaction(self):
        with self.conn:
            yield self.conn

    def rows(self, sql, args=()):
        return [dict(r) for r in self.conn.execute(sql, args)]

    def setting(self, key, default=None):
        row = self.conn.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key, value):
        with self.conn:
            self.conn.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, json.dumps(value, ensure_ascii=False)))

    def backup(self, path):
        destination = Path(path)
        if destination.resolve() == self.path.resolve():
            raise ValueError('Выберите другой файл для резервной копии')
        if destination.exists():
            raise ValueError('Файл уже существует. Выберите новое имя')
        with closing(sqlite3.connect(destination)) as target:
            self.conn.backup(target)

    def close(self):
        self.conn.close()
