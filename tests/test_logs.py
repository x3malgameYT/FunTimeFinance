import tempfile
import unittest
from pathlib import Path
from funtime_finance.db import Database
from funtime_finance.engine import Ledger
from funtime_finance.logs import LogTailer,parse_line,clean,DEMO_PATTERN,validate_pattern

PATTERNS=[dict(expression=DEMO_PATTERN,kind='auto',enabled=True)]

class LogTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Database(Path(self.temp.name)/'db.sqlite')
        self.ledger=Ledger(self.db)
        self.path=Path(self.temp.name)/'latest.log'
        self.path.write_bytes(b'old history\n')
        self.tail=LogTailer(self.ledger,self.path)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def append(self,text):
        with self.path.open('ab') as f:f.write(text.encode())

    def test_parse_color_and_numbers(self):
        p=parse_line('[12:30:01] §a[DEMO BUY] Сахар x64 = 1,49kk',PATTERNS)
        self.assertEqual(p['item_name'],'Сахар')
        self.assertEqual(p['qty'],64)
        self.assertEqual(p['amount'],'1490000.00')
        self.assertFalse(p['unresolved'])
        self.assertEqual(clean('\x1b[31m§x§f§f§0§0§0§0abc'),'abc')

    def test_shulker_pending_sale(self):
        p=parse_line('[DEMO SELL] Шалкер x1 = 5 000 000',PATTERNS)
        self.assertTrue(p['unresolved'])
        self.assertEqual(p['kind'],'sale')

    def test_unknown_formats_and_disabled_patterns_ignored(self):
        self.assertIsNone(parse_line('Настоящий неизвестный формат',PATTERNS))
        self.assertIsNone(parse_line('[DEMO BUY] Сахар x1 = 10',[dict(PATTERNS[0],enabled=False)]))
        with self.assertRaises(ValueError):validate_pattern('(?P<item>.*)')

    def test_only_new_lines_and_no_duplicate_after_restart(self):
        self.assertEqual(self.tail.poll(PATTERNS),[])
        self.append('[12:00:00] [DEMO BUY] Сахар x64 = 1000\n')
        self.assertEqual(len(self.tail.poll(PATTERNS)),1)
        self.assertEqual(self.tail.poll(PATTERNS),[])
        self.tail=LogTailer(self.ledger,self.path)
        self.assertEqual(self.tail.poll(PATTERNS),[])
        self.assertEqual(len(self.ledger.events()),1)

    def test_partial_utf8_line(self):
        self.tail.poll(PATTERNS)
        raw='[DEMO BUY] Светопыль x16 = 2000\n'.encode()
        with self.path.open('ab') as f:f.write(raw[:19])
        self.assertEqual(self.tail.poll(PATTERNS),[])
        with self.path.open('ab') as f:f.write(raw[19:])
        self.assertEqual(len(self.tail.poll(PATTERNS)),1)
        self.assertEqual(self.ledger.events()[0]['item_name'],'Светопыль')

    def test_identical_messages_at_different_offsets_are_real_trades(self):
        self.tail.poll(PATTERNS)
        self.append('[DEMO BUY] Сахар x1 = 10\n'*2)
        self.assertEqual(len(self.tail.poll(PATTERNS)),2)
        self.assertEqual(self.ledger.stock()[0]['qty'],2)

    def test_truncation_and_replacement(self):
        self.tail.poll(PATTERNS)
        self.append('[DEMO BUY] Сахар x1 = 10\n')
        self.tail.poll(PATTERNS)
        self.path.write_text('[DEMO BUY] Сахар x2 = 20\n',encoding='utf-8')
        self.assertEqual(len(self.tail.poll(PATTERNS)),1)
        self.path.rename(self.path.with_name('previous.log'))
        self.path.write_text('[DEMO BUY] Сахар x3 = 30\n',encoding='utf-8')
        self.assertEqual(len(self.tail.poll(PATTERNS)),1)
        self.assertEqual(self.ledger.stock()[0]['qty'],6)

    def test_equal_size_rewrite_detected(self):
        self.tail.poll(PATTERNS)
        self.append('[DEMO BUY] Сахар x1 = 10\n')
        self.tail.poll(PATTERNS)
        content=self.path.read_text(encoding='utf-8').replace('x1','x2')
        self.path.write_text(content,encoding='utf-8')
        self.assertEqual(len(self.tail.poll(PATTERNS)),1)
        self.assertEqual(self.ledger.stock()[0]['qty'],3)

    def test_only_latest_log(self):
        with self.assertRaises(ValueError):LogTailer(self.ledger,self.path.with_name('other.log'))

    def test_regex_time_budget(self):
        bad=[dict(expression=r'(?P<item>(a|aa)+)(?P<amount>b)$',kind='sale')]
        with self.assertRaisesRegex(ValueError,'25 мс'):
            parse_line('a'*4000+'!',bad)

    def test_huge_unterminated_line_does_not_stall_cursor(self):
        self.tail.poll(PATTERNS)
        self.append('a'*300000)
        self.tail.poll(PATTERNS)
        self.append('\n[DEMO BUY] Сахар x1 = 10\n')
        self.assertEqual(len(self.tail.poll(PATTERNS)),1)

    def test_midnight_date_rollover(self):
        self.tail.poll(PATTERNS)
        self.append('[23:59:59] [DEMO BUY] Сахар x1 = 10\n[00:00:01] [DEMO BUY] Сахар x1 = 10\n')
        self.tail.poll(PATTERNS)
        dates=sorted(e['occurred'] for e in self.ledger.events())
        from datetime import datetime
        self.assertEqual((datetime.fromisoformat(dates[1])-datetime.fromisoformat(dates[0])).total_seconds(),2)

    def test_failed_batch_rolls_back_events_and_cursor(self):
        self.tail.poll(PATTERNS)
        self.append('[DEMO BUY] Сахар x1 = 10\n[DEMO BUY] Светопыль x0 = 20\n')
        with self.assertRaises(ValueError):self.tail.poll(PATTERNS)
        self.assertEqual(self.ledger.events(),[])
        fixed=self.path.read_text(encoding='utf-8').replace('x0','x2')
        self.path.write_text(fixed,encoding='utf-8')
        self.assertEqual(len(self.tail.poll(PATTERNS)),2)

if __name__=='__main__':unittest.main()
