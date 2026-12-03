import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend import main,admin_v31

class AdminV31Tests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(main.app)
        self.auth=("admin","test-password-123")
        self.env=patch.dict("os.environ",{"ADMIN_PASSWORD":"test-password-123"})
        self.env.start()
    def tearDown(self):
        self.client.close()
        self.env.stop()
    def test_admin_requires_auth(self):
        for path in ("summary","settings","customers","import-folders","import-runs","snapshot"):
            self.assertEqual(self.client.get("/api/admin/"+path).status_code,401)
        self.assertEqual(self.client.post("/api/admin/manual-product",json={"name":"Demo"}).status_code,401)
    def test_empty_manual_name_rejected(self):
        self.assertEqual(self.client.post("/api/admin/manual-product",auth=self.auth,json={"name":"  "}).status_code,422)
    def test_wrong_account_rejected(self):
        self.assertEqual(self.client.post("/api/admin/import",auth=self.auth,json={"folder":"benly","account":"other","dry_run":True}).status_code,422)
    def test_path_escape_rejected(self):
        with tempfile.TemporaryDirectory() as d,patch.object(admin_v31,"IMPORT",Path(d).resolve()):
            self.assertEqual(self.client.post("/api/admin/import",auth=self.auth,json={"folder":"..","account":"benly_2hand","dry_run":True}).status_code,422)
    def test_invalid_image_rejected(self):
        self.assertEqual(self.client.post("/api/admin/upload-image",auth=self.auth,content=b"not an image").status_code,422)
    def test_import_folder_listing(self):
        with tempfile.TemporaryDirectory() as d,patch.object(admin_v31,"IMPORT",Path(d).resolve()):
            (Path(d)/"benly").mkdir()
            (Path(d)/"not_folder.json").write_text("{}")
            r=self.client.get("/api/admin/import-folders",auth=self.auth)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json(),{"folders":["benly"]})
if __name__=="__main__":unittest.main()
