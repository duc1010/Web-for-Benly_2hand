import os, unittest
from unittest.mock import patch
from backend.commerce import shipment_payload, shipping_label, parcel_info, shipping_fee
from fastapi import HTTPException
class ShippingTests(unittest.TestCase):
    @patch.dict(os.environ,{"GHN_PARCEL_WEIGHT":"500","GHN_PARCEL_EXTRA_WEIGHT":"300","GHN_PARCEL_LENGTH":"30","GHN_PARCEL_WIDTH":"25","GHN_PARCEL_HEIGHT":"5"})
    def test_prepaid(self):
        row={"id":"order-test","address_snapshot":{"recipient":"Test","phone":"+84901234567","street":"Test street","ward_name":"Phường test","province_name":"Tỉnh test"}}
        d=shipment_payload(row,2)
        self.assertEqual(d["cod_amount"],0);self.assertEqual(d["payment_type_id"],1)
        self.assertEqual(d["client_order_code"],"order-test")
        self.assertEqual(d["weight"],800)
        self.assertEqual(d["height"],10)
        self.assertEqual(d["to_phone"],"0901234567")
    @patch("backend.commerce.ghn_call",return_value={"token":"test-valid-token"})
    def test_label(self,call):
        self.assertTrue(shipping_label("GHN123").endswith("token=test-valid-token"))
        call.assert_called_once_with("print",{"order_codes":["GHN123"]})


class BenlyParcelTests(unittest.TestCase):
    @patch.dict(os.environ,{"GHN_PARCEL_WEIGHT":"500","GHN_PARCEL_EXTRA_WEIGHT":"300","GHN_PARCEL_LENGTH":"30","GHN_PARCEL_WIDTH":"25","GHN_PARCEL_HEIGHT":"5"})
    def test_benly_stack(self):
        for count,weight,height in [(1,500,5),(2,800,10),(3,1100,15),(10,3200,50),(30,9200,150)]:
            self.assertEqual(parcel_info(count),{"weight":weight,"length":30,"width":25,"height":height})
        for invalid in [0,-1,41]:
            with self.assertRaises(HTTPException):
                parcel_info(invalid)

    @patch.dict(os.environ,{"GHN_ENABLED":"true","GHN_PARCEL_WEIGHT":"500","GHN_PARCEL_EXTRA_WEIGHT":"300","GHN_PARCEL_LENGTH":"30","GHN_PARCEL_WIDTH":"25","GHN_PARCEL_HEIGHT":"5"})
    @patch("backend.commerce.ghn_call",return_value={"total":25000})
    def test_quote_matches_dispatch(self,ghn):
        address={"recipient":"Test","phone":"0901234567","street":"Test street","ward_code":"1000001","ward_name":"Phường test","province_name":"Tỉnh test"}
        fee=shipping_fee(address,[{},{}])
        self.assertEqual(fee,25000)
        args=ghn.call_args.args
        self.assertEqual(args[0],"fee")
        shipment=shipment_payload({"id":"test-order","address_snapshot":address},2)
        for key in ("weight","length","width","height"):
            self.assertEqual(args[1][key],shipment[key])
        self.assertEqual(shipment["cod_amount"],0)

    @patch.dict(os.environ,{"GHN_PARCEL_EXTRA_WEIGHT":"-300"})
    def test_reject_invalid_extra_weight(self):
        with self.assertRaises(HTTPException):
            parcel_info(2)
