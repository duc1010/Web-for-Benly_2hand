import unittest
from backend.parser import extract
from backend.import_ig import posts_from,fix_text

class ParserTests(unittest.TestCase):
    def test_caption(self):
        p=extract("Baggy denim\n350k\nNgang eo 42 / Dài 105 / Ống 26 / Đùi 33\nSize 32\nCondition 9/10\n❌ SOLD ❌")
        self.assertEqual(p["price"],350000)
        self.assertEqual(p["measurements"]["waist_flat_cm"],42)
        self.assertNotIn("waist_unspecified_cm",p["measurements"])
        self.assertEqual(p["size"],"32")
        self.assertEqual(p["inferred_status"],"sold")
    def test_ambiguity(self):
        p=extract("Jeans\n350k / 400k\nEo 42\nKhông sold")
        self.assertIsNone(p["price"])
        self.assertEqual(p["inferred_status"],"unknown")
        self.assertEqual(p["measurements"]["waist_unspecified_cm"],42)
    def test_available(self):
        self.assertEqual(extract("Cargo\nGiá: 250.000đ\nCòn hàng")["inferred_status"],"available")
        self.assertEqual(extract("Cargo\nGiá: 250.000đ")["price"],250000)
    def test_export(self):
        p={"ig_posts":[{"media":[{"uri":"media/posts/a.jpg","title":"Jeans"},{"uri":"media/posts/b.jpg"}]}]}
        self.assertEqual(len(list(posts_from(p))),1)
        self.assertEqual(len(list(posts_from(p))[0]["media"]),2)
        self.assertEqual(fix_text("áo"),"áo")
if __name__=="__main__":unittest.main()
