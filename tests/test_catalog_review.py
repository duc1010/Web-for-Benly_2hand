import tempfile
import unittest
from pathlib import Path
from backend.catalog_review import local_images,review_reason,reparsed_candidate

class CatalogReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/"a.jpg").write_bytes(b"image")
        self.row={"status":"review","source_type":"graph","name":"CUSTOM","price":180000,"caption":"CUSTOM\nSOLD\nGiá: 180","inferred_status":"sold","media":[{"type":"image","url":"/media/a.jpg"}]}
    def test_sold_ready(self):self.assertEqual(review_reason(self.row,self.root),"sold_ready")
    def test_unknown_never_available(self):self.assertEqual(review_reason({**self.row,"caption":"CUSTOM\nGiá: 180","inferred_status":"unknown"},self.root),"confirm_stock")
    def test_conflict(self):self.assertEqual(review_reason({**self.row,"inferred_status":"unknown"},self.root),"stock_conflict")
    def test_protected(self):
        for s in ("available","reserved","hidden","sold"):self.assertEqual(review_reason({**self.row,"status":s},self.root),"protected")
        self.assertEqual(review_reason({**self.row,"source_type":"manual"},self.root),"protected")
    def test_missing_image(self):self.assertEqual(review_reason({**self.row,"media":[]},self.root),"missing_image")
    def test_missing_price(self):self.assertEqual(review_reason({**self.row,"price":None},self.root),"missing_name_price")
    def test_local_only_and_dedup(self):
        media=self.row["media"]*2+[{"type":"image","url":"/media/../x.jpg"},{"type":"image","url":"https://example.com/a.jpg"}]
        self.assertEqual(local_images({"media":media},self.root),["/media/a.jpg"])

    def test_available_ready(self):
        row={**self.row,"caption":"CUSTOM\nGiá: 180","inferred_status":"unknown","measurements":{"waist_unspecified_cm":"80–90","length_cm":104,"leg_opening_cm":30,"thigh_cm":34}}
        self.assertEqual(review_reason(row,self.root),"available_ready")
        self.assertEqual(review_reason({**row,"caption":"SOLD?\nGiá: 180"},self.root),"stock_conflict")

    def test_legacy_recovery(self):
        row={**self.row,"caption":"Jeans❌SOLD❌\n• Zá: 220\nEo chun: 76-82","price":None,"inferred_status":"unknown"}
        result=reparsed_candidate(row)
        self.assertEqual(result["price"],220000)
        self.assertEqual(result["measurements"]["waist_unspecified_cm"],"76–82")
        self.assertEqual(review_reason(result,self.root),"sold_ready")
        self.assertIsNone(row["price"])
    def test_preserve_existing_facts(self):
        row={**self.row,"caption":"Jeans❌SOLD❌\n• Zá: 220\nEo chun: 76-82","measurements":{"waist_circumference_cm":85}}
        result=reparsed_candidate(row)
        self.assertEqual(result["price"],180000)
        self.assertEqual(result["name"],"CUSTOM")
        self.assertNotIn("waist_unspecified_cm",result["measurements"])
        self.assertEqual(reparsed_candidate({**row,"status":"hidden"}),{**row,"status":"hidden"})

    def test_sold_blank_price_archive(self):
        r={**self.row,"caption":"Jeans ❌SOLD❌\nEo: 80 | Dài: 100 | Ống: 28\n• Zá:","price":None,"inferred_status":"unknown"}
        candidate=reparsed_candidate(r)
        self.assertIsNone(candidate["price"])
        self.assertEqual(review_reason(candidate,self.root),"sold_ready")
    def test_pending_not_for_sale(self):
        r={**self.row,"caption":"Jeans ❌PENDING❌\n• Zá: 160\nEo: 80 | Dài: 100 | Ống: 28","inferred_status":"unknown"}
        self.assertEqual(review_reason(reparsed_candidate(r),self.root),"sold_ready")

    def test_existing_available_hold_to_sold(self):
        r={**self.row,"status":"available","caption":"Jeans ❌đã cọc❌","inferred_status":"available"}
        candidate=reparsed_candidate(r)
        self.assertEqual(candidate["inferred_status"],"sold")
        self.assertEqual(review_reason(candidate,self.root),"sold_ready")
        for status in ("reserved","hidden","sold"):
            self.assertEqual(review_reason(reparsed_candidate({**r,"status":status}),self.root),"protected")

    def test_recover_upper_width(self):
        r={**self.row,"caption":"INC HAWAII\n• Ngang: 57 | Dài: 76 |\n💸 Giá: 130","inferred_status":"unknown","price":130000,"measurements":{"length_cm":76}}
        candidate=reparsed_candidate(r)
        self.assertEqual(candidate["measurements"],{"length_cm":76,"width_cm":57})
        self.assertEqual(review_reason(candidate,self.root),"available_ready")
        self.assertEqual(r["measurements"],{"length_cm":76})
