ETI Dehydrator Monitor V4 - Ethernet
Windows PowerShell 5.1 / WPF; no extra packages.
Close V3 before opening V4. Run Launch.cmd or Start-Monitor.ps1 in STA.
Default: 192.168.52.9, UDP 52091. PC must have an unused 192.168.52.x address /24 on the isolated bench network. No automatic network changes.
Poll M, R, Q every 5 s; I, T, C every 60 s. UDP replies matched to command and index; no guessed readings. Metric pressure in mbar, enclosure temperature in Celsius, duty in percent. Quick status bit reports pressurizing, not all compressor operation (purge may run compressor). Optional requests have 650 ms timeout; UI may briefly pause on network failures.
ETI Tools opens device HTTP page; select Tools / Force Canister to Regenerate. No direct write commands, no automatic regeneration. On isolated bench only, confirm alternate canister ready and follow ETI procedures. Do not force both or use on a live system. Forced service intervals are not evidence of saturation capacity.
HIST: choose Ethernet or Previous COM4. Both use the existing V2/V3 archive in %LOCALAPPDATA%\ETI-Dehydrator-Monitor\V2\Default. Cycle timing statistics for live view use current IP only; previous COM4 separately visible. Use -UnitId UNIQUE for a different physical dehydrator to avoid mixing data if same IP reused. History is observed by software, not downloadable prior events. The controller's lifetime hours are queried and logged. No numerical dew point or canister temperature in documented M protocol; external probe not integrated.
Run: powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File .\Start-Monitor.ps1
Demo: powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File .\Start-Monitor.ps1 -Demo
Decoder checks: powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Test-Decoder.ps1
Source: ETI ADH NETCOM 23526 Rev G, pages 30, 32, 58-61.
https://networketi.com/wp-content/uploads/2020/12/Netcom-Model-ADH-Manual-Updated-12-04-2020.pdf
Validation in build environment: XML and ZIP checked; PowerShell/WPF and physical device not executed.
