# ETI Pi canister observation logger

**Scope:** record controller evidence from the existing ETI, using the existing bench plumbing. No external pneumatic module, new sensors, control writes, or automated acceptance certification. No dependencies beyond Python 3.9+.

## Start

On an isolated bench network, configure the Pi so its Ethernet interface has a free address on the ETI's subnet (e.g. Pi 192.168.52.1/24, ETI default 192.168.52.9). Verify the actual addresses and that they do not conflict. Do not connect to a live waveguide or change its settings for this test.

```sh
git clone https://github.com/joemullen0461-wq/Dehydrators.git
cd Dehydrators/Software/Pi-Canister-Test
python3 eti_test.py --host 192.168.52.9 --note "Bench test"
```

Use `git pull` from an existing clone instead. Normal operations are read-only UDP. No sudo or extra Python dependencies for the logger. The optional localhost-only dashboard below uses Python's built-in HTTP server. The script polls M/R/Q/I/T/C/M every five seconds, validates command/index and brackets critical status fields; logs invalid observations and breaks regeneration continuity when there is missing/ambiguous data. The actual modified ETI firmware and Pi network have not been tested. A different payload or unsupported query will result in an invalid observation, not an invented result.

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

Keep the existing logger running. In a second SSH session on the Pi:

```sh
cd ~/Dehydrators && git pull --ff-only
cd Software/Pi-Canister-Test
python3 dashboard.py --kiosk
```

This starts a local-only dashboard on http://127.0.0.1:8765 and tries to launch a browser on the Pi's existing graphical desktop. If the browser does not open automatically (e.g. different desktop user, no graphical session or missing browser), open that URL in the Pi desktop browser and press F11. The server listens only on loopback and never sends ETI requests or modifies test files. Use another terminal session to stop the dashboard independently of the logger. Select a different port with `--port` or a nondefault log root with `--logs`.

The dashboard automatically selects the latest timestamped test folder, renders both canister states, observed dry-delivery counts, regeneration observations, pressure/duty trends, temperature, compressor hours and alarms. It labels stale/stopped/invalid telemetry rather than presenting those observations as live. No measured saturation percentage is displayed. The report link opens the original report generated by the logger. Test logs remain local and are excluded from Git by the scoped ignore file.

Dashboard HTTP endpoints and waiting/live snapshot logic were exercised via local test fixtures; JavaScript syntax was checked. The actual Pi desktop/browser launch has not been tested.
