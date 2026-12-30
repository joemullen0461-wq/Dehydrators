import socket
import threading
import unittest
from eti_test import Controller, Evidence, metric, poll, quick, report


def sample(t, c1="OU", c2="OI", alarms=(), valid=True, pumping=True, identity="test;123"):
    return dict(timestamp_utc=f"sample-{t}", elapsed_s=t, valid=valid, error="",
                identity=identity, pressure_config="M010020035100", mode="N",
                alarm_codes=list(alarms), pressurizing=pumping, reluctant=False,
                c1_condition=c1[0], c1_usage=c1[1], c2_condition=c2[0], c2_usage=c2[1])


class TestEvidence(unittest.TestCase):
    def test_parser(self):
        m=metric("035+020012SNNOUOI-")
        self.assertEqual(m["temp_c"], 20)
        self.assertEqual(m["c1_usage"], "U")
        self.assertTrue(quick("B050")["pressurizing"])
        with self.assertRaises(ValueError): metric("bad")

    def test_both_dry_not_regen(self):
        e=Evidence(5, 2)
        for t in (0,5): e.ingest(sample(t))
        for t in (10,15): e.ingest(sample(t,"OI","OU"))
        self.assertTrue(e.summary()["both_dry_delivery_observed"])
        self.assertFalse(e.summary()["both_regenerations_observed_dry"])
        self.assertIn("Controller evidence only", report(e.summary()))

    def test_complete_regeneration_and_recovery(self):
        e=Evidence(5,2)
        for s in (sample(0), sample(5,"FR","OU"),sample(10,"OR","OU"),
                  sample(15,"OI","OU"),sample(20,"OU","FR"),
                  sample(25,"OU","OR"),sample(30,"OU","OI")): e.ingest(s)
        self.assertTrue(e.summary()["both_regenerations_observed_dry"])
        self.assertTrue(e.summary()["both_dry_delivery_observed"])

    def test_gap_and_left_censored(self):
        e=Evidence(5,2)
        e.ingest(sample(0,"FR","OU"))
        e.ingest(sample(5,"OI","OU"))
        e.ingest(sample(10,"FR","OU"))
        e.ingest(sample(40,"OI","OU"))
        c=e.summary()["canisters"][0]
        self.assertEqual(c["regen_complete"], [])
        self.assertGreaterEqual(c["regen_incomplete"],2)

    def test_fault_and_no_flow(self):
        e=Evidence(5,2)
        for t in (0,5): e.ingest(sample(t,pumping=False))
        self.assertEqual(e.summary()["canisters"][0]["status"], "NOT DEMONSTRATED")
        e.ingest(sample(10,"DI","OU",alarms=(7,)))
        self.assertEqual(e.summary()["canisters"][0]["status"], "FAULT OBSERVED")

    def test_changed_identity(self):
        e=Evidence(5,2)
        e.ingest(sample(0))
        with self.assertRaises(RuntimeError):
            e.ingest(sample(5,identity="test;456"))

    def test_udp_simulator(self):
        payloads={"M":"035+020012SNNOUOI-", "R":"", "Q":"B050",
                  "I":"test;123", "T":"120.3", "C":"M010020035100"}
        commands=[]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1",0))
            s.settimeout(2)
            port=s.getsockname()[1]
            def server():
                for _ in range(7):
                    data,addr=s.recvfrom(2048)
                    commands.append(chr(data[2]))
                    s.sendto(b"Y"+data[1:3]+payloads[chr(data[2])].encode(),addr)
            thread=threading.Thread(target=server)
            thread.start()
            row=poll(Controller("127.0.0.1", port,.65))
            thread.join()
        self.assertTrue(row["valid"])
        self.assertEqual(commands,list("MRQITCM"))
        self.assertEqual(row["identity"],"test;123")

    def test_write_blocked(self):
        with self.assertRaises(ValueError):
            Controller("127.0.0.1",52091,.65).query("7")


if __name__ == "__main__":
    unittest.main()
