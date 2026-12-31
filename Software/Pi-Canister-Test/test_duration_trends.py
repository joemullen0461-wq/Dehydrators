import csv
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from dashboard import snapshot
from duration_trends import TrendIndex

START = dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc)
def ts(seconds):
    return (START + dt.timedelta(seconds=seconds)).isoformat()

def write(path, rows, append=False):
    rows = list(rows)
    with path.open("a" if append else "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        if not append: w.writeheader()
        w.writerows(rows)

def fast_row(t, pressure=20, pumping=False, valid=True):
    return dict(timestamp_utc=ts(t),valid=valid,pressure_mbar=pressure,pressurizing=pumping)

class DurationTests(unittest.TestCase):
    def test_shared_timeline_and_recalled_long_trace(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = root/"20261230T000000Z-abcdef"
            p.mkdir()
            (p/"summary.json").write_text(json.dumps({"start_utc":ts(0),"stopped_utc":ts(7500)}))
            write(p/"telemetry.csv", (dict(timestamp_utc=ts(i),valid=True,pressure_mbar=20,duty_pct=5) for i in range(0,7500,5)))
            write(p/"fast.csv", (fast_row(i/10, 99 if i==41 else 20, i==41) for i in list(range(800))+list(range(74000,75000))))
            write(p/"humidity.csv",(dict(timestamp_utc=ts(i),valid=True,voltage_v=3 if i==47 else 1.3,rh_est_pct=45 if i==47 else 19.3) for i in range(7500)))
            cache = {}
            data = snapshot(root,range_name="auto",trend_cache=cache)
            tl = data["timeline"]
            self.assertEqual(tl["elapsed_s"],7500)
            self.assertEqual(tl["left_utc_ms"],START.timestamp()*1000)
            self.assertEqual(tl["right_utc_ms"]-tl["left_utc_ms"],21600*1000)
            self.assertIn("99",[r["pressure_mbar"] for r in data["fast_trend"]])
            self.assertIn("True",[r["pressurizing"] for r in data["fast_trend"]])
            self.assertIn("3",[r["voltage_v"] for r in data["humidity_trend"]])
            self.assertLess(len(data["humidity_trend"]),2000)
            self.assertTrue(data["history_ready"])
            zoom = snapshot(root,range_name="60s",trend_cache=cache)
            self.assertEqual(zoom["trend_window_s"],60)
            self.assertEqual(len(zoom["fast_trend"]),600)
            self.assertEqual(zoom["fast_trend"][0]["timestamp_utc"],ts(7440))
            self.assertNotIn("99",[r["pressure_mbar"] for r in zoom["fast_trend"]])
            self.assertEqual(zoom["trend_widths"]["fast.csv"],0)
            all_data = snapshot(root,range_name="all",trend_cache=cache)
            self.assertEqual(all_data["trend_window_s"],7500)

    def test_incremental_index_growth_and_partial_line(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"fast.csv"
            write(p,[fast_row(i,100 if i==5 else 20,i==5,valid=i!=12) for i in range(60)])
            start=START.timestamp()
            idx=TrendIndex(p.name)
            rows,ready,width=idx.update(p,60,start,start+60,[])
            self.assertTrue(ready)
            offset=idx.offset
            with p.open("ab") as f:f.write(f"{ts(60)},True,20".encode())
            rows,ready,_=idx.update(p,60,start,start+60,[])
            self.assertFalse(ready)
            self.assertEqual(idx.offset,offset)
            with p.open("ab") as f:f.write(b",False\r\n")
            write(p,[fast_row(7200,3)],append=True)
            rows,ready,big_width=idx.update(p,7200,start,start+7200,[])
            self.assertTrue(ready)
            self.assertGreater(big_width,width)
            self.assertGreater(idx.offset,offset)
            self.assertIn("100",[r["pressure_mbar"] for r in rows])
            self.assertIn("False",[r["valid"] for r in rows])
            self.assertEqual(rows[-1]["pressure_mbar"],"3")

    def test_large_archive_indexes_in_chunks(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"fast.csv"
            write(p,[fast_row(i,100 if i==5 else 20) for i in range(1000)])
            idx=TrendIndex(p.name)
            start=START.timestamp()
            with patch("duration_trends.READ_BYTES",4000):
                rows,ready,_=idx.update(p,1000,start,start+1000,[])
                self.assertFalse(ready)
                self.assertLess(idx.offset,p.stat().st_size)
                for i in range(30):
                    rows,ready,_=idx.update(p,1000,start,start+1000,[])
                    if ready:break
            self.assertTrue(ready)
            self.assertIn("100",[r["pressure_mbar"] for r in rows])
            self.assertEqual(rows[-1]["timestamp_utc"],ts(999))

if __name__=="__main__":
    unittest.main()
