import unittest
from unittest.mock import patch
from backend.instagram import identity,SyncError,allowed_cdn,next_status,timestamp
from backend.parser import extract

class InstagramTests(unittest.TestCase):
    def test_right_account(self):
        with patch.dict("os.environ",{"IG_LOGIN_MODE":"instagram"}),patch("backend.instagram.graph",return_value={"username":"benly_2hand","user_id":"123"}):
            self.assertEqual(identity()["id"],"123")
    def test_wrong_account(self):
        with patch("backend.instagram.graph",return_value={"username":"other","user_id":"123"}):
            with self.assertRaises(SyncError):identity()
    def test_unified_account(self):
        with patch.dict("os.environ",{"IG_LOGIN_MODE":"unified","IG_ACCOUNT_ID":""}),patch("backend.instagram.graph",side_effect=[{"data":[{"id":"123","username":"benly_2hand"}]},{"id":"123","username":"benly_2hand"}]) as graph:
            self.assertEqual(identity()["id"],"123")
            self.assertEqual(graph.call_args_list[0].args[0],"me/assigned_instagram_accounts")
    def test_unified_wrong_explicit_account(self):
        with patch.dict("os.environ",{"IG_LOGIN_MODE":"unified","IG_ACCOUNT_ID":"456"}),patch("backend.instagram.graph",return_value={"id":"456","username":"other"}):
            with self.assertRaises(SyncError):identity()
    def test_cdn(self):
        self.assertTrue(allowed_cdn("https://scontent.cdninstagram.com/a.jpg"))
        for u in ("http://cdninstagram.com/a","https://cdninstagram.com.evil.test/a","https://127.0.0.1/a"):
            self.assertFalse(allowed_cdn(u))
    def test_sold(self):
        sold=extract("Jeans\nSOLD")
        self.assertEqual(next_status("available",sold,True),"sold")
        self.assertEqual(next_status("reserved",sold,True),"reserved")
        self.assertEqual(next_status("sold",extract("Còn hàng"),True),"sold")
    def test_changed(self):
        self.assertEqual(next_status("available",extract("350k"),True),"review")
        self.assertEqual(next_status("review",extract("350k"),True),"review")
    def test_timestamp(self):
        self.assertIsNotNone(timestamp("2026-12-01T00:00:00+0000"))
        self.assertIsNone(timestamp("bad"))
