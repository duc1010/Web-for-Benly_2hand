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
    def test_benly_sold(self):
        p=extract("BAGGY JEANS 🔥\n\n❌SOLD❌\n\n• Eo: 84-90 | Dài: 104 | Ống: 30 | Đùi: 34\n• Cạp trước: 36 | Cạp sau: 42\n\nTình trạng: Đã qua sử dụng, chất liệu dày dặn, form đẹp 👖\nChất liệu: Jean dày dặn, details đẹp, độ ngầu 10/10 😎\n\n💸 Giá: 280")
        self.assertEqual(p["name"],"BAGGY JEANS")
        self.assertEqual(p["price"],280000)
        self.assertEqual(p["inferred_status"],"sold")
        self.assertEqual(p["measurements"]["waist_unspecified_cm"],"84–90")
        self.assertEqual(p["measurements"]["front_rise_cm"],36)
        self.assertEqual(p["measurements"]["back_rise_cm"],42)
        self.assertTrue(p["condition"].startswith("Đã qua sử dụng"))
        self.assertTrue(p["material"].startswith("Jean dày dặn"))
        self.assertEqual(p["size"],"")
    def test_benly_unknown(self):
        p=extract("🔥 BAGGY JEANS 🔥\n• Eo: 76-84 | Dài: 102 | Ống: 25 | Đùi: 30\n• Cạp trước: 32 | Cạp sau: 36\n💸 Giá: 170")
        self.assertEqual(p["price"],170000)
        self.assertEqual(p["measurements"]["waist_unspecified_cm"],"76–84")
        self.assertEqual(p["measurements"]["length_cm"],102)
        self.assertEqual(p["inferred_status"],"unknown")
    def test_shorthand_requires_label(self):
        self.assertIsNone(extract("Eo: 84-90\nĐộ ngầu 10/10\n280")["price"])
        self.assertIsNone(extract("Giá: 170\nGiá: 280")["price"])
if __name__=="__main__":unittest.main()
