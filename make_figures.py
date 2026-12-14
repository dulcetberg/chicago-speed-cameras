"""Dark figures for the bergstromgis.com page, built from the notebooks' saved results.

Run after notebooks 01-03:   ~/miniconda3/envs/geo/bin/python make_figures.py
Writes figures/*_dark.png and figures/hero_dark.png (1200x630 card).
An optional argument sends the output to another folder.
"""
import sys
from pathlib import Path

import geopandas as gpd
import h3
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parent
DATA, RES = ROOT / "data", ROOT / "results"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "figures"
OUT.mkdir(parents=True, exist_ok=True)
UTM = 26916
CREDIT = "Map by Brian Bergstrom  ·  December 14, 2026  ·  bergstromgis.com"

# bergstromgis.com brand tokens (--bg, --text, --text-muted) plus a land tone, as in the holiday-plants figures
BG, TEXT, SUB, MUTED, LAND = "#120D0B", "#F1E7D6", "#D8CAB4", "#B4A28C", "#2A201B"
# dataviz palette, dark steps (validated against BG): blue ramp dark->light = fewer->more; categorical blue/orange
RAMP = ["#1757ac", "#257de0", "#519ced", "#84b9f3", "#cce3fd"]
BLUE, ORANGE, NEUTRAL = "#338ced", "#e76624", "#8f8f8f"
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": TEXT, "axes.edgecolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.labelcolor": MUTED})

ca = gpd.read_file(DATA / "raw" / "community_areas.geojson").to_crs(UTM)
ksi = gpd.read_file(DATA / "ksi_crashes.gpkg")
sites = gpd.read_file(DATA / "camera_sites.gpkg")


def base(ax):
    ca.plot(ax=ax, facecolor=LAND, edgecolor="none")
    ax.set_axis_off()


def finish(fig, ax, title, sub, note, path, legend=None):
    fig.text(0.03, 0.975, title, fontsize=22, fontweight="bold", color=TEXT, va="top")
    fig.text(0.03, 0.93, sub, fontsize=13, color=SUB, va="top", wrap=True)
    if legend:
        ax.legend(*legend, loc="lower left", frameon=False, fontsize=12.5, labelcolor=TEXT, borderaxespad=0.2,
                  handlelength=1.6, labelspacing=0.45)
    fig.text(0.03, 0.014, note + "\n" + CREDIT, fontsize=9.5, color=MUTED, va="bottom", linespacing=1.5)
    fig.savefig(path, dpi=150, facecolor=BG)
    plt.close(fig)
    print("wrote", path)


# ---- 1 · KSI crashes per hexagon, with camera sites --------------------------------------------
hexes = ksi.groupby("hex").agg(ksi=("crash_record_id", "size"), killed=("injuries_fatal", "sum"))
hexes = gpd.GeoDataFrame(hexes, crs=4326, geometry=[
    Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(h)]) for h in hexes.index]).to_crs(UTM)
top = hexes.sort_values(["ksi", "killed"], ascending=False).head(25).copy()
top["camera_near"] = top.centroid.apply(lambda p: sites.distance(p).min() <= 700)
BINS, LABELS = [0, 9, 19, 34, 59, 1000], ["1-9", "10-19", "20-34", "35-59", "60+"]


def ksi_map(ax, label_size=9.5):
    base(ax)
    cls = pd.cut(hexes.ksi, BINS, labels=LABELS)
    for lab, col in zip(LABELS, RAMP):
        hexes[cls == lab].plot(ax=ax, color=col, edgecolor=BG, linewidth=0.25)
    top[~top.camera_near].boundary.plot(ax=ax, color=BG, linewidth=2.6, zorder=4)   # top-25 hexes are all light steps
    sites.plot(ax=ax, color=ORANGE, markersize=13, edgecolor=BG, linewidth=0.7, zorder=5)


fig = plt.figure(figsize=(8, 10.4), facecolor=BG)
ax = fig.add_axes([0.0, 0.06, 1.0, 0.84])
ksi_map(ax)
handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in RAMP] + [
    plt.Line2D([], [], marker="o", color="none", markerfacecolor=ORANGE, markeredgecolor=BG, markersize=7),
    plt.Rectangle((0, 0), 1, 1, facecolor=RAMP[-1], edgecolor=BG, linewidth=2.6)]
labels = [f"{l} crashes" for l in LABELS] + ["speed camera site", "top-25 place, no camera\nwithin 700 m (dark outline)"]
finish(fig, ax, "Where people are killed or seriously hurt",
       "Crashes that killed or seriously injured someone, 2018-2026",
       "2018 to November 2026. Hexagons about 0.74 km². Data: City of Chicago.",
       OUT / "ksi_map_dark.png", (handles, labels))


# ---- 2 · Distance check: ratio of ratios at 200 / 400 / 800 m ---------------------------------
d_all = pd.read_csv(RES / "distance_check_recent.csv")
fig, axes = plt.subplots(1, 2, figsize=(8, 5.6), sharey=True, facecolor=BG)
fig.subplots_adjust(left=0.2, right=0.98, top=0.7, bottom=0.21, wspace=0.08)
for ax, (label, title) in zip(axes, [("injury crashes", "All injury crashes"),
                                     ("KSI crashes", "Killed or seriously injured")]):
    ax.set_facecolor(BG)
    d = d_all[(d_all.outcome == label) & (d_all.batch == "both")].reset_index(drop=True)
    x = np.arange(len(d))
    ax.axhline(1, color=MUTED, lw=0.8)
    ax.vlines(x, d.lo, d.hi, color=BLUE, lw=2.2)
    ax.plot(x, d.ratio, "o", color=BLUE, markersize=9, markeredgecolor=BG, markeredgewidth=1.8)
    for xi, v in zip(x, d.ratio):
        ax.text(xi + 0.1, v, f"{(1 - v) * 100:.0f}% fewer" if v < 0.995 else "no change",
                fontsize=11, color=TEXT, va="center")
    ax.set_xticks(x, [f"{r} m" for r in d.radius], fontsize=11.5)
    ax.set_xlim(-0.4, len(d) + 0.05)   # room on the right for the last label
    ax.set_title(title, loc="left", fontsize=13.5, color=TEXT)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(labelsize=10.5)
ticks = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1]
axes[0].set_yticks(ticks, ["no difference  1.0" if t == 1.0 else f"{t:.1f}" for t in ticks])
for ax in axes: ax.set_xlabel("distance from the camera", fontsize=11)
fig.text(0.02, 0.965, "The new cameras' effect is strongest\nclose to the camera", fontsize=18, fontweight="bold", va="top", linespacing=1.2)
fig.text(0.02, 0.83, "42 camera sites added in 2023 and 2025, each vs 5 similar places without one",
         fontsize=12, color=SUB, va="top")
fig.text(0.02, 0.015, "Lines: 95% bootstrap intervals; every one still includes 'no difference'.\n" + CREDIT.replace("Map", "Chart"),
         fontsize=9.5, color=MUTED, va="bottom", linespacing=1.5)
fig.savefig(OUT / "distance_check_dark.png", dpi=150, facecolor=BG)
plt.close(fig)
print("wrote", OUT / "distance_check_dark.png")


# ---- 3 · Safety zones and KSI crashes ---------------------------------------------------------
elig = gpd.read_file(DATA / "ksi_eligibility.gpkg")
zones = gpd.read_file(DATA / "safety_zones.gpkg")
city = ca.union_all()
fig = plt.figure(figsize=(8, 10.4), facecolor=BG)
ax = fig.add_axes([0.0, 0.06, 1.0, 0.84])
base(ax)
gpd.GeoSeries([zones.geometry[1].intersection(city)], crs=UTM).plot(ax=ax, color="#3A2D26", edgecolor="none")
gpd.GeoSeries([zones.geometry[0].intersection(city)], crs=UTM).plot(ax=ax, color="#54443A", edgecolor="none")
inside = elig.eligibility.isin(["inside a safety zone", "possibly inside (next-intersection rule)"])
outside = elig.eligibility == "outside every safety zone"
excluded = elig.eligibility.str.startswith("excluded")
for mask, col in [(inside, BLUE), (outside, ORANGE), (excluded, NEUTRAL)]:
    elig[mask].plot(ax=ax, color=col, markersize=1.3, linewidth=0, zorder=3)
handles = [plt.Rectangle((0, 0), 1, 1, color="#54443A"), plt.Rectangle((0, 0), 1, 1, color="#3A2D26")] + [
    plt.Line2D([], [], marker="o", color="none", markerfacecolor=c, markeredgecolor="none", markersize=6)
    for c in (BLUE, ORANGE, NEUTRAL)]
labels = ["safety zone (1/8 mile from a school or park)", "probably in a zone (next intersection)",
          f"crash in or probably in a zone ({inside.sum():,})", f"crash outside every zone ({outside.sum():,})",
          f"crash on Lake Shore Drive ({excluded.sum():,})"]
finish(fig, ax, "Where the law allows a speed camera",
       "Safety zones, and crashes that killed or seriously injured someone, 2018-2026",
       "Zones: 201 m from school grounds (OpenStreetMap) and Park District land (City of Chicago).\n"
       "Darker band: +200 m, an upper bound for the next-intersection rule. Law: 625 ILCS 5/11-208.8.",
       OUT / "safety_zones_dark.png", (handles, labels))


# ---- 4 · Hero card, 1200 x 630 ------------------------------------------------------------------
fig = plt.figure(figsize=(8, 4.2), dpi=150, facecolor=BG)
ax = fig.add_axes([0.56, 0.02, 0.42, 0.96])
ksi_map(ax)
fig.text(0.05, 0.84, "Chicago's speed cameras\nmostly miss its\ndeadliest streets", fontsize=19, fontweight="bold",
         color=TEXT, va="top", linespacing=1.15)
fig.text(0.05, 0.42, "1,157 people killed in crashes since 2018.\nThe deadliest stretch, the West Side,\nhas few cameras.",
         fontsize=9.5, color=SUB, va="top", linespacing=1.5)
fig.text(0.05, 0.12, "bergstromgis.com", fontsize=8, color=MUTED)
fig.savefig(OUT / "hero_dark.png", dpi=150, facecolor=BG)
plt.close(fig)
print("wrote", OUT / "hero_dark.png")
