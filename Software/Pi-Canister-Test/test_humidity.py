import csv
import datetime as dt
import json
import tempfile
import time
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from humidity import calibration, warmed_rh, estimate, parse_source, Recorder, read_session, FIELDS, utc, json_rows
from dashboard import make_handler
from http.server import ThreadingHTTPServer
from urllib.request import urlopen

def payload(now=1000,v=1.3,count=1300):
    return dict(count=count,volts=v,error="",samples=[[now-.1,v,count]],good=5,bad=0)

class HumidityTests(unittest.TestCase):
    def test_weather_anchor_and_assumptions(self):
        c=calibration()
        self.assertAlmostEqual(c["anchor_rh_pct"],19.353,places=3)
        self.assertAlmostEqual(c["weather_low_rh_pct"],14.413,places=3)
        self.assertAlmostEqual(c["weather_high_rh_pct"],25.740,places=3)
        self.assertEqual(c["zero_voltage_v"],0)
        self.assertTrue(c["provisional"])
        self.assertAlmostEqual(estimate(1.3,c)[0],19.353,places=3)
        self.assertAlmostEqual(estimate(.65,c)[0],9.677,places=3)
        self.assertIsNone(estimate(-.1,c)[0])
        self.assertAlmostEqual(warmed_rh(0,81,21.5),19.353,places=3)
    def test_source_valid_stale_error_demo_and_mismatch(self):
        c=calibration()
        current,history=parse_source(payload(),c,1000)
        self.assertTrue(current["valid"])
        self.assertEqual(current["adc_counts"],1300)
        self.assertAlmostEqual(current["rh_est_pct"],19.353,places=3)
        self.assertTrue(history)
        for change,now in [({"error":"EOC timeout"},1000),({"demo":True},1000),({},1010)]:
            cur,h=parse_source(dict(payload(),**change),c,now)
            self.assertFalse(cur["valid"]);self.assertIsNone(cur["rh_est_pct"]);self.assertFalse(h)
        with self.assertRaises(ValueError):
            parse_source(dict(payload(),count=1400),c,1000)
    def test_extended_source_point(self):
        c=calibration()
        cur,rows=parse_source(dict(count=1300,volts=1.3,ok=True,demo=False,error=None,history=[[999.9,1.3]]),c,1000)
        self.assertTrue(cur["valid"])
        self.assertEqual(cur["adc_counts"],1300)
        self.assertEqual(json_rows(rows)[0]["valid"],"True")
    def test_recorder_and_archive(self):
        c=calibration()
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            with patch("humidity.read_source",side_effect=lambda cal:parse_source(payload(time.time()),cal)):
                rec=Recorder(folder,c);rec.start()
                deadline=time.monotonic()+2
                while rec.summary()["valid_samples"]<1 and time.monotonic()<deadline:time.sleep(.01)
                rec.close()
                self.assertGreater(rec.summary()["valid_samples"],0)
            data=read_session(folder,60)
            self.assertTrue(data["available"])
            self.assertEqual(data["current"]["adc_counts"],"1300")
            self.assertEqual(data["rows"][0]["valid"],"True")
            self.assertFalse(read_session(folder/"old",60)["available"])
    def test_status_live_and_archive_separation(self):
        c=calibration()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/"20261231T012345Z-abcdef";folder.mkdir()
            (folder/"telemetry.csv").write_text("timestamp_utc,valid\n"+utc()+",False\n")
            (folder/"summary.json").write_text(json.dumps({"external_humidity":{"calibration":c}}))
            older,_=parse_source(payload(time.time()-1,v=.65,count=650),c)
            with (folder/"humidity.csv").open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerow(older)
            live,history=parse_source(payload(time.time()),c)
            with patch("dashboard.read_source",return_value=(live,history)):
                with ThreadingHTTPServer(("127.0.0.1",0),make_handler(root)) as server:
                    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                    base=f"http://127.0.0.1:{server.server_port}"
                    try:
                        data=json.load(urlopen(base+"/api/status"))["humidity"]
                        self.assertEqual(data["mode"],"live")
                        self.assertEqual(data["current"]["adc_counts"],1300)
                        data=json.load(urlopen(base+"/api/status?session="+folder.name))["humidity"]
                        self.assertEqual(data["mode"],"archive")
                        self.assertEqual(data["current"]["adc_counts"],"650")
                        self.assertIn(b"rh_est_pct",urlopen(base+"/download?file=humidity.csv&session="+folder.name).read())
                    finally:server.shutdown();thread.join()

if __name__=="__main__":unittest.main()
