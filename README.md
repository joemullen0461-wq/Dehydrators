# Dehydrators

ETI ADH NETCOM / NEMA diagnostic reference and monitoring software archive.

## Scope (2026-12-30)

Preserve the existing monitor versions, manufacturer documentation, protocol findings and bench-test lessons. The proposed standalone smart pneumatic load/humidity module, humidity conditioning chamber, external sensor acquisition and automated load control are **out of scope**. They are documented as deferred concepts only. Scope clarification: a small read-only Raspberry Pi logger using existing ETI telemetry and bench plumbing is in scope; no external hardware, firmware modification or automatic control/acceptance certification.

## Scope addendum (2026-12-31)

The standalone MAX187 legacy humidity-sensor retrofit and local Raspberry Pi test utility are now included as a narrowly scoped, read-only bench diagnostic. This does not change the deferral of automatic load control, humidity conditioning, calibrated acceptance tests or firmware/control modification. The MAX187 source is now also integrated into the standalone read-only canister test dashboard and per-test humidity CSV as a provisional estimate only.

## Repository contents

- [Manufacturer manuals](Manuals/) — four previously archived ETI PDFs.
- [Controller interface reference](Docs/ETI-Interface-Reference.md) — documented serial, UDP, HTTP and SNMP capabilities and limitations.
- [Canister and bench-test notes](Docs/Canister-and-Bench-Test-Notes.md) — humidity, duty, regeneration, independent measurements and scope decision.
- [Monitor archive](Software/README.md) — original Windows PowerShell/WPF V1–V4 ZIP packages with hashes and usage notes.
- [Pi canister test logger](Software/Pi-Canister-Test/README.md) — read-only UDP evidence logging, independent external MAX187 provisional RH trace, and human-readable report.
- [MAX187 sensor tester](Software/MAX187-Sensor-Test/README.md) — standalone Pi GPIO acquisition, custom DB25 harness schematic, and Pi Connect HDMI installer.
- [V4 source](Software/V4/) — extracted latest historical monitor source for inspection, unchanged from the ZIP.

The existing software is a diagnostic aid, not a certified safety or acceptance system. No new equipment tests were performed for this archive. Verify model/firmware and actual behavior before relying on reported data. Keep the equipment network isolated; do not expose the controller web interface to the public Internet.
