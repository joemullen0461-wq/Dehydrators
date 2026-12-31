#!/usr/bin/env python3
"""Local browser dashboard for the existing ETI test logger. No device I/O."""
import argparse
import csv
import datetime as dt
import io
import ipaddress
import json
import os
import shutil
import subprocess
import threading
import tempfile
import zipfile
import stat
import math
import time
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from test_station import Station, sessions, session_path
from humidity import calibration, read_source, read_session, json_rows

ROOT = Path(__file__).resolve().parent
MAX_TAIL = 500_000


def load_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def latest_session(root):
    try:
        return max((p for p in root.iterdir() if p.is_dir() and (p/"telemetry.csv").is_file()),
                   key=lambda p: p.name, default=None)
    except OSError:
        return None


def tail_rows(path,limit=360):
    try:
        with path.open("rb") as f:
            header = f.readline()
            offset = f.tell()
            f.seek(0, 2)
            size = f.tell()
            if size - offset > MAX_TAIL:
                f.seek(size-MAX_TAIL)
                f.readline()  # discard partial record
            else:
                f.seek(offset)
            body = f.read()
        # Writer can be active. Ignore a trailing partial row.
        if body and not body.endswith(b"\n"):
            body = body[:body.rfind(b"\n")+1]
        data = (header+body).decode("utf-8", errors="replace")
        rows = list(csv.DictReader(io.StringIO(data)))
        return [r for r in rows if r.get("timestamp_utc")][-limit:]
    except (OSError, UnicodeError, csv.Error):
        return []


def auto_window(elapsed):
    """Expand on readable boundaries; retain the complete observed test."""
    for span in (60,120,300,600,900,1800,3600,7200,21600,43200,86400,172800,259200,604800):
        if elapsed <= span: return span
    return math.ceil(elapsed/604800)*604800


def historical_trend(path, latest_utc, start_utc, range_name, window=None):
    """Downsample in time buckets, retaining both pressure and duty extrema."""
    durations={"6h":21600,"24h":86400,"all":None}
    try:
        end=dt.datetime.fromisoformat(latest_utc).timestamp()
        start=(dt.datetime.fromisoformat(start_utc).timestamp() if start_utc else end-1800)
        span=window or durations[range_name] or max(60,end-start)
        cutoff=end-span
        width=max(1,span/300)
        buckets={}
        with path.open(newline="",encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    t=dt.datetime.fromisoformat(row["timestamp_utc"]).timestamp()
                    if t < cutoff: continue
                    bucket=int((t-cutoff)/width)
                    b=buckets.setdefault(bucket,{})
                    if row.get("valid")!="True":
                        b.setdefault("invalid",row)
                        continue
                    b.setdefault("first",row)
                    b["last"]=row
                    for field in ("pressure_mbar","duty_pct"):
                        x=float(row[field])
                        if field+"min" not in b or x<float(b[field+"min"][field]):
                            b[field+"min"]=row
                        if field+"max" not in b or x>float(b[field+"max"][field]):
                            b[field+"max"]=row
                except (KeyError,ValueError,TypeError):
                    continue
        unique={r["timestamp_utc"]:r for b in buckets.values() for r in b.values()}
        return sorted(unique.values(),key=lambda r:r["timestamp_utc"]),span
    except (OSError,KeyError,TypeError,ValueError):
        return [],1800


def snapshot(root, sid=None, range_name="auto", trend_cache=None):
    p = session_path(root, sid) if sid else latest_session(root)
    if p is None:
        return {"session": None, "rows": [], "summary": {}, "events": [], "age_s": None}
    rows = tail_rows(p/"telemetry.csv")
    summary = load_json(p/"summary.json", {})
    events = load_json(p/"events.json", [])
    fast=load_json(p/"fast-summary.json",{}) or {}
    fast_rows=tail_rows(p/"fast.csv",limit=650)
    fast_age=None
    if fast_rows:
        try: fast_age=max(0,(dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(fast_rows[-1]["timestamp_utc"])).total_seconds())
        except (ValueError,TypeError): pass
    age = None
    if rows:
        try:
            timestamp = dt.datetime.fromisoformat(rows[-1]["timestamp_utc"])
            age = max(0, (dt.datetime.now(dt.timezone.utc)-timestamp).total_seconds())
        except (ValueError, TypeError):
            pass
    span=1800
    trend=rows
    if rows:
        try:
            start=summary.get("start_utc")
            if not start:
                with (p/"telemetry.csv").open(newline="",encoding="utf-8") as f:
                    start=next(csv.DictReader(f),{}).get("timestamp_utc")
            first=dt.datetime.fromisoformat(start or rows[0]["timestamp_utc"]).timestamp()
            end=dt.datetime.fromisoformat(rows[-1]["timestamp_utc"]).timestamp()
            if range_name=="auto":
                span=auto_window(max(0,end-first))
            elif range_name=="all":
                span=max(60,end-first)
            else:
                span={"30m":1800,"6h":21600,"24h":86400}.get(range_name,1800)
            # Tail is enough if it reaches the left side of the requested view.
            tail_start=dt.datetime.fromisoformat(rows[0]["timestamp_utc"]).timestamp()
            if tail_start>max(first,end-span)+0.01:
                key=(p.name,range_name,0 if range_name=="all" else span)
                cached=trend_cache.get(key) if trend_cache is not None else None
                now=time.monotonic()
                if cached and now-cached[0]<15:
                    old=cached[1]
                else:
                    old,_=historical_trend(p/"telemetry.csv",rows[-1]["timestamp_utc"],summary.get("start_utc"),range_name,span)
                    if trend_cache is not None:
                        # Keep bounded memory for many recalled tests/ranges.
                        if len(trend_cache)>=12: trend_cache.clear()
                        trend_cache[key]=(now,old)
                merged={r["timestamp_utc"]:r for r in old+rows}
                trend=sorted(merged.values(),key=lambda r:r["timestamp_utc"])
        except (OSError,ValueError,TypeError,KeyError):
            pass
    return {"session": p.name, "rows": rows, "trend":trend, "trend_window_s":span, "summary": summary, "fast":fast, "fast_rows":fast_rows, "fast_age_s":fast_age,
            "events": events[-500:] if isinstance(events,list) else [], "event_count":len(events) if isinstance(events,list) else 0, "age_s": age}


def make_handler(logs, station=None):
    station = station or Station(logs, ROOT/"eti_test.py")
    trend_cache = {}
    humidity_cache = {}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            q = parse_qs(url.query)
            sid = q.get("session", [None])[0]
            try:
                if url.path == "/":
                    self.send(200, "text/html; charset=utf-8", (ROOT/"dashboard.html").read_bytes())
                elif url.path == "/api/status":
                    data = snapshot(logs, sid, q.get("range",["auto"])[0],trend_cache)
                    data["active"] = station.active()
                    aid=data["active"].get("id") if data["active"].get("running") else None
                    if aid and aid!=data.get("session"):
                        try:
                            live_events=load_json(session_path(logs,aid)/"events.json",[])
                            data["live_alerts"]={"id":aid,"events":live_events[-500:],"count":len(live_events)}
                        except (ValueError,TypeError): pass
                    elif aid:
                        data["live_alerts"]={"id":aid,"events":data.get("events",[]),"count":data.get("event_count",0)}
                    # A selected old test shows only its own trace, not today's sensor.
                    archive=bool(sid and aid!=sid)
                    try:
                        recorded_cal=(data.get("summary",{}).get("external_humidity") or {}).get("calibration")
                        cal=recorded_cal if (archive or aid==data.get("session")) and recorded_cal else calibration()
                        span=data.get("trend_window_s",1800)
                        recorded=read_session(session_path(logs,data["session"]),span,humidity_cache) if data.get("session") and (archive or aid==data["session"]) else None
                        if archive:
                            data["humidity"]={"mode":"archive","calibration":recorded_cal,
                                "current":recorded["current"] if recorded else None,
                                "rows":json_rows(recorded["rows"]) if recorded else [],"window_s":span,
                                "recorded":bool(recorded and recorded["available"])}
                        else:
                            current,history=read_source(cal,include_history=True)
                            rows=recorded["rows"] if recorded and recorded["rows"] else history
                            data["humidity"]={"mode":"live","calibration":cal,"current":current,
                                "rows":json_rows(rows),"window_s":span if recorded and recorded["rows"] else 60,
                                "recorded":bool(recorded and recorded["available"])}
                    except (OSError,ValueError,KeyError,TypeError) as exc:
                        data["humidity"]={"mode":"archive" if archive else "live","current":None,"rows":[],
                                          "error":"Humidity configuration or history unavailable: "+str(exc),"recorded":False}
                    data["sessions"] = sessions(logs)
                    data["disk_free_bytes"] = shutil.disk_usage(logs).free
                    self.send_json(200,data)
                elif url.path == "/api/sessions":
                    self.send_json(200,station.inventory())
                elif url.path == "/export":
                    if not sid: raise ValueError("Choose a saved test.")
                    # Open only regular session files while protected by the lock.
                    # Compress outside the lock so another test can still be stopped.
                    with ExitStack() as files, tempfile.TemporaryFile(dir=logs) as out:
                        with station.lock:
                            p=session_path(logs,sid)
                            station._protect(sid)
                            entries=[]
                            for f in sorted(p.iterdir()):
                                if stat.S_ISREG(f.lstat().st_mode):
                                    entries.append((p.name+"/"+f.name,files.enter_context(f.open("rb"))))
                        with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
                            for name,source in entries:
                                with z.open(name,"w",force_zip64=True) as dest:
                                    shutil.copyfileobj(source,dest,1024*1024)
                        out.seek(0)
                        self.send_open_file(out,sid+".zip","application/zip")
                elif url.path in ("/report","/download"):
                    p = session_path(logs,sid) if sid else latest_session(logs)
                    name = "report.txt" if url.path=="/report" else q.get("file",["telemetry.csv"])[0]
                    if p is None or name not in ("report.txt","telemetry.csv","raw.jsonl","events.json","summary.json","fast.csv","fast-summary.json","humidity.csv"):
                        raise ValueError("No matching log")
                    self.send_file(p/name, name if url.path=="/download" else None)
                else:
                    self.send(404,"text/plain",b"Not found")
            except (ValueError, OSError) as e:
                self.send_json(404,{"error":str(e)})

        def do_POST(self):
            # Loopback-only server and a custom header protect against cross-origin form posts.
            if self.headers.get("X-ETI-Dashboard")!="1" or not (self.headers.get("Content-Type") or "").startswith("application/json"):
                self.send_json(403,{"error":"Dashboard request required"});return
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0 < length <= 8192:
                    raise ValueError("Invalid request")
                body=json.loads(self.rfile.read(length))
                if not isinstance(body,dict):
                    raise ValueError("Invalid JSON object")
                if self.path=="/api/start":
                    self.send_json(200,station.start(body.get("name"),body.get("note","")))
                elif self.path=="/api/stop":
                    self.send_json(200,station.stop())
                elif self.path=="/api/rename":
                    self.send_json(200,station.rename(body.get("id"),body.get("name")))
                elif self.path=="/api/delete":
                    self.send_json(200,station.remove(body.get("id"),body.get("confirm")))
                elif self.path=="/api/restore":
                    self.send_json(200,station.restore(body.get("id")))
                elif self.path=="/api/purge":
                    self.send_json(200,station.purge(body.get("id"),body.get("confirm")))
                else:
                    self.send_json(404,{"error":"Unknown action"})
            except (ValueError,OSError,TypeError) as e:
                self.send_json(409,{"error":str(e)})

        def send_json(self,status,data):
            self.send(status,"application/json",json.dumps(data).encode("utf-8"))

        def send_file(self,path,attachment):
            with path.open("rb") as f:
                self.send_open_file(f,attachment,"text/plain; charset=utf-8")

        def send_open_file(self,f,attachment,content_type):
            size=os.fstat(f.fileno()).st_size
            self.send_response(200)
            self.send_header("Content-Type",content_type)
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(size))
            self.send_header("X-Content-Type-Options","nosniff")
            if attachment:
                self.send_header("Content-Disposition",'attachment; filename="'+attachment+'"')
            self.end_headers()
            try:
                while size:
                    chunk=f.read(min(size,65536))
                    if not chunk: break
                    self.wfile.write(chunk)
                    size-=len(chunk)
            except (BrokenPipeError,ConnectionResetError):
                pass

        def send(self, status, content_type, data):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, fmt, *args):
            pass
    return Handler


def launch_kiosk(url):
    browser = next((shutil.which(n) for n in ("chromium","chromium-browser","google-chrome","firefox-esr","firefox") if shutil.which(n)), None)
    if browser is None:
        print("No supported browser found. Open "+url+" in the Pi desktop browser.", flush=True)
        return None
    env = os.environ.copy()
    env.setdefault("DISPLAY", ":0")
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/"+str(os.getuid()))
    runtime = Path(env["XDG_RUNTIME_DIR"])
    if "WAYLAND_DISPLAY" not in env:
        sockets = sorted(p for p in runtime.glob("wayland-*") if p.is_socket())
        if sockets:
            env["WAYLAND_DISPLAY"] = sockets[0].name
    authority = Path.home()/".Xauthority"
    if authority.is_file():
        env.setdefault("XAUTHORITY", str(authority))
    cmd = [browser, "--kiosk", url] if "firefox" in Path(browser).name else [
        browser, "--kiosk", "--no-first-run", "--disable-session-crashed-bubble",
        "--user-data-dir="+str(Path.home()/".cache"/"eti-dashboard-chromium"), url]
    try:
        return subprocess.Popen(cmd, env=env, start_new_session=True)
    except OSError as e:
        print(f"Browser launch failed: {e}. Open {url} manually.", flush=True)
        return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--logs", type=Path, default=ROOT/"test-logs")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--fast-hz",type=float,default=10,help="Q samples per second for new tests (1–10)")
    p.add_argument("--host", type=ipaddress.IPv4Address, default="192.168.52.9")
    p.add_argument("--kiosk", action="store_true")
    a = p.parse_args()
    if not 1 <= a.fast_hz <= 10:
        p.error("fast-hz must be 1–10")
    if not 1 <= a.port <= 65535:
        p.error("port must be between 1 and 65535")
    station = Station(a.logs,ROOT/"eti_test.py",host=str(a.host),fast_hz=a.fast_hz)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.logs,station))
    url = f"http://127.0.0.1:{a.port}"
    print(f"ETI dashboard: {url} | reading {a.logs.resolve()} | Ctrl+C to stop dashboard only.", flush=True)
    if a.kiosk:
        threading.Timer(.4, launch_kiosk, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
