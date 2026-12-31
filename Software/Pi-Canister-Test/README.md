# ETI Pi canister observation logger

**Scope:** record controller evidence from the existing ETI, using the existing bench plumbing. No external pneumatic module, new sensors, control writes, or automated acceptance certification. No dependencies beyond Python 3.9+.

## Start

On an isolated bench network, configure the Pi so its Ethernet interface has a free address on the ETI's subnet (e.g. Pi 192.168.52.1/24, ETI default 192.168.52.9). Verify the actual addresses and that they do not conflict. Do not connect to a live waveguide or change its settings for this test.

```sh
git clone https://github.com/joemullen0461-wq/Dehydrators.git
cd Dehydrators/Software/Pi-Canister-Test
python3 eti_test.py --host 192.168.52.9 --note "Bench test"
```

Use `git pull` from an existing clone instead. Normal operations are read-only UDP. No sudo or extra Python dependencies for the logger. The optional localhost-only dashboard below uses Python's built-in HTTP server. The script has a high-resolution Q path (10 Hz target by default) and full M/R/Q/I/T/C/M observations every five seconds plus observed pumping onsets (limited to at most one extra full observation per second). It validates command/index and brackets critical status fields; invalid observations break regeneration continuity. The packet index cycles through 1–255, avoiding zero as a precaution for the eight-bit rollover errors observed on legacy firmware; the cause is not yet verified by raw mismatched response bytes. The actual modified ETI firmware and Pi network have not been tested. A different payload or unsupported query will result in an invalid observation, not an invented result.

## Practical test

1. Connect the ETI to the existing approved bench load and check it reaches its configured target pressure and cycles. Start the logger.
2. Record the active canister supplying air. A dry controller condition while in-use and pressurizing, with no active reported alarm or reluctant flag, is evidence of dry delivery.
3. Observe the other canister in service as well. Allow native switching or use only the official ETI web controls on an isolated bench under an approved procedure, confirming the alternate is ready. This script never commands a switch or regeneration. Do not force both canisters or bypass safety limits.
4. If the repair test requires regeneration, leave the logger running through complete observed transitions for each canister; actual cycles can take many hours. A prior cycle already underway when logging began is incomplete evidence. Check that the controller returns the canister to dry without observed alarms, and observe dry delivery for that canister after completion if required by the local procedure. This version does not automatically enforce post-regen ordering.
5. Ctrl+C finishes and writes the latest report. The files also update while running. Review all alarm codes, incomplete cycles and telemetry before deciding the disposition; a dry status today is not a capacity measurement.

Default observation minimum is two distinct valid dry-and-pressurizing samples per canister, not a continuous duration or a manufacturer acceptance limit. Change using `--min-dry-samples` if appropriate. A fixed run can use `--duration-minutes 60`; pumping may be intermittent and selected duration may not exercise both canisters. Set local acceptance criteria with the equipment/test owner, not the script.

## Output

A new UTC timestamped session folder under `test-logs/` stores:

- `telemetry.csv`: timestamp, unit identity, pressure mbar, enclosure temperature °C, duty, both canister conditions/usage, Q pumping state, alarms, lifetime compressor time and pressure configuration.
- `raw.jsonl`: request/reply bytes, partial responses, decode failures.
- `events.json`: observed usage changes, regeneration evidence, discontinuities.
- `summary.json`: per-canister evidence and recorded faults, start/stop metadata.
- `report.txt`: human-readable record. Copy this plus raw CSV/JSON to the test record.

The results are **DRY DELIVERY OBSERVED**, **NOT DEMONSTRATED**, or **FAULT OBSERVED**. Regeneration evidence is listed separately. No quantitative dew point or water capacity is claimed; the ETI protocol provides discrete moisture condition. Independent calibrated measurement is necessary if the requirement is a numerical outlet dew point or actual usable desiccant capacity. A successful forced regeneration does not establish endurance. Never represent the report as certified acceptance.

## Verification

```sh
python3 -m unittest -v
```

Unit tests exercise parser, localhost UDP emulator, both canister dry-delivery observations, complete/incomplete regeneration sequences, missing flow, faults, identity changes, and write-command rejection. Real Windows/Pi/ETI operation was not performed during development; verify in a controlled bench session.

See [interface reference](../../Docs/ETI-Interface-Reference.md) and [bench notes](../../Docs/Canister-and-Bench-Test-Notes.md).

## HDMI dashboard

For the named-test station, finish any older terminal logger with Ctrl+C and stop the previous dashboard with Ctrl+C first. Existing test folders are retained. Then start the Pi dashboard:

```sh
cd ~/Dehydrators && git pull --ff-only
cd Software/Pi-Canister-Test
python3 dashboard.py --kiosk
```

This starts a local-only dashboard on http://127.0.0.1:8765 and tries to launch a browser on the Pi's existing graphical desktop. If the browser does not open automatically (e.g. different desktop user, no graphical session or missing browser), open that URL in the Pi desktop browser and press F11. The server listens only on loopback. It manages a read-only logger subprocess on explicit Start/Stop requests; it does not send ETI commands itself or change ETI settings. A started logger runs detached from the dashboard and browser; closing either does not end the test. The GUI can reconnect to its verified running process. A reboot or power loss interrupts the test; there is no automatic resume. Use Stop & Save for a complete final report. Select a different port with `--port` or a nondefault log root with `--logs`.

The dashboard automatically selects the latest timestamped test folder, renders both canister states, observed dry-delivery counts, regeneration observations, pressure/duty trends, temperature, compressor hours and alarms. It labels stale/stopped/invalid telemetry rather than presenting those observations as live. The animated canister gauges are time-based estimates only, never measured desiccant saturation. The report link opens the original report generated by the logger. Test logs remain local and are excluded from Git by the scoped ignore file.

Dashboard HTTP endpoints, start/stop process lifecycle, archive recall, event generation and wet/regen time-estimate logic were tested locally (14 tests). JavaScript syntax checked; the actual Pi kiosk renderer and newly added workflow have not been hardware-tested.

### HDMI console and test manager

All six test plots share a single elapsed-time axis, anchored at the start of the test. Auto scale (default) expands from 60 seconds through minutes, hours, days and weeks, without sliding the beginning offscreen. Pressure, compressor duty, high-resolution Q pressure, Q pressurizing, estimated humidity and raw voltage all expand together. Choose Last 60 seconds for raw recent samples including individual Q bursts, Last 30 minutes, Last 6 hours, Last 24 hours, or Whole test for the exact duration. Before a test has a humidity log, the separate live humidity trace remains a rolling 60 seconds. The full-duration view keeps first/last observations, min/max values and invalid markers in merged time buckets. The compressed Q on/off plot shows sampled extrema as marks rather than inferring pulse widths. CSV exports retain all original samples. Incremental bounded indexes consume only new CSV data per poll after indexing; a large archive may show “indexing history” while its log is processed in 2 MiB chunks. Existing logger processes and logs are unchanged.

Manage tests opens saved sessions and Trash with search, storage size, sample counts, recall, display-name rename, and all-files ZIP export of inactive sessions. A rename preserves the report's original recorded name. Delete moves a session into local recoverable Trash; Restore brings it back, and Delete permanently frees its space after separate confirmation. Running tests are protected server-side; an untracked legacy logger blocks changes to sessions until it stops. ZIP compression needs temporary free disk space. Test records and Trash remain local, never in Git.

This revision changes the dashboard server as well as its HTML. Pull the update and restart only the dashboard process (not the detached logger); refresh the already-open kiosk. Existing tests keep their acquisition settings. Verify the actual HDMI layout on the Pi.

### Named test workflow

1. Enter a test name or ticket and press **Start test**. A new timestamped local directory is created and records start time, name and ETI identity. A duplicate logger is blocked; a previous terminal logger must be stopped first.
2. Leave it running as long as required. Samples, raw packets, event history, summary and report update automatically. CSV/raw data are flushed after every sample and synced periodically; an abrupt power loss can lose recent writes. Monitor available storage; no auto-deletion. Data stays on the Pi, not in Git.
3. Watch the persistent alert timeline for canister switches, changes in wet/dry/failed state, alarms, regeneration transitions and invalid observations/restored telemetry. Enable **Sound** for an on-screen/browser beep on new alert events; this needs a live browser and audio output. Alerts are sampled indications, not guaranteed instantaneous alarms, and no email/SMS is implemented. Closing the dashboard does not prevent events from being logged. An active change across a gap is explicitly marked as not witnessed.
4. Press **Stop & save** to request graceful logger termination. The GUI stops only its own verified logger process, not the ETI or unrelated processes. After a stopped status, the report includes the stop time. Choose any prior test from **Recall test**; select 30 min, 6 hours, 24 hours or whole test to view pressure/duty history. Longer-range charts retain observed bucket extrema, with full CSV and all event records available for export. Recall does not interrupt an active test.

### Animated canister levels — estimates, not a moisture sensor

The canisters visually fill according to an observed elapsed-service time proxy. Initially the reference is the documented 200-hour preventive service interval; this is **not** a claim that the canister becomes wet after 200 hours. When this test observes a continuous transition into dry service and then wet breakthrough, the shortest matching interval for that same canister becomes a learned time reference for subsequent service periods. Actual capacity varies with incoming moisture, duty and airflow; the observed time proxy is not a physical saturation fraction or guaranteed prediction. Interrupted/unknown starts are not learned, and incomplete service observations are marked as observed minima. A reported wet condition displays 100% of the controller's wet threshold, not 100% water saturation. For a witnessed regeneration start, the nominal 8-hour timer provides a separate percentage capped below 100% until completion; this does not indicate physical dryness or current internal regeneration stage. If there is no suitable observation, the gauge reports unknown. A reported dry return to idle after an observed successful regeneration resets the **service-time** proxy, not measured water content. No prior physical-unit logs are pooled for calibration.

This version continues to use the documented read-only UDP allowlist. It does not operate the ETI's native controls, add a sensor module or certify acceptance.

### High-resolution acquisition (10 Hz target)

Start a **new test** after updating the dashboard and logger. Tests already running keep the previous Python code and their original logs. Stop & Save the running test first, stop the old dashboard process, pull this update, then launch:

```sh
cd ~/Dehydrators/Software/Pi-Canister-Test
python3 dashboard.py --kiosk --fast-hz 10
```

For CLI operation use `python3 eti_test.py --host 192.168.52.9 --name "High resolution test" --fast-hz 10`. The target rate is configurable from 1 to 10 Hz. No overlapping requests; slow queries and timeouts may reduce achieved rate, and the logger does not catch up with bursts. Confirm actual unit response and lower the rate if UDP errors increase. The more frequent Q request is documented read-only; full status and identity checks remain separate. A full bracketed observation is attempted on the onset of an observed pressurization burst to capture canister status during short bursts. The ETI's built-in duty display and raw canister state are retained unmodified.

- `fast.csv`: each Q pressure measurement (native hundredths of psi, converted mbar), pressurization/reluctance flags, timestamp, sequence, raw bytes, validity/error and sampled start/end transitions. Converted mbar decimal places do not improve sensor resolution. No data invented in gaps.
- `fast-summary.json`: target rate, observed/invalid counts, duration-weighted estimated pressurizing duty, observed seconds, last 60-second coverage/duty, starts and complete burst durations. Gaps are excluded, not counted as off. A partial burst cannot establish its full duration. Q reports air pressurization, not all compressor operation (e.g. purge).
- Dashboard: rolling 60-second high-resolution pressure and discrete pumping-state plots; native and independently estimated Q duty; observed starts and most recent complete burst. Full-rate CSV remains downloadable. The 30-minute/6-hour/24-hour/whole-test overview still uses regular telemetry.

Fast CSV can grow by roughly 100–200 MB/day at 10 Hz depending on row lengths and achieved rate. Keep adequate SD/free storage for multi-day runs; no automatic deletion. Samples are flushed and periodically synced. Physical Pi/ETI operation at 10 Hz and actual kiosk rendering remain to be verified; automated simulator tests exercise 1-second bursts, dropped samples, sequence rollover, and actual high-rate CSV capture. 18 automated tests passed in development.

## External MAX187 humidity integration (2026-12-31)

Keep the [working MAX187 sensor tester](../MAX187-Sensor-Test/README.md) running on the **same Pi**, port 8787. It remains the single owner of the GPIO pins. The canister dashboard and its detached logger consume its fixed loopback HTTP endpoint; they never send commands to the ADC or ETI through this path. The tester browser window may be closed; leave its acquisition server running.

The external humidity panel displays measured input voltage, raw counts, provisional estimated RH and two auto-scaled time-series plots. The live sensor tiles remain available independently; when a session has humidity history, its graph shows the recorded test trace (not a mixture with live readings). New named tests record a separate one-second `humidity.csv` trace with UTC sensor timestamps, validity, raw counts/voltage, RH estimate, model coefficients and calibration ID, included in ZIP export. It continues during invalid ETI telemetry because sampling runs on its own thread. Recalled tests use only their recorded humidity data; no modern readings are substituted for pre-integration tests. Missing, stale, invalid or simulated ADC data produces no live numeric reading.

### Provisional weather anchor, not a measured calibration

Reported outside low −4 °C, high +4 °C, RH 81%; inside temperature 21.5 °C. The probe was open to room air and produced approximately 1.300 V. No indoor reference hygrometer was used. Using the midpoint outside temperature 0 °C and WMO Magnus saturation pressure over water,

```text
es(T) = 6.112 exp(17.62 T / (243.12 + T)) hPa
RH_warmed = RH_out * es(T_out) / es(T_inside)
```

If the outside air warms at approximately the same total pressure without adding/removing moisture, predicted RH is **19.353%** at 21.5 °C. The outdoor temperature bounds alone produce 14.413–25.740% at the same reported RH. This is a hypothetical warmed-air range, **not** a measured range or a confidence interval for actual indoor humidity: mixing, HVAC humidification, occupancy and outdoor RH timing can all invalidate it.

A single point cannot determine a transfer curve. The default temporary model assumes a positive linear response with zero RH at 0 V, giving RH estimate = 14.886948 × input voltage in V (1.300 V → 19.353% RH). The unknown real sensor may have a nonzero offset, inverse/nonlinear response or temperature dependence. The controller enclosure temperature is not the humidity probe temperature; it is not used as a substitute. The UI labels RH as estimated, does not infer desiccant saturation/pressure dew point, and does not use it for alarms or test acceptance. Never use this model for an ESD compliance decision.

Defaults are versioned in `humidity_calibration.json`. To provide your own reference measurements, copy it to `humidity_calibration.local.json` (ignored by Git); set a measured `anchor_rh_override_pct` and measured `anchor_voltage_v`, plus `second_voltage_v` and `second_rh_pct` when available. Two different reference voltages determine slope and intercept. Change the ID for every calibration. Restart the dashboard and start a new test to freeze the new calibration with its records. Existing test files are never recalculated. Actual probe calibration remains to be performed at appropriate temperatures/pressures against a known reference.

Source for saturation-pressure relation: [WMO Guide to Meteorological Instruments and Methods of Observation, chapter 4](https://www.weather.gov/media/epz/mesonet/CWOP-WMO8.pdf#page=119).

### Update and launch

Stop & Save any existing test before a new test if you need the new humidity trace. Existing detached loggers can finish in the old version. Stop/restart only the dashboard, leaving the MAX187 acquisition process on 8787 running:

```bash
cd ~/Dehydrators && git pull --ff-only
cd Software/Pi-Canister-Test
python3 dashboard.py --kiosk --fast-hz 10
```

If the MAX187 source is unavailable, launch its working installer first. The main dashboard remains usable if the humidity service or calibration is unavailable. New hardware integration has been tested with simulated HTTP input; actual physical deployment and reference calibration must be verified on the Pi.

## Standalone humidity history (HDMI kiosk)

For room-air or humidity-only duration logging, use the separate monitor instead of
the ETI controller dashboard:

```bash
cd ~/Dehydrators && git pull --ff-only
cd Software/Pi-Canister-Test
bash launch_humidity.sh
```

The launcher closes the ETI dashboard server and its dedicated Chromium kiosk,
but deliberately leaves any existing ETI test logger running. To finish that
test first, use Stop & Save on the ETI dashboard. It also leaves the existing
MAX187 acquisition service on port 8787 untouched. If MAX187 is unavailable,
the monitor shows an error instead of inventing sensor readings.

The monitor fits a single HDMI viewport and displays a local 24-hour clock and calendar date. The humidity graph has an optional display-only five-second exponential filter for near-raw samples, and non-overshooting smooth curves for compressed history; the raw CSV is never modified. The monitor runs on loopback port 8788; it records at approximately 1 Hz to
`~/.local/share/ewj-humidity/humidity.csv`, appends across restarts, and starts
its history at the first standalone observation (it does not import old ETI
sessions). The X axis grows automatically. Switch the chart between estimated
RH and raw voltage; Export CSV returns the original recorded observations,
calibration metadata and invalid readings. The existing provisional calibration
is used, so it is not a measured absolute RH reference. For a fresh independent
history, stop the monitor and start it with `--data /path/to/new/folder`.
To stop logging cleanly, run:

```bash
pkill -TERM -u "$(id -u)" -f '[p]ython3 .*humidity_monitor\.py' || true
pkill -TERM -u "$(id -u)" -f '[e]wj-humidity-chromium' || true
```

No original test files or sensor firmware are changed.

### Canister switches on the humidity history

The humidity monitor also observes the existing ETI unit at 192.168.52.9 UDP
port 52091 (override with `--host` / `--eti-port`). It sends only validated
read-only M (state) and I (identity) requests approximately once per second,
on an independent thread. It never commands a switch. If the existing ETI
logger owns its `test-logs/.logger.lock`, the monitor consumes its most recent
telemetry instead of sending competing requests; that source has a slower
observation cadence. `--eti-logs` selects a different logger directory.
`--no-canisters` disables this observer.

A transition between exclusively in-use A and B produces an event at the
timestamp of the first new-state observation. It includes the prior observation
timestamp, from/to canister, unit identity, observation source and quality.
Changes after stale, ambiguous or disconnected observations are labeled
uncertain, with dashed markers. This is sampled status, not an asynchronous
controller notification; transitions between polls can be missed. Both
directions are marked directly on the humidity/voltage graph using the same
timebase, and hovering a switch line shows its time. The switch and observation
CSV files append across restarts alongside humidity.csv. Old ETI logs are not
automatically imported. Switch count and previous events survive restarts.

To deploy a new version while preserving all local CSV history:

```bash
cd ~/Dehydrators && git pull --ff-only
cd Software/Pi-Canister-Test
bash launch_humidity.sh --restart
```

The standalone monitor does not stop an independent ETI test or MAX187
acquisition service.
