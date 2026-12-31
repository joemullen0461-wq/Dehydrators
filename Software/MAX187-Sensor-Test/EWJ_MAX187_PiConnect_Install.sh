#!/usr/bin/env bash
bash <<'EWJ_INSTALL'
set -e
mkdir -p "$HOME/ewj-max187"
cd "$HOME/ewj-max187"
cat > EWJ_MAX187_Test.py <<'PY'
import time, threading, json, csv, io
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VREF = 4.096
samples = deque(maxlen=6000)
lock = threading.Lock()
status = dict(count=None, volts=None, frame=None, good=0, bad=0, error="Starting")

def acquire():
    try:
        from gpiozero import DigitalOutputDevice, DigitalInputDevice
        cs = DigitalOutputDevice(8, initial_value=True)
        clk = DigitalOutputDevice(11, initial_value=False)
        dout = DigitalInputDevice(9, pull_up=None, active_state=True)
    except Exception as e:
        with lock:
            status["error"] = "GPIO setup: " + str(e)
        return
    while True:
        try:
            clk.off()
            cs.off()
            try:
                time.sleep(.00003)
                end = time.monotonic() + .03
                while not dout.value:
                    if time.monotonic() > end:
                        raise TimeoutError("EOC timeout: check power, CS and DOUT")
                    time.sleep(.00003)
                frame = 0
                for i in range(16):
                    clk.on()
                    time.sleep(.00003)
                    frame = (frame << 1) | int(dout.value)
                    clk.off()
                    time.sleep(.00003)
                if frame & 0x8007 != 0x8000:
                    raise ValueError("Invalid SPI frame: %04X" % frame)
            finally:
                clk.off()
                cs.on()
            n = (frame >> 3) & 4095
            v = n * VREF / 4096
            with lock:
                samples.append((time.time(), v, n))
                status.update(count=n, volts=v, frame=frame, good=status["good"]+1, error="")
        except Exception as e:
            with lock:
                status.update(bad=status["bad"]+1, error=str(e))
        time.sleep(.1)

HTML = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EWJ MAX187 Test</title>
<style>
body{background:#0b1220;color:#edf5ff;font:18px system-ui;margin:24px}
section{background:#172437;padding:20px;border-radius:12px;margin:14px 0}
h1{font-size:26px}#reading{font: bold 56px monospace;color:#53dfc2}
canvas{width:100%;height:320px}button,a{color:#53dfc2;background:#22354b;padding:10px;border:0;border-radius:6px}
#state{color:#ffbc83}#details{font-family:monospace}
</style>
<h1>EWJ MAX187 Sensor Test</h1>
<section><div>Sensor voltage</div><div id="reading">Waiting...</div>
<div id="state"></div><p id="details"></p></section>
<section><b>Live voltage - last 60 seconds</b><canvas id="chart"></canvas><div id="range"></div></section>
<a href="/data.csv" download>Export CSV</a>
<p>CS GPIO8 | SCLK GPIO11 | DOUT GPIO9 | VREF 4.096 V (nominal) | Humidity not calibrated</p>
<script>
const el=id=>document.getElementById(id);
const c=el('chart'),x=c.getContext('2d');
async function refresh(){
try{
let r=await fetch('/api/status',{cache:'no-store'}),d=await r.json();
el('reading').textContent=d.error?'--- V':d.volts.toFixed(3)+' V';
el('state').textContent=d.error||'LIVE - valid ADC frames';
el('details').textContent='Counts: '+(d.error?'---':d.count)+' | Binary: '+(d.error?'---':d.count.toString(2).padStart(12,'0'))+' | Good: '+d.good+' | Errors: '+d.bad;
let w=c.width=c.clientWidth,h=c.height=c.clientHeight,end=Date.now()/1000,start=end-60;
let p=d.samples.filter(a=>a[0]>=start),vs=p.map(a=>a[1]);
let lo=vs.length?Math.max(0,Math.min(...vs)-.005):0,hi=vs.length?Math.min(4.096,Math.max(...vs)+.005):4.096;
let X=t=>62+(w-74)*(t-start)/60,Y=v=>12+(h-35)*(hi-v)/(hi-lo);
x.font='12px monospace';x.strokeStyle='#395069';x.fillStyle='#aabacf';
for(let i=0;i<=4;i++){let v=lo+(hi-lo)*i/4,y=Y(v);x.beginPath();x.moveTo(62,y);x.lineTo(w-12,y);x.stroke();x.fillText(v.toFixed(3)+'V',0,y+4)}
x.strokeStyle='#53dfc2';x.lineWidth=2;x.beginPath();p.forEach((a,i)=>{if(!i||a[0]-p[i-1][0]>.5)x.moveTo(X(a[0]),Y(a[1]));else x.lineTo(X(a[0]),Y(a[1]))});x.stroke();
el('range').textContent=vs.length?'Min '+Math.min(...vs).toFixed(3)+' V | Max '+Math.max(...vs).toFixed(3)+' V':'No samples yet';
}catch(e){el('reading').textContent='--- V';el('state').textContent='Server disconnected';}
}
refresh();setInterval(refresh,500);
</script>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        if self.path == "/":
            kind, body = "text/html; charset=utf-8", HTML
        elif self.path == "/api/status":
            with lock:
                body = json.dumps(dict(status, samples=list(samples)))
            kind = "application/json"
        elif self.path == "/data.csv":
            f = io.StringIO()
            writer = csv.writer(f)
            writer.writerow(["unix_time","voltage_V","adc_counts"])
            with lock:
                writer.writerows(samples)
            kind, body = "text/csv", f.getvalue()
        else:
            self.send_error(404)
            return
        body = body.encode()
        self.send_response(200)
        self.send_header("Content-Type",kind)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1",8787),Handler)
    threading.Thread(target=acquire,daemon=True).start()
    server.serve_forever()
PY
if ! python3 -c 'import gpiozero' 2>/dev/null; then
    sudo apt-get install -y python3-gpiozero python3-lgpio
fi
if ! curl -fsS http://127.0.0.1:8787/api/status >/dev/null 2>&1; then
    nohup python3 -u EWJ_MAX187_Test.py >/tmp/max187.log 2>&1 &
fi
for i in $(seq 1 10); do
    curl -fsS http://127.0.0.1:8787/api/status >/dev/null 2>&1 && break
    sleep 1
done
curl -fsS http://127.0.0.1:8787/api/status | head -c 400
echo
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export WAYLAND_DISPLAY=wayland-0
export DISPLAY=:0
BROWSER=$(command -v chromium || command -v chromium-browser)
nohup "$BROWSER" --ozone-platform=wayland --user-data-dir="$HOME/.cache/ewj-max187-ui" --no-first-run --start-maximized http://127.0.0.1:8787 >/tmp/max187-ui.log 2>&1 &
echo "MAX187 dashboard launched on HDMI."
EWJ_INSTALL
