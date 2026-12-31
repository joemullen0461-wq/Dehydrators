# EWJ MAX187 humidity sensor bench tester

**2026-12-31 — standalone, read-only retrofit; Raspberry Pi 4B.**

The existing three-wire analog humidity probe and MAX187BCPA ADC were retained. The original PC parallel port is replaced by Pi GPIO bit-banging. The user reported that the compact Pi Connect / HDMI test utility worked correctly on the real Pi. This is not a calibrated humidity instrument or a pneumatic control/acceptance system.

## Hardware

- [EasyEDA Standard schematic project](Hardware/EWJ_MAX187_Pi_Schematic.json)
- [Raw EasyEDA Standard single-sheet source](Hardware/EWJ_MAX187_Pi_Sheet.json)
- [Schematic preview](Hardware/EWJ_MAX187_Pi_Preview.svg)
- [Pin-to-net manifest](Hardware/EWJ_MAX187_Pin_Nets.json)
- [Reproducible schematic generator](Hardware/generate_schematic.py)

Open the project JSON in EasyEDA **Standard**. If the editor expects sheet source, use the single-sheet JSON instead. Symbols are embedded editable schematic primitives; the drawing is schematic-only, not a footprint-linked PCB project. The generator checks 27 pin connections across nine named nets and both JSON files parse. The SVG preview was rendered and inspected; import/ERC in EasyEDA itself has not yet been run.

### As wired

| Wire | DB25 | MAX187 | Pi BCM GPIO | Pi physical pin |
|---|---:|---|---|---:|
| Blue | 2 | Pin 7 CS (active low) | 8 | 24 |
| White/Blue | 3 | Pin 8 SCLK | 11 | 23 |
| Brown | 12 | Pin 6 DOUT through divider | 9 | 21 |
| White/Orange | 16 | Pin 5 GND | Ground | 6 |
| Orange | 17 | Pin 1 VDD | +5 V supply | 2 |

Pins 16 and 17 on this custom connector are repurposed, not standard LPT power. **Never plug the modified connector into the original PC parallel port.** Disconnect power before changing wiring and ensure the old serial-port power source does not backfeed the Pi. Verify supply polarity, shared ground, measured DOUT high level, and resistor values before connecting another Pi.

The MAX187 is a 5 V ADC; the Pi control outputs are 3.3 V and compatible with its CS and SCLK input thresholds. DOUT is 5 V logic and must be level-shifted. The documented nominal resistor divider is R1 = 10 kΩ (ADC DOUT to DB25 pin 12) and R2 = 15 kΩ (pin 12 to ground), about 3.0 V at a 5.0 V input. The user confirmed the retrofitted circuit worked, but the actual resistor measurements were not provided; the values in the drawing are the recommended nominal values. For this slow bit-banged clock, the divider is suitable if measured logic levels and signal integrity are valid.

### Original-board details not yet verified

- Three-wire sensor model, supply voltage/routing and exact lead mapping remain unidentified. The sensor supply is deliberately shown as an unresolved net; do not use the schematic as authority to connect it to 5 V.
- SHDN tied high and the 4.7 µF capacitor on REF are inferred from the MAX187 internal-reference circuit and the original observed capacitor marking, not a complete trace of the original perfboard. Verify these and the actual reference voltage.
- Existing filtering, regulation and other original analog components are not fully traced.
- The fitting's pressure rating and sealing are not established; do not modify a pressurized assembly.

MAX187 pinout and electrical characteristics: [Analog Devices datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/max187-max189.pdf). Native schematic format: [EasyEDA Standard file format](https://docs.easyeda.com/en/DocumentFormat/EasyEDA-Format-Standard/).

## Software

- `EWJ_MAX187_Test.py`: the exact compact utility embedded in the working installer. Localhost-only HTTP UI with live nominal voltage, ADC counts, binary, framing diagnostics, 60-second graph, and last ~10 minutes of samples as CSV.
- `EWJ_MAX187_PiConnect_Install.sh`: paste-ready installer. Copies the compact utility into `~/ewj-max187`, installs GPIO dependencies when needed, launches on port 8787 and opens a separate Chromium profile on Wayland HDMI.
- `EWJ_MAX187_Test_Extended.py`: earlier extended dashboard with configurable reference, sample rate, time window, pause view, CSV, demo and driver self-test. Tested using simulated ADC data; not independently confirmed on the real Pi. By default it listens on all interfaces; pass `--host 127.0.0.1` to keep it local.

### Run on Raspberry Pi OS

In the repo directory on the Pi, with the wiring checked and the desktop logged in:

```bash
bash EWJ_MAX187_PiConnect_Install.sh
```

Or manually:

```bash
sudo apt install -y python3-gpiozero python3-lgpio
python3 EWJ_MAX187_Test.py
```

Open `http://127.0.0.1:8787` on the Pi. Only one acquisition program should own GPIO 8, 9 and 11. The software controls these pins directly; do not enable hardware SPI or 1-Wire solely for this tester. If another device or driver already owns these pins, resolve the conflict before running.

### Conversion framing

CS falling initiates conversion. DOUT high signals end of conversion. The program reads a 16-clock SPI mode 0 frame with one leading high bit, 12 ADC data bits (MSB first), and three zero padding bits. Count = (frame >> 3) & 0xFFF. At the nominal 4.096 V reference, voltage = count × 0.001 V. The compact tester uses a 100 ms inter-sample delay plus read overhead; it is intended for slow bench acquisition, not 75 kSPS operation.

## Calibration next step

Capture pairs of raw ADC counts/voltage and independently established RH or dew point, plus temperature and pressure if applicable. Verify the actual reference and determine the old instrument's reported quantity and calibration function. Do not label raw voltage as humidity or derive acceptance limits before calibration against appropriate reference measurements.

## Verification

```bash
python3 EWJ_MAX187_Test_Extended.py --self-test
python3 Hardware/generate_schematic.py
bash -n EWJ_MAX187_PiConnect_Install.sh
```

The previous simulated driver and HTTP tests passed. The user confirmed the compact UI works on their Pi; no independent physical sensor calibration has been performed.

## Main dashboard integration

The Pi canister dashboard now reads this utility's local HTTP API (port 8787). Keep this acquisition process running; no second GPIO owner is needed. See [the main logger's external humidity integration and provisional calibration notes](../Pi-Canister-Test/README.md#external-max187-humidity-integration-2026-12-31).
