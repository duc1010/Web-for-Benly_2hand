import unittest
from backend.parser import extract, catalog_measurements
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
    def test_legacy_title_sold_and_price(self):
        p=extract("Baggy jeans big pockets ❌SOLD❌\n| Eo: 80 | Dài: 101 | Ống: 27 | Đùi: 32\n• Zá: 220\nBank full: Giảm 50% ship\nT315")
        self.assertEqual(p["inferred_status"],"sold")
        self.assertEqual(p["price"],220000)
        self.assertEqual(p["name"],"Baggy jeans big pockets")
    def test_legacy_sold_no_space(self):
        self.assertEqual(extract("BAGGY JEANS❌SOLD❌\nGiá: 180")["inferred_status"],"sold")
    def test_elastic_waist(self):
        self.assertEqual(extract("JEANS LOE\n• Eo chun: 76-82 | Dài: 110")["measurements"]["waist_unspecified_cm"],"76–82")
    def test_policy_not_sold(self):
        self.assertEqual(extract("Jeans\nGiá: 170\nQuy định ❌SOLD❌ = đã bán")["inferred_status"],"unknown")
    def test_legacy_multiple_prices(self):
        self.assertIsNone(extract("Jeans\n• Zá: 220\nGiá: 170")["price"])

    def test_legacy_marker_variants(self):
        for marker in ("❌SOLD❌sale","❌SOLD❌112","❌SSOLD❌","❌SOLD Threads❌","❌SÓLD❌"):
            p=extract("Jeans "+marker+"\nEo: 80 | Dài: 100 | Ống: 28\n• Zá: 160")
            self.assertEqual(p["inferred_status"],"sold",marker)
            self.assertEqual(p["price"],160000)
            self.assertEqual(p["name"],"Jeans")
        self.assertEqual(extract("Jeans\nButton Fly ❌SOLD❌\n• Zá: 100")["inferred_status"],"sold")
    def test_hold_marker(self):
        from backend.parser import held_caption
        for marker in ("❌PENDING❌","❌Peding❌","❌tạm hết❌","❌đã cọc❌","❌PENDING L❌"):
            self.assertTrue(held_caption("Jeans "+marker+"\n• Zá: 160"))
            self.assertEqual(extract("Jeans "+marker)["inferred_status"],"sold")

    def test_upper_measurements(self):
        for title,width,price in (("INC HAWAII",57,130),("EVI.SU GILE CUSTOM",60,210)):
            p=extract(f"{title}\n• Ngang: {width} | Dài: 76 |\n💸 Giá: {price}")
            self.assertEqual(p["measurements"],{"width_cm":width,"length_cm":76})
            self.assertEqual(p["price"],price*1000)
    def test_width_not_waist(self):
        self.assertNotIn("width_cm",extract("Jeans\nNgang eo: 42 | Dài: 100 | Ống: 28")["measurements"])
    def test_conflicting_width(self):
        self.assertNotIn("width_cm",extract("Áo\nNgang: 50 | Dài: 76\nNgang: 60")["measurements"])

    def test_legacy_sold_upper_catalog_projection(self):
        row={"source_type":"graph","status":"sold","caption":"INC HAWAII ❌SOLD❌\n• Ngang: 57 | Dài: 76 |\nGiá: 130","measurements":{"length_cm":76}}
        self.assertEqual(catalog_measurements(row),{"length_cm":76,"width_cm":57})
        self.assertEqual(row["measurements"],{"length_cm":76})
        self.assertEqual(row["status"],"sold")
        self.assertEqual(catalog_measurements({**row,"status":"available"}),{"length_cm":76,"width_cm":57})
        for state in ("review","hidden","reserved"):
            self.assertEqual(catalog_measurements({**row,"status":state}),row["measurements"])
    def test_catalog_preserves_existing_and_conflicts(self):
        row={"source_type":"graph","status":"sold","caption":"CUSTOM\nNgang áo 57 / Dài áo: 76","measurements":{"length_cm":75}}
        self.assertEqual(catalog_measurements(row),{"length_cm":75,"width_cm":57})
        self.assertEqual(catalog_measurements({**row,"measurements":{"width_cm":55,"length_cm":75}}),{"width_cm":55,"length_cm":75})
        self.assertEqual(catalog_measurements({**row,"measurements":{"waist_flat_cm":42,"length_cm":100}}),{"waist_flat_cm":42,"length_cm":100})
        self.assertEqual(catalog_measurements({**row,"caption":"CUSTOM\nNgang eo: 42 | Dài: 100"}),row["measurements"])
        self.assertEqual(catalog_measurements({**row,"caption":"CUSTOM\nNgang: 57 | Dài: 76 | Eo: 80"}),row["measurements"])
        self.assertEqual(catalog_measurements({**row,"caption":"CUSTOM\nNgang: 57 | Dài: 76\nNgang: 60"}),row["measurements"])
        self.assertEqual(catalog_measurements({**row,"source_type":"manual"}),row["measurements"])

if __name__=="__main__":unittest.main()
