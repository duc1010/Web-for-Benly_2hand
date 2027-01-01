"""Pure helper tests, no database, provider requests, or real transactions."""
import os, hashlib, hmac, io, unittest
from unittest.mock import patch
from PIL import Image
from fastapi import HTTPException
from backend.commerce import signature, password_hash, fit_image, normalize
class CommerceHelpers(unittest.TestCase):
    def test_signature_sorted(self):
        with patch.dict(os.environ,{"PAYOS_CHECKSUM_KEY":"unit-test"}):
            expected=hmac.new(b"unit-test",b"amount=150000&orderCode=123",hashlib.sha256).hexdigest()
            self.assertEqual(signature({"orderCode":123,"amount":150000}),expected)
    def test_password_salted(self):
        self.assertNotEqual(password_hash("test-password","00"*16),password_hash("test-password","01"*16))
    def test_address_normalize(self):
        self.assertEqual(normalize([{"_id":12,"name":"test"}]),[{"id":"12","name":"test"}])
    def test_image_invalid(self):
        with self.assertRaises(HTTPException): fit_image(b"not an image")
    def test_image_valid(self):
        out=io.BytesIO()
        Image.new("RGB",(24,24)).save(out,"PNG")
        self.assertTrue(fit_image(out.getvalue()))
if __name__=="__main__": unittest.main()
