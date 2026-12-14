import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "id": f"c{len(cells):02d}", "metadata": {}, "source": s.strip("\n")})
def code(s): cells.append({"cell_type": "code", "id": f"c{len(cells):02d}", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md(r"""
# 03 · Where can a speed camera legally go?

Notebook 01 found that many of the deadliest places in Chicago have no speed camera nearby. This notebook asks whether **state law would even allow one there.**

**The rule** (Illinois Vehicle Code, 625 ILCS 5/11-208.8, as amended through P.A. 104-787, effective 8/7/2026; text from the General Assembly's mirror at `ftp.ilga.gov/ILCS/Ch 0625/Act 0005/062500050K11-208.8.html`):
- Cameras may only operate in a **safety zone**: within **one-eighth of a mile (201 m)** of the property line of any public or private elementary or secondary school (or school-district land used for education), or of **park-district land used for recreation**.
- If any part of a roadway is inside that distance, the zone runs along the road **to the far side of the next intersection**.
- **Never** on Lake Shore Drive, on controlled-access highways with 8 or more lanes, or (since 2026) on a road whose 30 mph limit was lowered by local ordinance without a traffic study.
- **Hours:** school zones only on school days, 6am to 8:30pm (9pm on Fridays). Park zones from one hour before the park opens to one hour after it closes.
- Only in cities of 1,000,000 or more people, which in Illinois means only Chicago.

**Data:** KSI crashes and camera sites from notebook 01; school grounds from OpenStreetMap (read with DuckDB, as in notebook 02); park-district land from the City of Chicago's *CPD_Parks* layer (`ejsh-fztr`).

**To run:** run notebook 01 first, then **Run All** here (under a minute).

Judgement calls are marked **Choice:**.
""")

code(r"""
import json, urllib.request, warnings
from pathlib import Path
warnings.filterwarnings("ignore", category=DeprecationWarning)

import duckdb
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shapely

ZONE = 201.2          # one-eighth of a mile, in metres
EXTENSION = 200       # extra distance for "to the next intersection" (upper bound; see section 3)
NEAR = 400            # same "near a camera" distance as notebook 01
PARK_OPEN, PARK_CLOSE = 6, 23   # assumed park hours (6am-11pm), so park-zone cameras run 5am to midnight
UTM = 26916
OSM = Path.home() / "transit-access" / "data" / "chicagoland.osm.pbf"

ROOT = Path.home() / "speed-cameras"
RAW, OUT, FIG, RES = ROOT / "data" / "raw", ROOT / "data", ROOT / "figures", ROOT / "results"

ksi = gpd.read_file(OUT / "ksi_crashes.gpkg")
ksi["crash_date"] = pd.to_datetime(ksi.crash_date)
sites = gpd.read_file(OUT / "camera_sites.gpkg")
ca = gpd.read_file(RAW / "community_areas.geojson").to_crs(UTM)
city = ca.union_all()
print(f"{len(ksi):,} KSI crashes, {len(sites)} camera sites")
""")

md(r"""
## 1 · Schools

Every OpenStreetMap feature tagged `amenity=school`: school grounds drawn as areas, the outer edges of schools mapped as multipart areas, and schools mapped only as a point.

**Choice: OpenStreetMap grounds stand in for property lines.** The law measures from the property line. A mapped school area usually follows the fence or lot, which is close; a school mapped only as a point is treated as a 30 m circle, which understates its grounds. `amenity=school` covers public and private K-12 schools, and occasionally an early-learning center, which slightly overstates the zones.
""")

code(r"""
con = duckdb.connect()
con.sql("INSTALL spatial; LOAD spatial; SET enable_progress_bar = false;")
q = f'''
WITH s AS (SELECT kind, id, refs, ref_roles, ref_types, lat, lon FROM ST_ReadOSM('{OSM}') WHERE tags['amenity'] = 'school'),
rel AS (SELECT unnest(refs) AS way_id, unnest(ref_roles) AS role, unnest(ref_types) AS typ FROM s WHERE kind = 'relation'),
need AS (SELECT id FROM s WHERE kind = 'way' UNION SELECT way_id FROM rel WHERE role = 'outer' AND typ = 'way'),
w AS (SELECT id, unnest(refs) AS ref, unnest(generate_series(1, len(refs))) AS i
      FROM ST_ReadOSM('{OSM}') WHERE kind = 'way' AND id IN (SELECT id FROM need)),
n AS (SELECT id, lat, lon FROM ST_ReadOSM('{OSM}') WHERE kind = 'node' AND lat BETWEEN 41.6 AND 42.1 AND lon BETWEEN -88.0 AND -87.5)
SELECT w.id, list(n.lon ORDER BY w.i) AS xs, list(n.lat ORDER BY w.i) AS ys
FROM w JOIN n ON w.ref = n.id GROUP BY w.id ORDER BY w.id
'''
ways = con.sql(q).df()
def shape(xs, ys):
    pts = list(zip(xs, ys))
    if len(pts) >= 4 and pts[0] == pts[-1]:
        return shapely.Polygon(pts)
    return shapely.LineString(pts) if len(pts) >= 2 else None
school_geoms = [g for g in (shape(x, y) for x, y in zip(ways["xs"], ways["ys"])) if g is not None]
nodes = con.sql(f"SELECT lon, lat FROM ST_ReadOSM('{OSM}') WHERE kind = 'node' AND tags['amenity'] = 'school' ORDER BY id").df()

schools = gpd.GeoDataFrame(geometry=school_geoms, crs=4326).to_crs(UTM)
school_pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(nodes.lon, nodes.lat), crs=4326).to_crs(UTM)
school_pts["geometry"] = school_pts.buffer(30)
schools = pd.concat([schools, school_pts], ignore_index=True)
near_city = city.buffer(ZONE + EXTENSION)
schools = schools[schools.intersects(near_city)]
print(f"{len(schools):,} school shapes in or near Chicago ({len(school_pts[school_pts.intersects(near_city)]):,} of them points)")
""")

md(r"""
## 2 · Park-district land

The Chicago Park District's park boundaries (`ejsh-fztr`, last updated 2022).
""")

code(r"""
park_file = RAW / "cpd_parks.geojson"
if not park_file.exists():
    urllib.request.urlretrieve("https://data.cityofchicago.org/resource/ejsh-fztr.geojson?$limit=5000", park_file)
parks = gpd.read_file(park_file).to_crs(UTM)
print(f"{len(parks):,} parks, {parks.area.sum() / 1e6:,.1f} km²")
""")

md(r"""
## 3 · The safety zones

**Choice: two versions of the zone.**
- **Inside the zone:** within 201 m of a school or park. Cameras are definitely allowed (unless the road is excluded).
- **Possibly inside:** a further 200 m. The law extends the zone along any road that enters it "to the furthest portion of the next furthest intersection". A typical Chicago block is 100-200 m, so 200 m more covers most extensions. It's measured in every direction, though, not just along the road, so it's an **upper bound**: some of this band is really outside.

Crashes on Lake Shore Drive, the Chicago Skyway and expressways are **excluded by law**, whatever their distance. (Expressway crashes are mostly handled by the Illinois State Police and barely appear in this data.)
""")

code(r"""
school_zone = schools.buffer(ZONE).union_all()
park_zone = parks.buffer(ZONE).union_all()
zone = shapely.union(school_zone, park_zone)
for g in (school_zone, park_zone, zone): shapely.prepare(g)
zone_plus = zone.buffer(EXTENSION)

excluded_road = ksi.street.fillna("").str.contains("LAKE SHORE|SKYWAY|EXPY|EXPRESSWAY", regex=True)
in_zone = ksi.within(zone)
in_plus = ksi.within(zone_plus)
ksi["eligibility"] = np.select([excluded_road, in_zone, in_plus],
                               ["excluded road (Lake Shore Drive, expressway)", "inside a safety zone", "possibly inside (next-intersection rule)"],
                               "outside every safety zone")
ksi["zone_type"] = np.select([ksi.within(park_zone), ksi.within(school_zone)], ["park", "school"], "")

city_area = city.area
print(f"Safety zones cover {zone.intersection(city).area / city_area:.0%} of Chicago's land "
      f"({zone_plus.intersection(city).area / city_area:.0%} including the extra 200 m).")
order = ["inside a safety zone", "possibly inside (next-intersection rule)", "outside every safety zone",
         "excluded road (Lake Shore Drive, expressway)"]
tab = ksi.groupby("eligibility").agg(ksi_crashes=("crash_record_id", "size"), people_killed=("injuries_fatal", "sum")).reindex(order)
tab["% of KSI crashes"] = (100 * tab.ksi_crashes / tab.ksi_crashes.sum()).round(1)
tab
""")

md(r"""
## 4 · Hours

Even inside a zone, a camera may only ticket during set hours. Park-zone cameras can run from an hour before the park opens to an hour after it closes; school-zone cameras only on school days, 6am to 8:30pm.

**Choice: approximate hours.** Park hours are assumed to be 6am-11pm (`PARK_OPEN`, `PARK_CLOSE`), so a park-zone camera can run 5am to midnight. School days are approximated as weekdays outside July 1 to August 20. Where a crash is near both a park and a school, the park's longer hours apply.
""")

code(r"""
t = ksi.crash_date
hour = t.dt.hour + t.dt.minute / 60
school_day = (t.dt.weekday < 5) & ~((t.dt.month == 7) | ((t.dt.month == 8) & (t.dt.day <= 20)))
school_end = np.where(t.dt.weekday == 4, 21, 20.5)
park_hours = (hour >= PARK_OPEN - 1) & (hour < PARK_CLOSE + 1)
school_hours = school_day & (hour >= 6) & (hour < school_end)
eligible = ksi.eligibility.isin(["inside a safety zone", "possibly inside (next-intersection rule)"])
# school-only zones use school hours; park zones, and crashes in the 200 m "possibly" band, use park hours
ksi["enforceable_hours"] = eligible & np.where(ksi.zone_type == "school", school_hours, park_hours)

e = ksi[eligible]
print(f"Of {len(e):,} KSI crashes inside or possibly inside a zone, {e.enforceable_hours.mean():.0%} happened "
      "during hours a camera there could be on.")
print(f"KSI crashes between midnight and 5am, citywide: {((hour >= 0) & (hour < 5)).mean():.0%} of all, "
      f"and {ksi.loc[(hour >= 0) & (hour < 5), 'injuries_fatal'].sum() / ksi.injuries_fatal.sum():.0%} of deaths.")
""")

md(r"""
## 5 · The 25 worst places from notebook 01

The same H3 hexagons and ranking as notebook 01. For each: what share of its KSI crashes fall inside a zone, possibly inside, outside, or on an excluded road, and whether a camera site is near today.
""")

code(r"""
hexes = ksi.groupby("hex").agg(ksi=("crash_record_id", "size"), killed=("injuries_fatal", "sum"),
                               streets=("street", lambda s: ", ".join(s.value_counts().index[:3])))
top = hexes.sort_values(["ksi", "killed"], ascending=False).head(25).copy()
top.insert(0, "rank", range(1, len(top) + 1))
share = pd.crosstab(ksi.hex, ksi.eligibility, normalize="index").reindex(columns=order, fill_value=0)
short = {"inside a safety zone": "% inside", "possibly inside (next-intersection rule)": "% possibly",
         "outside every safety zone": "% outside", "excluded road (Lake Shore Drive, expressway)": "% excluded road"}
top = top.join((100 * share).round(0).rename(columns=short))
cent = ksi[ksi.hex.isin(top.index)].groupby("hex").geometry.apply(lambda g: g.union_all().centroid)
top["camera within ~700 m"] = [sites.distance(cent[h]).min() <= NEAR + 300 for h in top.index]
top.reset_index(drop=True)
""")

md(r"""
## 6 · Where a camera is allowed but missing

KSI crashes **inside a safety zone**, on a road that isn't excluded, and more than 400 m from any camera site running today. Grouped by hexagon: these are the places where the law would allow a camera and there isn't one.
""")

code(r"""
cx, cy = ksi.geometry.x.values[:, None], ksi.geometry.y.values[:, None]
ksi["m_to_camera_now"] = np.hypot(cx - sites.geometry.x.values[None, :], cy - sites.geometry.y.values[None, :]).min(axis=1)
gap = ksi[(ksi.eligibility == "inside a safety zone") & (ksi.m_to_camera_now > NEAR)]
gap_hex = gap.groupby("hex").agg(ksi_in_zone_no_camera=("crash_record_id", "size"), killed=("injuries_fatal", "sum"),
                                 pedestrian=("first_crash_type", lambda s: (s == "PEDESTRIAN").sum()),
                                 streets=("street", lambda s: ", ".join(s.value_counts().index[:3])))
gap_top = gap_hex.sort_values(["ksi_in_zone_no_camera", "killed"], ascending=False).head(15)
print(f"{len(gap):,} KSI crashes ({len(gap) / len(ksi):.0%}) were inside a safety zone with no camera within {NEAR} m today.")
gap_top.reset_index(drop=True)
""")

md(r"""
## 7 · Map

Safety zones in darker grey, the 200 m 'possibly' band in lighter grey. Each KSI crash, 2018 to November 2026, is a dot: **blue** inside a zone, **orange** outside every zone (the band that might be covered by the next-intersection rule is included with "inside" here, as the generous reading), **dark grey** on Lake Shore Drive or an expressway.
""")

code(r"""
BLUE, ORANGE, GREY = "#257de0", "#f47230", "#5c5c5c"
fig, ax = plt.subplots(figsize=(8.5, 11))
ca.plot(ax=ax, facecolor="#f5f5f5", edgecolor="none")
gpd.GeoSeries([zone_plus.intersection(city)], crs=UTM).plot(ax=ax, color="#e8e8e8", edgecolor="none")
gpd.GeoSeries([zone.intersection(city)], crs=UTM).plot(ax=ax, color="#d2d2d2", edgecolor="none")
ca.boundary.plot(ax=ax, color="white", linewidth=0.5)
groups = [("inside", eligible, BLUE), ("outside every safety zone", ksi.eligibility == "outside every safety zone", ORANGE),
          ("excluded road", excluded_road, GREY)]
for label, mask, col in groups:
    ksi[mask].plot(ax=ax, color=col, markersize=1.6, linewidth=0, zorder=3)
ax.set_axis_off()
n_in, n_out, n_ex = eligible.sum(), (ksi.eligibility == "outside every safety zone").sum(), excluded_road.sum()
handles = [plt.Rectangle((0, 0), 1, 1, color="#d2d2d2"), plt.Rectangle((0, 0), 1, 1, color="#e8e8e8")] + [
    plt.Line2D([], [], marker="o", color="none", markerfacecolor=c, markeredgecolor="none", markersize=6) for c in (BLUE, ORANGE, GREY)]
ax.legend(handles, ["safety zone (within 1/8 mile of a school or park)", "possibly in a zone (next-intersection rule, upper bound)",
                    f"KSI crash inside or possibly inside a zone ({n_in:,})",
                    f"KSI crash outside every zone ({n_out:,})",
                    f"KSI crash on Lake Shore Drive or an expressway ({n_ex:,})"],
          loc="lower left", frameon=False, fontsize=8.5)
ax.set_title("Where Illinois law allows Chicago's speed cameras,\nand where people are killed or seriously injured",
             loc="left", fontsize=13, color="#191919")
fig.text(0.02, 0.02, "KSI crashes 2018 to November 2026. Zones: 1/8 mile (201 m) from school grounds (OpenStreetMap) and Park District land "
         "(City of Chicago); 'possibly inside' adds 200 m for the next-intersection rule. 625 ILCS 5/11-208.8.",
         fontsize=7.5, color="#666666", wrap=True)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(FIG / "safety_zones_and_ksi.png", dpi=200, bbox_inches="tight")
plt.show()
""")

md(r"""
## 8 · Save
""")

code(r"""
ksi[["crash_record_id", "crash_date", "injuries_fatal", "street", "hex", "eligibility", "zone_type",
     "enforceable_hours", "m_to_camera_now", "geometry"]].to_file(OUT / "ksi_eligibility.gpkg", driver="GPKG")
gpd.GeoDataFrame({"zone": ["inside", "possibly inside"]}, geometry=[zone, zone_plus], crs=UTM).to_file(OUT / "safety_zones.gpkg", driver="GPKG")
top.to_csv(RES / "worst_hexagons_eligibility.csv")
gap_top.to_csv(RES / "allowed_but_no_camera.csv")
print("saved")
""")

md(r"""
## What's next

- **Check a few places by eye.** For the "allowed but no camera" list, look at a street view: is there really a school or park within a block, and is the road a normal city street?
- **Write it up.** With notebooks 01-03, the story has three parts: where people get hurt, whether the cameras help, and where the law lets them go.
""")

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3 (geo)", "language": "python", "name": "python3"}},
      "nbformat": 4, "nbformat_minor": 5}
out = Path(__file__).resolve().parents[1] / "notebooks" / "03-camera-eligibility.ipynb"
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)
