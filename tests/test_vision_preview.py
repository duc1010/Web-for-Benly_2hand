import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PIL import Image
from backend.vision_preview import image_payload,VisualFacts,preview,aggregate,media_hash,verified_facts,color_group,VISION_VERSION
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
        post.return_value.json.return_value={"message":{"content":'{"color":"black","graphic":"present"}'}}
        r=preview([{"type":"image","url":"/media/test.jpg"}])
        self.assertEqual(r["version"],VISION_VERSION)
        self.assertEqual(set(r["visual_suggestion"]),{"color","graphic"})
        self.assertTrue(r["review_required"])
        body=post.call_args.kwargs["json"]
        self.assertEqual(set(body["format"]["properties"]),set(r["visual_suggestion"]))
        self.assertEqual(body["messages"][0]["images"],["test-image"])
        self.assertFalse(body["think"])

    def test_aggregate(self):
        self.assertEqual(aggregate([{"color":"blue","graphic":"not_visible"},{"color":"blue","graphic":"present"},{"color":"gray","graphic":"unknown"}]),{"color":"blue","graphic":"present"})
        self.assertEqual(aggregate([{"color":"black","graphic":"not_visible"},{"color":"blue","graphic":"not_visible"}]),{"color":"unknown","graphic":"unknown"})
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
