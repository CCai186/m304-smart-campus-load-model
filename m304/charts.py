"""Render the three M3-04 charts directly from model arrays with Pillow."""
from __future__ import annotations

from functools import lru_cache
import math
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import model as sim


DPI = 300
SS = 2


def rgb(hex_color: str) -> tuple[int, int, int]:
    s = hex_color.lstrip("#")
    return tuple(int(s[i : i + 2], 16) for i in (0, 2, 4))


class Canvas:
    """Small supersampled RGB drawing surface used by the three charts."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (w * SS, h * SS), "white")
        self.d = ImageDraw.Draw(self.img)

    @staticmethod
    def _s(v: float) -> int:
        return int(round(v * SS))

    @staticmethod
    def _pts(points):
        return [(int(round(x * SS)), int(round(y * SS))) for x, y in points]

    @staticmethod
    def _pt_w(pt: float) -> int:
        return max(1, int(round(pt * DPI / 72 * SS)))

    def text(self, x, y, s, f, fill, anchor="la"):
        self.d.text((self._s(x), self._s(y)), s, font=f, fill=fill, anchor=anchor)

    def line(self, pts, fill, width_pt=2.0):
        p = self._pts(pts)
        self.d.line(p, fill=fill, width=self._pt_w(width_pt), joint="curve")
        r = self._pt_w(width_pt) // 2
        for xx, yy in (p[0], p[-1]):
            self.d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=fill)

    def dashed(self, pts, fill, width_pt=2.0, dash=18, gap=13):
        """Draw a dashed polyline. Dash and gap lengths are final-image pixels."""
        pp = self._pts(pts)
        width = self._pt_w(width_pt)
        on = True
        remaining = dash * SS
        cur = pp[0]
        segments = []
        for nxt in pp[1:]:
            x0, y0 = cur
            x1, y1 = nxt
            seg = math.hypot(x1 - x0, y1 - y0)
            pos = 0.0
            while pos < seg:
                step = min(remaining, seg - pos)
                a = (x0 + (x1 - x0) * pos / seg, y0 + (y1 - y0) * pos / seg)
                b = (x0 + (x1 - x0) * (pos + step) / seg, y0 + (y1 - y0) * (pos + step) / seg)
                if on:
                    segments.append((a, b))
                pos += step
                remaining -= step
                if remaining <= 1e-7:
                    on = not on
                    remaining = (dash if on else gap) * SS
            cur = nxt
        for a, b in segments:
            self.d.line((a, b), fill=fill, width=width)

    def rect(self, x0, y0, x1, y1, fill=None):
        self.d.rectangle(tuple(self._s(v) for v in (x0, y0, x1, y1)), fill=fill)

    def ellipse(self, cx, cy, r, fill, outline=None, width_px=1.0):
        box = tuple(self._s(v) for v in (cx - r, cy - r, cx + r, cy + r))
        self.d.ellipse(box, fill=fill, outline=outline, width=max(1, int(round(width_px * SS))))

    def polygon(self, pts, fill):
        self.d.polygon(self._pts(pts), fill=fill)

    def dot(self, cx, cy, r, fill, halo=3.5):
        if halo:
            self.ellipse(cx, cy, r + halo, (255, 255, 255))
        self.ellipse(cx, cy, r, fill)

    def save(self, path: Path):
        final = self.img.resize((self.w, self.h), Image.Resampling.LANCZOS)
        final.save(path, "PNG", dpi=(DPI, DPI), optimize=True)


# Restrained palette: black/gray text, crimson emphasis, and four curve colours.
INK = rgb("181818")
GRAY = rgb("454545")
RED = rgb("B52335")
BLUE = rgb("276C98")
ORANGE = rgb("BB5B25")
GREEN = rgb("287451")
GOLD = rgb("966207")
GRID = rgb("D9D9D9")
AXIS = rgb("8E8E8E")
TICK = rgb("4A4A4A")
ROSE_FILL = rgb("FCEEF0")
ROSE_EDGE = rgb("F1D4D8")
GREEN_FILL = rgb("EEF7F1")


@lru_cache(maxsize=None)
def afont(name: str, pt: float) -> ImageFont.FreeTypeFont:
    """Find Arial or a close open fallback; keep text metrics from getting clipped."""
    bold = "bold" in name.lower()
    candidates = []
    if os.environ.get("WINDIR"):
        candidates.append(Path(os.environ["WINDIR"]) / "Fonts")
    candidates += [
        Path("/usr/share/fonts/truetype/msttcorefonts"),
        Path("/usr/share/fonts/truetype/microsoft"),
        Path("/usr/share/fonts/truetype/liberation2"),
        Path("/usr/share/fonts/truetype/liberation"),
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/Library/Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
    ]
    files = ["arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else [
        "arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"
    ]
    for folder in candidates:
        for filename in files:
            path = folder / filename
            if path.exists():
                return ImageFont.truetype(str(path), int(round(pt * DPI / 72 * SS)))
    # Pillow ships a scalable built-in font; the plot is still readable if no system font is found.
    return ImageFont.load_default(size=int(round(pt * DPI / 72 * SS)))


def render_temperature(path: Path):
    W, H = 1700, 840
    c = Canvas(W, H)
    L, R, T, B = 112, 1664, 24, 757
    xmin, xmax, ymin, ymax = 8.0, 18.0, 22.0, 36.0

    def X(t):
        return L + (t - xmin) / (xmax - xmin) * (R - L)

    def Y(v):
        return B - (v - ymin) / (ymax - ymin) * (B - T)

    # Summer comfort evaluation band 24-28 C (GB 50736-2012 grades I-II);
    # a very light rose field, enough to read as a band but not shout.
    c.rect(L, Y(28), R, Y(24), fill=ROSE_FILL)
    c.line([(L, Y(28)), (R, Y(28))], ROSE_EDGE, width_pt=0.65)
    c.line([(L, Y(24)), (R, Y(24))], ROSE_EDGE, width_pt=0.65)
    for v in (22, 26, 30, 34):
        c.line([(L, Y(v)), (R, Y(v))], GRID, width_pt=0.72)
    # axes: bottom and left only, as in the new reference charts
    c.line([(L, T), (L, B)], AXIS, width_pt=0.9)
    c.line([(L, B), (R, B)], AXIS, width_pt=0.9)

    temp = sim.simulate_thermal()
    t = temp["time_h"]
    show = (t >= 8.0 - 1e-9) & (t <= 18.0 + 1e-9)
    ts, tout, tin = t[show], temp["outdoor_c"][show], temp["indoor_c"][show]
    c.dashed([(X(float(a)), Y(float(v))) for a, v in zip(ts, tout)], ORANGE, width_pt=2.25, dash=17, gap=12)
    c.line([(X(float(a)), Y(float(v))) for a, v in zip(ts, tin)], BLUE, width_pt=2.55)

    ft = afont("regular", 10.6)
    for v in (22, 26, 30, 34):
        c.text(L - 18, Y(v), str(v), ft, TICK, anchor="rm")
    for v in (24, 28):
        c.text(L - 18, Y(v), str(v), ft, GRAY, anchor="rm")
    for h in range(8, 19):
        c.text(X(h), B + 18, f"{h:02d}", ft, TICK, anchor="ma")

    # restrained callout on the one dramatic point of this panel
    j = int(np.argmax(tout))
    px, py = X(float(ts[j])), Y(float(tout[j]))
    c.dot(px, py, 9.0, ORANGE, halo=3.5)
    c.text(px + 24, py - 49, f"Peak {float(tout[j]):.1f} °C", afont("bold", 10.7), ORANGE)
    c.save(path)


def render_light(path: Path):
    W, H = 1700, 840
    c = Canvas(W, H)
    L, R, T, B = 112, 1664, 24, 757
    xmin, xmax, ymin, ymax = 8.0, 18.0, 0.0, 680.0

    def X(t):
        return L + (t - xmin) / (xmax - xmin) * (R - L)

    def Y(v):
        return B - (v - ymin) / (ymax - ymin) * (B - T)

    light = sim.light_model()
    t_all = light["time_h"]
    show = (t_all >= 8.0 - 1e-9) & (t_all <= 18.0 + 1e-9)
    t = t_all[show]
    day = light["daylight_lux"][show]
    total = light["total_lux"][show]
    led = light["led_output_lux"][show]
    upper = [(X(float(a)), Y(float(v))) for a, v in zip(t, total)]
    lower = [(X(float(a)), Y(float(v))) for a, v in zip(t, day)]
    # Pale green wedge: the LED supplement that fills the shortfall below 400 lux.
    c.polygon(upper + lower[::-1], GREEN_FILL)
    for v in (0, 200, 400, 600):
        c.line([(L, Y(v)), (R, Y(v))], GRID, width_pt=0.72)
    c.line([(L, T), (L, B)], AXIS, width_pt=0.9)
    c.line([(L, B), (R, B)], AXIS, width_pt=0.9)

    c.dashed(lower, GOLD, width_pt=2.25, dash=17, gap=12)
    c.line(upper, GREEN, width_pt=2.55)

    ft = afont("regular", 10.6)
    for v in (0, 200, 400, 600):
        c.text(L - 18, Y(v), str(v), ft, TICK, anchor="rm")
    for h in range(8, 19):
        c.text(X(h), B + 18, f"{h:02d}", ft, TICK, anchor="ma")

    j = int(np.argmax(day))
    px, py = X(float(t[j])), Y(float(day[j]))
    c.dot(px, py, 9.0, RED, halo=3.5)
    c.text(px + 25, py - 61, f"Peak {float(day[j]):.0f} lux", afont("bold", 10.7), RED)
    # Afternoon cloud dip: small neutral annotation so the control response is readable.
    dipmask = (t >= 13.5) & (t <= 15.0)
    k = np.flatnonzero(dipmask)[np.argmin(day[dipmask])]
    dx, dy = X(float(t[k])), Y(float(day[k]))
    c.dot(dx, dy, 7.0, GRAY, halo=3.0)
    c.text(dx + 20, dy + 26, f"Cloud dip · {float(day[k]):.0f} lux", afont("regular", 10.5), GRAY)
    c.save(path)


def render_load(path: Path):
    W, H = 2600, 1320
    c = Canvas(W, H)
    L, R, T, B = 125, 2558, 26, 1150
    xmin, xmax, ymin, ymax = 0.0, 24.0, 0.0, 240.0

    def X(t):
        return L + (t - xmin) / (xmax - xmin) * (R - L)

    def Y(v):
        return B - (v - ymin) / (ymax - ymin) * (B - T)

    loads = sim.simulate_loads()
    t = sim.TT
    manual, iot = loads["manual"]["total_kw"], loads["iot"]["total_kw"]
    tt, mm, ii = t, manual, iot
    # Shaded gap = demand avoided by IoT control (very pale rose, matching crimson accent).
    upper_gap = np.maximum(mm, ii)
    poly = [(X(float(a)), Y(float(b))) for a, b in zip(tt, upper_gap)] + [(X(float(a)), Y(float(b))) for a, b in zip(tt[::-1], ii[::-1])]
    c.polygon(poly, ROSE_FILL)
    for v in (0, 60, 120, 180, 240):
        c.line([(L, Y(v)), (R, Y(v))], GRID, width_pt=0.72)
    c.line([(L, T), (L, B)], AXIS, width_pt=0.9)
    c.line([(L, B), (R, B)], AXIS, width_pt=0.9)

    c.dashed([(X(float(a)), Y(float(v))) for a, v in zip(tt, mm)], ORANGE, width_pt=2.35, dash=21, gap=14)
    c.line([(X(float(a)), Y(float(v))) for a, v in zip(tt, ii)], BLUE, width_pt=2.7)

    ft = afont("regular", 10.7)
    for v in (0, 60, 120, 180, 240):
        c.text(L - 20, Y(v), str(v), ft, TICK, anchor="rm")
    for h in range(0, 25):
        c.text(X(h), B + 20, str(h), ft, TICK, anchor="ma")
    c.text((L + R) / 2, 1261, "Hour of day", afont("regular", 11.0), GRAY, anchor="ma")

    # Peak markers at the actual simulated peak minutes (different times on the two curves).
    jm = int(np.argmax(mm)); ji = int(np.argmax(ii))
    c.dot(X(float(tt[jm])), Y(float(mm[jm])), 10.0, ORANGE, halo=4)
    c.dot(X(float(tt[ji])), Y(float(ii[ji])), 10.0, BLUE, halo=4)
    c.text(X(float(tt[jm])) - 28, Y(float(mm[jm])) - 70, f"{float(mm[jm]):.0f} kW", afont("bold", 10.9), ORANGE, anchor="ra")
    c.text(X(float(tt[ji])) + 27, Y(float(ii[ji])) - 56, f"{float(ii[ji]):.0f} kW", afont("bold", 10.9), BLUE)

    # Noon trough marker on the IoT curve.
    midmask = (tt >= 10.5) & (tt <= 13.5)
    k = np.flatnonzero(midmask)[np.argmin(ii[midmask])]
    c.dot(X(float(tt[k])), Y(float(ii[k])), 10.0, BLUE, halo=4)
    c.text(X(float(tt[k])) + 26, Y(float(ii[k])) + 52, f"Lunch-time trough · {float(ii[k]):.0f} kW", afont("bold", 10.7), BLUE)
    c.save(path)


FIGURES = {
    "temperature_and_light.png": render_temperature,
    "daylight_and_led.png": render_light,
    "building_demand.png": render_load,
}


def render_all(output_dir=None) -> list[Path]:
    """Draw all three figures from the current model; return the written paths."""
    out = Path(output_dir) if output_dir is not None else sim.DEFAULT_OUTPUT_DIR / "figures"
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for filename, renderer in FIGURES.items():
        path = out / filename
        renderer(path)
        written.append(path)
    return written
