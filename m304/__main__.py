"""Command line entry point: ``python -m m304``."""
from __future__ import annotations

import argparse
from pathlib import Path
import time

from .charts import render_all
from .model import DEFAULT_OUTPUT_DIR, export_all


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the M3-04 one-day campus simulation and redraw its three figures.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="directory for metrics, parameters, CSVs and figures")
    parser.add_argument("--no-figures", action="store_true", help="write the data tables only")
    args = parser.parse_args()
    started = time.perf_counter()
    out = args.output_dir
    m, thermal, light, loads, hour_iot, hour_base = export_all(out)
    figures = [] if args.no_figures else render_all(out / "figures")
    d = m["loads"]
    print("M3-04 simulation complete")
    print(f"  indoor temperature: {m['thermal']['indoor_min_c']:.2f}-{m['thermal']['indoor_max_c']:.2f} C")
    print(f"  peak demand: manual {d['manual_peak_kw']:.2f} kW, IoT {d['iot_peak_kw']:.2f} kW")
    print(f"  daily electricity: manual {d['manual_energy_kwh']:,.1f} kWh, IoT {d['iot_energy_kwh']:,.1f} kWh")
    print(f"  files written to {out.resolve()}")
    if figures:
        print(f"  figures written to {Path(figures[0]).parent.resolve()}")
    print(f"  elapsed {time.perf_counter() - started:.1f} s")


if __name__ == "__main__":
    main()
