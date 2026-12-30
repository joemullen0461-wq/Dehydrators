# ETI ADH NETCOM — controller interface reference

Archived 2026-12-30. Based on ETI ADH NETCOM manuals and historical V1–V4 monitor development. Cabinet markings alone (including Hoffman A16148PHC Modified 989FG) do not establish the exact ETI model or firmware. Verify the actual unit. This is a reference, not evidence of live protocol validation.

## Interfaces

| Interface | Documented capability | Practical notes |
|---|---|---|
| RS-232 / RS-422 | ASCII terminal reports; legacy Scientific-Atlanta (S-A) framed protocol | Bench connection was reported as COM4 in ASCII mode; typical 9600 or 1200 baud, 7 data bits, even parity, 1 stop bit. V1–V3 issue only CR (0x0D) in ASCII mode. |
| Ethernet UDP | Command-based monitoring and control | Default unit IP 192.168.52.9, UDP 52091. Use unused address on dedicated 192.168.52.0/24 bench subnet. |
| HTTP | Built-in status, configuration, tools | Includes web-based forced regeneration, settings and administrative functions. The monitor opens the device page; does not make write requests. Raw form endpoints and parameters are not a documented API; inspect actual firmware before integration. |
| SNMP | Monitoring and traps, selected configuration/control objects | Use the manufacturer MIB and confirm version/OIDs on the actual device. Do not assume every listed object is writable. |
| Alarm relays | Three programmable relay outputs | Factory assignments commonly summary, low pressure and dew-point alarm. |

Use an isolated bench network and retain the ETI's native interlocks. No writes or forced regeneration should be automated without validated procedures and authorization.

## UDP framing and poll plan

Request bytes: 0x43, one-byte sequence index, ASCII command, optional data. Reply: ASCII Y/N/? result, matching index, matching command, ASCII payload. No XOR on UDP. Validate sender, length, index, command, response status, then payload. Unknown/failing replies remain unknown. Sequence wraps modulo 256.

Historical V4 polls M, R, Q every 5 seconds; I, T, C every 60 seconds. Its read-only allowlist is MRQTIC.

| Command | Data |
|---|---|
| M | Metric status: pressure, temperature, duty, system/mode/environment, both canister conditions and usage, alarm summary |
| E | US-unit variant of status |
| R | Active alarm/warning numbers, two decimal digits per code |
| Q | Quick status — first character's flags describe reluctance to pressurize and pumping toward antenna; then pressure in hundredths of psi |
| I | Firmware and serial identity (semicolon-separated) |
| T | Total accumulated compressor hours, decimal |
| C | Configuration: four pressure limits, units and system-size prefix |
| L | 22-position alarm/status flag string |
| 0 / 9 | Model/type/version identification (verify on firmware) |

Do not treat Q pumping as comprehensive compressor run state; regeneration purge may also involve compressor operation. T is a global cumulative counter, not a per-canister counter. Historical V4 uses 650 ms timeout; no raw outlet dew point is decoded.

### M payload (18 ASCII characters, zero-based offsets)

| Offset | Length | Field |
|---|---:|---|
| 0 | 3 | Pressure in mbar |
| 3 | 4 | Signed temperature in °C |
| 7 | 3 | Compressor duty percentage |
| 10 | 1 | System superstate code |
| 11 | 1 | Major mode code |
| 12 | 1 | Environment: N normal, C cold, H hot |
| 13 | 1 | Canister 1 condition |
| 14 | 1 | Canister 1 usage |
| 15 | 1 | Canister 2 condition |
| 16 | 1 | Canister 2 usage |
| 17 | 1 | Alarm active A, or - |

Condition: O dry/ready, F wet/full, U unknown, D dead/failed. Usage: I idle, U in use, R regenerating. These are discrete status codes, not actual desiccant moisture percentages.

C layout: Xaaabbbcccddd. X E/e indicates hundredths psi; M/m indicates mbar; lowercase indicates small-system setting. The four fields are low alarm, low target, high target, high alarm. Validate bounds and exact firmware format before parsing. Legacy S-A frame uses STX, address, command, data, ETX, XOR checksum; replies ACK/NAK; consult the manual before implementing.

### Alarm mapping
01 low pressure; 02 high pressure; 03 high duty; 04 high temperature; 05 low temperature; 06 unused; 07/08 canister 1 heating/cooling; 09/10 canister 2 heating/cooling; 11 unable to pressurize; 12 dew point; 13 reserved (verify revision); 14 communications; 15/16 canister thermistors; 17 ambient thermistor; 18 overpressure; 19 calibration memory; 20 pressure limits memory; 21 short cycling; 22 pump shutdown. Confirm alarm vs warning severity using actual manual revision. Unknown codes must not be silently discarded.

## What can and cannot be observed

**Available:** current pressure, enclosure/ambient temperature, compressor duty, total compressor hours, identity, mode, active alarms, pressure limits, discrete canister condition and usage, limited pumping indications.

**Not established as accessible:** numerical discharge dew point, actual canister water content, internal canister temperatures, heater current, regeneration stage timer, per-canister lifetime compressor hours or previous cycle/event history. Do not confuse native sensor existence with an exposed telemetry field.

The ETI has native pressure, moisture and temperature sensing and governs its own regeneration. The existing UI can log observed transitions and history going forward, but cannot reconstruct previously unobserved cycles or reliably predict exact remaining canister capacity.

## HTTP and SNMP control boundary

HTTP status/config/tools expose native settings and forced regeneration. Use official tools only on an isolated bench, follow ETI procedures, and check alternate canister readiness. Forced cycle duration is not a capacity test. Legacy command numbers 7 and 8 are standby/online; group/master-slave semantics matter. Other master/slave control commands are not generic pump overrides. Avoid command 5 (not a pure read). No write implementation is included here.

The ADH NETCOM MIB is available from the manufacturer. The published/mirrored older MIB uses enterprise root 1.3.6.1.4.1.32185.2; verify actual firmware, syntax, instance indices, access permissions and trap destination settings from the downloaded MIB and a read-only walk. Historical notes indicate status, pressure, duty, mode/conditions, temperature, alarms, hours and pressure limits; do not fabricate scalar instance suffixes or enumerations.

## References

- [Service manual (archived PDF)](../Manuals/ETI-Service-Manual.pdf)
- [NEMA installation guide](../Manuals/ETI-NEMA-Installation.pdf)
- [System schematic](../Manuals/ETI-System-Schematic.pdf)
- [NEMA datasheet](../Manuals/ETI-NEMA-Datasheet.pdf)
- [ETI manual 23526 Rev G, especially pp. 11, 30, 32, 58–62](https://networketi.com/wp-content/uploads/2020/12/Netcom-Model-ADH-Manual-Updated-12-04-2020.pdf)
- [Manufacturer software and MIB](https://www.networketi.com/software/)
- [ETI NETCOM FAQ](https://www.networketi.com/netcom-faqs-adh/)
