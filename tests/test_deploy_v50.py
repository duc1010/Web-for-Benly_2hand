import os
import unittest
from unittest.mock import patch
from backend.commerce import checkout_access, quote_access, local_payment_pilot, pilot_mode, shipment_create_enabled, shipment_tick
from backend.deploy_check import admin_cidrs, ghn_shop_check

class DeployTests(unittest.TestCase):
    @patch.dict(os.environ, {"BENLY_PRODUCTION":"true","BENLY_CHECKOUT_ENABLED":"",
        "BENLY_PILOT_ENABLED":"false","BENLY_SHIPPING_CREATE_ENABLED":""})
    def test_production_closed(self):
        self.assertFalse(checkout_access({"email":"owner@example.com","email_verified_at":True}))
        self.assertFalse(shipment_create_enabled())

    @patch.dict(os.environ, {"BENLY_PRODUCTION":"true","BENLY_CHECKOUT_ENABLED":"false",
        "BENLY_PILOT_ENABLED":"true","BENLY_PILOT_EMAILS":" Owner@EXAMPLE.com "})
    def test_pilot_verified_only(self):
        self.assertTrue(pilot_mode())
        self.assertTrue(checkout_access({"email":"owner@example.com","email_verified_at":True}))
        self.assertFalse(checkout_access({"email":"owner@example.com","email_verified_at":None}))
        self.assertFalse(checkout_access({"email":"other@example.com","email_verified_at":True}))

    @patch.dict(os.environ, {"BENLY_PRODUCTION":"true","BENLY_CHECKOUT_ENABLED":"true",
        "BENLY_PILOT_ENABLED":"false","BENLY_SHIPPING_CREATE_ENABLED":"true"})
    def test_public_enabled(self):
        self.assertTrue(checkout_access({"email":"customer@example.com"}))
        self.assertTrue(shipment_create_enabled())

    @patch.dict(os.environ, {"BENLY_PRODUCTION":"true","GHN_ENABLED":"true","BENLY_SHIPPING_CREATE_ENABLED":"false"})
    @patch("backend.commerce.ghn_call")
    @patch("backend.commerce.connect")
    def test_disabled_creation_still_checks_existing(self,connect,ghn):
        db=connect.return_value.__enter__.return_value
        db.execute.return_value.fetchall.return_value=[]
        shipment_tick()
        self.assertEqual(db.execute.call_count,1)
        self.assertIn("tracking_code IS NOT NULL",db.execute.call_args.args[0])
        ghn.assert_not_called()

    @patch.dict(os.environ, {"BENLY_PRODUCTION":"true","GHN_ENABLED":"true","BENLY_SHIPPING_CREATE_ENABLED":"true"})
    @patch("backend.commerce.connect")
    def test_pilot_orders_excluded_from_dispatch(self,connect):
        db=connect.return_value.__enter__.return_value
        db.execute.return_value.fetchall.return_value=[]
        shipment_tick()
        self.assertIn("NOT is_pilot",db.execute.call_args_list[0].args[0])

    @patch.dict(os.environ, {"GHN_BASE":"https://example.com","GHN_TOKEN":"private","GHN_SHOP_ID":"1"})
    @patch("backend.deploy_check.httpx.get")
    def test_no_secret_to_wrong_host(self,get):
        self.assertFalse(ghn_shop_check())
        get.assert_not_called()

    def test_admin_cidrs(self):
        with patch.dict(os.environ, {"BENLY_ADMIN_CIDRS":"0.0.0.0/0"}):
            self.assertFalse(admin_cidrs())
        with patch.dict(os.environ, {"BENLY_ADMIN_CIDRS":"203.0.113.10/32"}):
            self.assertTrue(admin_cidrs())


    def test_quote_preview_is_local_only_and_does_not_open_checkout(self):
        flags={"BENLY_CHECKOUT_ENABLED":"false","BENLY_PILOT_ENABLED":"false","BENLY_QUOTE_PREVIEW_ENABLED":"true"}
        user={"email":"test@example.com"}
        with patch.dict(os.environ,{**flags,"BENLY_PRODUCTION":"false"}):
            self.assertTrue(quote_access(user))
            self.assertFalse(checkout_access(user))
        with patch.dict(os.environ,{**flags,"BENLY_PRODUCTION":"true"}):
            self.assertFalse(quote_access(user))
            self.assertFalse(checkout_access(user))

    def test_local_payment_pilot_owner_only(self):
        flags={"BENLY_PRODUCTION":"false","BENLY_CHECKOUT_ENABLED":"false",
            "BENLY_PILOT_ENABLED":"true","BENLY_PILOT_EMAILS":"owner@example.com",
            "BENLY_LOCAL_PILOT_ENABLED":"true","BENLY_PUBLIC_URL":"http://localhost:8001",
            "BENLY_SHIPPING_CREATE_ENABLED":"false","BENLY_REQUIRE_VERIFIED_EMAIL":"false"}
        owner={"email":"owner@example.com","email_verified_at":None}
        other={"email":"other@example.com","email_verified_at":None}
        with patch.dict(os.environ,flags):
            self.assertTrue(local_payment_pilot())
            self.assertTrue(checkout_access(owner))
            self.assertFalse(checkout_access(other))
            self.assertTrue(pilot_mode())
            self.assertFalse(shipment_create_enabled())

    def test_local_payment_pilot_fails_closed(self):
        flags={"BENLY_PRODUCTION":"false","BENLY_CHECKOUT_ENABLED":"false",
            "BENLY_PILOT_ENABLED":"true","BENLY_PILOT_EMAILS":"owner@example.com",
            "BENLY_LOCAL_PILOT_ENABLED":"true","BENLY_PUBLIC_URL":"http://localhost:8001",
            "BENLY_SHIPPING_CREATE_ENABLED":"false","BENLY_REQUIRE_VERIFIED_EMAIL":"false"}
        owner={"email":"owner@example.com","email_verified_at":None}
        for override in ({"BENLY_PRODUCTION":"true"},{"BENLY_LOCAL_PILOT_ENABLED":"false"},
                         {"BENLY_PUBLIC_URL":"https://example.com"},
                         {"BENLY_PUBLIC_URL":"http://localhost.example.com"},
                         {"BENLY_PUBLIC_URL":"http://user:pass@localhost:8001"},
                         {"BENLY_PUBLIC_URL":"http://localhost:8001/path"},
                         {"BENLY_SHIPPING_CREATE_ENABLED":"true"},
                         {"BENLY_REQUIRE_VERIFIED_EMAIL":"true"},{"BENLY_PILOT_ENABLED":"false"}):
            with patch.dict(os.environ,{**flags,**override}):
                self.assertFalse(local_payment_pilot(),override)
                self.assertFalse(checkout_access(owner),override)
