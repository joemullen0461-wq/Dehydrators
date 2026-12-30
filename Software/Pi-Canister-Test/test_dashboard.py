import csv
import datetime as dt
import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from dashboard import snapshot, make_handler, auto_window
from eti_test import FIELDS


class TestDashboard(unittest.TestCase):
    def test_waiting(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(snapshot(Path(d))["session"])

    def test_auto_scale_preserves_early_extrema(self):
        self.assertEqual(auto_window(30),60)
        self.assertEqual(auto_window(601),900)
        self.assertEqual(auto_window(7500),21600)
        self.assertGreaterEqual(auto_window(8*86400),8*86400)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/"20261230T010000Z-abcdef";p.mkdir()
            start=dt.datetime(2026,12,30,1,tzinfo=dt.timezone.utc)
            (p/"summary.json").write_text(json.dumps({"start_utc":start.isoformat()}))
            with (p/"telemetry.csv").open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader()
                for i in range(1200):
                    w.writerow(dict(timestamp_utc=(start+dt.timedelta(seconds=5*i)).isoformat(),
                                    valid=True,pressure_mbar=75 if i==15 else 20,duty_pct=5))
            data=snapshot(root,range_name="auto",trend_cache={})
            self.assertEqual(data["trend_window_s"],7200)
            self.assertEqual(data["trend"][0]["timestamp_utc"],start.isoformat())
            self.assertIn("75",[r["pressure_mbar"] for r in data["trend"]])
            self.assertEqual(data["trend"][-1]["timestamp_utc"],data["rows"][-1]["timestamp_utc"])
            fixed=snapshot(root,range_name="30m")
            self.assertEqual(fixed["trend_window_s"],1800)
            self.assertNotIn("75",[r["pressure_mbar"] for r in fixed["trend"]])

    def test_latest_session_and_http(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"20261229T010000Z-old").mkdir()
            p=root/"20261230T010000Z-abcdef"
            p.mkdir()
            with (p/"telemetry.csv").open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=FIELDS)
                w.writeheader()
                w.writerow(dict(timestamp_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
                                valid=True,pressure_mbar=16,temp_c=27,duty_pct=1,
                                identity="test;123",c1_condition="U",c1_usage="U",
                                c2_condition="U",c2_usage="I",alarm_codes="[]",
                                pressurizing=False,compressor_hours=12.3))
            (p/"summary.json").write_text(json.dumps({"identity":"test;123","valid_samples":1}))
            (p/"events.json").write_text("[]")
            (p/"report.txt").write_text("Controller evidence only.")
            data=snapshot(root)
            self.assertEqual(data["session"],p.name)
            self.assertEqual(data["rows"][-1]["pressure_mbar"],"16")
            self.assertLess(data["age_s"],10)
            with ThreadingHTTPServer(("127.0.0.1",0),make_handler(root)) as server:
                t=threading.Thread(target=server.serve_forever,daemon=True)
                t.start()
                url="http://127.0.0.1:"+str(server.server_port)
                try:
                    self.assertIn(b"ETI Canister Test",urllib.request.urlopen(url,timeout=2).read())
                    self.assertEqual(json.load(urllib.request.urlopen(url+"/api/status",timeout=2))["summary"]["identity"],"test;123")
                    self.assertIn(b"Controller evidence only",urllib.request.urlopen(url+"/report",timeout=2).read())
                    self.assertIn(b"pressure_mbar",urllib.request.urlopen(url+"/download?file=telemetry.csv&session="+p.name,timeout=2).read())
                    req=urllib.request.Request(url+"/api/start",data=b'{"name":"blocked"}',headers={"Content-Type":"application/json"},method="POST")
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        urllib.request.urlopen(req,timeout=2)
                    self.assertEqual(err.exception.code,403)
                finally:
                    server.shutdown()
                    t.join()


if __name__=="__main__":
    unittest.main()
