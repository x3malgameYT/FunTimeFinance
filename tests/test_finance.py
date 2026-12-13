import json
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from funtime_finance.db import Database
from funtime_finance.engine import Ledger
from funtime_finance.money import decimal,purchase_calculator
from funtime_finance.demo import seed_demo

class FinanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Database(Path(self.temp.name)/'test.db')
        self.ledger=Ledger(self.db)
        self.sugar=self.ledger.item('Сахар')
        self.potion=self.ledger.item('Зелье',1)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def post(self,kind,item,qty,amount=0,**extra):
        return self.ledger.post(kind,dict(item=item,qty=qty,amount=amount,**extra))

    def event(self,key):
        return next(r for r in self.ledger.events() if r['id']==key)

    def stock(self,key):
        return next(r for r in self.ledger.stock() if r['id']==key)

    def recipe(self,**kwargs):
        p=dict(item=self.potion,qty=3,ingredients=[dict(item=self.sugar,qty=2)],xp=0,extra=6,price=40)
        p.update(kwargs)
        return self.ledger.save_recipe('Рецепт',p)

    def test_weighted_cost_and_later_purchase_does_not_revalue_sale(self):
        self.post('purchase',self.sugar,10,100)
        self.post('purchase',self.sugar,10,300)
        sale=self.post('sale',self.sugar,5,200)
        self.assertEqual(self.event(sale)['cost'],100)
        self.post('purchase',self.sugar,10,1000)
        self.assertEqual(self.event(sale)['cost'],100)
        self.assertEqual(self.stock(self.sugar)['value'],1300)
        self.assertEqual(self.stock(self.sugar)['qty'],25)

    def test_backdated_new_purchase_does_not_revalue_history(self):
        self.post('purchase',self.sugar,10,100)
        sale=self.post('sale',self.sugar,2,40)
        self.ledger.post('purchase',dict(item=self.sugar,qty=10,amount=1000),occurred='2020-01-01T00:00:00')
        self.assertEqual(self.event(sale)['cost'],20)

    def test_unknown_cost_never_invents_profit(self):
        sale=self.post('sale',self.sugar,4,100)
        self.assertIsNone(self.event(sale)['profit'])
        self.assertIsNone(self.ledger.summary()['profit'])
        self.assertEqual(self.event(sale)['status'],'unknown_cost')

    def test_cashflow_and_profit_no_double_count(self):
        self.post('purchase',self.sugar,10,100)
        self.post('sale',self.sugar,5,150)
        self.ledger.post('expense',dict(amount=20))
        s=self.ledger.summary()
        self.assertEqual(s['profit'],80)
        self.assertEqual(s['cash_flow'],30)
        self.assertEqual(s['stock_value'],50)

    def test_pending_purchase_counts_cash_only_then_resolves(self):
        key=self.post('purchase',self.sugar,None,500,unresolved=True)
        self.assertEqual(self.ledger.summary()['balance'],-500)
        self.assertEqual(self.stock(self.sugar)['qty'],0)
        self.ledger.resolve(key,[dict(item=self.sugar,qty=1728)])
        self.assertEqual(self.stock(self.sugar)['qty'],1728)
        self.assertEqual(self.stock(self.sugar)['value'],500)
        self.assertEqual(self.ledger.summary()['balance'],-500)

    def test_mixed_contents_allocation_conserves_value(self):
        key=self.post('purchase',self.sugar,None,100,unresolved=True)
        self.ledger.resolve(key,[dict(item=self.sugar,qty=2),dict(item=self.potion,qty=1)])
        self.assertEqual(sum(r['value'] for r in self.ledger.stock()),100)
        self.assertEqual(self.stock(self.sugar)['qty'],2)
        self.assertEqual(self.stock(self.potion)['qty'],1)

    def test_production_cost_and_undo(self):
        self.post('purchase',self.sugar,10,100)
        recipe=self.recipe()
        plan=self.ledger.production_plan(recipe,2)
        self.assertEqual(plan['cost'],52)
        self.assertEqual(plan['max_output'],15)
        key=self.ledger.produce(recipe,2)
        self.assertEqual(self.stock(self.sugar)['qty'],6)
        self.assertEqual(self.stock(self.potion)['qty'],6)
        self.assertEqual(self.stock(self.potion)['value'],52)
        self.ledger.delete(key)
        self.assertEqual(self.stock(self.sugar)['qty'],10)
        self.assertEqual(self.stock(self.potion)['qty'],0)

    def test_undo_used_production_is_blocked(self):
        self.post('purchase',self.sugar,10,100)
        key=self.ledger.produce(self.recipe(),1)
        self.post('sale',self.potion,1,100)
        with self.assertRaises(ValueError):self.ledger.delete(key)
        self.assertEqual(self.stock(self.potion)['qty'],2)

    def test_insufficient_production_is_atomic(self):
        recipe=self.recipe()
        with self.assertRaises(ValueError):self.ledger.produce(recipe,1)
        self.assertEqual(len(self.ledger.events()),0)

    def test_edit_breaking_production_rolls_back(self):
        buy=self.post('purchase',self.sugar,10,100)
        self.ledger.produce(self.recipe(),2)
        with self.assertRaises(ValueError):
            self.ledger.edit(buy,'purchase',dict(item=self.sugar,qty=1,amount=10),'2026-01-01T00:00:00')
        self.assertEqual(self.event(buy)['payload']['qty'],10)
        self.assertEqual(self.stock(self.sugar)['qty'],6)

    def test_experience_remainder_and_cost(self):
        self.post('farm',self.sugar,100)
        self.ledger.post('xp_buy',dict(bottles=2,points=100,amount=400))
        recipe=self.recipe(xp=30,extra=0)
        key=self.ledger.produce(recipe,2)
        self.assertEqual(self.event(key)['cost'],120)
        xp=self.db.setting('xp:1')
        self.assertEqual(decimal(xp['qty']),140)
        self.assertEqual(decimal(xp['value']),280)
        self.ledger.produce(recipe,1,xp_used=10)
        self.assertEqual(decimal(self.db.setting('xp:1')['qty']),130)

    def test_manual_adjustment_and_free_farm(self):
        self.post('farm',self.sugar,10)
        self.assertEqual(self.stock(self.sugar)['average'],0)
        self.post('adjust',self.sugar,4,400)
        self.assertEqual(self.stock(self.sugar)['qty'],4)
        self.assertEqual(self.ledger.summary()['balance'],0)
        self.assertEqual(self.stock(self.sugar)['average'],100)

    def test_idempotent_source(self):
        first=self.ledger.post('purchase',dict(item=self.sugar,qty=1,amount=10),source='one')
        second=self.ledger.post('purchase',dict(item=self.sugar,qty=1,amount=10),source='one')
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(self.stock(self.sugar)['qty'],1)

    def test_profiles_isolated(self):
        with self.db.conn:key=self.db.conn.execute("INSERT INTO profiles(name) VALUES('Анархия 2')").lastrowid
        other=Ledger(self.db,key)
        with self.assertRaises(ValueError):other.post('purchase',dict(item=self.sugar,qty=1,amount=5))
        self.assertEqual(other.events(),[])
        self.assertEqual(other.stock(),[])

    def test_export_import_new_profile_and_backup(self):
        self.post('purchase',self.sugar,10,100)
        self.ledger.produce(self.recipe(),1)
        path=Path(self.temp.name)/'export.json'
        self.ledger.export_data(path)
        key=self.ledger.import_data(path,'Импорт')
        other=Ledger(self.db,key)
        self.assertEqual(other.summary(),self.ledger.summary() | {'hourly':other.summary()['hourly']})
        self.assertEqual(len(other.recipes()),1)
        backup=Path(self.temp.name)/'backup.db'
        self.db.backup(backup)
        with self.assertRaises(ValueError):self.db.backup(backup)
        restored=Database(backup)
        self.assertEqual(len(Ledger(restored).events()),2)
        restored.close()

    def test_invalid_import_is_atomic(self):
        path=Path(self.temp.name)/'bad.json'
        path.write_text(json.dumps(dict(format='funtime-finance',version=1,items=[],events=[dict(kind='sale',payload='{}',occurred='bad')],recipes=[])))
        with self.assertRaises(Exception):self.ledger.import_data(path,'Плохой')
        self.assertEqual(len(self.db.rows('SELECT * FROM profiles')),1)

    def test_demo_seed_is_idempotent(self):
        seed_demo(self.db)
        count=len(self.ledger.events())
        seed_demo(self.db)
        self.assertEqual(len(self.ledger.events()),count)
        self.assertGreater(count,20)

    def test_numbers(self):
        for text,value in [('1 490 000',1490000),('1,49 млн',1490000),('1.49kk',1490000),('1,234,567',1234567),('1.234.567,5',1234567.5),('1,234,567.5',1234567.5),('1\u202f000',1000)]:
            self.assertEqual(decimal(text),Decimal(str(value)))
        for bad in ('NaN','Infinity','oops','1.22.3'):
            with self.assertRaises(ValueError):decimal(bad)

    def test_calculator(self):
        result=purchase_calculator(100,10,100,20,150)
        self.assertEqual(result['max_purchase'],700)
        self.assertEqual(result['target_profit'],200)
        with self.assertRaises(ValueError):purchase_calculator(10,1,0,100)

    def test_negative_experience_and_self_ingredient_rejected(self):
        self.post('farm',self.sugar,10)
        for payload in [dict(item=self.potion,qty=1,ingredients=[dict(item=self.sugar,qty=1)],xp_used=-1,extra=0,amount=0),dict(item=self.potion,qty=1,ingredients=[dict(item=self.potion,qty=1)],xp_used=0,extra=0,amount=0)]:
            with self.assertRaises(ValueError):self.ledger.post('production',payload)
        self.assertEqual(self.stock(self.sugar)['qty'],10)

if __name__=='__main__':unittest.main()
