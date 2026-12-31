import csv
import datetime as dt
import json
import socket
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

from canister_monitor import Reader, SwitchTracker, CanisterMonitor
from humidity import calibration
from humidity_monitor import Monitor, handler_for

BASE=dt.datetime(2026,12,31,tzinfo=dt.timezone.utc)
def row(t,active="A",valid=True,source="direct",identity="ETI;123"):
    return dict(timestamp_utc=(BASE+dt.timedelta(seconds=t)).isoformat(),valid=valid,
                identity=identity,c1_usage="U" if active=="A" else "I",
                c2_usage="U" if active=="B" else "I",source=source,error="")

class CanisterTests(unittest.TestCase):
    def test_switch_direction_no_duplicate_and_gaps(self):
        tr=SwitchTracker()
        self.assertIsNone(tr.ingest(row(0)))
        self.assertIsNone(tr.ingest(row(1)))
        e=tr.ingest(row(2,"B"))
        self.assertEqual((e["old"],e["new"],e["quality"]),("A","B","observed change"))
        self.assertIsNone(tr.ingest(row(2,"B")))
        self.assertIsNone(tr.ingest(row(3,valid=False)))
        e=tr.ingest(row(4,"A"))
        self.assertEqual(e["quality"],"change after observation gap")
        self.assertIsNone(tr.ingest(row(5,"B",identity="ETI;456")))
        e=tr.ingest(row(6,"A"))
        self.assertIsNone(e) # identity changed; fresh baseline
        self.assertIsNone(tr.ingest(row(7,active="neither")))
        e=tr.ingest(row(8,"B"))
        self.assertEqual(e["quality"],"change after observation gap")

    def test_read_only_udp(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1",0));sock.settimeout(2)
            sent=[]
            def serve():
                for _ in range(2):
                    b,addr=sock.recvfrom(1024)
                    cmd=chr(b[2]);sent.append(cmd)
                    payload={"M":"035+020012SNNOUOI-","I":"ETI;123"}[cmd]
                    sock.sendto(b"Y"+b[1:3]+payload.encode(),addr)
            thread=threading.Thread(target=serve);thread.start()
            reader=Reader("127.0.0.1",sock.getsockname()[1],Path(tmp))
            with patch("canister_monitor.logger_processes",return_value=[]):
                obs=reader.read()
            thread.join()
            self.assertTrue(obs["valid"])
            self.assertEqual(obs["c1_usage"],"U")
            self.assertEqual(sent,["M","I"])

    def test_existing_logger_prevents_parallel_poll(self):
        import fcntl
        with tempfile.TemporaryDirectory() as tmp:
            logs=Path(tmp);reader=Reader("127.0.0.1",52091,logs)
            session=logs/"20261231T000000Z-abcdef";session.mkdir()
            current=row(0,"B");current["timestamp_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
            with (session/"telemetry.csv").open("w",newline="") as f:
                w=csv.DictWriter(f,list(current));w.writeheader();w.writerow(current)
            with (logs/".logger.lock").open("a+") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                with patch.object(reader.controller,"query",side_effect=AssertionError("Unexpected network query")):
                    obs=reader.read()
                self.assertTrue(obs["valid"])
                self.assertEqual(obs["c2_usage"],"U")
                self.assertEqual(obs["source"],"ETI logger")

    def test_event_persistence_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);mon=CanisterMonitor(d,"127.0.0.1",52091,d/"logs")
            rows=iter([row(0),row(1,"B")])
            with patch.object(mon.reader,"read",side_effect=lambda:next(rows,row(1,"B"))):
                mon.start()
                try:
                    end=time.monotonic()+4
                    while not mon.status()["events"] and time.monotonic()<end:time.sleep(.03)
                    self.assertEqual(len(mon.status()["events"]),1)
                finally:mon.close()
            with mon.path.open(newline="") as f:
                self.assertEqual(list(csv.DictReader(f))[0]["new"],"B")
            mon2=CanisterMonitor(d,"127.0.0.1",52091,d/"logs")
            with patch.object(mon2.reader,"read",return_value=row(20,"A")):
                mon2.start()
                try:
                    end=time.monotonic()+4
                    while len(mon2.status()["events"])<2 and time.monotonic()<end:time.sleep(.03)
                    ev=mon2.status()["events"]
                    self.assertEqual(len(ev),2)
                    self.assertEqual(ev[-1]["quality"],"change after observation gap")
                    # Serve previous and new event markers and export via monitor.
                    ui=Monitor(d,calibration())
                    ui.canisters=mon2
                    with ThreadingHTTPServer(("127.0.0.1",0),handler_for(ui)) as srv:
                        thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
                        base=f"http://127.0.0.1:{srv.server_port}"
                        try:
                            self.assertEqual(len(json.load(urlopen(base+"/api/status"))["canisters"]["events"]),2)
                            self.assertIn(b"change after observation gap",urlopen(base+"/canister_switches.csv").read())
                        finally:srv.shutdown();thread.join()
                finally:mon2.close()

if __name__=="__main__":unittest.main()
