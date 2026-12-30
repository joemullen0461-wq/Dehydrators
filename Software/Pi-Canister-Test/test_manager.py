import io
import json
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from dashboard import make_handler
from test_station import Station, sessions

SID="20261230T010000Z-abcdef"

class TestManager(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.p=self.root/SID
        self.p.mkdir()
        self.original={"test_name":"Original bench test","stopped_utc":"2026-12-30T02:00:00+00:00","valid_samples":5}
        (self.p/"summary.json").write_text(json.dumps(self.original))
        (self.p/"telemetry.csv").write_text("timestamp_utc,valid\n")
        self.s=Station(self.root,Path(__file__).with_name("eti_test.py"))
        self.active=patch.object(self.s,"active",return_value={"running":False,"managed":False})
        self.a=self.active.start()
        self.addCleanup(self.active.stop)

    def test_rename_trash_restore_and_purge(self):
        self.assertEqual(self.s.rename(SID,"Repaired canisters")["name"],"Repaired canisters")
        self.assertEqual(json.loads((self.p/"summary.json").read_text()),self.original)
        self.assertEqual(sessions(self.root)[0]["original_name"],"Original bench test")
        with self.assertRaises(ValueError): self.s.remove(SID,False)
        self.s.remove(SID,SID)
        self.assertEqual(sessions(self.root),[])
        self.assertEqual(self.s.inventory()["trash"][0]["name"],"Repaired canisters")
        self.s.restore(SID)
        self.assertTrue((self.p/"telemetry.csv").is_file())
        self.s.remove(SID,SID)
        with self.assertRaises(ValueError): self.s.purge(SID,False)
        self.s.purge(SID,SID)
        self.assertEqual(self.s.inventory()["trash"],[])
        self.assertFalse(self.p.exists())

    def test_protected_sessions_and_paths(self):
        self.a.return_value={"running":True,"managed":True,"id":SID}
        with self.assertRaises(ValueError): self.s.remove(SID,SID)
        with self.assertRaises(ValueError): self.s.rename(SID,"No")
        self.a.return_value={"running":True,"managed":False,"id":"other"}
        with self.assertRaises(ValueError): self.s.remove(SID,SID)
        self.a.return_value={"running":False,"managed":False}
        with self.assertRaises(ValueError): self.s.remove("../unrelated","../unrelated")
        self.assertTrue(self.p.exists())

    def test_http_inventory_export_and_delete(self):
        (self.p/"unrelated-link").symlink_to("/etc/passwd")
        with ThreadingHTTPServer(("127.0.0.1",0),make_handler(self.root,self.s)) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            base="http://127.0.0.1:"+str(server.server_port)
            def post(path,body):
                req=urllib.request.Request(base+path,json.dumps(body).encode(),{"Content-Type":"application/json","X-ETI-Dashboard":"1"},method="POST")
                return json.load(urllib.request.urlopen(req,timeout=3))
            try:
                data=json.load(urllib.request.urlopen(base+"/api/sessions",timeout=3))
                self.assertEqual(data["sessions"][0]["id"],SID)
                with urllib.request.urlopen(base+"/export?session="+SID,timeout=3) as f:
                    self.assertEqual(f.headers["Content-Type"],"application/zip")
                    with zipfile.ZipFile(io.BytesIO(f.read())) as z:
                        self.assertIn(SID+"/summary.json",z.namelist())
                        self.assertNotIn(SID+"/unrelated-link",z.namelist())
                self.a.return_value={"running":True,"managed":True,"id":SID}
                with self.assertRaises(urllib.error.HTTPError) as err: post("/api/delete",{"id":SID,"confirm":SID})
                self.assertEqual(err.exception.code,409)
                self.a.return_value={"running":False,"managed":False}
                post("/api/delete",{"id":SID,"confirm":SID})
                post("/api/restore",{"id":SID})
                self.assertTrue(self.p.exists())
            finally:
                server.shutdown();t.join()

if __name__=="__main__": unittest.main()
