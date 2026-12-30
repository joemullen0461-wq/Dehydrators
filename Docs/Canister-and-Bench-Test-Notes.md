# Canister performance and bench-test notes

Decision recorded 2026-12-30: preserve this research; **the external smart test module is beyond current scope and will not be built**. No new hardware, automated acceptance process or sensor integration is authorized by this note. Scope clarification: the [read-only Pi test logger](../Software/Pi-Canister-Test/README.md) records existing ETI telemetry and is in scope.

## Physical operation
The compressor draws ambient air into the dryer and routes it through the active aluminium-oxide desiccant canister. Dry compressed air is delivered to the waveguide; the compressor cycles according to demand/pressure. The waveguide is not normally a return-air source. A bleed valve or leakage causes demand and permits air exchange. The alternate canister may be regenerating or idle/ready.

The controller measures outlet moisture and marks canisters wet using its native logic. ETI service documentation identifies a wet threshold equivalent to -25°F (about -31.7°C dew point). The published FAQ describes 30 minutes of accumulated compressor runtime with a saturated moisture sensor before declaring wet; confirm applicability to the actual firmware. Preventive regeneration can occur after 200 hours of service even without wet breakthrough. A regeneration is typically around eight hours, not a fixed guaranteed duration; heating, soak, purge and cooling are controlled internally. A completed observed cycle is not proof of restored capacity. High humidity and demand can cause the active canister to become wet before the alternate finishes regenerating.

ETI documentation recommends normal demand low enough for duty below 20%; high duty alarm factory default is commonly 50%. These are not verified compressor continuous-duty ratings. Increasing inlet moisture raises water load at the same flow; increasing outlet bleed raises compressor demand. These are separate variables. Do not deliberately run at 100% or bypass limits.

## Existing bench and measurement interpretation
Reported legacy bench: ETI outlet -> about 15 ft of tubing -> humidity-sensor module -> PC. The sensor assembly was reported to be leaky. Its exact plumbing, intentional vent/restriction, calibration, sample temperature, pressure and airflow are not verified. A leak may act as an uncontrolled test load; it is not evidence of a specific flow or stable duty. A sealed dead end can retain stagnant air. A wide-open outlet can prevent pressurization. Waveguide volume and leakage differ from a small bench tube.

Relative humidity is water vapor pressure relative to saturation at the sensor temperature, not a comparison with outside air or an estimate of desiccant water loading. Dew point is the temperature where the same vapor partial pressure reaches saturation; colder dew point indicates drier air. An older display that reports RH and a calculated dew point may derive the latter from RH and temperature; verify its sensor, voltage conversion and actual sample temperature. A temperature assumption can produce an inaccurate result. The ETI's binary wet condition is independent from a separate historical external probe.

Long tubing, permeable plastics, moisture adsorption/desorption, an uncharacterized leak, back diffusion, pressure and stagnant flow can all bias or delay low-dew-point readings. A pressure dew point and atmospheric dew point must be compared at the same reference pressure. Inspect and understand the existing bench before interpreting readings.

## Canister saturation — estimated only
The controller does not expose actual percentage water loading. A model would need measurements and repeatable calibration:

- Time in service is a coarse proxy, easily confounded by duty and preventive/forced switching.
- Compressor time attributable to each active canister is better but still affected by inlet conditions, airflow, purge and counter resolution.
- Inlet RH and temperature enable estimation of incoming water concentration.
- Integrated gas flow and inlet/outlet water concentrations on a common pressure/volume or dry-air-mass basis enable estimated net water uptake. Compare against measured usable capacity at the specified breakthrough criterion, not theoretical saturation.
- Never declare 0% saturation merely because regeneration completed; validate recovered capacity.
- An observed time margin (shortest valid service interval minus longest valid successful regeneration duration) is a descriptive estimate, not a guaranteed pass. Separate forced/periodic cycles, wet breakthrough, gaps/disconnects and failed/incomplete cycles.

## Deferred concept (NOT an implementation requirement)
Potential all-in-one detachable pneumatic bench module: pressure-rated metal quick-connect/manifold, independent humidity/dew-point probe and pressure measurement, airflow meter, adjustable controlled outlet bleed, independent pressure protection, electronics enclosure, and optional supervisory software. Use a defined load and verify safe operating range. A printed enclosure could house electronics; do not assume an FDM-printed chamber is pressure rated or a clean low-moisture sampling material. A dedicated inlet humidity-conditioning source was also discussed and is deferred. No CAD, BOM purchase, fabrication or control implementation is included.

SHT85 (I2C RH/temperature, typical ±1.5 percentage points RH) could be useful for inlet or rough outlet trends; it is not adequate to certify -31.7°C dew point at room temperature (roughly 1–2% RH, depending on reference convention). Its digital resolution is not accuracy. For a calibrated independent low-dew-point measurement, a suitable industrial transmitter with rated flow-through sample cell (e.g. Vaisala DMT143 with compatible sampling cell) could be considered in a future authorized scope. No purchase recommendation or device selection is committed.

The NEMA guide specifies the standard 1/8-inch NPT outlet with supplied 1/4- or 3/8-inch hose adapters; the actual modified coupling must be identified in person. The historical photos are not required to understand the concept and are not included in this public archive.

## References
- [ETI NETCOM FAQ — ADH](https://www.networketi.com/netcom-faqs-adh/)
- [ETI NETCOM FAQ — ADH-3COM / ADH-2ACOM (moisture and regeneration discussion; verify model applicability)](https://www.networketi.com/netcom-faqs-adh-3com-adh-2acom/)
- [ETI service manual](../Manuals/ETI-Service-Manual.pdf)
- [NEMA installation guide](../Manuals/ETI-NEMA-Installation.pdf)
- [Sensirion SHT85](https://sensirion.com/products/catalog/SHT85)
- [Vaisala DMT143](https://www.vaisala.com/en/products/instruments-sensors-and-other-measurement-devices/instruments-industrial-measurements/dmt143)
- [Vaisala compressed air dew point sampling note](https://www.vaisala.com/sites/default/files/documents/CompAir-Sampling-Cell-AppNote-B211229EN.pdf)
