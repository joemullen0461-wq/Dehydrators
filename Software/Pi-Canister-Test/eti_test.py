#!/usr/bin/env python3
"""Read-only ETI ADH NETCOM canister evidence logger for Python 3.9+."""
import argparse
import csv
import datetime as dt
import ipaddress
import json
import os
import signal
import fcntl
import re
import socket
import time
import uuid
from pathlib import Path
from highres import FAST_FIELDS, FastTrace
from humidity import Recorder, calibration

ALLOW = frozenset("MRQTIC")
FIELDS = ("timestamp_utc", "elapsed_s", "valid", "error", "identity",
          "pressure_mbar", "temp_c", "duty_pct", "mode", "environment",
          "c1_condition", "c1_usage", "c2_condition", "c2_usage",
          "pressurizing", "reluctant", "alarm_codes", "compressor_hours",
          "pressure_config", "raw_m", "raw_q")
CONDITION = dict(O="dry/ready", F="wet", U="unknown", D="failed")
USAGE = dict(I="idle", U="in use", R="regenerating")


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


class Controller:
    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, port, timeout
        self.index = 0
        self.raw = []

    def query(self, command, timeout=None):
        if command not in ALLOW or len(command) != 1:
            raise ValueError("Command blocked: read-only allowlist")
        self.index = self.index % 255 + 1  # avoid zero index on legacy firmware
        request = bytes((0x43, self.index, ord(command)))
        entry = {"command": command, "tx_hex": request.hex(), "rx_hex": None}
        self.raw.append(entry)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(self.timeout if timeout is None else timeout)
            s.connect((self.host, self.port))
            s.send(request)
            response = s.recv(2048)
        entry["rx_hex"] = response.hex()
        if len(response) < 3 or response[1:3] != request[1:3]:
            raise ValueError("Unmatched UDP response")
        if response[0] != 0x59:
            raise ValueError("Controller rejected " + command)
        return response[3:].decode("ascii")


def metric(p):
    if not re.fullmatch(r"\d{3}[+-]\d{3}\d{3}[SMNDE][NSLRAJ][NCH][OFUD][IUR][OFUD][IUR][A-]", p):
        raise ValueError("Unexpected M payload: " + repr(p))
    duty = int(p[7:10])
    if duty > 100:
        raise ValueError("Duty outside 0–100%")
    return dict(pressure_mbar=int(p[:3]), temp_c=int(p[3:7]), duty_pct=duty,
                mode=p[11], environment=p[12], c1_condition=p[13], c1_usage=p[14],
                c2_condition=p[15], c2_usage=p[16], alarm_flag=p[17])


def quick(p):
    if len(p) != 4 or not 0x40 <= ord(p[0]) <= 0x57 or not re.fullmatch(r"\d{3}", p[1:]):
        raise ValueError("Unexpected Q payload: " + repr(p))
    code = ord(p[0]) - 0x40
    return dict(pressurizing=bool(code & 2), reluctant=bool(code & 1), q_mode=code >> 2)


def fast_sample(controller, start):
    controller.raw=[]
    try:
        payload=controller.query("Q",timeout=.25)
        q=quick(payload)
        psi=int(payload[1:])/100
        row=dict(valid=True,error="",raw_q=payload,pressure_psi=psi,
                 pressure_mbar=round(psi*68.9475729,3),**q)
    except (OSError,ValueError) as exc:
        row=dict(valid=False,error=str(exc))
    packet=controller.raw[-1] if controller.raw else {}
    row.update(timestamp_utc=utc(),elapsed_s=round(time.monotonic()-start,3),
               tx_hex=packet.get("tx_hex"),rx_hex=packet.get("rx_hex"))
    return row


def alarm_codes(p):
    if not re.fullmatch(r"(?:\d{2})*", p):
        raise ValueError("Unexpected R payload: " + repr(p))
    return [int(p[i:i+2]) for i in range(0, len(p), 2)]


def poll(c):
    # Bracket the quick/alarms queries with M to reject ambiguous transitions.
    # I every observation prevents accidental mixing when an IP is reused.
    c.raw = []
    first = c.query("M")
    m = metric(first)
    r = alarm_codes(c.query("R"))
    q_raw = c.query("Q")
    q = quick(q_raw)
    identity = c.query("I")
    if not re.fullmatch(r"[^;\r\n]+;[^;\r\n]+", identity):
        raise ValueError("Unexpected I payload")
    hours = c.query("T")
    if not re.fullmatch(r"\d+\.\d", hours):
        raise ValueError("Unexpected T payload")
    config = c.query("C")
    if not re.fullmatch(r"[EeMm]\d{12}", config):
        raise ValueError("Unexpected C payload")
    last = c.query("M")
    latest = metric(last)
    stable = all(m[k] == latest[k] for k in
                 ("mode", "environment", "c1_condition", "c1_usage",
                  "c2_condition", "c2_usage", "alarm_flag"))
    row = {**latest, **q, "identity": identity, "compressor_hours": float(hours),
           "pressure_config": config, "alarm_codes": r, "raw_m": last, "raw_q": q_raw}
    if not stable:
        row.update(valid=False, error="Canister/mode/alarm changed during poll")
    elif (latest["alarm_flag"] == "A") != bool(r):
        row.update(valid=False, error="M and R alarm state disagree")
    elif {"N":0, "S":1, "L":2, "R":3, "A":4, "J":5}[latest["mode"]] != q["q_mode"]:
        row.update(valid=False, error="M and Q operating modes disagree")
    else:
        row.update(valid=True, error="")
    return row


class Evidence:
    def __init__(self, interval, minimum):
        self.max_gap = interval * 2.5
        self.minimum = minimum
        self.previous = None
        self.identity = None
        self.valid = self.invalid = 0
        self.alarms = set()
        self.configs = set()
        self.cans = [{"dry_delivery_samples": 0, "dry_service_samples": 0,
                      "first_delivery": None, "last_delivery": None, "faults": set(),
                      "regen_start": None, "regen_complete": [], "regen_incomplete": 0,
                      "last_state": None} for _ in range(2)]
        self.events = []
        self.in_gap = False
        self.last_active = None
        self.last_alarms = None
        self.service = [{"start":None,"known":False,"started_dry":False,"observed_s":None,"wet_seen":False,"wet_baselines":[]} for _ in range(2)]
        self.latest_elapsed = None

    def event(self, row, canister, action, **details):
        self.events.append({"sequence": len(self.events) + 1, "timestamp_utc": row["timestamp_utc"],
                            "canister": canister, "event": action, **details})

    def invalidate(self, row):
        self.invalid += 1
        if not self.in_gap:
            self.event(row, None, "telemetry gap", severity="warning", reason=row.get("error") or "observation continuity lost")
        self.in_gap = True
        for service in self.service:
            service.update(start=None, known=False, started_dry=False, observed_s=None, wet_seen=False)
        for i, can in enumerate(self.cans, 1):
            if can["regen_start"] is not None:
                can["regen_incomplete"] += 1
                self.event(row, i, "regeneration interrupted by observation gap")
                can["regen_start"] = None
        self.previous = None

    def ingest(self, row):
        if row.get("identity"):
            if self.identity and row["identity"] != self.identity:
                self.invalidate(row)
                raise RuntimeError("Unit identity changed. Start a fresh test.")
            self.identity = row["identity"]
        if not row.get("valid"):
            self.invalidate(row)
            return
        self.valid += 1
        self.latest_elapsed = row["elapsed_s"]
        self.alarms.update(row["alarm_codes"])
        self.configs.add(row["pressure_config"])
        prev = self.previous
        if prev and row["elapsed_s"] - prev["elapsed_s"] > self.max_gap:
            self.invalidate(row)
            prev = None
        if self.in_gap:
            self.event(row, None, "telemetry restored", severity="info")
        self.in_gap = False
        active = [i for i in (1, 2) if row[f"c{i}_usage"] == "U"]
        if len(active) == 1:
            current = active[0]
            if self.last_active and current != self.last_active:
                witnessed = bool(prev and prev.get(f"c{self.last_active}_usage") == "U")
                self.event(row, current, "canister switch" if witnessed else "active canister changed; exact switch not observed",
                           severity="info", old=self.last_active, new=current)
            self.last_active = current
        alarms = set(row["alarm_codes"])
        before = self.last_alarms or set()
        if alarms - before:
            self.event(row, None, "alarm raised", severity="warning", codes=sorted(alarms-before))
        if before - alarms:
            self.event(row, None, "alarm cleared", severity="info", codes=sorted(before-alarms))
        self.last_alarms = alarms
        for i, can in enumerate(self.cans, 1):
            condition, usage = row[f"c{i}_condition"], row[f"c{i}_usage"]
            old_condition = can["last_state"][0] if can["last_state"] else None
            if old_condition != condition and (old_condition is not None or condition in ("D", "F")):
                self.event(row, i, "condition changed" if prev else "condition observed",
                           old=old_condition, new=condition, severity="warning" if condition in ("D","F") else "info")
            can["last_state"] = [condition, usage]
            if condition == "D":
                can["faults"].add("controller reported failed canister")
            for code in set(row["alarm_codes"]) & ({7, 8, 15} if i == 1 else {9, 10, 16}):
                can["faults"].add(f"canister-specific alarm {code:02d}")
            # Observation, not a capacity measurement. Do not credit wet, unknown,
            # reluctant, standby or ambiguous multi-canister use.
            other = 3 - i
            dry_service = (condition == "O" and usage == "U" and row["mode"] == "N"
                           and row[f"c{other}_usage"] != "U" and not row["alarm_codes"]
                           and not row["reluctant"])
            if dry_service:
                can["dry_service_samples"] += 1
                if row["pressurizing"]:
                    can["dry_delivery_samples"] += 1
                    can["first_delivery"] = can["first_delivery"] or row["timestamp_utc"]
                    can["last_delivery"] = row["timestamp_utc"]
            previous_usage = prev.get(f"c{i}_usage") if prev else None
            service = self.service[i-1]
            if usage == "U" and (previous_usage != "U" or service["start"] is None):
                service.update(start=row["elapsed_s"], known=previous_usage in ("I","R"),
                               started_dry=condition=="O", observed_s=0.0, wet_seen=False)
            if service["start"] is not None and (usage == "U" or previous_usage == "U"):
                service["observed_s"] = max(0, row["elapsed_s"]-service["start"])
                if condition == "F" and not service["wet_seen"]:
                    service["wet_seen"] = True
                    if service["known"] and service["started_dry"] and service["observed_s"] >= self.max_gap:
                        service["wet_baselines"].append(service["observed_s"])
                        self.event(row,i,"wet breakthrough interval observed",severity="warning",
                                   observed_service_s=round(service["observed_s"],1),
                                   note="Time proxy, not a water mass or capacity measurement")
                if usage != "U":
                    service["start"] = None
            if usage == "R":
                service.update(start=None,known=False,started_dry=False,observed_s=None,wet_seen=False)
            if previous_usage and previous_usage != usage:
                self.event(row, i, "usage transition", old=previous_usage, new=usage)
            if usage == "R":
                if previous_usage in ("I", "U"):
                    can["regen_start"] = {"elapsed_s": row["elapsed_s"],
                                          "timestamp": row["timestamp_utc"],
                                          "alarms": set(), "failed": False}
                    self.event(row, i, "regeneration start observed")
                elif previous_usage is None:
                    can["regen_incomplete"] += 1
                    self.event(row, i, "already regenerating; start unknown")
                if can["regen_start"] is not None:
                    can["regen_start"]["alarms"].update(row["alarm_codes"])
                    can["regen_start"]["failed"] |= condition == "D"
            elif previous_usage == "R" and can["regen_start"] is not None:
                start = can["regen_start"]
                alarms = sorted(start["alarms"] | set(row["alarm_codes"]))
                completed = dict(start_utc=start["timestamp"], end_utc=row["timestamp_utc"],
                                 observed_duration_s=round(row["elapsed_s"]-start["elapsed_s"], 1),
                                 end_condition=condition, alarms=alarms,
                                 returned_dry_without_observed_alarm=condition=="O" and not alarms and not start["failed"])
                can["regen_complete"].append(completed)
                can["regen_start"] = None
                self.event(row, i, "regeneration end observed", **completed)
                if completed["returned_dry_without_observed_alarm"] and usage=="I":
                    service.update(observed_s=0.0, known=True, started_dry=True, wet_seen=False)
        self.previous = dict(row)

    def summary(self):
        results = []
        for i, can in enumerate(self.cans, 1):
            status = ("FAULT OBSERVED" if can["faults"] else
                      "DRY DELIVERY OBSERVED" if can["dry_delivery_samples"] >= self.minimum
                      else "NOT DEMONSTRATED")
            results.append({k: sorted(v) if isinstance(v, set) else v for k,v in can.items()
                            if k != "regen_start"} | {
                "number": i, "status": status,
                "regeneration_ongoing_at_last_observation": can["regen_start"] is not None,
                "regeneration_dry_completion_observed": any(c["returned_dry_without_observed_alarm"] for c in can["regen_complete"])})
        for i, result in enumerate(results):
            service=self.service[i]
            elapsed=service["observed_s"]
            baselines=service["wet_baselines"]
            baseline=min(baselines) if baselines else 200*3600
            condition, usage = result["last_state"] or (None,None)
            percent=None if elapsed is None else round(min(99,100*elapsed/baseline),2)
            if condition=="F":
                percent=100
            start=self.cans[i]["regen_start"]
            regen_elapsed=(max(0,self.latest_elapsed-start["elapsed_s"]) if start is not None and self.latest_elapsed is not None else None)
            result.update(service_observed_s=elapsed,service_start_observed=service["known"],
                          wet_interval_baseline_s=min(baselines) if baselines else None,
                          wet_interval_count=len(baselines),
                          service_progress_pct=percent,
                          service_progress_basis=("controller reports wet threshold" if condition=="F" else
                              "learned wet-breakthrough time (same test)" if baselines else
                              "200-hour preventive service time proxy"),
                          regen_elapsed_s=regen_elapsed,
                          regen_progress_pct=None if regen_elapsed is None else round(min(99,100*regen_elapsed/(8*3600)),1),
                          estimate_notice="Time proxy only; not measured desiccant moisture or guaranteed remaining capacity.")
        return {"identity": self.identity, "valid_samples": self.valid, "invalid_or_gap_events": self.invalid,
                "observed_alarm_codes": sorted(self.alarms), "observed_pressure_configs": sorted(self.configs),
                "minimum_dry_delivery_samples": self.minimum, "canisters": results,
                "both_dry_delivery_observed": all(c["status"]=="DRY DELIVERY OBSERVED" for c in results),
                "both_regenerations_observed_dry": all(c["regeneration_dry_completion_observed"] for c in results),
                "limitation": "Controller evidence only; no independent dew point, moisture capacity, or certified acceptance."}


def write_atomic(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(value, encoding="utf-8")
    temp.replace(path)


def report(summary):
    lines = ["ETI CANISTER OBSERVATION REPORT", "=" * 34,
             f"Test: {summary.get('test_name', 'Unnamed test')}",
             f"Unit: {summary['identity'] or 'unknown'}",
             f"Test start: {summary.get('start_utc', 'unknown')} | stop: {summary.get('stopped_utc') or 'in progress'}",
             f"Operator note: {summary.get('note', '')}",
             f"Observation criterion: {summary['minimum_dry_delivery_samples']} dry-delivery samples per canister (not a capacity test)",
             f"Valid samples: {summary['valid_samples']} | invalid/gap events: {summary['invalid_or_gap_events']}",
             f"Observed alarms: {summary['observed_alarm_codes']}",
             f"Pressure configurations: {summary['observed_pressure_configs']}",
             ""]
    for c in summary["canisters"]:
        lines += [f"CANISTER {c['number']}: {c['status']}",
                  f"  Dry in use samples: {c['dry_service_samples']}",
                  f"  Dry while pressurizing samples: {c['dry_delivery_samples']}",
                  f"  First/last dry delivery: {c['first_delivery']} / {c['last_delivery']}",
                  f"  Complete observed regenerations: {len(c['regen_complete'])}",
                  f"  Dry completion without observed alarms: {c['regeneration_dry_completion_observed']}",
                  f"  Incomplete observations: {c['regen_incomplete']}; active observed cycle: {c['regeneration_ongoing_at_last_observation']}",
                  f"  Canister faults: {c['faults']}",
                  f"  Service progress: {c['service_progress_pct']}% ({c['service_progress_basis']})",
                  f"  Regeneration time estimate: {c['regen_progress_pct']}% (nominal 8 h; not dry percentage)", ""]
        for cycle in c["regen_complete"]:
            lines += [f"  Regen: {cycle['observed_duration_s']/3600:.3f} h, "
                      f"end={cycle['end_condition']}, alarms={cycle['alarms']}, "
                      f"start/end={cycle['start_utc']} / {cycle['end_utc']}"]
    lines += [f"Both canisters observed dry during delivery: {summary['both_dry_delivery_observed']}",
              f"Both observed completing regeneration dry: {summary['both_regenerations_observed_dry']}",
              "", summary["limitation"], "No automated pass/fail certification is claimed."]
    fast=summary.get("high_resolution")
    if fast:
        lines += ["","HIGH-RESOLUTION Q OBSERVATIONS",f"Target sample rate: {fast['target_hz']} Hz",
                  f"Valid / invalid: {fast['valid_samples']} / {fast['invalid_samples']}",
                  f"Observed pressurization duty: {fast['observed_pressurizing_duty_pct']}%",
                  f"Observed time: {fast['observed_seconds']} s; pressurizing starts: {fast['observed_starts']}",
                  f"Complete bursts: {fast['completed_bursts']}; last duration: {fast['last_completed_burst_s']} s",
                  fast["limitation"]]
    humidity=summary.get("external_humidity")
    if humidity:
        cal=humidity.get("calibration",{})
        lines += ["","EXTERNAL MAX187 HUMIDITY ESTIMATE",
                  f"Calibration: {cal.get('calibration_basis','unavailable')}",
                  f"Anchor: {cal.get('anchor_voltage_v','—')} V = {cal.get('anchor_rh_pct','—')} % RH (provisional)",
                  f"Valid / invalid: {humidity.get('valid_samples',0)} / {humidity.get('invalid_samples',0)}",
                  f"Logging error: {humidity.get('logging_error') or 'none'}",
                  "Raw ADC/voltage and provisional estimates: humidity.csv.",
                  humidity.get("limitation","Not a calibrated humidity measurement.")]
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", default="192.168.52.9", type=ipaddress.IPv4Address)
    p.add_argument("--port", type=int, default=52091)
    p.add_argument("--interval", type=float, default=5)
    p.add_argument("--fast-hz", type=float, default=10, help="High-resolution Q reads per second (1–10)")
    p.add_argument("--duration-minutes", type=float, default=0, help="0: run until Ctrl+C")
    p.add_argument("--min-dry-samples", type=int, default=2, help="Observation threshold, not ETI acceptance criterion")
    p.add_argument("--output", type=Path, default=Path("test-logs"))
    p.add_argument("--name", default="Unnamed test", help="Test name stored with the results")
    p.add_argument("--session-id", help=argparse.SUPPRESS)
    p.add_argument("--note", default="", help="Optional operator/test context; stored locally")
    a = p.parse_args()
    if not 0 < a.port < 65536 or a.interval < 5 or not 1 <= a.fast_hz <= 10 or a.duration_minutes < 0 or a.min_dry_samples < 2:
        p.error("interval >=5 s, fast-hz 1–10, duration >=0, min-dry-samples >=2, valid UDP port required")
    if not a.name.strip() or len(a.name)>100 or len(a.note)>2000:
        p.error("Test name must be 1–100 characters; notes <=2000")
    if a.session_id and not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{6}", a.session_id):
        p.error("Invalid session identifier")
    a.output.mkdir(parents=True, exist_ok=True)
    with (a.output/".logger.lock").open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            p.error("Another logger owns this log directory; stop it first")
        return run(a)


def run(a):
    start = time.monotonic()
    folder = a.output / (a.session_id or (dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]))
    folder.mkdir(parents=True, exist_ok=False)
    c = Controller(str(a.host), a.port, .65)
    evidence = Evidence(a.interval, a.min_dry_samples)
    trace=FastTrace(a.fast_hz)
    metadata = dict(start_utc=utc(), host=str(a.host), port=a.port, interval_s=a.interval,
                    note=a.note, test_name=a.name.strip(), logger_pid=os.getpid(), mode="read-only UDP", stopped_utc=None, fast_hz=a.fast_hz)
    write_atomic(folder/"summary.json", json.dumps({**metadata, **evidence.summary()}, indent=2)+"\n")
    write_atomic(folder/"events.json", "[]\n")
    write_atomic(folder/"fast-summary.json", json.dumps(trace.summary(),indent=2)+"\n")
    humidity=None
    humidity_error=None
    try:
        humidity=Recorder(folder,calibration())
    except (ValueError,OSError,KeyError,TypeError) as exc:
        humidity_error={"logging_error":str(exc),"limitation":"Humidity disabled: invalid calibration. Controller logging continues."}
    def humidity_summary():
        return humidity.summary() if humidity is not None else humidity_error
    last_sync = start
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    print(f"Logging to {folder.resolve()} | Ctrl+C to finish. NO CONTROL WRITES.", flush=True)
    exit_code = 0
    with (folder/"telemetry.csv").open("w",newline="",encoding="utf-8") as cf, \
         (folder/"raw.jsonl").open("w",encoding="utf-8") as rf, \
         (folder/"fast.csv").open("w",newline="",encoding="utf-8") as ff:
        writer=csv.DictWriter(cf,fieldnames=FIELDS,extrasaction="ignore")
        fast_writer=csv.DictWriter(ff,fieldnames=FAST_FIELDS,extrasaction="ignore")
        writer.writeheader();fast_writer.writeheader()
        cf.flush();ff.flush()
        next_fast=next_slow=next_fast_summary=start
        last_slow=-1e9
        period=1/a.fast_hz
        if humidity: humidity.start()
        try:
            while not a.duration_minutes or time.monotonic()-start < a.duration_minutes*60:
                now=time.monotonic()
                if now<next_fast:
                    time.sleep(next_fast-now)
                tick=time.monotonic()
                # Never catch up through a network timeout with a burst of requests.
                previous=trace.previous
                frow=fast_sample(c,start)
                transition=trace.ingest(frow)
                frow["transition"]=transition
                fast_writer.writerow(frow);ff.flush()
                next_fast=max(tick+period,time.monotonic())
                now=time.monotonic()
                if now>=next_fast_summary:
                    write_atomic(folder/"fast-summary.json",json.dumps(trace.summary(),indent=2)+"\n")
                    next_fast_summary=now+1
                # Keep the full identity/config/status observation at five seconds.
                # Also take one full bracketed observation at an observed pump onset
                # (never more frequently than once a second) to catch brief delivery.
                onset=(frow.get("valid") and frow.get("pressurizing") and
                       (not previous or not previous.get("pressurizing")))
                if now>=next_slow or (onset and now-last_slow>=1):
                    last_slow=now
                    if now>=next_slow: next_slow=now+a.interval
                    try:
                        row=poll(c)
                    except (OSError,ValueError) as exc:
                        row=dict(valid=False,error=str(exc))
                    row.update(timestamp_utc=utc(),elapsed_s=round(time.monotonic()-start,3))
                    frozen=dict(row,alarm_codes=json.dumps(row.get("alarm_codes",[])))
                    writer.writerow(frozen);cf.flush()
                    rf.write(json.dumps({"row":row,"packets":c.raw})+"\n");rf.flush()
                    evidence.ingest(row)
                    summary={**metadata,**evidence.summary(),"high_resolution":trace.summary(),"external_humidity":humidity_summary()}
                    write_atomic(folder/"summary.json",json.dumps(summary,indent=2)+"\n")
                    write_atomic(folder/"report.txt",report(summary))
                    write_atomic(folder/"events.json",json.dumps(evidence.events,indent=2)+"\n")
                    if row["valid"]:
                        print(f"{row['timestamp_utc']} | {row['pressure_mbar']:3} mbar | {row['temp_c']:3} C | duty {row['duty_pct']:3}% | "
                              f"A {CONDITION[row['c1_condition']]}/{USAGE[row['c1_usage']]} | "
                              f"B {CONDITION[row['c2_condition']]}/{USAGE[row['c2_usage']]} | "
                              f"Q observed duty {trace.summary()['last_60s_duty_pct']}% | starts {trace.starts} | alarms {row['alarm_codes']}",flush=True)
                    else:
                        print(f"{row['timestamp_utc']} | INVALID: {row['error']}",flush=True)
                if time.monotonic()-last_sync>=60:
                    for f in (cf,rf,ff):
                        f.flush();os.fsync(f.fileno())
                    last_sync=time.monotonic()
        except KeyboardInterrupt:
            print("\nStopped by operator.",flush=True)
        except RuntimeError as exc:
            print(str(exc),flush=True)
            exit_code=2
            metadata["stop_error"]=str(exc)
        finally:
            if humidity: humidity.close()
            for f in (cf,rf,ff):
                f.flush();os.fsync(f.fileno())
            metadata["stopped_utc"]=utc()
            summary={**metadata,**evidence.summary(),"high_resolution":trace.summary(),"external_humidity":humidity_summary()}
            write_atomic(folder/"summary.json",json.dumps(summary,indent=2)+"\n")
            write_atomic(folder/"fast-summary.json",json.dumps(trace.summary(),indent=2)+"\n")
            write_atomic(folder/"report.txt",report(summary))
            write_atomic(folder/"events.json",json.dumps(evidence.events,indent=2)+"\n")
            print(report(summary),flush=True)
            print(f"Report: {folder.resolve() / 'report.txt'}",flush=True)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
