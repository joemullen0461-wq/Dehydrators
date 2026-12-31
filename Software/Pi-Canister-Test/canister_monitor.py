"""Read-only canister state observation and persistent switch event tracking."""
import csv
import fcntl
import os
import threading
import time
from pathlib import Path

from dashboard import latest_session, tail_rows
from duration_trends import timestamp
from eti_test import Controller, metric
from humidity import utc
from test_station import logger_processes

EVENT_FIELDS = ("timestamp_utc","previous_timestamp_utc","identity","old","new","quality","source")
OBS_FIELDS = ("timestamp_utc","valid","identity","c1_usage","c2_usage","c1_condition","c2_condition","source","error")


def observation(valid=False, error="", source="direct", **values):
    return {"timestamp_utc":utc(),"valid":valid,"error":error,"source":source,**values}


class Reader:
    """Use local ETI logger telemetry if it owns the device; otherwise poll M/I."""
    def __init__(self, host, port, logs):
        self.controller=Controller(host,port,.65)
        self.logs=Path(logs)
        self.logs.mkdir(parents=True,exist_ok=True)

    def existing(self):
        p=latest_session(self.logs)
        if p is None:
            return observation(error="Existing ETI logger has no telemetry yet",source="ETI logger")
        rows=tail_rows(p/"telemetry.csv",limit=1)
        if not rows:
            return observation(error="Waiting for existing ETI logger",source="ETI logger")
        r=rows[-1]
        when=timestamp(r.get("timestamp_utc"))
        if when is None or time.time()-when>15 or when>time.time()+2:
            return observation(error="Existing ETI telemetry is stale",source="ETI logger")
        return {**r,"valid":r.get("valid")=="True","source":"ETI logger"}

    def read(self):
        try:
            with (self.logs/".logger.lock").open("a+") as lock:
                try:
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    return self.existing()
                # An older/external logger may use a different folder. Don't
                # send parallel queries into an unknown active logger.
                if logger_processes():
                    return self.existing()
                c=self.controller
                c.raw=[]
                m=metric(c.query("M"))
                when=utc()
                identity=c.query("I")
                if not identity or ";" not in identity or "\r" in identity or "\n" in identity:
                    raise ValueError("Unexpected ETI identity")
                return observation(True,**m,identity=identity,timestamp_utc=when)
        except (OSError,ValueError) as exc:
            return observation(error=str(exc)[:250])


class SwitchTracker:
    def __init__(self):
        self.active=None
        self.identity=None
        self.previous=None
        self.gap=True
        self.source=None

    def ingest(self,row):
        t=timestamp(row.get("timestamp_utc"))
        if not row.get("valid") or t is None or not row.get("identity"):
            self.gap=True
            return None
        if row["identity"]!=self.identity:
            self.active=None
            self.previous=None
            self.gap=True
            self.identity=row["identity"]
        if self.previous and t<=timestamp(self.previous):
            return None
        active=[name for name,field in (("A","c1_usage"),("B","c2_usage")) if row.get(field)=="U"]
        if len(active)!=1:
            self.gap=True
            return None
        new=active[0]
        event=None
        if self.active and new!=self.active:
            limit=15 if row.get("source")=="ETI logger" else 4
            continuous=(not self.gap and self.source==row.get("source") and
                        self.previous and t-timestamp(self.previous)<=limit)
            event=dict(timestamp_utc=row["timestamp_utc"],previous_timestamp_utc=self.previous,
                       identity=self.identity,old=self.active,new=new,
                       quality="observed change" if continuous else "change after observation gap",
                       source=row.get("source",""))
        self.active=new
        self.previous=row["timestamp_utc"]
        self.source=row.get("source")
        self.gap=False
        return event


def append_writer(path,fields):
    # A partial final line after abrupt power loss must not swallow the next row.
    existing=path.exists() and path.stat().st_size>0
    if existing:
        with path.open("r+b") as f:
            head=f.readline()
            if tuple(next(csv.reader([head.decode("utf-8")])))!=fields:
                raise ValueError("Incompatible "+path.name+" header")
            f.seek(0,2)
            size=f.tell()
            f.seek(max(0,size-65536))
            tail=f.read()
            if not tail.endswith(b"\n"):
                pos=tail.rfind(b"\n")
                if pos<0:raise ValueError("Cannot recover "+path.name)
                with path.with_suffix(".partial").open("ab") as out:
                    out.write(tail[pos+1:]+b"\n")
                f.truncate(size-len(tail)+pos+1)
    f=path.open("a",newline="",encoding="utf-8")
    w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore")
    if not existing:w.writeheader()
    f.flush()
    return f,w


class CanisterMonitor:
    def __init__(self, folder, host, port, logs):
        self.folder=Path(folder)
        self.path=self.folder/"canister_switches.csv"
        self.observations=self.folder/"canister_observations.csv"
        self.reader=Reader(host,port,logs)
        self.tracker=SwitchTracker()
        self.events=[]
        self.current=None
        self.error=""
        self.lock=threading.Lock()
        self.stop=threading.Event()
        self.thread=None

    def start(self):
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()

    def run(self):
        try:
            event_file,events=append_writer(self.path,EVENT_FIELDS)
            with event_file:
                observation_file,observations=append_writer(self.observations,OBS_FIELDS)
                with observation_file:
                    # Restore event history, but do not fabricate a switch during
                    # the time the observer was offline.
                    with self.path.open(newline="",encoding="utf-8") as f:
                        saved=list(csv.DictReader(f))
                    with self.lock:self.events=saved
                    # Restore the last known exclusively active state; any change
                    # at restart remains explicitly uncertain.
                    for row in reversed(tail_rows(self.observations,limit=360)):
                        if row.get("valid")=="True":
                            self.tracker.ingest({**row,"valid":True})
                            self.tracker.gap=True
                            if self.tracker.active:break
                    last=None
                    last_sync=time.monotonic()
                    while not self.stop.is_set():
                        tick=time.monotonic()
                        row=self.reader.read()
                        key=(row.get("timestamp_utc"),row.get("source"))
                        if key!=last:
                            event=self.tracker.ingest(row)
                            observations.writerow(row)
                            observation_file.flush()
                            if event:
                                events.writerow(event)
                                event_file.flush()
                                os.fsync(event_file.fileno())
                            with self.lock:
                                self.current=row
                                if event:self.events.append(event)
                            last=key
                        if time.monotonic()-last_sync>=30:
                            os.fsync(observation_file.fileno())
                            last_sync=time.monotonic()
                        self.stop.wait(max(.01,1-(time.monotonic()-tick)))
                    os.fsync(observation_file.fileno())
        except (OSError,ValueError,csv.Error) as exc:
            with self.lock:self.error=str(exc)
            print("Canister monitor error:",exc,flush=True)

    def status(self):
        with self.lock:
            current=dict(self.current) if self.current else None
            # Events are infrequent and all retained for exact graph markers.
            return dict(current=current,events=list(self.events),error=self.error)

    def close(self):
        self.stop.set()
        if self.thread:self.thread.join(4)
