import tempfile
import time
import unittest
from pathlib import Path
from test_station import Station, sessions, session_path, read_json
from eti_test import Evidence
from test_eti_test import sample

class TestSessions(unittest.TestCase):
    def test_managed_start_stop_recall(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            st=Station(root, Path(__file__).with_name("eti_test.py"), host="127.0.0.1")
            launch=st.start("Bench 123")
            try:
                self.assertEqual(st.active()["id"],launch["id"])
                with self.assertRaises(ValueError): st.start("duplicate")
                deadline=time.monotonic()+6
                while not (root/launch["id"]/"report.txt").exists() and time.monotonic()<deadline:
                    time.sleep(.05)
                self.assertEqual(sessions(root)[0]["name"],"Bench 123")
                self.assertEqual(session_path(root,launch["id"]).name,launch["id"])
                # A restarted dashboard can find the detached test.
                reopened=Station(root,Path(__file__).with_name("eti_test.py"),host="127.0.0.1")
                reopened.stop()
                while reopened.active()["running"] and time.monotonic()<deadline:
                    time.sleep(.05)
                self.assertFalse(reopened.active()["running"])
                self.assertTrue(read_json(root/launch["id"]/"summary.json")["stopped_utc"])
                self.assertTrue((root/launch["id"]/"report.txt").exists())
            finally:
                if st.active().get("managed"): st.stop()

    def test_switch_and_alarm_events(self):
        e=Evidence(5,2)
        e.ingest(sample(0))
        e.ingest(sample(5,"OI","OU"))
        e.ingest(sample(10,"OI","OU",alarms=(12,)))
        e.ingest(sample(15,"OI","OU"))
        events=e.events
        self.assertTrue(any(x["event"]=="canister switch" and x["new"]==2 for x in events))
        self.assertTrue(any(x["event"]=="alarm raised" for x in events))
        self.assertTrue(any(x["event"]=="alarm cleared" for x in events))
        self.assertEqual([x["sequence"] for x in events],list(range(1,len(events)+1)))

    def test_time_proxy_wet_threshold_learning_and_regen(self):
        e=Evidence(5,2)
        e.ingest(sample(0,"OI","OU"))
        e.ingest(sample(5,"OU","OI"))
        for t in range(10,25,5): e.ingest(sample(t,"OU","OI"))
        a=e.summary()["canisters"][0]
        self.assertEqual(a["service_progress_basis"],"200-hour preventive service time proxy")
        self.assertTrue(a["service_start_observed"])
        e.ingest(sample(25,"FU","OI"))
        a=e.summary()["canisters"][0]
        self.assertEqual(a["service_progress_pct"],100)
        self.assertEqual(a["wet_interval_baseline_s"],20)
        e.ingest(sample(30,"FR","OU"))
        e.ingest(sample(35,"FR","OU"))
        self.assertGreater(e.summary()["canisters"][0]["regen_elapsed_s"],0)
        self.assertLess(e.summary()["canisters"][0]["regen_progress_pct"],100)

    def test_gap_does_not_invent_wet_baseline(self):
        e=Evidence(5,2)
        e.ingest(sample(0,"OI","OU"))
        e.ingest(sample(5,"OU","OI"))
        e.ingest(sample(60,"FU","OI"))
        self.assertIsNone(e.summary()["canisters"][0]["wet_interval_baseline_s"])

if __name__=="__main__": unittest.main()
