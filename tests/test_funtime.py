"""Synthetic records of a format verified against user-provided evidence.

Names, amounts and times in the public fixture are fictional. No private game
log is included or opened by these tests.
"""
import os
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from funtime_finance.logs import parse_line,FUNTIME_PATTERNS,LogTailer,discover_logs,install_funtime_patterns
from funtime_finance.db import Database
from funtime_finance.engine import Ledger

FIXTURE=Path(__file__).parent/'fixtures/funtime-chat.txt'

class FunTimeTests(unittest.TestCase):
    def setUp(self):
        self.lines=FIXTURE.read_text(encoding='utf-8').splitlines()

    def test_user_sale(self):
        p=parse_line(self.lines[0],FUNTIME_PATTERNS)
        self.assertEqual((p['kind'],p['item_name'],p['qty'],Decimal(p['amount'])),('sale','Тестовое зелье',8,Decimal(1200000)))
        self.assertFalse(p['unresolved'])

    def test_user_purchase_keeps_level_label_without_guessing_xp(self):
        p=parse_line(self.lines[1],FUNTIME_PATTERNS)
        self.assertEqual((p['kind'],p['item_name'],p['qty'],Decimal(p['amount'])),('purchase','Уровень 15',64,Decimal(3200000)))
        self.assertNotIn('points',p)

    def test_listings_and_relistings_are_not_trades(self):
        for i in (2,4):self.assertIsNone(parse_line(self.lines[i],FUNTIME_PATTERNS))

    def test_markdown_escaped_pasted_lines(self):
        for i in (0,1,3):
            escaped=self.lines[i].replace('INFO]:','INFO]\\:')+'\\'
            self.assertEqual(parse_line(escaped,FUNTIME_PATTERNS),parse_line(self.lines[i],FUNTIME_PATTERNS))

    def test_dollar_thousands_and_small_amounts(self):
        for text,expected in [('1,250',1250),('100,000',100000),('999',999),('1,250.50',Decimal('1250.5')),('1234567',1234567)]:
            line=self.lines[0].replace('1,200,000',text)
            self.assertEqual(Decimal(parse_line(line,FUNTIME_PATTERNS)['amount']),expected)
        self.assertIsNone(parse_line(self.lines[0].replace('1,200,000','1,25'),FUNTIME_PATTERNS))

    def test_colors_and_shulker_need_clarification(self):
        line=self.lines[1].replace('Уровень 15','§dШалкеровый ящик§r')
        p=parse_line(line,FUNTIME_PATTERNS)
        self.assertTrue(p['unresolved'])
        self.assertEqual(p['qty'],64)

    def test_player_chat_and_quotes_do_not_create_money(self):
        body=self.lines[0].split('[CHAT] ',1)[1]
        for line in [self.lines[0].replace('[CHAT] ','[CHAT] <Player> '),'Player: '+body,body+' а это пример',self.lines[0].replace('У Вас купили','У Вас не купили')]:
            self.assertIsNone(parse_line(line,FUNTIME_PATTERNS))

    def test_real_sequence_posts_three_trades_once(self):
        with tempfile.TemporaryDirectory() as directory:
            db=Database(Path(directory)/'db.sqlite')
            try:
                ledger=Ledger(db)
                path=Path(directory)/'latest.log'
                path.write_text('',encoding='utf-8')
                tail=LogTailer(ledger,path)
                patterns=db.rows('SELECT * FROM patterns WHERE enabled=1')
                tail.poll(patterns)
                path.write_text('\n'.join(self.lines)+'\n',encoding='utf-8')
                self.assertEqual(len(tail.poll(patterns)),3)
                self.assertEqual(tail.poll(patterns),[])
                self.assertEqual(LogTailer(ledger,path).poll(patterns),[])
                sales=[e for e in ledger.events() if e['kind']=='sale']
                self.assertEqual(len(sales),2)
                self.assertEqual(sum(e['amount'] for e in sales),2400000)
                self.assertEqual(ledger.summary()['balance'],-800000)
                self.assertIsNone(ledger.summary()['profit'])
                bottles=next(r for r in ledger.stock() if r['name']=='Уровень 15')
                self.assertEqual(bottles['qty'],64)
                self.assertEqual(bottles['value'],3200000)
            finally:db.close()

    def test_presets_upgrade_without_overwriting_disabled_or_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'db.sqlite'
            db=Database(path)
            with db.conn:
                db.conn.execute('UPDATE patterns SET enabled=0')
                db.conn.execute('DELETE FROM patterns WHERE kind=?',('sale',))
            install_funtime_patterns(db)
            self.assertEqual(len(db.rows('SELECT * FROM patterns')),1)
            db.close()
            db=Database(path)
            try:
                self.assertEqual(len(db.rows('SELECT * FROM patterns')),1)
                self.assertEqual(db.rows('SELECT * FROM patterns')[0]['enabled'],0)
                self.assertFalse(db.setting('admin_permission',False))
                self.assertEqual(db.rows('SELECT * FROM log_cursors'),[])
            finally:db.close()

    def test_upgrade_existing_database_keeps_data_and_custom_pattern(self):
        with tempfile.TemporaryDirectory() as directory:
            db=Database(Path(directory)/'db.sqlite')
            try:
                ledger=Ledger(db)
                item=ledger.item('Мой ресурс')
                ledger.post('purchase',dict(item=item,qty=10,amount=123))
                with db.conn:
                    db.conn.execute('DELETE FROM patterns')
                    db.conn.execute('DELETE FROM settings WHERE key=?',('builtin_funtime_patterns:1',))
                    db.conn.execute('INSERT INTO patterns(name,expression,kind,enabled) VALUES(?,?,?,?)',('Мой',r'(?P<item>abc)(?P<amount>123)','sale',0))
                install_funtime_patterns(db)
                self.assertEqual(len(db.rows('SELECT * FROM patterns')),3)
                self.assertEqual(db.rows('SELECT * FROM patterns WHERE name=?',('Мой',))[0]['enabled'],0)
                self.assertEqual(ledger.stock()[0]['value'],123)
            finally:db.close()

    def test_pulse_discovery_uses_game_instances_and_sorts_by_freshness(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            home=root/'home';roaming=root/'roaming'
            old=roaming/'.minecraft/logs/latest.log'
            pulse=roaming/'.pulse/game/instances/pulse-26.3/logs/latest.log'
            other=home/'.pulse/game/instances/custom/logs/latest.log'
            launcher=roaming/'.pulse/launcher/logs/latest.log'
            for index,path in enumerate((old,pulse,other,launcher)):
                path.parent.mkdir(parents=True,exist_ok=True)
                path.touch()
                os.utime(path,(100+index,100+index))
            self.assertEqual(discover_logs(home,roaming),[str(other),str(pulse),str(old)])

if __name__=='__main__':unittest.main()
