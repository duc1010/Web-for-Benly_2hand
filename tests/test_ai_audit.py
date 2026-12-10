import unittest
from backend.ai import Extraction,compare,price_value,compact_caption,preserve_history

def result(**kwargs):
    fields=dict.fromkeys(Extraction.model_fields,None)
    fields.update(status="unknown")
    fields.update(kwargs)
    return Extraction.model_validate(fields)

class AIAuditTests(unittest.TestCase):
    def test_raw_price_and_range(self):
        c="BAGGY JEANS\n❌SOLD❌\nEo: 84-90 | Dài: 104\n💸 Giá: 280"
        r=compare(c,result(gia="280",eo="84-90",loai_eo="eo",dai="104",status="sold"))
        self.assertEqual(r["ai"]["price"],280000)
        self.assertTrue(r["agreement"])
        self.assertTrue(r["review_required"])
    def test_unquoted_price_rejected(self):
        r=compare("BAGGY JEANS\nGiá: 280",result(gia="300",status="available"))
        self.assertIsNone(r["ai"]["price"])
        self.assertFalse(r["agreement"])
        self.assertIn("inferred_status",[x["field"] for x in r["differences"]])
    def test_other_examples(self):
        for price,eo,dai,ong,dui,front,back in [(170,"76-84","102","25","30","32","36"),(155,"60-72","104","27","30","40","42")]:
            c=f"🔥 BAGGY JEANS 🔥\n• Eo: {eo} | Dài: {dai} | Ống: {ong} | Đùi: {dui}\n• Cạp trước: {front} | Cạp sau: {back}\n💸 Giá: {price}"
            r=compare(c,result(gia=str(price),eo=eo,loai_eo="eo",dai=dai,ong=ong,dui=dui,cap_truoc=front,cap_sau=back))
            self.assertTrue(r["agreement"],r["differences"])
            self.assertEqual(r["ai"]["price"],price*1000)
    def test_false_sold_not_masked(self):
        r=compare("BAGGY JEANS\nGiá: 170",result(gia="170",status="sold"))
        self.assertFalse(r["agreement"])
        self.assertEqual(r["ai"]["inferred_status"],"sold")
        self.assertEqual(r["regex"]["inferred_status"],"unknown")
    def test_price_not_any_number(self):
        self.assertIsNone(price_value("104","Dài: 104\nGiá: 280"))
        self.assertEqual(price_value("Giá: 280","💸 Giá: 280"),280000)
        self.assertEqual(price_value("350k","Jeans\n350k"),350000)
    def test_invalid_measurement_not_masked(self):
        r=compare("BAGGY JEANS\nGiá: 170",result(gia="170",dai="900"))
        self.assertFalse(r["agreement"])
        self.assertIn("invalid_length_cm",r["validation_issues"])
    def test_compact_preserves_stock(self):
        c="❌SOLD❌\n💸 Giá: 280\n💳 Có thể thanh toán qua ví / trả sau MoMo"
        self.assertEqual(compact_caption(c),"❌SOLD❌\n💸 Giá: 280")

    def test_scalar_waist_not_range(self):
        caption="CARGO JEANS\nSOLD\nEo: 79 | Dài: 103\nGiá: 195"
        good=compare(caption,result(gia="195",eo="79",loai_eo="eo",dai="103",status="sold"))
        self.assertTrue(good["agreement"],good["differences"])
        bad=compare(caption,result(gia="195",eo="79-103",loai_eo="eo",dai="103",status="sold"))
        self.assertFalse(bad["agreement"])
        self.assertEqual({d["field"] for d in bad["differences"]},{"waist_unspecified_cm"})
    def test_waist_type_error_visible(self):
        caption="BAGGY JEANS\nEo: 80\nGiá: 180"
        r=compare(caption,result(gia="180",eo="80",loai_eo="ngang eo"))
        self.assertFalse(r["agreement"])
        self.assertEqual({d["field"] for d in r["differences"]},{"waist_unspecified_cm","waist_flat_cm"})
    def test_measurement_preprocessing(self):
        c="• Eo: 80 | Dài: 99 | Ống: 26\n• Cạp trước: 35 | Cạp sau: 37\n❌SOLD❌\n💸 Giá: 180"
        self.assertEqual(compact_caption(c),"• Eo: 80\nDài: 99\nỐng: 26\n• Cạp trước: 35\nCạp sau: 37\n❌SOLD❌\n💸 Giá: 180")
    def test_other_pipe_lines_unchanged(self):
        c="Giá: 180 | Giá cũ: 250\nEo: 80 | chưa xác nhận"
        self.assertEqual(compact_caption(c),c)

    def test_name_category_out_of_scope(self):
        for name in ("CUSTOM (not lg)","ELEVEN CARPENTER","CARGO CAMO"):
            r=compare(name+"\nEo: 80\nGiá: 180",result(gia="180",eo="80",loai_eo="eo"))
            self.assertTrue(r["agreement"])
            self.assertNotIn("name",r["ai"])
            self.assertNotIn("category",r["regex"])
            self.assertEqual(r["excluded_fields"],["name","category"])
    def test_history_kept(self):
        old={"version":"caption-audit-v3","agreement":False,"previous_v2":{"version":"caption-audit-v2"}}
        new=preserve_history({"version":"caption-audit-v4"},old)
        self.assertFalse(new["previous_v3"]["agreement"])
        self.assertNotIn("previous_v2",new["previous_v3"])
        self.assertEqual(new["previous_v2"]["version"],"caption-audit-v2")

    def test_upper_width_and_legacy_price(self):
        c="INC HAWAII\n• Ngang: 57 | Dài: 76 |\n• Zá: 130"
        r=compare(c,result(gia="130",ngang="57",dai="76"))
        self.assertTrue(r["agreement"],r["differences"])
        self.assertEqual(r["ai"]["measurements"]["width_cm"],"57")
        self.assertEqual(r["ai"]["price"],130000)
        self.assertNotIn("waist_flat_cm",r["ai"]["measurements"])
        self.assertEqual(compact_caption(c),"INC HAWAII\n• Ngang: 57\nDài: 76\n• Zá: 130")
    def test_new_stock_markers(self):
        for mark in ("PENDING","Peding","tạm hết","đã cọc","SSOLD","SOLD Threads"):
            c=f"JEANS ❌{mark}❌\n• Zá: 170"
            self.assertTrue(compare(c,result(gia="170",status="sold"))["agreement"])
    def test_blank_price_not_guessed(self):
        c="JEANS ❌SOLD❌112\n• Zá:"
        self.assertTrue(compare(c,result(status="sold"))["agreement"])
        self.assertFalse(compare(c,result(gia="112",status="sold"))["agreement"])
    def test_preserve_v4(self):
        r=preserve_history({"version":"caption-audit-v5"},{"version":"caption-audit-v4","agreement":True})
        self.assertTrue(r["previous_v4"]["agreement"])
