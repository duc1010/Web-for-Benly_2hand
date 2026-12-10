import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PIL import Image
from backend.vision_preview import image_payload,VisualFacts,preview,aggregate,media_hash,verified_facts,color_group,VISION_VERSION,catalog_facts,CargoFacts,LEGACY_VERSION
from pydantic import ValidationError

class VisionPreviewTests(unittest.TestCase):
    def test_local_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB",(700,300)).save(Path(tmp)/"a.png")
            self.assertTrue(image_payload("/media/a.png",tmp))
            with self.assertRaises(ValueError):image_payload("https://example.com/a.png",tmp)
            with self.assertRaises(ValueError):image_payload("/media/../a.png",tmp)
    def test_unknown_allowed_no_brand(self):
        d={"color":"unknown","graphic":"unknown"}
        self.assertEqual(VisualFacts.model_validate(d).color,"unknown")
        with self.assertRaises(ValidationError):VisualFacts.model_validate({**d,"brand":"fake"})

    def test_only_requested_fields(self):
        d={"color":"black","graphic":"present"}
        self.assertEqual(VisualFacts.model_validate(d).model_dump(),d)
        for extra in ("wash","pattern","silhouette","details","material","cargo_pockets","carpenter","printed_graphic","embroidered_graphic"):
            with self.assertRaises(ValidationError):VisualFacts.model_validate({**d,extra:"unknown"})
    def test_not_visible_distinct_from_unknown(self):
        d={"color":"blue","graphic":"not_visible"}
        self.assertEqual(VisualFacts.model_validate(d).model_dump(),d)
        with self.assertRaises(ValidationError):VisualFacts.model_validate({**d,"graphic":False})
    @patch("backend.vision_preview.image_payload",return_value="test-image")
    @patch("backend.vision_preview.httpx.post")
    def test_preview_schema_and_payload(self,post,payload):
        post.return_value.json.side_effect=[{"message":{"content":'{"color":"black","graphic":"present"}'}},{"message":{"content":'{"cargo":"present"}'}}]
        r=preview([{"type":"image","url":"/media/test.jpg"}])
        self.assertEqual(r["version"],VISION_VERSION)
        self.assertEqual(set(r["visual_suggestion"]),{"color","graphic","cargo"})
        self.assertTrue(r["review_required"])
        body=post.call_args_list[0].kwargs["json"]
        self.assertEqual(set(body["format"]["properties"]),{"color","graphic"})
        self.assertEqual(set(post.call_args_list[1].kwargs["json"]["format"]["properties"]),{"cargo"})
        self.assertEqual(body["messages"][0]["images"],["test-image"])
        self.assertFalse(body["think"])

    def test_aggregate(self):
        self.assertEqual(aggregate([{"color":"blue","graphic":"not_visible"},{"color":"blue","graphic":"present"},{"color":"gray","graphic":"unknown"}]),{"color":"blue","graphic":"present","cargo":"unknown"})
        self.assertEqual(aggregate([{"color":"black","graphic":"not_visible"},{"color":"blue","graphic":"not_visible"}]),{"color":"unknown","graphic":"unknown","cargo":"unknown"})
    def test_verified_stale(self):
        media=[{"type":"image","url":"/media/x.jpg"}]
        row={"media":media,"vision_verified":{"media_hash":media_hash(media),"color":"blue","graphic":"plain"}}
        self.assertEqual(verified_facts(row),{"color":"blue","graphic":"plain"})
        row["media"]=[]
        self.assertEqual(verified_facts(row),{"color":"unknown","graphic":"unknown"})

    def test_color_groups(self):
        for c in ("blue","green"):self.assertEqual(color_group(c),"blue")
        for c in ("gray","brown","beige","red","yellow","orange","pink","purple","multicolor","other"):self.assertEqual(color_group(c),"other")
        for c in ("black","white","camo","unknown"):self.assertEqual(color_group(c),c)
        self.assertEqual(color_group(None),"unknown")
    def test_camo_and_other_votes(self):
        self.assertEqual(VisualFacts.model_validate({"color":"camo","graphic":"not_visible"}).color,"camo")
        self.assertEqual(aggregate([{"color":"other","graphic":"not_visible"},{"color":"other","graphic":"unknown"},{"color":"blue","graphic":"unknown"}])["color"],"other")
        self.assertEqual(aggregate([{"color":"camo","graphic":"not_visible"},{"color":"camo","graphic":"not_visible"},{"color":"green","graphic":"unknown"}])["color"],"camo")

    def test_catalog_ai_fallback(self):
        media=[{"type":"image","url":"/media/a.jpg"},{"type":"image","url":"/media/b.jpg"}]
        row={"media":media,"vision_suggestion":{"version":VISION_VERSION,"media_hash":media_hash(media),"visual_suggestion":{"color":"camo","graphic":"present"}}}
        self.assertEqual(catalog_facts(row),{"color":"camo","graphic":"present","color_source":"ai","graphic_source":"ai","cargo":"unknown","cargo_source":"unknown"})
        self.assertEqual(verified_facts(row)["color"],"unknown")
        row["vision_verified"]={"media_hash":media_hash(media),"color":"black","graphic":"plain"}
        self.assertEqual(catalog_facts(row),{"color":"black","graphic":"plain","color_source":"verified","graphic_source":"verified","cargo":"unknown","cargo_source":"unknown"})
        row["media"]=[]
        self.assertEqual(catalog_facts(row)["color"],"unknown")
    def test_catalog_plain_requires_full_coverage(self):
        media=[{"type":"image","url":"/media/a.jpg"},{"type":"image","url":"/media/b.jpg"}]
        s={"version":VISION_VERSION,"media_hash":media_hash(media),"visual_suggestion":{"color":"blue","graphic":"unknown"},"image_results":[{"image":x["url"],"graphic":"not_visible"} for x in media],"skipped_images":[]}
        row={"media":media,"vision_suggestion":s}
        self.assertEqual(catalog_facts(row)["graphic"],"plain")
        s["image_results"][1]["graphic"]="unknown"
        self.assertEqual(catalog_facts(row)["graphic"],"unknown")
        s["image_results"][1]["graphic"]="not_visible"
        s["image_results"].pop()
        self.assertEqual(catalog_facts(row)["graphic"],"unknown")

    def test_cargo_separate_and_legacy(self):
        media=[{"type":"image","url":"/media/a.jpg"}]
        row={"media":media,"vision_suggestion":{"version":LEGACY_VERSION,"media_hash":media_hash(media),"visual_suggestion":{"color":"camo","graphic":"present"}}}
        self.assertEqual(catalog_facts(row)["color"],"camo")
        self.assertEqual(catalog_facts(row)["cargo"],"unknown")
        row["vision_suggestion"]["version"]=VISION_VERSION
        row["vision_suggestion"]["visual_suggestion"]["cargo"]="present"
        self.assertEqual(catalog_facts(row)["cargo"],"present")
        row["vision_verified"]={"media_hash":media_hash(media),"color":"black","graphic":"plain","cargo":"absent"}
        self.assertEqual(catalog_facts(row)["cargo"],"absent")
        self.assertEqual(aggregate([{"color":"blue","graphic":"present","cargo":"present"}])["cargo"],"present")
        self.assertEqual(aggregate([{"color":"blue","graphic":"not_visible","cargo":"not_visible"}])["cargo"],"unknown")
        self.assertEqual(CargoFacts.model_validate({"cargo":"present"}).cargo,"present")
