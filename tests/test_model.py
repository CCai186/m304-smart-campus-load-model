from __future__ import annotations

import csv
import json
from pathlib import Path
import shutil
import unittest

import numpy as np
from PIL import Image

from m304 import charts, model


class ModelRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m, cls.thermal, cls.light, cls.loads, cls.hour_iot, cls.hour_base = model.analyze()

    def test_thermal_regression(self):
        t = self.m["thermal"]
        self.assertEqual(t["indoor_min_c"], 25.27)
        self.assertEqual(t["indoor_max_c"], 25.93)
        self.assertEqual(t["indoor_min_h"], 19.0)
        self.assertAlmostEqual(t["indoor_max_h"], 13.02, places=2)
        self.assertAlmostEqual(t["indoor_range_c"], 0.65, places=2)
        self.assertGreater(min(self.thermal["indoor_c"]), 24.0)
        self.assertLess(max(self.thermal["indoor_c"]), 26.0)

    def test_daylight_and_led_regression(self):
        l = self.m["lighting"]
        self.assertAlmostEqual(l["daylight_peak_lux"], 587.2, places=1)
        self.assertAlmostEqual(l["daylight_peak_h"], 12.28, places=2)
        self.assertAlmostEqual(l["afternoon_cloud_min_lux"], 273.6, places=1)
        self.assertAlmostEqual(l["afternoon_cloud_min_h"], 14.3, places=2)
        self.assertAlmostEqual(l["led_max_lux_08_18"], 274.9, places=1)
        self.assertAlmostEqual(l["total_light_peak_lux_08_18"], l["daylight_peak_lux"], places=1)
        mask = (model.TT >= 8.0) & (model.TT <= 18.0)
        self.assertTrue(np.allclose(self.light["total_lux"][mask], np.maximum(self.light["daylight_lux"][mask], 400.0)))

    def test_loads_and_savings_regression(self):
        d = self.m["loads"]
        self.assertAlmostEqual(d["manual_peak_kw"], 202.0, places=2)
        self.assertAlmostEqual(d["iot_peak_kw"], 159.73, places=2)
        self.assertEqual(d["manual_peak_h"], 15.5)
        self.assertEqual(d["iot_peak_h"], 14.4)
        self.assertAlmostEqual(d["peak_reduction_kw"], 42.27, places=2)
        self.assertAlmostEqual(d["peak_reduction_pct"], 20.93, places=2)
        self.assertAlmostEqual(d["manual_energy_kwh"], 2759.4, places=1)
        self.assertAlmostEqual(d["iot_energy_kwh"], 2010.5, places=1)
        self.assertAlmostEqual(d["energy_saving_kwh"], 749.0, places=1)
        self.assertAlmostEqual(d["energy_saving_pct"], 27.14, places=2)
        self.assertAlmostEqual(d["manual_hourly_avg_peak_kw"], 201.77, places=2)
        self.assertAlmostEqual(d["iot_hourly_avg_peak_kw"], 157.62, places=2)

    def test_component_and_energy_consistency(self):
        man, iot = self.loads["manual"], self.loads["iot"]
        for case in (man, iot):
            parts = case["hvac_kw"] + case["lighting_kw"] + case["plug_kw"] + case["other_kw"]
            self.assertTrue(np.allclose(case["total_kw"], parts, rtol=0, atol=1e-12))
        e_man = float(np.trapezoid(man["total_kw"], model.TT))
        e_iot = float(np.trapezoid(iot["total_kw"], model.TT))
        self.assertAlmostEqual(sum(self.hour_base), e_man, places=9)
        self.assertAlmostEqual(sum(self.hour_iot), e_iot, places=9)
        d = self.m["loads"]
        for name, case in (("manual", man), ("iot", iot)):
            for comp in ("hvac", "lighting", "plug", "other"):
                e = float(np.trapezoid(case[f"{comp}_kw"], model.TT))
                self.assertAlmostEqual(e, d[f"{name}_{comp}_energy_kwh"], places=1)

    def test_thermal_columns_have_defined_window(self):
        self.assertEqual(self.thermal["time_h"][0], 8.0)
        self.assertEqual(self.thermal["time_h"][-1], 19.0)
        self.assertEqual(len(self.thermal["time_h"]), 661)


class ExportAndFigureTests(unittest.TestCase):
    def test_exports_and_charts(self):
        # A normal directory under the checkout works in sandboxed environments
        # where the OS temp directory may not be writable.
        out = Path(__file__).resolve().parent / "_test_output"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir()
        try:
            m, *_ = model.export_all(out)
            self.assertEqual(m["run_id"], "M3-04")
            for name in ("metrics.json", "parameters.json", "full_day_1min.csv", "hourly_summary.csv", "teaching_window_1min.csv"):
                self.assertTrue((out / name).is_file(), name)
            with (out / "full_day_1min.csv").open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 1441)
            for row in rows:
                t = float(row["Time_h"])
                solved = 8.0 - 1e-9 <= t <= 19.0 + 1e-9
                self.assertEqual(row["Indoor_temp_C"] != "", solved)
                self.assertEqual(row["PID_cooling_command_kW_th"] != "", solved)
            paths = charts.render_all(out / "figures")
            self.assertEqual(len(paths), 3)
            sizes = []
            for p in paths:
                with Image.open(p) as im:
                    sizes.append(im.size)
                    self.assertEqual(im.format, "PNG")
            self.assertEqual(sizes, [(1700, 840), (1700, 840), (2600, 1320)])
        finally:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
