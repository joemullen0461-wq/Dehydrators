#!/usr/bin/env python3
"""Standalone persistent MAX187 humidity history. Read-only ETI observations; no GPIO or control writes."""
import argparse
import csv
import fcntl
import json
import ipaddress
import os
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from dashboard import auto_window, launch_kiosk, tail_rows
from duration_trends import TrendIndex, timestamp
from humidity import FIELDS, blank, calibration, read_source
from canister_monitor import CanisterMonitor

ROOT = Path(__file__).resolve().parent
DATA = Path.home()/".local/share/ewj-humidity"


class Monitor:
    def __init__(self, folder, cal, host=None, port=52091, logs=None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder/"humidity.csv"
        self.cal = cal
        self.halt = threading.Event()
        self.lock = threading.Lock()
        self.current = None
        self.error = ""
        self.start = None
        self.index = TrendIndex("humidity.csv")
        self.thread = None
        self.owner = None
        self.canisters = CanisterMonitor(self.folder,str(host),port,logs or ROOT/"test-logs") if host else None

    def open(self):
        # A single writer for persistent history, even if launched twice.
        self.owner = (self.folder/"monitor.lock").open("a")
        try:
            fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if self.path.exists() and self.path.stat().st_size:
                with self.path.open(newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    if tuple(reader.fieldnames or ()) != FIELDS:
                        raise ValueError("Existing humidity.csv has an incompatible header; no data changed.")
                    self.start = timestamp(next(reader,{}).get("timestamp_utc"))
                # A power loss may leave a partial final record. Preserve it
                # separately and truncate only that incomplete line.
                with self.path.open("r+b") as f:
                    f.seek(0,2)
                    length = f.tell()
                    f.seek(max(0,length-65536))
                    data = f.read()
                    if not data.endswith(b"\n"):
                        i = data.rfind(b"\n")
                        if i < 0: raise ValueError("Cannot safely recover incomplete CSV record")
                        with (self.folder/"partial-records.txt").open("ab") as recovered:
                            recovered.write(data[i+1:]+b"\n")
                        f.truncate(length-len(data)+i+1)
            self.thread = threading.Thread(target=self.run, daemon=True)
            self.thread.start()
            if self.canisters:self.canisters.start()
        except BaseException:
            self.owner.close()
            self.owner = None
            raise

    def run(self):
        try:
            existing = self.path.exists() and self.path.stat().st_size > 0
            with self.path.open("a",newline="",encoding="utf-8") as f:
                writer = csv.DictWriter(f,fieldnames=FIELDS)
                if not existing:
                    writer.writeheader()
                else:
                    writer.writerow(blank(self.cal,"Monitor restarted; history interrupted"))
                f.flush()
                last_sync = time.monotonic()
                last_timestamp = None
                while not self.halt.is_set():
                    tick = time.monotonic()
                    row,_ = read_source(self.cal)
                    # Avoid duplicating a sample if the acquisition service
                    # has not produced a new observation since the last poll.
                    if row["timestamp_utc"] != last_timestamp:
                        writer.writerow(row)
                        f.flush()
                        last_timestamp = row["timestamp_utc"]
                        with self.lock:
                            if self.start is None:
                                self.start = timestamp(last_timestamp)
                            self.current = row
                    if time.monotonic()-last_sync >= 30:
                        os.fsync(f.fileno())
                        last_sync = time.monotonic()
                    self.halt.wait(max(.01,1-(time.monotonic()-tick)))
                f.flush()
                os.fsync(f.fileno())
        except (OSError,ValueError) as exc:
            with self.lock:
                self.error = str(exc)
            print("Humidity logging error:", exc, flush=True)

    def status(self):
        with self.lock:
            start, current, error = self.start, self.current, self.error
        now = time.time()
        if start is None: start = now
        elapsed = max(0,now-start)
        span = auto_window(elapsed)
        tail = tail_rows(self.path,limit=360)
        history, ready, width = self.index.update(self.path,max(elapsed,60),start,start+span,tail)
        return dict(current=current,error=error,history=history,indexed=ready,bucket_s=width,
                    start_ms=start*1000,end_ms=(start+span)*1000,elapsed_s=elapsed,
                    calibration=self.cal,logging=not self.halt.is_set() and not bool(error),
                    canisters=self.canisters.status() if self.canisters else None)

    def close(self):
        self.halt.set()
        if self.canisters:self.canisters.close()
        if self.thread: self.thread.join(3)
        if self.owner: self.owner.close()


def handler_for(monitor):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, kind, data):
            self.send_response(status)
            self.send_header("Content-Type",kind)
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            try: self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError): pass

        def do_GET(self):
            route=urlsplit(self.path).path
            try:
                if route=="/":
                    self.respond(200,"text/html; charset=utf-8",(ROOT/"humidity_monitor.html").read_bytes())
                elif route=="/api/status":
                    self.respond(200,"application/json",json.dumps(monitor.status(),allow_nan=False).encode())
                elif route in ("/humidity.csv","/canister_switches.csv","/canister_observations.csv"):
                    if route!="/humidity.csv" and not monitor.canisters:
                        return self.respond(404,"text/plain",b"Canister monitoring disabled")
                    path=monitor.path if route=="/humidity.csv" else monitor.folder/route[1:]
                    # Stream a snapshot length without holding up acquisition.
                    with path.open("rb") as f:
                        length=os.fstat(f.fileno()).st_size
                        self.send_response(200)
                        self.send_header("Content-Type","text/csv; charset=utf-8")
                        self.send_header("Content-Disposition",'attachment; filename="'+path.name+'"')
                        self.send_header("Content-Length",str(length))
                        self.send_header("Cache-Control","no-store")
                        self.end_headers()
                        while length:
                            chunk=f.read(min(65536,length))
                            if not chunk: break
                            self.wfile.write(chunk)
                            length-=len(chunk)
                else: self.respond(404,"text/plain",b"Not found")
            except (BrokenPipeError,ConnectionResetError): pass
            except (OSError,ValueError) as exc:
                self.respond(503,"application/json",json.dumps({"error":str(exc)}).encode())

        def log_message(self,*args): pass
    return Handler


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--port",type=int,default=8788)
    p.add_argument("--kiosk",action="store_true")
    p.add_argument("--host",type=ipaddress.IPv4Address,default="192.168.52.9")
    p.add_argument("--eti-port",type=int,default=52091)
    p.add_argument("--eti-logs",type=Path,default=ROOT/"test-logs")
    p.add_argument("--no-canisters",action="store_true")
    a=p.parse_args()
    mon=Monitor(a.data,calibration(),None if a.no_canisters else a.host,a.eti_port,a.eti_logs)
    # Bind before starting the logger; port collision cannot create a second writer.
    server=ThreadingHTTPServer(("127.0.0.1",a.port),handler_for(mon))
    server.timeout=.5
    try:
        mon.open()
        signal.signal(signal.SIGTERM,lambda *_:mon.halt.set())
        signal.signal(signal.SIGINT,lambda *_:mon.halt.set())
        url=f"http://127.0.0.1:{a.port}"
        print(f"Humidity history: {url} | {mon.path}",flush=True)
        if a.kiosk:
            launch_kiosk(url,profile="ewj-humidity-chromium")
        while not mon.halt.is_set(): server.handle_request()
    finally:
        mon.close()
        server.server_close()


if __name__=="__main__": main()
