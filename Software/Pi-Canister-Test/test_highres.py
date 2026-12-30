import csv
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from highres import FastTrace
from eti_test import Controller

def obs(t,pumping=False,valid=True):
    return {"elapsed_s":t,"valid":valid,"pressurizing":pumping}

class TestFastTrace(unittest.TestCase):
    def test_one_second_burst(self):
        e=FastTrace(10)
        for i in range(31):
            e.ingest(obs(i/10,10<=i<20))
        s=e.summary()
        self.assertEqual(s["observed_starts"],1)
        self.assertEqual(s["completed_bursts"],1)
        self.assertAlmostEqual(s["last_completed_burst_s"],1,places=2)
        self.assertAlmostEqual(s["observed_pressurizing_duty_pct"],33.33,places=2)

    def test_gap_not_counted_as_off(self):
        e=FastTrace(10)
        e.ingest(obs(0))
        e.ingest(obs(.1,True))
        e.ingest(obs(.2,True))
        e.ingest(obs(.3,valid=False))
        e.ingest(obs(2,False))
        self.assertEqual(e.summary()["interrupted_bursts"],1)
        self.assertEqual(e.summary()["completed_bursts"],0)
        self.assertAlmostEqual(e.summary()["observed_seconds"],.2)

    def test_rollover_skips_zero(self):
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1",0));s.settimeout(2)
            seen=[]
            def loop():
                for _ in range(2):
                    data,addr=s.recvfrom(2048)
                    seen.append(data[1]);s.sendto(b"Y"+data[1:3]+b"B025",addr)
            th=threading.Thread(target=loop);th.start()
            c=Controller("127.0.0.1",s.getsockname()[1],.65)
            c.index=254;c.query("Q");c.query("Q");th.join()
            self.assertEqual(seen,[255,1])

    def test_actual_logger_fast_csv_and_slow_onset(self):
        start=time.monotonic()
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s,tempfile.TemporaryDirectory() as directory:
            s.bind(("127.0.0.1",0));s.settimeout(.1)
            done=threading.Event();seen=[]
            fixed={"M":"017+028005SNNOUOI-","R":"","I":"ADH test;123","T":"4370.0","C":"e012020030100"}
            def serve():
                while not done.is_set():
                    try: request,addr=s.recvfrom(2048)
                    except socket.timeout: continue
                    cmd=chr(request[2]);seen.append(cmd)
                    if cmd=="Q":
                        elapsed=(time.monotonic()-start)%2
                        payload=("B" if .6<=elapsed<1.6 else "@")+"025"
                    else: payload=fixed[cmd]
                    s.sendto(b"Y"+request[1:3]+payload.encode(),addr)
            th=threading.Thread(target=serve);th.start()
            try:
                result=subprocess.run([sys.executable,str(Path(__file__).with_name("eti_test.py")),
                    "--host","127.0.0.1","--port",str(s.getsockname()[1]),"--duration-minutes",".06",
                    "--fast-hz","10","--output",directory],capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                p=next(x for x in Path(directory).iterdir() if x.is_dir())
                with (p/"fast.csv").open() as f:
                    rows=list(csv.DictReader(f))
                summary=json.loads((p/"summary.json").read_text())
                self.assertGreaterEqual(len(rows),28)
                self.assertGreaterEqual(summary["high_resolution"]["observed_starts"],1)
                self.assertGreaterEqual(summary["high_resolution"]["completed_bursts"],1)
                self.assertGreaterEqual(summary["canisters"][0]["dry_delivery_samples"],1)
                self.assertTrue(set(seen)<=set("MRQTIC"))
            finally:
                done.set();th.join()

if __name__=="__main__":unittest.main()
