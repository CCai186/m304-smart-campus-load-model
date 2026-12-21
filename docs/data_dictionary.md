# Data dictionary

All times are local clock hours written as decimal hours: `8.25` is 08:15 and `14.4` is 14:24. Values in the CSV files are rounded for display at the stated precision. `metrics.json` is also rounded for presentation. Calculations in the code, including the trapezoidal integrals and percentages, use the unrounded arrays.

## `outputs/full_day_1min.csv`

1,441 rows: `t = 0, 1/60, ..., 24` hours. UTF-8 with BOM for spreadsheet compatibility.

| Column | Unit | Meaning |
|---|---|---|
| `Time_h` | h | Decimal local time |
| `Outdoor_temp_C` | °C | Outdoor weather input |
| `Indoor_temp_C` | °C | Simulated zone temperature; present only for 08:00–19:00 inclusive, blank otherwise |
| `PID_cooling_command_kW_th` | kW thermal | PID output; positive = cooling, negative would be heating; same reporting window as indoor temperature |
| `Daylight_lux` | lux | Daylight reaching the zone after cloud attenuation |
| `LED_output_lux` | lux | Supplemental illuminance from the LED control rule, `clip(400 - Daylight, 0, 400)`, before occupancy zoning. It equals 400 at night; this is the available command, not night-time consumption |
| `Total_illuminance_lux` | lux | `Daylight_lux + LED_output_lux`, equal to `max(Daylight_lux, 400)` |
| `Occupancy_fraction` | fraction | `O(t)` from 0 to 1, PCHIP interpolation of the published anchors |
| `Manual_total_kW` | kW electrical | Manual-case total building demand; chart series on slide 7 |
| `IoT_total_kW` | kW electrical | IoT-case total building demand before PV or battery; chart series on slide 7 |
| `Manual_HVAC_kW` | kW electrical | Fixed-speed chiller and fan power, 58 kW times the manual gate |
| `Manual_lighting_kW` | kW electrical | Manual lighting, 44 kW times the manual gate |
| `IoT_HVAC_kW` | kW electrical | Variable cooling power: 16 equivalent zones × positive PID thermal output ÷ COP × cooling gate |
| `IoT_lighting_kW` | kW electrical | Zoned, daylight-dimmed LED power; already includes occupancy, do not multiply by `Occupancy_fraction` again |
| `Plug_load_kW` | kW electrical | `50 O(t)`; identical in both cases |
| `Other_load_kW` | kW electrical | `40 + 10 O(t)`; identical in both cases |
| `COP` | – | `5.0 - 0.055 (Outdoor_temp_C - 24)` |
| `Avoided_demand_kW` | kW electrical | `Manual_total_kW - IoT_total_kW`. Integrated over the day, this equals 748.95 kWh of electricity saved |

For either case, total power is the sum of its HVAC, lighting, plug and other components. Daily energy is `∫P dt` by the trapezoidal rule. With a uniform one-minute grid this is equivalent to

```text
E [kWh] = (sum(interior samples) + 0.5 × first + 0.5 × last) / 60
```

`Avoided_demand_kW` is negative in a few off-peak minutes. This happens when the IoT case retains a little occupancy-linked LED power while the fixed manual schedule has already shut everything down. It is expected and does not reverse the positive daily saving.

## `outputs/hourly_summary.csv`

24 rows, one for each clock hour starting at `Hour_start`.

| Column | Unit | Meaning |
|---|---|---|
| `Hour_start` | h | 0 to 23, start of the clock hour |
| `Manual_hourly_avg_kW` | kW | Mean of manual total power over `[h:00, (h+1):00]`, using all 61 one-minute endpoints |
| `IoT_hourly_avg_kW` | kW | Same for IoT total power |
| `Avoided_demand_kW` | kW | Difference of the two hourly means; can be negative off-peak |
| `Manual_energy_kWh` | kWh | Energy in the hour; numerically equal to the one-hour mean |
| `IoT_energy_kWh` | kWh | Energy in the hour; numerically equal to the one-hour mean |
| `Outdoor_temp_C` | °C | Weather value sampled at the integer hour |
| `Indoor_temp_C_at_hour` | °C | Indoor value at the hour for h = 08…19; blank for earlier and later hours |
| `Daylight_lux_at_hour` | lux | Daylight sampled at the integer hour |
| `LED_output_lux_at_hour` | lux | LED command sampled at the integer hour |

The hourly series is a re-sampling aid. `metrics.json` separates hourly-average peaks from the one-minute headline peaks.

## `outputs/teaching_window_1min.csv`

601 rows from 08:00 through 18:00 inclusive, the data behind the slide 6 plots.

| Column | Unit | Meaning |
|---|---|---|
| `Time_h` | h | Decimal local time |
| `Outdoor_temp_C` | °C | Outdoor weather input |
| `Indoor_temp_C` | °C | Simulated zone temperature |
| `PID_cooling_command_kW_th` | kW thermal | PID cooling command |
| `Daylight_lux` | lux | Daylight after cloud attenuation |
| `LED_output_lux` | lux | LED supplement |
| `Total_illuminance_lux` | lux | Daylight plus LED supplement |

## `outputs/metrics.json`

Keys follow the structure of the model.

- `weather`: min/max outdoor temperature and their clock hours inside the 08:00–19:00 thermal window. The weather formula itself ranges 22.3–35.3 °C over the full day.
- `thermal`: indoor extrema and times, temperature span, maximum positive cooling command and its time, and ∫positive cooling command over the solved window.
- `lighting`: daylight peak and afternoon cloud minimum with times, minimum/maximum LED command and peak total illuminance between 08:00 and 18:00.
- `loads`: peak demand and time for each case, difference and percentage, integrated daily energies and percentage saving, hourly-average peak alternatives, night power, and energy by end use for both cases.

Peak demand is `max(P)`. Peak reduction is `(max(Pmanual) - max(PIoT)) / max(Pmanual)`. Energy saving is `(Emanual - EIoT) / Emanual`.

## `outputs/parameters.json`

`thermal_plant` contains the 13 scalar fields of the `ThermalPlant` dataclass: `C`, `UA`, `solar_peak_kw`, `base_gain_kw`, `occupied_gain_kw`, `setpoint_c`, `Kp`, `Ki`, `Kd`, `initial_c`, `output_min_kw`, `output_max_kw`, `solar_exponent`.

`constants` contains the scalar radiation, cloud, LED, equipment and schedule parameters plus `occupancy_anchors`, a list of `[hour, fraction]` pairs in increasing time order. Names match the variables in `m304/model.py`.
