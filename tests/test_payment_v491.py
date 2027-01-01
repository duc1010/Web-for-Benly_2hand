import os, unittest
from datetime import datetime, timezone
from unittest.mock import patch
from backend.commerce import RESERVE_SECONDS,provider_state,payment_payload,signature

class PaymentSafety(unittest.TestCase):
    def setUp(self):
        self.intent={"code":17,"amount":300000,"provider_link_id":"test-link","order_id":"test-order"}
        self.data={"id":"test-link","orderCode":17,"amount":300000,"amountPaid":0,"amountRemaining":300000,"status":"PENDING"}
    def test_two_minutes_and_signature(self):
        self.assertEqual(RESERVE_SECONDS,120)
        deadline=datetime.fromtimestamp(1900000120,timezone.utc)
        with patch.dict(os.environ,{"PAYOS_CHECKSUM_KEY":"test","BENLY_PUBLIC_URL":"https://example.com"}):
            data=payment_payload(self.intent,deadline)
            self.assertEqual(data.pop("expiredAt"),1900000120)
            sig=data.pop("signature")
            self.assertEqual(sig,signature(data))
    def test_pending_not_paid(self):
        self.assertEqual(provider_state(self.intent,self.data),"pending")
    def test_exact_paid(self):
        self.assertEqual(provider_state(self.intent,{**self.data,"status":"PAID","amountPaid":300000,"amountRemaining":0}),"paid")
    def test_partial_mismatch(self):
        for patchdata in [{"amountPaid":100000,"amountRemaining":200000},{"amount":400000},{"id":"other"},{"amountPaid":350000,"amountRemaining":0,"status":"PAID"},{"amountPaid":None}]:
            self.assertEqual(provider_state(self.intent,{**self.data,**patchdata}),"review")
    def test_only_terminal_zero_releases(self):
        for status in ["CANCELLED","EXPIRED"]:
            self.assertEqual(provider_state(self.intent,{**self.data,"status":status}),"expired")
            self.assertEqual(provider_state(self.intent,{**self.data,"status":status,"amountPaid":20000}),"review")
        self.assertEqual(provider_state(self.intent,{**self.data,"status":"UNKNOWN"}),"pending")
if __name__=="__main__":unittest.main()
