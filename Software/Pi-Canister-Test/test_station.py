"""Local session manager. Only stops its own verified logger subprocess."""
import datetime as dt
import json
import os
import re
import signal
import subprocess
import sys
import threading
import uuid
from pathlib import Path

SESSION = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{6}")


def read_json(path, fallback=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def atomic_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2)+"\n", encoding="utf-8")
    tmp.replace(path)


def session_path(root, sid):
    if not isinstance(sid, str) or SESSION.fullmatch(sid) is None:
        raise ValueError("Invalid session")
    path = root/sid
    if not path.is_dir() or path.is_symlink():
        raise ValueError("Unknown session")
    return path


def sessions(root):
    if not root.is_dir():
        return []
    output = []
    for p in sorted(root.iterdir(), reverse=True):
        if not p.is_dir() or p.is_symlink() or SESSION.fullmatch(p.name) is None:
            continue
        s = read_json(p/"summary.json", {}) or {}
        if not isinstance(s, dict): s = {}
        output.append(dict(id=p.name, name=s.get("test_name") or s.get("note") or p.name,
                           start_utc=s.get("start_utc"), stopped_utc=s.get("stopped_utc"),
                           identity=s.get("identity"), valid_samples=s.get("valid_samples",0)))
    return output


def proc_args(pid):
    try:
        proc=Path("/proc")/str(int(pid))
        if proc.stat().st_uid != os.getuid():
            return []
        return [x.decode(errors="replace") for x in (proc/"cmdline").read_bytes().split(b"\0") if x]
    except (OSError, ValueError, TypeError):
        return []


def logger_processes():
    result=[]
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        args=proc_args(p.name)
        if any(Path(a).name == "eti_test.py" for a in args[1:]):
            result.append(int(p.name))
    return result


class Station:
    def __init__(self, logs, logger, host="192.168.52.9", interval=5, fast_hz=10):
        self.logs=logs.resolve()
        self.logger=logger.resolve()
        self.host=host
        self.interval=interval
        self.fast_hz=fast_hz
        self.lock=threading.Lock()
        self.record=self.logs/".active.json"
        self.logs.mkdir(parents=True, exist_ok=True)

    def active(self):
        r=read_json(self.record,{}) or {}
        args=proc_args(r.get("pid"))
        if (args and str(self.logger) in args and "--session-id" in args
            and args[args.index("--session-id")+1:args.index("--session-id")+2]==[r.get("id")]):
            return {"running": True, "managed": True, **r}
        external=logger_processes()
        if external:
            newest=next(iter(sessions(self.logs)),{})
            return {"running": True, "managed": False, "id":newest.get("id"),"name":newest.get("name")}
        return {"running":False,"managed":False}

    def start(self, name, note=""):
        if not isinstance(name,str) or not name.strip() or len(name)>100:
            raise ValueError("Enter a test name (1–100 characters).")
        if not isinstance(note,str) or len(note)>2000:
            raise ValueError("Notes exceed 2000 characters.")
        with self.lock:
            if self.active()["running"]:
                raise ValueError("A logger is already running. Stop the current test first (Ctrl+C for a legacy terminal logger).")
            sid=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:6]
            runner=self.logs/(sid+".runner.log")
            cmd=[sys.executable,str(self.logger),"--host",self.host,"--interval",str(self.interval),
                 "--fast-hz",str(self.fast_hz),"--output",str(self.logs),"--session-id",sid,"--name",name.strip(),"--note",note]
            with runner.open("ab") as log:
                child=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                                       start_new_session=True,cwd=str(self.logger.parent))
            try:
                atomic_json(self.record,dict(pid=child.pid,id=sid,name=name.strip()))
            except OSError:
                child.terminate()
                child.wait(timeout=10)
                raise
            threading.Thread(target=child.wait,daemon=True).start()
            return {"id":sid,"name":name.strip(),"pid":child.pid}

    def stop(self):
        with self.lock:
            a=self.active()
            if not a.get("running") or not a.get("managed"):
                raise ValueError("No dashboard-managed test running. Stop a legacy terminal logger with Ctrl+C.")
            if not (self.logs/a["id"]/"report.txt").is_file():
                raise ValueError("Logger is starting. Wait a moment before stopping.")
            os.kill(a["pid"],signal.SIGTERM)
            return {"id":a["id"],"message":"Stop requested; waiting for final save."}
