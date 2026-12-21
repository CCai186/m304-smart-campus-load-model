# M3-04: teaching-building load, thermal and daylight simulation

Repository: <https://github.com/CCai186/m304-smart-campus-load-model>

This repository is the calculation record behind slides 6–7 of our Group 14 Engineering English project, *Smart Campus IoT Monitoring & Control*.

It simulates one teaching building for one assumed teaching day at one-minute resolution. A single-zone thermal model with a PID controller produces the temperature curves. A small daylight-and-cloud model produces the illuminance curves. An itemised bottom-up model produces the electricity demand for a fixed-speed manual baseline and an IoT-controlled case.

The inputs describe a synthetic hot day with an afternoon cloud band. They are not measurements from a real building, and the results are meant for coursework-level comparison, not as a design guarantee.

![Indoor and outdoor temperature over the teaching day](outputs/figures/temperature_and_light.png)

![Daylight, total illuminance and the LED supplement](outputs/figures/daylight_and_led.png)

![Manual and IoT building demand over 24 hours](outputs/figures/building_demand.png)

## Results for run M3-04

| Quantity | Result |
|---|---:|
| Outdoor temperature, 08:00–19:00 solved window | 25.55–35.30 °C, peak at 16:00 |
| Indoor temperature, 08:00–19:00 solved window | 25.27–25.93 °C; lowest at 19:00, highest at 13:01 |
| Indoor temperature shown in the 08:00–18:00 chart | 25.43–25.93 °C, displayed as 25.4–25.9 °C |
| Daylight | peak 587.2 lux around 12:17; afternoon cloud minimum 273.6 lux around 14:18 |
| LED supplement | 0–274.9 lux between 08:00 and 18:00; 126.4 lux at the cloud minimum |
| Manual peak demand | 202.00 kW at 15:30 |
| IoT peak demand | 159.73 kW at 14:24 |
| Peak difference between the two daily maxima | 42.27 kW, or 20.93% |
| Daily electricity, manual → IoT | 2,759.42 → 2,010.46 kWh |
| Daily saving | 748.95 kWh, or 27.14% |

The two peaks occur at different times: the comparison is between each curve's own daily maximum, not a before/after reading at one instant. Hourly averaging gives different, smoother peak values (201.77 and 157.62 kW); those are a separate cross-check and are not used for the headline percentages.

Daily electricity by end use:

| End use | Manual, kWh | IoT, kWh | Saved, kWh |
|---|---:|---:|---:|
| HVAC | 696.0 | 401.3 | 294.7 |
| Lighting | 528.0 | 73.7 | 454.3 |
| Plug load | 479.5 | 479.5 | 0 |
| Other/base | 1055.9 | 1055.9 | 0 |
| **Total** | **2759.4** | **2010.5** | **749.0** |

The last row is computed from the unrounded power series. Component rows are rounded to 0.1 kWh and may not add exactly to the unrounded total.

## How the data are generated

Time `t` is local clock time in decimal hours. The simulation step is one minute. Loads, weather, daylight and LED logic cover 00:00–24:00. The thermal ODE and PID controller are solved only over the occupied period, 08:00–19:00.

### Weather, daylight and LED control

Outdoor temperature is a sinusoid with mean 28.8 °C, amplitude 6.5 °C and maximum at 16:00:

```text
Tout(t) = 28.8 + 6.5 cos(2π (t - 16) / 24)
```

Clear-sky daylight is a half-sine over sunrise 05:30 to sunset 19:30, with peak 590 lux and exponent 1.4. A Gaussian cloud band centred at 14.25 h removes up to 48% of that daylight:

```text
Dclear(t) = 590 [sin(π (t - 5.5) / 14)]^1.4
ccloud(t) = 1 - 0.48 exp(-0.5 ((t - 14.25) / 0.62)^2)
D(t) = Dclear(t) ccloud(t)
```

The LED supplement targets 400 lux: `LED(t) = clip(400 - D(t), 0, 400)`. Total illuminance is therefore `max(D(t), 400)`. The luminaire bank draws 44 kW at full output. In the IoT case its power is scaled by the LED fraction and the occupancy share, which represents occupancy zoning.

### Thermal zone and PID loop

The room is one lumped thermal zone with effective capacitance `C = 12 kWh/K` and conductance `UA = 0.85 kW/K`. Heat gains are envelope transfer, solar gain, a constant base gain and an occupied gain:

```text
C dTin/dt = UA (Tout - Tin) + Qsolar + Qbase + Qocc - qHVAC
Qsolar = 5.0 (D / 590)^1.1  kW
```

`Qbase = 0.8 kW`; `Qocc = 1.2 kW` during the occupied teaching window. A PID controller on the error `e = Tin - 25 °C` commands cooling:

```text
qHVAC = clip(Kp e + Ki ∫e dt + Kd de/dt, -8, +30)  kW thermal
Kp = 8 kW/K, Ki = 1.5 kW/(K h), Kd = 0.8 kW h/K
```

The integral is clamped at ±6 K h. The loop uses forward-Euler steps of one minute and starts at 25.6 °C at 08:00. Positive command is cooling; negative command would be heating. Observed command stays positive in this run.

### Electricity demand

Both cases share the same occupancy-driven plug load and other/base load. The occupancy fraction `O(t)` is a PCHIP curve through assumed anchors from 0 at night to 1 at 15:30; all anchors are listed in [`outputs/parameters.json`](outputs/parameters.json).

```text
Pplug(t)  = 50 O(t)               kW
Pother(t) = 40 + 10 O(t)          kW
```

**Manual baseline.** A fixed-speed chiller plus air-handling fan draws 58 kW and full lighting draws 44 kW. Both follow a smooth on/off availability gate: on from 07:00 to 07:30, full until 19:00, off by 19:30. This is a fixed schedule, not an occupancy-based controller.

**IoT control.** Cooling power comes from the PID cooling command scaled to 16 equivalent zones and converted to electricity with an outdoor-temperature-dependent COP:

```text
COP(Tout) = 5.0 - 0.055 (Tout - 24)
PHVAC,iot(t) = 16 max(qHVAC(t), 0) / COP(Tout) gcool(t)
```

`gcool` ramps on from 07:45 to 08:15, runs at full availability and ramps off from 18:00 to 18:30. LED power is `44 fLED(t) O(t)` where `fLED = clip((400 - D)/400, 0, 1)`; i.e. daylight dimming and zoning by occupancy. Plug and other loads are unchanged. Daily electricity is the trapezoidal integral of total power over the 1,441 one-minute samples.

`Avoided_demand_kW` in the CSV is simply `Manual_total_kW - IoT_total_kW`. It can be slightly negative around 06:00 and 20:00–21:00, when small occupancy-driven LED lighting remains in the IoT case while the scheduled manual plant is off. This is a result of the two control rules, not a sign error. Net daily electricity is still lower.

The complete parameter register, including all 18 occupancy anchors, is in [`outputs/parameters.json`](outputs/parameters.json). A more detailed data dictionary is in [`docs/data_dictionary.md`](docs/data_dictionary.md).

## Run it

Python 3.11 or newer is required. The published outputs were generated with Python 3.12.14, NumPy 2.3.5 and Pillow 12.3.0. There is no randomness; repeated runs return the same data tables.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m m304
```

The command takes about two seconds here. It rewrites the CSV/JSON outputs and the three PNG figures in [`outputs/`](outputs). Use `python -m m304 --no-figures` if only the numbers are needed. `python -m m304 --output-dir path/to/folder` writes elsewhere. An editable install (`pip install -e .`) is optional but not needed for the command above.

To redraw only the figures, call `charts.render_all()` from Python. The renderer reads the model arrays directly; it does not trace or digitise the PNGs or slides. The figures in the repository were rendered with Arial at 300 dpi. If Arial is absent on another machine, the renderer checks common Liberation Sans and DejaVu Sans locations before using Pillow's built-in font. Those fallbacks can change glyph widths and therefore exact pixel output, but never the numerical data.

## What is written

| File | Contents |
|---|---|
| `outputs/metrics.json` | Headline results used on the slides, rounded for presentation, plus component energy figures |
| `outputs/parameters.json` | Every constant, sampled weather/control parameter and occupancy anchor |
| `outputs/full_day_1min.csv` | 1,441 rows × 18 columns. Outdoor state, daylight, LED command, occupancy, both demand totals, each demand component, COP and avoided demand |
| `outputs/hourly_summary.csv` | 24 rows. Clock-hour mean power, energy and readings at each hour |
| `outputs/teaching_window_1min.csv` | 601 rows for 08:00–18:00: outdoor/indoor temperature, PID command, daylight, LED and total illuminance |
| `outputs/figures/temperature_and_light.png` | Temperature panel: outdoor (dashed orange) and indoor (solid blue) with 24–26 °C comfort band |
| `outputs/figures/daylight_and_led.png` | Daylight and controlled total illuminance; green fill is LED supplement |
| `outputs/figures/building_demand.png` | Manual and IoT total demand for 24 hours, with peak and noon-trough markers |

Indoor temperature and PID command are reported only inside the solved thermal window, 08:00–19:00. They are blank outside it in the full-day CSV and `metrics.json` reports the full-window range. The slide-facing range 25.4–25.9 °C refers to the 08:00–18:00 plot. `teaching_window_1min.csv` is the data behind the temperature/light slides; `full_day_1min.csv` is the load data behind slide 7.

## Check it

```bash
python -m unittest discover -s tests -v
```

Six tests cover the thermal, daylight/LED and load regressions, heat/power energy conservation, the reporting window and a clean export with all three figures. They run in about two seconds. The three PNGs in this checkout are byte-for-byte the images embedded in the M3-04 slide deck before any slide-level rescaling.

## Repository layout

```text
m304/
  model.py          equations, parameters, simulation and exports
  charts.py         Pillow renderer for the three plots
  __main__.py       command-line entry point
tests/test_model.py regression and export tests
outputs/            generated data, metrics, parameters and figures
docs/data_dictionary.md
requirements.txt
pyproject.toml
```

## Limits

- The weather, cloud, occupancy and equipment values are assumed inputs for an illustrative teaching day. They are not metered data and nothing here is fitted to a measured building.
- The thermal model is a single lumped zone with constant effective capacitance/conductance. It omits humidity, latent cooling, solar geometry, thermal bridges, zoning of the air side and comfort indices beyond air temperature.
- The manual case is a stylised fixed-speed, fixed-schedule reference, not a measured baseline. Savings are relative to that assumption. Both cases use the same lamp-bank rating; the IoT case does not assume a lamp retrofit.
- The load model stops at the building meter. It has no PV generation, battery dispatch, tariffs, demand charges, maintenance cost or life-cycle analysis. Those are separate downstream extensions.
- Indoor temperature and PID output outside 08:00–19:00 are undefined in this run and are deliberately left blank rather than extrapolated.

The presentation, Word report and hand-off workbook are separate course deliverables and are not rebuilt by this repository. This repository reproduces the source data and the three embedded chart images.
