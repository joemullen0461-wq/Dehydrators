import csv
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

from humidity import calibration, parse_source
from humidity_monitor import Monitor, handler_for


def source(cal):
    now=time.time()
    return parse_source(dict(count=1300,volts=1.3,error="",samples=[[now,1.3,1300]]),cal,now)


def wait_current(mon):
    for _ in range(100):
        if mon.current: return
        time.sleep(.02)
    raise AssertionError("No observation recorded")


class MonitorTests(unittest.TestCase):
    def test_persistent_history_restart_and_http(self):
        with tempfile.TemporaryDirectory() as d, patch("humidity_monitor.read_source",side_effect=source):
            folder=Path(d)
            cal=calibration()
            first=Monitor(folder,cal)
            first.open()
            try:
                wait_current(first)
                data=first.status()
                self.assertTrue(data["logging"])
                self.assertAlmostEqual(data["current"]["rh_est_pct"],19.353,places=3)
                self.assertEqual(data["history"][0]["voltage_v"],"1.3")
                locked=Monitor(folder,cal)
                with self.assertRaises(BlockingIOError): locked.open()
            finally: first.close()
            original=first.path.read_bytes()
            second=Monitor(folder,cal)
            second.open()
            try:
                wait_current(second)
                self.assertTrue(second.path.read_bytes().startswith(original))
                self.assertIn(b"Monitor restarted",second.path.read_bytes())
                with ThreadingHTTPServer(("127.0.0.1",0),handler_for(second)) as server:
                    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
                    base=f"http://127.0.0.1:{server.server_port}"
                    try:
                        self.assertIn(b"Humidity history",urlopen(base).read())
                        status=json.load(urlopen(base+"/api/status"))
                        self.assertEqual(status["start_ms"],data["start_ms"])
                        self.assertGreaterEqual(len(status["history"]),2)
                        self.assertIn(original,urlopen(base+"/humidity.csv").read())
                    finally:server.shutdown();t.join()
            finally:second.close()
            with second.path.open(newline="") as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(sum(r["valid"]=="True" for r in rows),2)

    def test_incomplete_record_recovered(self):
        with tempfile.TemporaryDirectory() as d, patch("humidity_monitor.read_source",side_effect=source):
            m=Monitor(Path(d),calibration());m.open()
            wait_current(m);m.close()
            original=m.path.read_bytes()
            with m.path.open("ab") as f:f.write(b"incomplete")
            mon=Monitor(Path(d),calibration());mon.open()
            try:wait_current(mon)
            finally:mon.close()
            self.assertTrue(mon.path.read_bytes().startswith(original))
            self.assertNotIn(b"incomplete",mon.path.read_bytes())
            self.assertIn(b"incomplete",(Path(d)/"partial-records.txt").read_bytes())

if __name__=="__main__":unittest.main()
