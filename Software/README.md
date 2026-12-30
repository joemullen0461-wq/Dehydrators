# Historical Windows monitor archive

Original ZIP packages retained unmodified. Extract one version into a separate writable folder and launch `Launch.cmd` or, from that folder in Windows PowerShell 5.1:

```powershell
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File .\Start-Monitor.ps1
```

Only execute software after reviewing it. Close any other serial terminal before opening COM4.

| Version | Scope |
|---|---|
| [V1](Archive/ETI-Dehydrator-Monitor-V1.zip) | ASCII serial read-only monitor, raw logs and graph |
| [V2](Archive/ETI-Dehydrator-Monitor-V2.zip) | UI fit, Celsius, canister cycle tracking and continuity-aware history |
| [V3](Archive/ETI-Dehydrator-Monitor-V3.zip) | Historical graphs and optional read-only controller UDP snapshots |
| [V4](Archive/ETI-Dehydrator-Monitor-V4.zip) | Ethernet UDP-first read-only monitoring, previous COM4 archives, links to native HTTP tools |

[V4 source](V4/) is reproducibly extracted from the original package. The ZIP is authoritative, including original file bytes and README. All four ZIPs were recovered and passed CRC verification. No new application changes or execution against Windows or ETI hardware were made for this archive.

V4 uses 192.168.52.9/UDP 52091 by default; an unused address on the local isolated /24 subnet is required. It does not change network configuration. For prior serial versions, verify COM4, ASCII terminal, 9600 7E1 (or the configured speed). Demo mode is available. Use separate identifiers for different physical units; archive directories are documented inside the packages.

## SHA-256 (original files)

```text
b6e294dc0531ebd04732a11091b37d4fbe9c36825c745f690e6efcc6723d1a67  ETI-Dehydrator-Monitor-V1.zip
b786b07bc47b0b1c4652b953d91309da9fe53e04f182381d6b6f2acfee19f430  ETI-Dehydrator-Monitor-V2.zip
1666d1f6d76b2592a6f6111c18d138b762885d22518de4f133cc09d9174d27dc  ETI-Dehydrator-Monitor-V3.zip
7c2942269d01baf6f62b5fc617199d8be94b81f0a69eb468d50b98a2c18b3276  ETI-Dehydrator-Monitor-V4.zip
```

The proposed independent sensor/load module is out of scope. This directory is an archive rather than a commitment to build more software or hardware.
