#!/usr/bin/env python3
"""Local browser dashboard for the existing ETI test logger. No device I/O."""
import argparse
import csv
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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


def tail_rows(path):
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
        return [r for r in rows if r.get("timestamp_utc")][-360:]
    except (OSError, UnicodeError, csv.Error):
        return []


def snapshot(root):
    p = latest_session(root)
    if p is None:
        return {"session": None, "rows": [], "summary": {}, "events": [], "age_s": None}
    rows = tail_rows(p/"telemetry.csv")
    summary = load_json(p/"summary.json", {})
    events = load_json(p/"events.json", [])
    age = None
    if rows:
        try:
            timestamp = dt.datetime.fromisoformat(rows[-1]["timestamp_utc"])
            age = max(0, (dt.datetime.now(dt.timezone.utc)-timestamp).total_seconds())
        except (ValueError, TypeError):
            pass
    return {"session": p.name, "rows": rows, "summary": summary,
            "events": events[-80:] if isinstance(events,list) else [], "age_s": age}


def make_handler(logs):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = self.path.split("?", 1)[0]
            if route == "/":
                self.send(200, "text/html; charset=utf-8", (ROOT/"dashboard.html").read_bytes())
            elif route == "/api/status":
                self.send(200, "application/json", json.dumps(snapshot(logs)).encode("utf-8"))
            elif route == "/report":
                p = latest_session(logs)
                try:
                    if p is None:
                        raise FileNotFoundError()
                    self.send(200, "text/plain; charset=utf-8", (p/"report.txt").read_bytes())
                except OSError:
                    self.send(404, "text/plain; charset=utf-8", b"No report yet.")
            else:
                self.send(404, "text/plain", b"Not found")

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
    p.add_argument("--kiosk", action="store_true")
    a = p.parse_args()
    if not 1 <= a.port <= 65535:
        p.error("port must be between 1 and 65535")
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.logs))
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
