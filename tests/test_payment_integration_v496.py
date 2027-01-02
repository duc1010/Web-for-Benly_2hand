"""Real Postgres locking tests using ONLY benly_test; fake payOS, no money/API calls."""
import os, unittest, threading, tempfile
from pathlib import Path
from PIL import Image
from psycopg.types.json import Jsonb
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from datetime import datetime, timezone
from fastapi import HTTPException, Request
from backend import commerce as co
from backend.db import connect, init_db

@unittest.skipUnless(os.getenv("BENLY_TEST_DATABASE")=="1" and os.getenv("POSTGRES_DB")=="benly_test","isolated database required")
class PaymentIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):init_db()
    def setUp(self):
        self.state={};self.lock=threading.Lock()
        self.env=patch.dict(os.environ,{"PAYOS_CLIENT_ID":"fake","PAYOS_API_KEY":"fake","PAYOS_CHECKSUM_KEY":"fake-key","BENLY_PUBLIC_URL":"https://example.invalid","BENLY_CHECKOUT_ENABLED":"true","BENLY_REQUIRE_VERIFIED_EMAIL":"false","GHN_ENABLED":"false","BENLY_FLAT_SHIPPING_FEE":"20000","BENLY_SMTP_HOST":""})
        self.env.start();self.addCleanup(self.env.stop)
        self.provider=patch.object(co,"payos_request",side_effect=self.fake_provider);self.provider.start();self.addCleanup(self.provider.stop)
        self.users=[];self.product="test-"+str(uuid4())
        with connect() as c:
            for _ in range(2):
                uid=uuid4();email=f"{uid}@example.invalid"
                c.execute("INSERT INTO customer_accounts(id,email,name,salt,password_hash) VALUES(%s,%s,'Test','salt','hash')",(uid,email))
                c.execute("INSERT INTO customer_addresses(customer_id,recipient,phone,province_id,province_name,ward_code,ward_name,street) VALUES(%s,'Test','0901234567','1','Test city','2','Test ward','Test street')",(uid,))
                self.users.append({"id":uid,"email":email,"email_verified_at":None})
            c.execute("INSERT INTO products(id,source_account,source_type,source_key,name,price,status) VALUES(%s,'benly_2hand','test',%s,'Test garment',350000,'available')",(self.product,self.product))
    def fake_provider(self,method,path,payload=None):
        with self.lock:
            if method=="POST" and not path:
                code=payload["orderCode"]
                self.assertLessEqual(payload["expiredAt"]-int(datetime.now(timezone.utc).timestamp()),120)
                link=f"fake-link-{code:010}"
                self.state[code]={"id":link,"orderCode":code,"amount":payload["amount"],"amountPaid":0,"amountRemaining":payload["amount"],"status":"PENDING"}
                return {"paymentLinkId":link,"currency":"VND","checkoutUrl":"https://pay.payos.vn/web/"+link,**self.state[code]}
            code=int(path.split("/")[1])
            if method=="POST" and path.endswith("/cancel"):
                if self.state[code]["amountPaid"]==0:self.state[code]["status"]="CANCELLED"
            return dict(self.state[code])
    def create(self,user):
        req=Request({"type":"http","client":("test-"+str(user["id"]),1234),"headers":[]})
        data=co.Checkout(product_ids=[self.product],method="qr",request_id=uuid4(),expected_amount=370000)
        return co.checkout(data,req,user)
    def intent(self,oid):
        with connect() as c:return c.execute("SELECT * FROM payment_intents WHERE order_id=%s",(oid,)).fetchone()
    def expire(self,oid):
        with connect() as c:c.execute("UPDATE orders SET reserve_until=now()-interval '1 second' WHERE id=%s",(oid,))
    def status(self):
        with connect() as c:return c.execute("SELECT status FROM products WHERE id=%s",(self.product,)).fetchone()["status"]
    def test_two_buyers_one_item_expire_and_late_payment(self):
        barrier=threading.Barrier(2)
        def attempt(u):
            barrier.wait()
            try:return self.create(u)
            except HTTPException as e:return e.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:out=list(pool.map(attempt,self.users))
        self.assertEqual(sum(isinstance(x,dict) for x in out),1)
        self.assertIn(409,out)
        winner=next(x for x in out if isinstance(x,dict));loser=self.users[out.index(409)]
        self.assertEqual(self.status(),"reserved")
        self.assertGreater((winner["reserve_until"]-datetime.now(timezone.utc)).total_seconds(),100)
        intent=self.intent(winner["id"]);self.expire(winner["id"]);co.reconcile_payment(intent["code"])
        self.assertEqual(self.status(),"available")
        other=self.create(loser);self.assertEqual(self.status(),"reserved")
        self.state[intent["code"]].update(status="PAID",amountPaid=370000,amountRemaining=0)
        co.reconcile_payment(intent["code"])
        self.assertEqual(self.status(),"reserved")
        self.assertEqual(self.intent(winner["id"])["status"],"review")
        self.assertEqual(self.intent(other["id"])["status"],"pending")
    def test_paid_and_duplicate_webhook(self):
        order=self.create(self.users[0]);i=self.intent(order["id"]);code=i["code"]
        self.state[code].update(status="PAID",amountPaid=370000,amountRemaining=0)
        data={"orderCode":code,"amount":370000,"currency":"VND","code":"00","reference":"mock-ref","paymentLinkId":i["provider_link_id"]}
        body={"code":"00","data":data,"signature":co.signature(data)}
        co.payos_webhook(body);co.payos_webhook(body)
        self.assertEqual(self.status(),"sold");self.assertEqual(self.intent(order["id"])["status"],"paid")
        with connect() as c:self.assertEqual(c.execute("SELECT count(*) AS n FROM payment_events WHERE payment_code=%s",(code,)).fetchone()["n"],1)
    def test_paid_item_archive_timestamp_and_customer_image(self):
        # Isolated DB + temporary media only: old receipts can resolve the exact garment
        # photo by product ID regardless of current archive status.
        from backend import main
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            Image.new("RGB",(12,12),"gray").save(root/"garment.jpg")
            with connect() as c:
                c.execute("UPDATE products SET media=%s WHERE id=%s",(Jsonb([{"type":"image","url":"/media/garment.jpg"},{"type":"image","url":"https://example.invalid/private"}]),self.product))
            with patch.dict(os.environ,{"MEDIA_ROOT":tmp}),patch.object(main,"MEDIA",root):
                order=self.create(self.users[0])
                intent=self.intent(order["id"])
                self.state[intent["code"]].update(status="PAID",amountPaid=370000,amountRemaining=0)
                co.reconcile_payment(intent["code"])
                product=next(p for p in main.products() if p["id"]==self.product)
                self.assertTrue(product["sold"])
                self.assertEqual(product["sold_at"],self.intent(order["id"])["paid_at"])
                self.assertFalse(any(p["id"]==self.product for p in main.stock_snapshot()["items"]))
                receipt=co.customer_orders(self.users[0])[0]
                self.assertEqual(receipt["id"],order["id"])
                self.assertEqual(receipt["items"][0]["image"],"/media/garment.jpg")
                self.assertEqual(receipt["items"][0]["price"],350000)
                self.assertNotIn("media",receipt["items"][0])
                self.assertEqual(co.customer_orders(self.users[1]),[])
                # Not in the current public catalog, but receipt still works.
                with connect() as c:c.execute("UPDATE products SET status='hidden' WHERE id=%s",(self.product,))
                self.assertEqual(co.customer_orders(self.users[0])[0]["items"][0]["image"],"/media/garment.jpg")
                self.assertFalse(any(p["id"]==self.product for p in main.products()))
    def test_outage_does_not_release_stock(self):
        order=self.create(self.users[0]);i=self.intent(order["id"]);self.expire(order["id"])
        with patch.object(co,"payos_request",side_effect=HTTPException(503,"offline")):co.reconcile_payment(i["code"])
        self.assertEqual(self.status(),"reserved")
        self.assertEqual(self.intent(order["id"])["status"],"pending")
        co.reconcile_payment(i["code"]);self.assertEqual(self.status(),"available")
