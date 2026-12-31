"""Read the already-running local MAX187 utility; no second GPIO owner.

The weather anchor is a hypothetical warmed-outdoor-air RH, not a measured
indoor reference. With one voltage point, a zero-voltage RH zero is explicitly
assumed. Independent reference points are required for real calibration.
"""
import csv
import datetime as dt
import json
import math
import os
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = "http://127.0.0.1:8787/api/status"
MAX_BYTES = 2_000_000
FIELDS = ("timestamp_utc", "valid", "error", "sensor_age_s", "voltage_v",
          "adc_counts", "rh_est_pct", "estimate_error", "calibration_id",
          "anchor_voltage_v", "anchor_rh_pct", "slope_pct_per_v",
          "intercept_pct", "calibration_basis")

def utc(timestamp=None):
    return (dt.datetime.now(dt.timezone.utc) if timestamp is None else
            dt.datetime.fromtimestamp(timestamp,dt.timezone.utc)).isoformat(timespec="milliseconds")

def finite(value):
    if type(value) not in (int,float) or not math.isfinite(value):
        raise ValueError("Nonfinite or missing sensor/calibration value")
    return float(value)

def saturation_hpa(temp_c):
    """WMO Magnus water-vapour relation, near surface pressure."""
    t=finite(temp_c)
    if not -45 <= t <= 60: raise ValueError("Temperature outside Magnus range")
    return 6.112*math.exp(17.62*t/(243.12+t))

def warmed_rh(outdoor_c, outdoor_rh, indoor_c):
    rh=finite(outdoor_rh)
    if not 0 <= rh <= 100: raise ValueError("RH must be 0–100%")
    return rh*saturation_hpa(outdoor_c)/saturation_hpa(indoor_c)

def calibration(path=None):
    source=ROOT/"humidity_calibration.json"
    local=ROOT/"humidity_calibration.local.json"
    source=Path(path) if path is not None else local if local.is_file() else source
    cfg=json.loads(source.read_text(encoding="utf-8"))
    low,high=finite(cfg["outdoor_low_c"]),finite(cfg["outdoor_high_c"])
    if low>high: raise ValueError("Outdoor low exceeds high")
    mid=(low+high)/2
    indoor=finite(cfg["indoor_temp_c"]); outdoor_rh=finite(cfg["outdoor_rh_pct"])
    weather=warmed_rh(mid,outdoor_rh,indoor)
    bounds=[warmed_rh(t,outdoor_rh,indoor) for t in (low,high)]
    anchor_v=finite(cfg["anchor_voltage_v"]); zero_v=finite(cfg["zero_voltage_v"])
    override=cfg.get("anchor_rh_override_pct")
    anchor=weather if override is None else finite(override)
    if not 0<=anchor<=100 or not 0<=anchor_v<=5.25 or not 0<=zero_v<=5.25:
        raise ValueError("Invalid anchor or zero-voltage value")
    sv,sr=cfg.get("second_voltage_v"),cfg.get("second_rh_pct")
    if (sv is None)!=(sr is None): raise ValueError("Both second reference fields are required")
    if sv is None:
        if anchor_v==zero_v: raise ValueError("Anchor and assumed zero voltage must differ")
        slope=anchor/(anchor_v-zero_v); intercept=-slope*zero_v
        model="one-point linear; assumed zero-RH voltage"
    else:
        sv,sr=finite(sv),finite(sr)
        if not 0<=sv<=5.25 or not 0<=sr<=100 or sv==anchor_v:
            raise ValueError("Invalid second reference point")
        slope=(sr-anchor)/(sv-anchor_v);intercept=anchor-slope*anchor_v
        model="two-point linear"
    basis=("weather-derived provisional anchor" if override is None else "operator-entered reference anchor")+"; "+model
    return {**cfg,"outdoor_mid_c":mid,"weather_anchor_rh_pct":weather,
            "weather_low_rh_pct":bounds[0],"weather_high_rh_pct":bounds[1],
            "anchor_rh_pct":anchor,"slope_pct_per_v":slope,"intercept_pct":intercept,
            "calibration_basis":basis,"provisional":True}

def metadata(cal):
    return dict(calibration_id=cal["id"],anchor_voltage_v=cal["anchor_voltage_v"],
                anchor_rh_pct=cal["anchor_rh_pct"],slope_pct_per_v=cal["slope_pct_per_v"],
                intercept_pct=cal["intercept_pct"],calibration_basis=cal["calibration_basis"])

def estimate(v,cal):
    result=cal["slope_pct_per_v"]*finite(v)+cal["intercept_pct"]
    if not 0<=result<=100:
        return None,"Outside provisional model's physical RH range"
    return round(result,3),""

def blank(cal,error,now=None):
    return dict(timestamp_utc=utc(now),valid=False,error=error,sensor_age_s=None,
                voltage_v=None,adc_counts=None,rh_est_pct=None,estimate_error="",**metadata(cal))

def point(timestamp,v,count,cal,now):
    t=finite(timestamp);v=finite(v)
    if not 0<=v<=5.25: raise ValueError("Voltage outside plausible ADC range")
    if count is not None and (type(count) is not int or not 0<=count<=4095):
        raise ValueError("Invalid ADC count")
    rh,why=estimate(v,cal)
    return dict(timestamp_utc=utc(t),valid=True,error="",sensor_age_s=round(max(0,now-t),3),
                voltage_v=round(v,6),adc_counts=count,rh_est_pct=rh,estimate_error=why,**metadata(cal))

def parse_source(data,cal,now=None):
    now=time.time() if now is None else now
    if not isinstance(data,dict): raise ValueError("Invalid source response")
    if data.get("demo"): return blank(cal,"Simulated sensor data rejected",now),[]
    if data.get("error") or data.get("ok") is False:
        return blank(cal,str(data.get("error") or "ADC frame invalid")[:300],now),[]
    compact=data.get("samples")
    rows=compact if isinstance(compact,list) else data.get("history")
    if not isinstance(rows,list) or not rows:
        return blank(cal,"No MAX187 samples yet",now),[]
    last=rows[-1]
    if not isinstance(last,list) or len(last)<2: raise ValueError("Malformed sample")
    count=data.get("count")
    if type(count) is not int or not 0<=count<=4095: raise ValueError("Missing/invalid ADC count")
    if len(last)>=3 and last[2]!=count: raise ValueError("ADC count mismatch")
    if abs(finite(last[1])-finite(data.get("volts")))>0.0011: raise ValueError("ADC voltage mismatch")
    age=now-finite(last[0])
    if age>3 or age< -2: return blank(cal,"Stale or future-dated MAX187 sample",now),[]
    current=point(last[0],last[1],count,cal,now)
    # One actual observation per second from the last 60s; preserve time order.
    buckets={}
    for r in rows:
        if not isinstance(r,list) or len(r)<2: continue
        try:
            t=finite(r[0])
            if now-60<=t<=now+2:
                buckets[int(t)]=point(t,r[1],r[2] if len(r)>=3 else None,cal,now)
        except (ValueError,OverflowError,OSError):
            continue
    history=sorted(buckets.values(),key=lambda r:r["timestamp_utc"])
    return current,history

def read_source(cal,include_history=False):
    try:
        # Fixed loopback URL; do not accept URLs from HTTP requests or config.
        with urllib.request.urlopen(SOURCE,timeout=.5) as r:
            raw=r.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES: raise ValueError("MAX187 payload too large")
        current,history=parse_source(json.loads(raw),cal)
        return current,history if include_history else []
    except (OSError,ValueError,TypeError,OverflowError) as e:
        return blank(cal,"MAX187 unavailable: "+str(e)[:250]),[]

class Recorder:
    """One independent 1 Hz trace per new test; controller polling is unaffected."""
    def __init__(self,folder,cal):
        self.folder=folder;self.cal=cal;self.stop=threading.Event()
        self.failure=None;self.count=0;self.invalid=0;self.latest=None
        self.lock=threading.Lock()
        self.thread=threading.Thread(target=self.run,daemon=True)
    def start(self):
        self.thread.start()
    def run(self):
        try:
            with (self.folder/"humidity.csv").open("w",newline="",encoding="utf-8") as f:
                writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader();f.flush()
                last_sync=time.monotonic()
                while not self.stop.is_set():
                    started=time.monotonic()
                    row,_=read_source(self.cal)
                    writer.writerow(row);f.flush()
                    with self.lock:
                        self.count+=int(row["valid"]);self.invalid+=int(not row["valid"]);self.latest=row
                    if time.monotonic()-last_sync>=60:
                        os.fsync(f.fileno());last_sync=time.monotonic()
                    self.stop.wait(max(.01,1-(time.monotonic()-started)))
                f.flush();os.fsync(f.fileno())
        except OSError as e:
            with self.lock:self.failure=str(e)
    def close(self):
        self.stop.set();self.thread.join(3)
    def summary(self):
        with self.lock:
            return dict(calibration=self.cal,valid_samples=self.count,invalid_samples=self.invalid,
                        latest=self.latest,logging_error=self.failure,
                        limitation="Estimated external RH only; not calibrated humidity, dew point, desiccant moisture or acceptance evidence.")

def read_session(folder,window_s,cache=None):
    """Return recorded humidity only; never merge live data into a recalled test."""
    path=folder/"humidity.csv"
    if not path.is_file(): return {"available":False,"rows":[],"current":None}
    try:
        st=path.stat();now=time.monotonic();key=(str(path),window_s)
        cached=cache.get(key) if cache is not None else None
        if cached and now-cached[0]<5:
            return cached[1]
        # Read recent tail to anchor time; stream the full file only if necessary.
        with path.open("rb") as f:
            head=f.readline();offset=f.tell()
            if st.st_size-offset>500_000:
                f.seek(st.st_size-500_000);f.readline()
            body=f.read()
        if body and not body.endswith(b"\n"):body=body[:body.rfind(b"\n")+1]
        tail=list(csv.DictReader((head+body).decode("utf-8",errors="replace").splitlines()))
        if not tail:return {"available":True,"rows":[],"current":None}
        latest=tail[-1]
        end=dt.datetime.fromisoformat(latest["timestamp_utc"]).timestamp()
        cutoff=end-window_s;step=max(1,window_s/300)
        buckets={}
        def add(row):
            try:
                t=dt.datetime.fromisoformat(row["timestamp_utc"]).timestamp()
                if t<cutoff or t>end:return
                b=buckets.setdefault(int((t-cutoff)/step),{})
                if row["valid"]!="True":b.setdefault("invalid",row);return
                b.setdefault("first",row);b["last"]=row
                for field in ("voltage_v","rh_est_pct"):
                    try:v=float(row[field])
                    except (ValueError,TypeError,KeyError):continue
                    if not math.isfinite(v):continue
                    if field+"min" not in b or v<float(b[field+"min"][field]):b[field+"min"]=row
                    if field+"max" not in b or v>float(b[field+"max"][field]):b[field+"max"]=row
            except (KeyError,ValueError,TypeError):return
        if dt.datetime.fromisoformat(tail[0]["timestamp_utc"]).timestamp()>cutoff and st.st_size>500_000:
            with path.open(newline="",encoding="utf-8") as f:
                for row in csv.DictReader(f):add(row)
        else:
            for row in tail:add(row)
        out={"available":True,"current":latest,"rows":sorted(
            {r["timestamp_utc"]:r for b in buckets.values() for r in b.values()}.values(),key=lambda r:r["timestamp_utc"])}
        if cache is not None:
            if len(cache)>12:cache.clear()
            cache[key]=(now,out)
        return out
    except (OSError,ValueError,TypeError,KeyError,csv.Error):
        return {"available":False,"rows":[],"current":None}

def json_rows(rows):
    # Existing graph renderer expects CSV-compatible true strings.
    return [{**r,"valid":"True" if r.get("valid") in (True,"True") else "False"} for r in rows]
