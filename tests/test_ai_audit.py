import unittest
from backend.ai import Extraction,compare
class AIAuditTests(unittest.TestCase):
    def test_raw_price_and_range(self):
        caption="BAGGY JEANS\n❌SOLD❌\nEo: 84-90 | Dài: 104\nGiá: 280"
        ai=Extraction.model_validate({"name":"BAGGY JEANS","category":"Jeans","price_text":"Giá: 280","size":None,"measurements":{"waist_unspecified_cm":"84-90","length_cm":104},"status":"sold","condition":None,"material":None})
        result=compare(caption,ai)
        self.assertEqual(result["ai"]["price"],280000)
        self.assertTrue(result["agreement"])
        self.assertTrue(result["review_required"])
    def test_unquoted_price_is_rejected(self):
        ai=Extraction.model_validate({"name":"Jeans","category":"Jeans","price_text":"Giá: 300","size":None,"measurements":{},"status":"available","condition":None,"material":None})
        result=compare("Jeans\nGiá: 280",ai)
        self.assertIsNone(result["ai"]["price"])
        self.assertFalse(result["agreement"])
        self.assertIn("inferred_status",[x["field"] for x in result["differences"]])
