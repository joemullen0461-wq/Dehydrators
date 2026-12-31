#!/usr/bin/env python3
"""Standalone MAX187 sensor tester. Raspberry Pi OS: sudo apt install python3-gpiozero python3-lgpio."""
import argparse
import collections
import csv
import io
import json
import math
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EWJ MAX187 Sensor Test</title>
<style>
:root{color-scheme:dark;--bg:#0a1018;--panel:#121c28;--edge:#273749;--fg:#edf4fc;--muted:#9bacbf;--cyan:#48d9be}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px system-ui,sans-serif}main{max-width:1100px;margin:auto;padding:18px}header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:18px}h1{font-size:23px;margin:0 0 5px}h2{font-size:15px;margin:0}p{margin:0;color:var(--muted)}.status{font-weight:700;border:1px solid var(--edge);padding:9px 14px;border-radius:8px}.ok{color:var(--cyan)}.bad{color:#ff9b8e}.grid{display:grid;grid-template-columns:2fr 1fr 1fr;gap:12px}.panel{background:var(--panel);border:1px solid var(--edge);border-radius:12px;padding:16px;min-width:0}.value{font:700 clamp(26px,5vw,44px) ui-monospace,monospace;letter-spacing:-1px;margin:10px 0 4px}.voltage{color:var(--cyan)}small,.muted{color:var(--muted)}.graph{margin-top:12px}.controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:space-between;margin-bottom:12px}.buttons{display:flex;flex-wrap:wrap;gap:8px}button,select,a.action{background:#19283a;color:var(--fg);border:1px solid #394b60;border-radius:7px;padding:9px 12px;font:inherit;text-decoration:none;cursor:pointer}canvas{width:100%;height:300px;display:block}.details{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}dl{display:grid;grid-template-columns:1fr auto;gap:9px;margin:12px 0 0}dt{color:var(--muted)}dd{margin:0;text-align:right;font-family:ui-monospace,monospace;overflow-wrap:anywhere}.banner{margin:12px 0;color:#ffbb85;overflow-wrap:anywhere}.binary{font-size:clamp(17px,3vw,25px);letter-spacing:1px;margin-top:10px;font-family:ui-monospace,monospace}.footer{margin-top:12px;font-size:12px;color:var(--muted)}@media(max-width:600px){main{padding:12px}.grid{grid-template-columns:1fr 1fr}.grid>.panel:first-child{grid-column:1/-1}.details{grid-template-columns:1fr}canvas{height:240px}.panel{padding:13px}}
</style></head><body><main>
<header><div><h1>EWJ MAX187 Sensor Test</h1><p>Hoffman humidity input · raw electrical measurements</p></div><div class="status" id="status">Connecting…</div></header>
<div class="grid">
<div class="panel"><h2>Sensor voltage</h2><div class="value voltage" id="volts">—</div><small id="ref">Reference: —</small></div>
<div class="panel"><h2>ADC counts</h2><div class="value" id="counts">—</div><small>12-bit · 0–4095</small></div>
<div class="panel"><h2>Sampling</h2><div class="value" id="rate">—</div><small>Successful samples/sec</small></div>
</div>
<div id="error" class="banner" hidden></div>
<section class="panel graph"><div class="controls"><h2>Live sensor voltage</h2><div class="buttons"><select id="window" aria-label="Time window"><option value="15">15 seconds</option><option value="60" selected>60 seconds</option><option value="300">5 minutes</option><option value="600">10 minutes</option></select><button id="pause">Pause view</button><a class="action" href="/data.csv" download>CSV</a></div></div><canvas id="chart" aria-label="Live voltage chart"></canvas><small id="stats">Waiting for readings…</small></section>
<div class="details"><section class="panel"><h2>Digital diagnostics</h2><div class="binary" id="binary">—</div><dl><dt>Received SPI frame</dt><dd id="frame">—</dd><dt>Valid frames</dt><dd id="good">0</dd><dt>Failed reads</dt><dd id="bad">0</dd><dt>Last good reading</dt><dd id="last">—</dd></dl></section>
<section class="panel"><h2>GPIO connections</h2><dl><dt>CS · blue</dt><dd>GPIO 8 / pin 24</dd><dt>SCLK · white/blue</dt><dd>GPIO 11 / pin 23</dd><dt>DOUT · brown</dt><dd>GPIO 9 / pin 21</dd><dt>+5 V · orange</dt><dd>pin 2</dd><dt>GND · white/orange</dt><dd>pin 6</dd></dl></section></div>
<div class="footer">Voltage only — humidity calibration has not been established. The displayed reference is configured, not independently measured. DOUT must be level-shifted.</div></main>
<script>
const $=id=>document.getElementById(id);let data=null,paused=false,cursor=null;const canvas=$('chart'),ctx=canvas.getContext('2d');
function draw(){
const w=canvas.clientWidth,h=canvas.clientHeight,dpr=devicePixelRatio||1;canvas.width=w*dpr;canvas.height=h*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
const L=59,R=14,T=13,B=32,pw=w-L-R,ph=h-T-B;
let end=data?.now??Date.now()/1000,span=Number($('window').value),start=end-span;
let pts=(data?.history??[]).filter(p=>p[0]>=start&&p[0]<=end);
let low=0,high=data?.vref??4.096;
if(pts.length){let vals=pts.map(p=>p[1]);let mn=Math.min(...vals),mx=Math.max(...vals);let pad=Math.max((mx-mn)*.15,.005);low=Math.max(0,mn-pad);high=Math.min(data.vref,mx+pad);if(high<=low)high=low+.01;
$('stats').textContent='Min '+mn.toFixed(3)+' V   ·   Max '+mx.toFixed(3)+' V   ·   Mean '+(vals.reduce((a,b)=>a+b,0)/vals.length).toFixed(3)+' V   ·   '+pts.length+' samples in view';}
else $('stats').textContent='No valid readings in this time window';
const x=t=>L+(t-start)/span*pw,y=v=>T+(high-v)/(high-low)*ph;
ctx.font='11px ui-monospace,monospace';ctx.fillStyle='#9bacbf';ctx.strokeStyle='#283849';ctx.lineWidth=1;
for(let i=0;i<=5;i++){let v=low+(high-low)*i/5,yy=y(v);ctx.beginPath();ctx.moveTo(L,yy);ctx.lineTo(w-R,yy);ctx.stroke();ctx.textAlign='right';ctx.textBaseline='middle';ctx.fillText(v.toFixed(3)+' V',L-7,yy);}
for(let i=0;i<=4;i++){let xx=L+pw*i/4;ctx.beginPath();ctx.moveTo(xx,T);ctx.lineTo(xx,h-B);ctx.stroke();ctx.textAlign='center';ctx.textBaseline='top';ctx.fillText((i===4?'now':(Math.round(-span+span*i/4)+'s')),xx,h-B+8);}
ctx.save();ctx.beginPath();ctx.rect(L,T,pw,ph);ctx.clip();ctx.strokeStyle='#48d9be';ctx.fillStyle='#48d9be';ctx.lineWidth=2;ctx.beginPath();pts.forEach((p,i)=>{if(!i||p[0]-pts[i-1][0]>Math.max(.5,3/(data.target||10)))ctx.moveTo(x(p[0]),y(p[1]));else ctx.lineTo(x(p[0]),y(p[1]));});ctx.stroke();if(pts.length){let p=pts.at(-1);ctx.beginPath();ctx.arc(x(p[0]),y(p[1]),3,0,Math.PI*2);ctx.fill();}ctx.restore();
}
function render(d){data=d;let fresh=d.last!==null&&d.now-d.last<Math.max(2,5/d.target),ok=d.ok&&fresh;
$('status').className='status '+(ok?'ok':'bad');$('status').textContent=d.demo?(ok?'DEMO · simulated':'DEMO · waiting'):(ok?'LIVE · valid data':'NO VALID DATA');
$('volts').textContent=ok?d.volts.toFixed(3)+' V':'—';$('counts').textContent=ok?d.count:'—';$('rate').textContent=d.rate.toFixed(1);$('ref').textContent='Configured VREF: '+d.vref.toFixed(3)+' V';
$('binary').textContent=ok?d.count.toString(2).padStart(12,'0'):'—';$('frame').textContent=ok?'0x'+d.frame.toString(16).toUpperCase().padStart(4,'0'):'—';$('good').textContent=d.good;$('bad').textContent=d.bad;$('last').textContent=d.last===null?'Never':new Date(d.last*1000).toLocaleTimeString();$('error').hidden=!d.error;$('error').textContent=d.error||'';draw();}
async function refresh(){if(paused)return;try{let r=await fetch('/api/status',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);let d=await r.json();if(!paused)render(d);}catch(e){$('status').className='status bad';$('status').textContent='SERVER OFFLINE';$('volts').textContent=$('counts').textContent=$('rate').textContent='—';$('error').hidden=false;$('error').textContent=String(e);}}
$('pause').onclick=()=>{paused=!paused;$('pause').textContent=paused?'Resume view':'Pause view';if(paused){$('status').className='status';$('status').textContent='VIEW PAUSED';}else refresh();};$('window').onchange=draw;window.addEventListener('resize',draw);refresh();setInterval(refresh,500);
</script></body></html>"""

class MAX187:
    def __init__(self, cs, clock, dout, delay=25e-6):
        self.cs, self.clock, self.dout = cs, clock, dout
        self.delay = delay
    def read(self):
        self.clock.off()
        self.cs.on()
        time.sleep(self.delay)
        self.cs.off()
        try:
            # CS falling starts conversion; do not clock while ADC is busy.
            time.sleep(self.delay)
            deadline = time.monotonic() + .02
            while not self.dout.value:
                if time.monotonic() > deadline:
                    raise TimeoutError("EOC timeout: check +5 V, ground, SHDN, CS and divided DOUT.")
                time.sleep(self.delay)
            frame = 0
            # SPI mode 0: sample on rising edge; falling edge advances output.
            # Leading EOC bit, 12 result bits, three trailing zero bits.
            for _ in range(16):
                self.clock.on()
                time.sleep(self.delay)
                frame = (frame << 1) | int(bool(self.dout.value))
                self.clock.off()
                time.sleep(self.delay)
            if frame & 0x8000 == 0 or frame & 7:
                raise ValueError(f"Invalid framing 0x{frame:04X}: check SCLK, CS and DOUT wiring.")
            return (frame >> 3) & 0xFFF, frame
        finally:
            self.clock.off()
            self.cs.on()
    def close(self):
        self.clock.off()
        self.cs.on()
        for dev in (self.dout, self.clock, self.cs):
            dev.close()

def open_adc():
    from gpiozero import DigitalOutputDevice, DigitalInputDevice
    devices = []
    try:
        cs = DigitalOutputDevice(8, initial_value=True); devices.append(cs)
        clk = DigitalOutputDevice(11, initial_value=False); devices.append(clk)
        dout = DigitalInputDevice(9, pull_up=None, active_state=True); devices.append(dout)
        return MAX187(cs, clk, dout)
    except Exception:
        for dev in reversed(devices):
            dev.close()
        raise

class State:
    def __init__(self, args):
        self.args=args; self.lock=threading.Lock(); self.history=collections.deque(maxlen=math.ceil(args.hz*600))
        self.count=self.frame=self.last=None; self.good=self.bad=0; self.error=None; self.ok=False
        self.stop=threading.Event()
    def snapshot(self):
        now=time.time()
        with self.lock:
            recent=sum(1 for p in reversed(self.history) if p[0]>=now-5)
            return dict(now=now, demo=self.args.demo, vref=self.args.vref,target=self.args.hz,
                        count=self.count,frame=self.frame,volts=None if self.count is None else self.count*self.args.vref/4096,
                        last=self.last,good=self.good,bad=self.bad,error=self.error,ok=self.ok,
                        rate=recent/min(5,max(.1,now-self.started)),
                        history=[(t,v) for t,v,_ in self.history])
    def run(self):
        adc=None
        try:
            while not self.stop.is_set():
                tick=time.monotonic()
                try:
                    if self.args.demo:
                        n=round(1650+180*math.sin(tick/8)+12*math.sin(tick*5)); frame=0x8000|(n<<3)
                    else:
                        if adc is None:
                            adc=open_adc()
                        n,frame=adc.read()
                    now=time.time()
                    with self.lock:
                        self.count,self.frame,self.last=n,frame,now
                        self.history.append((now,n*self.args.vref/4096,n));self.good+=1;self.error=None;self.ok=True
                except Exception as e:
                    with self.lock:
                        self.bad+=1;self.ok=False
                        self.error=str(e) if adc is not None else f"GPIO initialization: {e}. Check GPIO access, python3-gpiozero/python3-lgpio, and whether SPI or another program owns these pins."
                self.stop.wait(max(.001,1/self.args.hz-(time.monotonic()-tick)) if adc is not None or self.args.demo else 1)
        finally:
            if adc:
                adc.close()

def handler_for(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def do_GET(self):
            path=urlsplit(self.path).path
            if path=="/":
                mime="text/html; charset=utf-8"; body=PAGE.encode()
            elif path=="/api/status":
                mime="application/json"; body=json.dumps(state.snapshot()).encode()
            elif path=="/data.csv":
                with state.lock: rows=list(state.history)
                s=io.StringIO(); writer=csv.writer(s);writer.writerow(["unix_seconds","voltage_V","adc_counts","simulated"])
                writer.writerows((f"{t:.3f}",f"{v:.6f}",n,state.args.demo) for t,v,n in rows)
                mime="text/csv; charset=utf-8";body=s.getvalue().encode()
            else:
                self.send_error(404);return
            self.send_response(200);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
            if path=="/data.csv": self.send_header("Content-Disposition",'attachment; filename="max187_samples.csv"')
            self.end_headers()
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):pass
    return Handler

def self_test():
    # Stateful mock reproduces the MAX187 shift register advancing on falling SCLK.
    class Bus:
        def __init__(self, frame):
            self.frame=frame; self.index=0; self.selected=False; self.clock=False
        class Pin:
            def __init__(self,bus,kind): self.b=bus;self.kind=kind
            def on(self):
                if self.kind=="cs": self.b.selected=False
                else:self.b.clock=True
            def off(self):
                if self.kind=="cs": self.b.selected=True;self.b.index=0
                elif self.b.clock:self.b.index+=1;self.b.clock=False
            @property
            def value(self):
                return ((self.b.frame>>(15-self.b.index))&1) if self.b.selected and self.b.index<16 else 0
        def adc(self):
            return MAX187(*(self.Pin(self,k) for k in ("cs","clk","dout")),delay=0)
    for val in [0,1,0x123,2048,4094,4095]:
        f=0x8000|(val<<3);b=Bus(f); assert b.adc().read()==(val,f); assert not b.selected and not b.clock
    b=Bus(0x8001)
    try:b.adc().read();raise AssertionError("bad padding accepted")
    except ValueError:pass
    b=Bus(0)
    try:b.adc().read();raise AssertionError("missing EOC accepted")
    except TimeoutError:pass
    print("PASS: six ADC values, invalid padding, EOC timeout, and idle state.")

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--host",default="0.0.0.0");p.add_argument("--port",type=int,default=8787);p.add_argument("--vref",type=float,default=4.096);p.add_argument("--hz",type=float,default=10);p.add_argument("--demo",action="store_true");p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test: self_test();return
    if not 2.5<=args.vref<=5.25 or not 1<=args.hz<=50: p.error("vref must be 2.5–5.25 and hz must be 1–50")
    s=State(args);s.started=time.time();srv=ThreadingHTTPServer((args.host,args.port),handler_for(s));worker=threading.Thread(target=s.run,daemon=True);worker.start()
    def terminate(signum,frame): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,terminate)
    print(f"EWJ MAX187 {'DEMO' if args.demo else 'hardware'} UI: http://localhost:{args.port}",flush=True)
    print("For LAN access, substitute the Pi IP address. Ctrl+C to stop.",flush=True)
    try:srv.serve_forever()
    except KeyboardInterrupt:pass
    finally:s.stop.set();worker.join(3);srv.server_close()
if __name__=="__main__": main()
