import os, unittest
from unittest.mock import patch
from backend.commerce import shipment_payload, shipping_label
class ShippingTests(unittest.TestCase):
    @patch.dict(os.environ,{"GHN_PARCEL_WEIGHT":"500","GHN_PARCEL_LENGTH":"30","GHN_PARCEL_WIDTH":"25","GHN_PARCEL_HEIGHT":"5"})
    def test_prepaid(self):
        row={"id":"order-test","address_snapshot":{"recipient":"Test","phone":"+84901234567","street":"Test street","ward_name":"Phường test","province_name":"Tỉnh test"}}
        d=shipment_payload(row,2)
        self.assertEqual(d["cod_amount"],0);self.assertEqual(d["payment_type_id"],1)
        self.assertEqual(d["client_order_code"],"order-test")
        self.assertEqual(d["weight"],1000)
        self.assertEqual(d["to_phone"],"0901234567")
    @patch("backend.commerce.ghn_call",return_value={"token":"test-valid-token"})
    def test_label(self,call):
        self.assertTrue(shipping_label("GHN123").endswith("token=test-valid-token"))
        call.assert_called_once_with("print",{"order_codes":["GHN123"]})
