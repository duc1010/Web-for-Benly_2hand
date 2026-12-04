import tempfile
import unittest
from pathlib import Path
from PIL import Image
from backend.vision_preview import image_payload,VisualFacts
from pydantic import ValidationError

class VisionPreviewTests(unittest.TestCase):
    def test_local_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB",(700,300)).save(Path(tmp)/"a.png")
            self.assertTrue(image_payload("/media/a.png",tmp))
            with self.assertRaises(ValueError):image_payload("https://example.com/a.png",tmp)
            with self.assertRaises(ValueError):image_payload("/media/../a.png",tmp)
    def test_unknown_allowed_no_brand(self):
        d={"color":"unknown","wash":"unknown","pattern":"unknown","silhouette":"unknown","details":[],"visibility":"unclear"}
        self.assertEqual(VisualFacts.model_validate(d).color,"unknown")
        with self.assertRaises(ValidationError):VisualFacts.model_validate({**d,"brand":"fake"})
