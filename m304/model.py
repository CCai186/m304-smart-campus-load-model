"""M3-04: one-minute thermal, daylight and electricity model for one teaching day.

The plant is a single-zone reduced-order RC network controlled by a PID loop.
Lighting is a 400-lux daylight-following LED model. Electricity demand is built
bottom-up for a fixed-speed manual baseline and an IoT-controlled case.
All inputs and outputs in this file belong to run M3-04.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import csv
import json

import numpy as np


def pchip_slopes(x, y):
    """Shape-preserving cubic slopes (Fritsch-Carlson / PCHIP)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    h = np.diff(x)
    delta = np.diff(y) / h
    d = np.zeros_like(y)
    for k in range(1, len(x) - 1):
        if delta[k - 1] * delta[k] > 0:
            w1 = 2 * h[k] + h[k - 1]
            w2 = h[k] + 2 * h[k - 1]
            d[k] = (w1 + w2) / (w1 / delta[k - 1] + w2 / delta[k])
    d[0] = ((2 * h[0] + h[1]) * delta[0] - h[0] * delta[1]) / (h[0] + h[1])
    if np.sign(d[0]) != np.sign(delta[0]):
        d[0] = 0
    elif np.sign(delta[0]) != np.sign(delta[1]) and abs(d[0]) > 3 * abs(delta[0]):
        d[0] = 3 * delta[0]
    d[-1] = ((2 * h[-1] + h[-2]) * delta[-1] - h[-1] * delta[-2]) / (h[-1] + h[-2])
    if np.sign(d[-1]) != np.sign(delta[-1]):
        d[-1] = 0
    elif np.sign(delta[-1]) != np.sign(delta[-2]) and abs(d[-1]) > 3 * abs(delta[-1]):
        d[-1] = 3 * delta[-1]
    return d


def pchip_eval(x, y, xx):
    """Evaluate a PCHIP interpolant at ``xx``."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    d = pchip_slopes(x, y)
    xx = np.asarray(xx, dtype=float)
    idx = np.clip(np.searchsorted(x, xx, side="right") - 1, 0, len(x) - 2)
    h = x[idx + 1] - x[idx]
    t = (xx - x[idx]) / h
    h00 = 2 * t**3 - 3 * t**2 + 1
    h10 = t**3 - 2 * t**2 + t
    h01 = -2 * t**3 + 3 * t**2
    h11 = t**3 - t**2
    return h00 * y[idx] + h10 * h * d[idx] + h01 * y[idx + 1] + h11 * h * d[idx + 1]


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = ROOT / "outputs"

# Time grid: local clock hours as decimal hours from midnight.
DT_MIN = 1.0
TT = np.linspace(0.0, 24.0, 24 * 60 + 1)             # full day, 1-minute steps
T_TEACH = TT[(TT >= 8.0 - 1e-9) & (TT <= 19.0 + 1e-9)]


# Weather, daylight and LED supplement.
OUTDOOR_MEAN_C = 28.8
OUTDOOR_AMPLITUDE_C = 6.5
OUTDOOR_PEAK_TIME_H = 16.0

DAYLIGHT_REFERENCE_LUX = 590.0   # clear-sky peak at the classroom sensor
SUNRISE_H, SUNSET_H = 5.5, 19.5
DAYLIGHT_SHAPE_EXP = 1.4
CLOUD_CENTER_H = 14.25
CLOUD_SIGMA_H = 0.62
CLOUD_ATTENUATION = 0.48         # maximum fractional reduction of daylight

LIGHT_TARGET_LUX = 400.0


def outdoor_temperature(t):
    t = np.asarray(t, float)
    return OUTDOOR_MEAN_C + OUTDOOR_AMPLITUDE_C * np.cos(2 * np.pi * (t - OUTDOOR_PEAK_TIME_H) / 24.0)


def cloud_transmittance(t):
    t = np.asarray(t, float)
    return 1.0 - CLOUD_ATTENUATION * np.exp(-0.5 * ((t - CLOUD_CENTER_H) / CLOUD_SIGMA_H) ** 2)


def daylight_lux(t):
    t = np.asarray(t, float)
    phase = np.clip((t - SUNRISE_H) / (SUNSET_H - SUNRISE_H), 0.0, 1.0)
    clear = DAYLIGHT_REFERENCE_LUX * np.clip(np.sin(np.pi * phase), 0.0, None) ** DAYLIGHT_SHAPE_EXP
    return clear * cloud_transmittance(t)


def light_model(t=TT):
    d = daylight_lux(t)
    led_cmd = np.maximum(0.0, LIGHT_TARGET_LUX - d)
    # Saturation guard at the rated output; never active above 400 lx because LED=0 there.
    led = np.clip(led_cmd, 0.0, LIGHT_TARGET_LUX)
    return {"time_h": t, "daylight_lux": d, "led_output_lux": led, "total_lux": d + led}


# Closed-loop thermal model, solved over the occupied period 08:00-19:00.
@dataclass
class ThermalPlant:
    C: float = 12.0               # effective thermal capacitance, kWh/K
    UA: float = 0.85              # envelope conductance, kW/K
    solar_peak_kw: float = 5.0    # solar gain at clear-sky daylight peak, kW
    base_gain_kw: float = 0.8     # always-on internal gain, kW
    occupied_gain_kw: float = 1.2 # extra gain while occupied, kW
    setpoint_c: float = 25.0
    Kp: float = 8.0               # kW/K
    Ki: float = 1.5               # kW/(K h)
    Kd: float = 0.8               # kW h/K
    initial_c: float = 25.6
    output_min_kw: float = -8.0   # heating allowed; negative command
    output_max_kw: float = 30.0   # rated cooling output, thermal kW
    solar_exponent: float = 1.1


PLANT = ThermalPlant()


def simulate_thermal(plant: ThermalPlant = PLANT, t=T_TEACH):
    t = np.asarray(t, float)
    dt_h = DT_MIN / 60.0
    tout = outdoor_temperature(t)
    day = daylight_lux(t)
    n = len(t)
    tin = np.zeros(n)
    tin[0] = plant.initial_c
    integral = 0.0
    prev_e = tin[0] - plant.setpoint_c
    q_cmd = np.zeros(n)
    q_gain = np.zeros(n)
    for k in range(n):
        gain = (
            plant.UA * (tout[k] - tin[k])
            + plant.solar_peak_kw * (day[k] / DAYLIGHT_REFERENCE_LUX) ** plant.solar_exponent
            + plant.base_gain_kw
            + plant.occupied_gain_kw
        )
        q_gain[k] = gain
        err = tin[k] - plant.setpoint_c
        integral = float(np.clip(integral + err * dt_h, -6.0, 6.0))
        derivative = (err - prev_e) / dt_h
        q = plant.Kp * err + plant.Ki * integral + plant.Kd * derivative
        q_cmd[k] = float(np.clip(q, plant.output_min_kw, plant.output_max_kw))
        if k < n - 1:
            tin[k + 1] = tin[k] + dt_h * (gain - q_cmd[k]) / plant.C
            prev_e = err
    return {"time_h": t, "outdoor_c": tout, "indoor_c": tin, "q_command_kw": q_cmd, "q_gain_kw": q_gain}


# Full-day electricity model: equipment, schedules and controllers.
# Occupancy / activity fraction O(t), a design schedule for a teaching day.
OCCUPANCY_ANCHORS = [
    (0.0, 0.00), (6.5, 0.00), (7.0, 0.08), (7.5, 0.30), (8.0, 0.72),
    (9.0, 0.92), (11.5, 0.97), (12.0, 0.68), (13.0, 0.72), (14.0, 0.93),
    (15.5, 1.00), (17.0, 0.90), (18.0, 0.62), (18.5, 0.22), (19.0, 0.08),
    (21.0, 0.02), (22.0, 0.00), (24.0, 0.00),
]

# Shared building loads.
P_OTHER_BASE_KW = 40.0        # ICT/security/lifts/base ventilation, always on
P_OTHER_VAR_KW = 10.0         # occupancy-dependent auxiliaries at O=1
P_PLUG_PEAK_KW = 50.0         # computers/AV/plug loads at O=1
P_LIGHT_RATED_KW = 44.0       # LED lighting bank at full 400-lux output

# IoT plant / controllers.
N_EQUIV_ZONES = 16            # equivalent classrooms served by the central plant
COP_INTERCEPT = 5.0
COP_TEMPERATURE_SLOPE = 0.055 # COP = 5.0 - 0.055*(Tout-24)

# Manual baseline.
P_HVAC_MANUAL_KW = 58.0       # fixed-speed compressor + AHU electrical input
MANUAL_PLANT_ON_H, MANUAL_PLANT_FULL_H = 7.0, 7.5
MANUAL_PLANT_START_OFF_H, MANUAL_PLANT_OFF_H = 19.0, 19.5


def smooth_gate(t, rise_start, rise_end, fall_start, fall_end):
    """Raised-cosine availability gate; integral over ramps = half ramp length."""
    t = np.asarray(t, float)
    up = np.clip((t - rise_start) / (rise_end - rise_start), 0.0, 1.0)
    down = np.clip((fall_end - t) / (fall_end - fall_start), 0.0, 1.0)
    a = np.minimum(up, down)
    return a * a * (3.0 - 2.0 * a)


def simulate_loads(thermal=None, light=None):
    if light is None:
        light = light_model(TT)
    if thermal is None:
        thermal = simulate_thermal()
    occ = pchip_eval(*zip(*OCCUPANCY_ANCHORS), TT)
    tout = outdoor_temperature(TT)
    plug = P_PLUG_PEAK_KW * occ
    other = P_OTHER_BASE_KW + P_OTHER_VAR_KW * occ

    # ---- IoT-controlled case
    # HVAC electricity is driven by the PID cooling command, ramped down with the
    # classroom occupancy clear-out from 18:00 to 18:30.
    cool_gate = smooth_gate(TT, 7.75, 8.15, 18.0, 18.5)
    q_teach = np.maximum(thermal["q_command_kw"], 0.0)
    q_full = np.interp(TT, thermal["time_h"], q_teach, left=0.0, right=0.0) * cool_gate
    cop = COP_INTERCEPT - COP_TEMPERATURE_SLOPE * (tout - 24.0)
    hvac_iot = N_EQUIV_ZONES * q_full / cop
    # Zoned LED lighting: daylight dimming fraction times local occupancy share.
    led_frac = np.clip((LIGHT_TARGET_LUX - light["daylight_lux"]) / LIGHT_TARGET_LUX, 0.0, 1.0)
    light_iot = P_LIGHT_RATED_KW * led_frac * occ
    iot_total = hvac_iot + light_iot + plug + other
    iot = {"time_h": TT, "hvac_kw": hvac_iot, "lighting_kw": light_iot, "plug_kw": plug, "other_kw": other, "total_kw": iot_total}

    # ---- Manual baseline
    manual_gate = smooth_gate(TT, MANUAL_PLANT_ON_H, MANUAL_PLANT_FULL_H, MANUAL_PLANT_START_OFF_H, MANUAL_PLANT_OFF_H)
    hvac_manual = P_HVAC_MANUAL_KW * manual_gate
    light_manual = P_LIGHT_RATED_KW * manual_gate
    manual_total = hvac_manual + light_manual + plug + other
    manual = {"time_h": TT, "hvac_kw": hvac_manual, "lighting_kw": light_manual, "plug_kw": plug, "other_kw": other, "total_kw": manual_total}
    return {"occupancy_fraction": occ, "cop": cop, "cool_gate": cool_gate, "manual_gate": manual_gate, "iot": iot, "manual": manual}


def hourly_average(t, values):
    """Integrate a 1-min signal over each clock hour -> 24 hourly mean powers."""
    out = []
    for h in range(24):
        # Include both clock-hour endpoints: an hour is the integral over
        # [h:00, (h+1):00], so 61 one-minute samples (60 intervals).
        m = (t >= h - 1e-9) & (t <= h + 1 + 1e-9)
        seg_t, seg_v = t[m], values[m]
        out.append(float(np.trapezoid(seg_v, seg_t) / (seg_t[-1] - seg_t[0])))
    return np.array(out)


def analyze():
    light = light_model(TT)
    thermal = simulate_thermal()
    loads = simulate_loads(thermal, light)
    iot, manual = loads["iot"], loads["manual"]
    # Teaching-window daylight/LED metrics
    teach_mask = (TT >= 8.0 - 1e-9) & (TT <= 18.0 + 1e-9)
    i_day_max = int(np.argmax(light["daylight_lux"] * teach_mask))
    # afternoon dip: local minimum between 13:30 and15:00
    dip_mask = (TT >= 13.5) & (TT <= 15.0)
    i_dip = np.flatnonzero(dip_mask)[np.argmin(light["daylight_lux"][dip_mask])]
    # LED episodes: on where D<400 and t within 08-18
    led_on = (light["led_output_lux"] > 0.5) & teach_mask
    iot_peak_i = int(np.argmax(iot["total_kw"]))
    base_peak_i = int(np.argmax(manual["total_kw"]))
    e_iot = float(np.trapezoid(iot["total_kw"], TT))
    e_base = float(np.trapezoid(manual["total_kw"], TT))
    hour_iot = hourly_average(TT, iot["total_kw"])
    hour_base = hourly_average(TT, manual["total_kw"])
    m = {
        "run_id": "M3-04",
        "weather": {
            "outdoor_min_c": round(float(thermal["outdoor_c"].min()), 2),
            "outdoor_min_h": round(float(thermal["time_h"][int(np.argmin(thermal["outdoor_c"]))]), 2),
            "outdoor_max_c": round(float(thermal["outdoor_c"].max()), 2),
            "outdoor_max_h": round(float(thermal["time_h"][int(np.argmax(thermal["outdoor_c"]))]), 2),
        },
        "thermal": {
            "indoor_min_c": round(float(thermal["indoor_c"].min()), 2),
            "indoor_min_h": round(float(thermal["time_h"][int(np.argmin(thermal["indoor_c"]))]), 2),
            "indoor_max_c": round(float(thermal["indoor_c"].max()), 2),
            "indoor_max_h": round(float(thermal["time_h"][int(np.argmax(thermal["indoor_c"]))]), 2),
            "indoor_range_c": round(float(thermal["indoor_c"].max() - thermal["indoor_c"].min()), 2),
            "cooling_command_max_kw_th": round(float(np.maximum(thermal["q_command_kw"], 0).max()), 3),
            "cooling_command_max_h": round(float(thermal["time_h"][int(np.argmax(thermal["q_command_kw"]))]), 2),
            "cooling_energy_kwh_th": round(float(np.trapezoid(np.maximum(thermal["q_command_kw"], 0), thermal["time_h"])), 2),
        },
        "lighting": {
            "daylight_peak_lux": round(float(light["daylight_lux"][i_day_max]), 1),
            "daylight_peak_h": round(float(TT[i_day_max]), 2),
            "afternoon_cloud_min_lux": round(float(light["daylight_lux"][i_dip]), 1),
            "afternoon_cloud_min_h": round(float(TT[i_dip]), 2),
            "led_max_lux_08_18": round(float(light["led_output_lux"][teach_mask].max()), 1),
            "led_min_lux_08_18": round(float(light["led_output_lux"][teach_mask].min()), 1),
            "total_light_peak_lux_08_18": round(float(light["total_lux"][teach_mask].max()), 1),
        },
        "loads": {
            "iot_peak_kw": round(float(iot["total_kw"][iot_peak_i]), 2),
            "iot_peak_h": round(float(TT[iot_peak_i]), 2),
            "manual_peak_kw": round(float(manual["total_kw"][base_peak_i]), 2),
            "manual_peak_h": round(float(TT[base_peak_i]), 2),
            "peak_reduction_kw": round(float(manual["total_kw"].max() - iot["total_kw"].max()), 2),
            "peak_reduction_pct": round((float(manual["total_kw"].max()) - float(iot["total_kw"].max())) / float(manual["total_kw"].max()) * 100, 2),
            "iot_energy_kwh": round(e_iot, 1),
            "manual_energy_kwh": round(e_base, 1),
            "energy_saving_kwh": round(e_base - e_iot, 1),
            "energy_saving_pct": round((e_base - e_iot) / e_base * 100, 2),
            "iot_hourly_avg_peak_kw": round(float(hour_iot.max()), 2),
            "iot_hourly_avg_peak_h": int(np.argmax(hour_iot)),
            "manual_hourly_avg_peak_kw": round(float(hour_base.max()), 2),
            "manual_hourly_avg_peak_h": int(np.argmax(hour_base)),
            "iot_night_power_kw": round(float(iot["total_kw"][0]), 1),
            "manual_night_power_kw": round(float(manual["total_kw"][0]), 1),
        },
    }
    for name in ("iot", "manual"):
        d = iot if name == "iot" else manual
        for comp in ("hvac_kw", "lighting_kw", "plug_kw", "other_kw"):
            m["loads"][f"{name}_{comp[:-3]}_energy_kwh"] = round(float(np.trapezoid(d[comp], TT)), 1)
    return m, thermal, light, loads, hour_iot, hour_base


def export_all(output_dir=DEFAULT_OUTPUT_DIR):
    """Run the model and write the parameter register, metrics and CSV tables."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    m, thermal, light, loads, hour_iot, hour_base = analyze()
    iot, manual = loads["iot"], loads["manual"]
    (out / "metrics.json").write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "parameters.json").write_text(json.dumps({"thermal_plant": asdict(PLANT), "constants": {
        "outdoor_mean_c": OUTDOOR_MEAN_C, "outdoor_amplitude_c": OUTDOOR_AMPLITUDE_C, "outdoor_peak_time_h": OUTDOOR_PEAK_TIME_H,
        "clear_daylight_peak_lux": DAYLIGHT_REFERENCE_LUX, "sunrise_h": SUNRISE_H, "sunset_h": SUNSET_H, "daylight_shape_exponent": DAYLIGHT_SHAPE_EXP,
        "cloud_center_h": CLOUD_CENTER_H, "cloud_sigma_h": CLOUD_SIGMA_H, "cloud_attenuation": CLOUD_ATTENUATION, "light_target_lux": LIGHT_TARGET_LUX,
        "other_base_kw": P_OTHER_BASE_KW, "other_variable_kw": P_OTHER_VAR_KW, "plug_peak_kw": P_PLUG_PEAK_KW, "light_rated_kw": P_LIGHT_RATED_KW,
        "n_equivalent_zones": N_EQUIV_ZONES, "cop_intercept": COP_INTERCEPT, "cop_temp_coefficient": COP_TEMPERATURE_SLOPE,
        "manual_hvac_kw": P_HVAC_MANUAL_KW, "manual_on_h": MANUAL_PLANT_ON_H, "manual_full_h": MANUAL_PLANT_FULL_H,
        "manual_off_start_h": MANUAL_PLANT_START_OFF_H, "manual_off_h": MANUAL_PLANT_OFF_H, "dt_min": DT_MIN,
        "occupancy_anchors": OCCUPANCY_ANCHORS}}, indent=2, ensure_ascii=False), encoding="utf-8")

    with (out / "full_day_1min.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Time_h", "Outdoor_temp_C", "Indoor_temp_C", "PID_cooling_command_kW_th", "Daylight_lux", "LED_output_lux", "Total_illuminance_lux", "Occupancy_fraction", "Manual_total_kW", "IoT_total_kW", "Manual_HVAC_kW", "Manual_lighting_kW", "IoT_HVAC_kW", "IoT_lighting_kW", "Plug_load_kW", "Other_load_kW", "COP", "Avoided_demand_kW"])
        for i, t in enumerate(TT):
            tin = float(np.interp(t, thermal["time_h"], thermal["indoor_c"]))
            q = float(np.interp(t, thermal["time_h"], thermal["q_command_kw"]))
            # The thermal ODE and PID are solved only on 08:00–19:00.
            # Do not let np.interp clamp the first/last solved value into
            # the unsolved hours; those cells must stay empty.
            in_window = (t >= 8.0 - 1e-9) and (t <= 19.0 + 1e-9)
            w.writerow([f"{t:.3f}", f"{outdoor_temperature(t):.3f}", f"{tin:.4f}" if in_window else "", f"{q:.3f}" if in_window else "", f"{light['daylight_lux'][i]:.2f}", f"{light['led_output_lux'][i]:.2f}", f"{light['total_lux'][i]:.2f}", f"{loads['occupancy_fraction'][i]:.4f}", f"{manual['total_kw'][i]:.3f}", f"{iot['total_kw'][i]:.3f}", f"{manual['hvac_kw'][i]:.3f}", f"{manual['lighting_kw'][i]:.3f}", f"{iot['hvac_kw'][i]:.3f}", f"{iot['lighting_kw'][i]:.3f}", f"{iot['plug_kw'][i]:.3f}", f"{iot['other_kw'][i]:.3f}", f"{loads['cop'][i]:.3f}", f"{manual['total_kw'][i]-iot['total_kw'][i]:.3f}"])
    with (out / "hourly_summary.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Hour_start", "Manual_hourly_avg_kW", "IoT_hourly_avg_kW", "Avoided_demand_kW", "Manual_energy_kWh", "IoT_energy_kWh", "Outdoor_temp_C", "Indoor_temp_C_at_hour", "Daylight_lux_at_hour", "LED_output_lux_at_hour"])
        for h in range(24):
            i = h * 60
            indoor_txt = f"{thermal['indoor_c'][int(np.argmin(np.abs(thermal['time_h']-h)))]:.2f}" if 8 <= h <= 19 else ""
            w.writerow([h, f"{hour_base[h]:.2f}", f"{hour_iot[h]:.2f}", f"{hour_base[h]-hour_iot[h]:.2f}", f"{hour_base[h]:.2f}", f"{hour_iot[h]:.2f}", f"{outdoor_temperature(h):.2f}", indoor_txt, f"{light['daylight_lux'][i]:.1f}", f"{light['led_output_lux'][i]:.1f}"])
    with (out / "teaching_window_1min.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Time_h", "Outdoor_temp_C", "Indoor_temp_C", "PID_cooling_command_kW_th", "Daylight_lux", "LED_output_lux", "Total_illuminance_lux"])
        msk = (TT >= 8.0 - 1e-9) & (TT <= 18.0 + 1e-9)
        for i in np.flatnonzero(msk):
            t = TT[i]
            tin = float(np.interp(t, thermal["time_h"], thermal["indoor_c"]))
            q = float(np.interp(t, thermal["time_h"], thermal["q_command_kw"]))
            w.writerow([f"{t:.3f}", f"{outdoor_temperature(t):.3f}", f"{tin:.4f}", f"{q:.3f}", f"{light['daylight_lux'][i]:.2f}", f"{light['led_output_lux'][i]:.2f}", f"{light['total_lux'][i]:.2f}"])
    return m, thermal, light, loads, hour_iot, hour_base

