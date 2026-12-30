"""High-resolution Q observations; does not infer desiccant condition."""
from collections import deque

FAST_FIELDS=("timestamp_utc","elapsed_s","valid","error","pressure_psi",
             "pressure_mbar","pressurizing","reluctant","q_mode","raw_q",
             "tx_hex","rx_hex","transition")


class FastTrace:
    def __init__(self,hz):
        self.hz=hz
        self.max_gap=max(.25,3/hz)
        self.previous=None
        self.last_row=None
        self.samples=self.valid=self.invalid=self.starts=self.completed=0
        self.incomplete=0
        self.observed_s=self.pumping_s=0.0
        self.start_time=None
        self.last_burst_s=None
        self.recent=deque()

    def ingest(self,row):
        self.samples+=1
        self.last_row=dict(row)
        t=row["elapsed_s"]
        self.valid += int(bool(row.get("valid")))
        self.invalid += int(not row.get("valid"))
        previous=self.previous
        gap=not row.get("valid") or not previous or t-previous["elapsed_s"]>self.max_gap
        transition=""
        if gap:
            if self.start_time is not None:
                self.incomplete+=1
            self.start_time=None
            self.previous=dict(row) if row.get("valid") else None
            if previous:
                transition="observation gap"
        else:
            dt=t-previous["elapsed_s"]
            a,b=bool(previous["pressurizing"]),bool(row["pressurizing"])
            if dt>0:
                on=dt*(int(a)+int(b))/2
                self.observed_s+=dt
                self.pumping_s+=on
                self.recent.append((t-dt,t,on))
                if a!=b:
                    mid=t-dt/2
                    if b:
                        self.starts+=1
                        self.start_time=mid
                        transition="pressurization start"
                    else:
                        transition="pressurization end"
                        if self.start_time is not None:
                            self.completed+=1
                            self.last_burst_s=mid-self.start_time
                            self.start_time=None
            self.previous=dict(row)
        while self.recent and self.recent[0][1]<=t-60:
            self.recent.popleft()
        return transition

    def summary(self):
        t=self.last_row["elapsed_s"] if self.last_row else 0
        coverage=on=0.0
        for begin,end,pump in self.recent:
            span=end-begin
            part=max(0,end-max(begin,t-60))
            if span>0:
                coverage+=part
                on+=pump*part/span
        return {"target_hz":self.hz,"samples":self.samples,"valid_samples":self.valid,
                "invalid_samples":self.invalid,"observed_seconds":round(self.observed_s,3),
                "estimated_pressurizing_seconds":round(self.pumping_s,3),
                "observed_pressurizing_duty_pct":round(100*self.pumping_s/self.observed_s,2) if self.observed_s else None,
                "last_60s_coverage_s":round(coverage,3),
                "last_60s_duty_pct":round(100*on/coverage,2) if coverage else None,
                "observed_starts":self.starts,"completed_bursts":self.completed,
                "interrupted_bursts":self.incomplete,
                "last_completed_burst_s":round(self.last_burst_s,3) if self.last_burst_s is not None else None,
                "burst_start_observed":self.start_time is not None,
                "last_sample":self.last_row,
                "limitation":"Q reports pressurization toward the antenna, not all compressor operation. Estimated from sampled transitions; gaps excluded."}
