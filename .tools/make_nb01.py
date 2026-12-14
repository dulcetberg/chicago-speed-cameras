import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "id": f"c{len(cells):02d}", "metadata": {}, "source": s.strip("\n")})
def code(s): cells.append({"cell_type": "code", "id": f"c{len(cells):02d}", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md(r"""
# 01 · Where the cameras are, and where people get hurt

**The question for the whole project:** do Chicago's speed cameras sit where people are killed and seriously hurt in crashes, and did the newer ones make those places safer?

This notebook does the first half: **where serious crashes happen, where the cameras are, and the worst places that have no camera.** Notebook 02 will do the before/after for the cameras added in 2023 and 2025.

**Data (City of Chicago data portal):**
- *Speed Camera Locations* (`4i42-qv3h`): one row per camera, with an address, the direction(s) it watches, and its go-live date.
- *Speed Camera Violations* (`hhkd-xvj4`): tickets per camera per day. We only pull monthly totals.
- *Traffic Crashes - Crashes* (`85ca-t3if`): every crash reported to the Chicago police. We pull only crashes where someone was **killed or seriously injured** (police code "incapacitating injury"). Traffic-safety work calls this **KSI**, and it's the measure Chicago's Vision Zero plan uses.
- *Community areas* (`igwz-8jzy`), for the map.

**Choice: 2018 onward.** The police switched to electronic crash reports district by district through 2017, so earlier years are incomplete. The data runs through the end of November 2026, the last complete month.

**To run:** open in JupyterLab with the `geo` kernel and **Run All**. Downloads (about a minute) are saved in `data/raw/` with the pull date in the file name, and skipped if already there. Change `PULLED` to get fresh data.

Judgement calls are marked **Choice:**, so you can argue with them.
""")

code(r"""
import json, urllib.parse, urllib.request
from pathlib import Path

import geopandas as gpd
import h3
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

START, END = "2018-01-01", "2026-12-01"   # crashes from START up to (not including) END
PULLED = "2026-12-14"                      # date stamp on the downloaded files
NEAR = 400                                 # metres: what counts as "near a camera" (see section 4)
UTM = 26916                                # UTM zone 16N, for distances in metres

ROOT = Path.home() / "speed-cameras"
RAW, OUT, FIG, RES = ROOT / "data" / "raw", ROOT / "data", ROOT / "figures", ROOT / "results"
for p in (RAW, FIG, RES):
    p.mkdir(parents=True, exist_ok=True)

def soql(dataset, query):
    url = f"https://data.cityofchicago.org/resource/{dataset}.json?" + urllib.parse.urlencode({"$query": query})
    return pd.DataFrame(json.loads(urllib.request.urlopen(url, timeout=300).read()))

def cached(name, dataset, query):
    f = RAW / f"{name}_{PULLED}.csv"
    if not f.exists():
        soql(dataset, query).to_csv(f, index=False)
        print("downloaded", f.name)
    return pd.read_csv(f)
""")

md(r"""
## 1 · Download
""")

code(r"""
cams = cached("camera_locations", "4i42-qv3h",
              "SELECT location_id, address, first_approach, second_approach, go_live_date, latitude, longitude LIMIT 5000")

tickets = cached("tickets_monthly", "hhkd-xvj4",
                 "SELECT camera_id, address, date_trunc_ym(violation_date) AS month, sum(violations) AS tickets "
                 "GROUP BY camera_id, address, month LIMIT 200000")

ksi = cached("ksi_crashes", "85ca-t3if",
             "SELECT crash_record_id, crash_date, latitude, longitude, most_severe_injury, injuries_fatal, "
             "injuries_incapacitating, first_crash_type, posted_speed_limit, street_no, street_direction, street_name "
             f"WHERE crash_date >= '{START}' AND crash_date < '{END}' "
             "AND most_severe_injury IN ('FATAL', 'INCAPACITATING INJURY') LIMIT 200000")

ca_file = RAW / "community_areas.geojson"
if not ca_file.exists():
    urllib.request.urlretrieve("https://data.cityofchicago.org/resource/igwz-8jzy.geojson?$limit=100", ca_file)
ca = gpd.read_file(ca_file).to_crs(UTM)

print(f"{len(cams)} cameras | {len(tickets):,} camera-months of tickets | {len(ksi):,} KSI crashes")
""")

md(r"""
## 2 · The crashes

Serious crashes per year, and how many people died. Crashes without coordinates can't be mapped; the last column shows how many that is.
""")

code(r"""
ksi["crash_date"] = pd.to_datetime(ksi.crash_date)
ksi["year"] = ksi.crash_date.dt.year
by_year = ksi.groupby("year").agg(ksi_crashes=("crash_record_id", "size"),
                                  people_killed=("injuries_fatal", "sum"),
                                  people_seriously_hurt=("injuries_incapacitating", "sum"),
                                  no_location=("latitude", lambda s: s.isna().sum()))
by_year.loc["2026 (Jan-Nov)"] = by_year.loc[2026]
by_year = by_year.drop(index=2026)
by_year
""")

code(r"""
print("What kind of crash (share of KSI crashes, 2018 on):")
(ksi.first_crash_type.value_counts(normalize=True).head(8) * 100).round(1).to_frame("%")
""")

code(r"""
ksi = ksi.dropna(subset=["latitude", "longitude"])
ksi = ksi[(ksi.latitude > 41.6) & (ksi.longitude < -87.5)]   # a few records sit at 0,0
ksi = gpd.GeoDataFrame(ksi, geometry=gpd.points_from_xy(ksi.longitude, ksi.latitude), crs=4326).to_crs(UTM)
ksi["street"] = (ksi.street_direction.fillna("") + " " + ksi.street_name.fillna("")).str.strip()
print(f"{len(ksi):,} KSI crashes with a location")
""")

md(r"""
## 3 · The cameras

**Choice: cameras grouped into sites.** Many locations have two cameras, one for each direction (for example CHI039 and CHI040 on Fullerton at 6200 W). Cameras within 100 m of each other count as **one site**, live from its earliest go-live date.

Note: the locations list holds the cameras running now. The ticket data has a few more camera IDs, cameras that have since been removed; those aren't counted as sites here.
""")

code(r"""
cams["go_live_date"] = pd.to_datetime(cams.go_live_date)
cams = gpd.GeoDataFrame(cams, geometry=gpd.points_from_xy(cams.longitude, cams.latitude), crs=4326).to_crs(UTM)

# group cameras within 100 m into sites
groups = gpd.GeoSeries(cams.buffer(50).union_all(), crs=UTM).explode(index_parts=False).reset_index(drop=True)
cams["site"] = gpd.sjoin(cams, gpd.GeoDataFrame(geometry=groups, crs=UTM), predicate="within").index_right.values
sites = cams.dissolve("site", aggfunc={"location_id": ", ".join, "address": "first", "go_live_date": "min"})
sites["geometry"] = sites.centroid
sites["batch"] = sites.go_live_date.dt.year.map(lambda y: "2013-15" if y <= 2015 else str(y) if y in (2023, 2025) else "other")

print(f"{len(cams)} cameras at {len(sites)} sites")
sites.groupby("batch").size().to_frame("sites")
""")

code(r"""
tickets["month"] = pd.to_datetime(tickets.month)
t25 = tickets[tickets.month.dt.year == 2025].groupby("camera_id").tickets.sum()
cams["tickets_2025"] = cams.location_id.map(t25).fillna(0)
print(f"Tickets in 2025: {t25.sum():,.0f} from {len(t25)} cameras")
cams.nlargest(10, "tickets_2025")[["location_id", "address", "go_live_date", "tickets_2025"]]
""")

md(r"""
## 4 · How many serious crashes happen near a camera?

For each KSI crash: the distance to the nearest camera site **that was already running on the crash date**.

**Choice: "near" = within 400 m (a quarter mile) in a straight line.** A camera watches one spot, but drivers slow down for a stretch before and after it. A quarter mile is a common corridor length in camera studies. Straight-line distance can also catch a crash on a parallel or cross street, so this overcounts a bit.
""")

code(r"""
def dist_to_live_site(crashes, sites):
    # crash x site distance matrix; sites not yet live on the crash date count as infinitely far
    cx, cy = crashes.geometry.x.values[:, None], crashes.geometry.y.values[:, None]
    sx, sy = sites.geometry.x.values[None, :], sites.geometry.y.values[None, :]
    d = np.hypot(cx - sx, cy - sy)
    d[crashes.crash_date.values[:, None] < sites.go_live_date.values[None, :]] = np.inf
    return pd.Series(d.min(axis=1), index=crashes.index)

ksi["m_to_live_camera"] = dist_to_live_site(ksi, sites)
ksi["near_camera"] = ksi.m_to_live_camera <= NEAR
share = ksi.groupby("year").near_camera.mean().mul(100).round(1)
print(f"KSI crashes within {NEAR} m of a running camera: {ksi.near_camera.mean():.1%} overall")
share.to_frame(f"% within {NEAR} m of a camera")
""")

md(r"""
For scale: the area within 400 m of a camera site is this share of the city's land:
""")

code(r"""
city = ca.union_all()
covered = sites.buffer(NEAR).union_all().intersection(city).area / city.area
print(f"{covered:.1%} of Chicago's land is within {NEAR} m of a camera site (all sites, as of today)")
""")

md(r"""
## 5 · The worst places, and whether they have a camera

**Choice: hexagons.** The city is cut into H3 hexagons at resolution 8, each about 0.74 km² (roughly 460 m across a side). Each hexagon gets its count of KSI crashes, 2018-2026. That's a blunt tool: a hexagon edge can split a corridor in two. It's enough to find the hot spots. Notebook 02 or 03 can work along streets.

For each of the 25 worst hexagons: the streets its crashes were on, and the distance from its center to the nearest camera site running today.
""")

code(r"""
RES_H3 = 8
ll = ksi.to_crs(4326)
ksi["hex"] = [h3.latlng_to_cell(y, x, RES_H3) for x, y in zip(ll.geometry.x, ll.geometry.y)]

def hex_poly(h):
    from shapely.geometry import Polygon
    return Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(h)])

hexes = ksi.groupby("hex").agg(ksi=("crash_record_id", "size"), killed=("injuries_fatal", "sum"),
                               pedestrian=("first_crash_type", lambda s: (s == "PEDESTRIAN").sum()),
                               streets=("street", lambda s: ", ".join(s.value_counts().index[:3])))
hexes = gpd.GeoDataFrame(hexes, geometry=[hex_poly(h) for h in hexes.index], crs=4326).to_crs(UTM)
hexes["m_to_camera"] = hexes.centroid.apply(lambda p: sites.distance(p).min()).round(-1)
hexes["camera_near"] = hexes.m_to_camera <= NEAR + 300   # centre within ~ a hexagon's width of a site

top = hexes.sort_values(["ksi", "killed"], ascending=False).head(25).copy()
top.insert(0, "rank", range(1, len(top) + 1))
print(f"{len(hexes):,} hexagons had at least one KSI crash. The 25 worst:")
top[["rank", "ksi", "killed", "pedestrian", "streets", "m_to_camera", "camera_near"]]
""")

code(r"""
print(f"Of the 25 worst hexagons, {top.camera_near.sum()} have a camera site within about {NEAR + 300} m of their center; "
      f"{(~top.camera_near).sum()} don't.")
""")

md(r"""
## 6 · Map

KSI crashes per hexagon (one colour, darker = more), with today's camera sites on top. The 25 worst hexagons are numbered and outlined: a **thick** outline means no camera site within about 700 m.

**Choice: bins.** The steps are roughly the quarters of the hexagons (under 10, 10-19, 20-34) with the top tenth split in two (35-59, 60+).
""")

code(r"""
BINS = [0, 9, 19, 34, 59, 1000]
LABELS = ["1-9", "10-19", "20-34", "35-59", "60+"]
BLUES = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]

fig, ax = plt.subplots(figsize=(8.5, 11))
ca.plot(ax=ax, facecolor="#f5f5f5", edgecolor="none")
cls = pd.cut(hexes.ksi, BINS, labels=LABELS)
for lab, col in zip(LABELS, BLUES):
    hexes[cls == lab].plot(ax=ax, color=col, edgecolor="white", linewidth=0.2)
ca.boundary.plot(ax=ax, color="white", linewidth=0.5)
sites.plot(ax=ax, color="#f47230", markersize=14, edgecolor="white", linewidth=0.6, zorder=3)
import matplotlib.patheffects as pe
top[top.camera_near].boundary.plot(ax=ax, color="#191919", linewidth=0.8, zorder=4)
top[~top.camera_near].boundary.plot(ax=ax, color="#191919", linewidth=2.2, zorder=4)
for _, r in top.iterrows():
    c = r.geometry.centroid
    ax.annotate(str(r["rank"]), (c.x, c.y), fontsize=7.5, ha="center", va="center", color="#191919", zorder=5,
                path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])
ax.set_axis_off()

handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in BLUES]
handles.append(plt.Line2D([], [], marker="o", color="none", markerfacecolor="#f47230", markeredgecolor="white", markersize=7))
handles.append(plt.Rectangle((0, 0), 1, 1, facecolor="none", edgecolor="#191919", linewidth=0.8))
handles.append(plt.Rectangle((0, 0), 1, 1, facecolor="none", edgecolor="#191919", linewidth=2.2))
ax.legend(handles, [f"{l} KSI crashes" for l in LABELS] + ["speed camera site", "top 25, camera nearby",
          "top 25, no camera nearby"], loc="lower left",
          frameon=False, fontsize=9)
ax.set_title("Crashes that killed or seriously injured someone, 2018 to November 2026,\nand Chicago's speed cameras",
             loc="left", fontsize=13, color="#191919")
fig.text(0.02, 0.02, "KSI = crashes where someone was killed or had an incapacitating injury. H3 hexagons, about 0.74 km² each. "
         "Numbered: the 25 worst hexagons; thick outline = no camera site within ~700 m. Data: City of Chicago.",
         fontsize=7.5, color="#666666", wrap=True)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(FIG / "ksi_hexes_and_cameras.png", dpi=200, bbox_inches="tight")
plt.show()
""")

md(r"""
## 7 · Save

Notebook 02 reads these.
""")

code(r"""
ksi.drop(columns=["latitude", "longitude"]).to_file(OUT / "ksi_crashes.gpkg", driver="GPKG")
sites.reset_index().to_file(OUT / "camera_sites.gpkg", driver="GPKG")
cams.to_file(OUT / "cameras.gpkg", driver="GPKG")
top.drop(columns="geometry").to_csv(RES / "worst_hexagons.csv", index=False)
print("saved to", OUT, "and", RES)
""")

md(r"""
## What's next

**Notebook 02 (did the new cameras help?):** compare KSI crashes near the 20 sites added in 2023 and the 48 added in 2025, before vs after they went live. Two traps to plan for:
- **Regression to the mean.** If the city put cameras where crashes had just spiked, crashes would likely have fallen there anyway. We need comparison places: spots that looked similar before but got no camera.
- **Citywide trends.** Whatever section 2 shows for the city as a whole, a change near a camera only counts if it's bigger than the change elsewhere.

**A question for later:** Illinois law only allows Chicago's speed cameras in "safety zones" near parks and schools. Some of the worst places may not be legally eligible, which would mean the camera program *can't* reach them.
""")

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3 (geo)", "language": "python", "name": "python3"}},
      "nbformat": 4, "nbformat_minor": 5}
out = Path(__file__).resolve().parents[1] / "notebooks" / "01-cameras-and-crashes.ipynb"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)
