"""Bounded, incremental time-bucket indexes for long-duration CSV traces."""
import csv
import datetime as dt
import math
import os
import threading

READ_BYTES = 2 * 1024 * 1024
TARGET_BUCKETS = 300
METRICS = {
    "telemetry.csv": ("pressure_mbar", "duty_pct"),
    "fast.csv": ("pressure_mbar", "pressurizing"),
    "humidity.csv": ("voltage_v", "rh_est_pct"),
}


def timestamp(value):
    try:
        return dt.datetime.fromisoformat(value).timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def number(row, key):
    v = row.get(key)
    if key == "pressurizing":
        return {"True": 1, "False": 0}.get(v)
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (ValueError, TypeError):
        return None


class TrendIndex:
    def __init__(self, filename):
        self.fields = METRICS[filename]
        self.identity = None
        self.offset = 0
        self.header = None
        self.width = .25
        self.buckets = {}
        self.lock = threading.Lock()

    def add(self, t, row):
        b = self.buckets.setdefault(math.floor(t / self.width), {})
        # Only retain graph fields; keep raw controller frames in CSV.
        row = {k: row.get(k) for k in ("timestamp_utc", "valid", *self.fields)}
        item = (t, row)
        for key, first in (("first", True), ("last", False)):
            if key not in b or (t < b[key][0] if first else t >= b[key][0]):
                b[key] = item
        if row.get("valid") != "True":
            for key, first in (("bad_first", True), ("bad_last", False)):
                if key not in b or (t < b[key][0] if first else t >= b[key][0]):
                    b[key] = item
            return
        for field in self.fields:
            value = number(row, field)
            if value is None:
                continue
            for suffix, low in (("min", True), ("max", False)):
                key = field + suffix
                if key not in b or (value < number(b[key][1], field) if low else value > number(b[key][1], field)):
                    b[key] = item

    def update(self, path, duration, lo, hi, tail):
        with self.lock:
            try:
                with path.open("rb") as f:
                    st = os.fstat(f.fileno())
                    identity = (st.st_dev, st.st_ino)
                    if self.identity != identity or st.st_size < self.offset:
                        self.identity = identity
                        self.offset = 0
                        self.header = None
                        self.buckets.clear()
                        self.width = .25
                    # Aligned power-of-two bins merge without losing prior extrema.
                    width = max(.25, 2 ** math.ceil(math.log2(max(.25, duration / TARGET_BUCKETS))))
                    if width > self.width:
                        old = self.buckets
                        self.buckets = {}
                        self.width = width
                        for b in old.values():
                            for t, row in b.values():
                                self.add(t, row)
                    if self.header is None:
                        head = f.readline()
                        if not head.endswith(b"\n"):
                            return [], False, self.width
                        self.header = next(csv.reader([head.decode("utf-8")]))
                        self.offset = f.tell()
                    f.seek(self.offset)
                    body = f.read(READ_BYTES)
                    # Leave an incomplete record for the next request.
                    body = body[:body.rfind(b"\n")+1]
                    self.offset += len(body)
                    for row in csv.DictReader(body.decode("utf-8", errors="replace").splitlines(), fieldnames=self.header):
                        t = timestamp(row.get("timestamp_utc"))
                        if t is not None:
                            self.add(t, row)
                    complete = self.offset >= st.st_size
            except (OSError, UnicodeError, csv.Error, ValueError):
                return [], False, self.width
            points = {t: row for b in self.buckets.values() for t, row in b.values() if lo <= t <= hi}
            # Always include freshest tail while indexing a large recalled file.
            # Bucket the tail when the selected timeline is compressed, too.
            if tail:
                recent = TrendIndex(path.name)
                recent.width = self.width
                for row in tail:
                    t = timestamp(row.get("timestamp_utc"))
                    if t is not None and lo <= t <= hi:
                        recent.add(t, row)
                points.update({t: row for b in recent.buckets.values() for t, row in b.values()})
            return [points[t] for t in sorted(points)], complete, self.width


def indexed_rows(path, duration, lo, hi, tail, cache):
    if not path.is_file():
        return [], True, 0
    key = str(path)
    if key not in cache:
        if len(cache) >= 18:
            cache.clear()
        cache[key] = TrendIndex(path.name)
    # Retain this object even if another request changes the cache.
    index = cache.get(key)
    if index is None:
        index = TrendIndex(path.name)
    return index.update(path, duration, lo, hi, tail)


def clip_rows(rows, lo, hi):
    return [r for r in rows if (t := timestamp(r.get("timestamp_utc"))) is not None and lo <= t <= hi]
