import unittest
from datetime import datetime,timezone,timedelta
from backend.stock_policy import classify
class StockTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.p={"name":"BAGGY JEANS","price":280000,"category":"Jeans","status":"review","inferred_status":"unknown","caption":"Giá: 280","posted_at":self.now,"measurements":{"waist_unspecified_cm":"84–90","length_cm":104,"leg_opening_cm":30,"thigh_cm":34},"media":[{"type":"image"}]}
    def test_default(self):self.assertEqual(classify(self.p,now=self.now),"review")
    def test_sold(self):self.assertEqual(classify({**self.p,"inferred_status":"sold"}),"sold")
    def test_opt_in(self):self.assertEqual(classify(self.p,True,self.now),"available")
    def test_old(self):self.assertEqual(classify({**self.p,"posted_at":self.now-timedelta(days=31)},True,self.now),"available")
    def test_missing(self):self.assertEqual(classify({**self.p,"measurements":{}},True,self.now),"review")
    def test_reserved(self):self.assertEqual(classify({**self.p,"status":"reserved","inferred_status":"sold"},True,self.now),"reserved")
    def test_ambiguous(self):self.assertEqual(classify({**self.p,"caption":"SOLD? Còn hàng?"},True,self.now),"review")

    def test_category_not_required(self):self.assertEqual(classify({**self.p,"category":""},True,self.now),"available")

    def test_conflicting_available_marker(self):self.assertEqual(classify({**self.p,"inferred_status":"available","caption":"SOLD?\nCòn hàng"},True,self.now),"review")
    def test_empty_caption(self):self.assertEqual(classify({**self.p,"caption":""},True,self.now),"review")
    def test_sold_never_reopens(self):self.assertEqual(classify({**self.p,"status":"sold"},True,self.now),"sold")

    def test_missing_optional_thigh(self):
        m={k:v for k,v in self.p["measurements"].items() if k!="thigh_cm"}
        self.assertEqual(classify({**self.p,"measurements":m},True,self.now),"available")
    def test_pending_never_available(self):
        self.assertEqual(classify({**self.p,"caption":"Jeans ❌PENDING❌\nGiá: 280"},True,self.now),"sold")

    def test_upper_ready(self):
        p={**self.p,"name":"CUSTOM","category":"","caption":"Ngang: 57 | Dài: 76\nGiá: 130","measurements":{"width_cm":57,"length_cm":76}}
        self.assertEqual(classify(p,True),"available")
        self.assertEqual(classify(p,False),"review")
        self.assertEqual(classify({**p,"price":None},True),"review")
        self.assertEqual(classify({**p,"measurements":{"length_cm":76}},True),"review")
        self.assertEqual(classify({**p,"measurements":{**p["measurements"],"waist_flat_cm":40}},True),"review")
        self.assertEqual(classify({**p,"caption":"❌PENDING❌\n"+p["caption"]},True),"sold")
