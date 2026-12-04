import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PIL import Image
from backend.vision_preview import image_payload,VisualFacts,preview
from pydantic import ValidationError

class VisionPreviewTests(unittest.TestCase):
    def test_local_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB",(700,300)).save(Path(tmp)/"a.png")
            self.assertTrue(image_payload("/media/a.png",tmp))
            with self.assertRaises(ValueError):image_payload("https://example.com/a.png",tmp)
            with self.assertRaises(ValueError):image_payload("/media/../a.png",tmp)
    def test_unknown_allowed_no_brand(self):
        d={"color":"unknown","printed_graphic":"unknown","embroidered_graphic":"unknown"}
        self.assertEqual(VisualFacts.model_validate(d).color,"unknown")
        with self.assertRaises(ValidationError):VisualFacts.model_validate({**d,"brand":"fake"})

    def test_only_requested_fields(self):
        d={"color":"black","printed_graphic":"present","embroidered_graphic":"present"}
        self.assertEqual(VisualFacts.model_validate(d).model_dump(),d)
        for extra in ("wash","pattern","silhouette","details","material","cargo_pockets","carpenter"):
            with self.assertRaises(ValidationError):VisualFacts.model_validate({**d,extra:"unknown"})
    def test_not_visible_distinct_from_unknown(self):
        d={"color":"blue","printed_graphic":"not_visible","embroidered_graphic":"unknown"}
        self.assertEqual(VisualFacts.model_validate(d).model_dump(),d)
        with self.assertRaises(ValidationError):VisualFacts.model_validate({**d,"printed_graphic":False})
    @patch("backend.vision_preview.image_payload",return_value="test-image")
    @patch("backend.vision_preview.httpx.post")
    def test_preview_schema_and_payload(self,post,payload):
        post.return_value.json.return_value={"message":{"content":'{"color":"black","printed_graphic":"present","embroidered_graphic":"unknown"}'}}
        r=preview([{"type":"image","url":"/media/test.jpg"}])
        self.assertEqual(r["version"],"visual-color-art-v2")
        self.assertEqual(set(r["visual_suggestion"]),{"color","printed_graphic","embroidered_graphic"})
        self.assertTrue(r["review_required"])
        body=post.call_args.kwargs["json"]
        self.assertEqual(set(body["format"]["properties"]),set(r["visual_suggestion"]))
        self.assertEqual(body["messages"][0]["images"],["test-image"])
        self.assertFalse(body["think"])
