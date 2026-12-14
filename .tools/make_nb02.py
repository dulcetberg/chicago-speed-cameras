import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "id": f"c{len(cells):02d}", "metadata": {}, "source": s.strip("\n")})
def code(s): cells.append({"cell_type": "code", "id": f"c{len(cells):02d}", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md(r"""
# 02 · Did the new cameras make those places safer?

Chicago added speed cameras at **18 sites in 2023** and **47 sites in 2025**. For each one, we compare injury crashes nearby **before vs after** it went live.

A plain before/after would mislead in two ways:
1. **Crashes fell citywide** (notebook 01, section 2). A site could look better just because the whole city did.
2. **Regression to the mean.** If a camera went where crashes had just spiked, crashes there would probably drop back anyway.

So every camera site gets **5 comparison places**: spots on main streets with no camera nearby that had a similar number of crashes beforehand, *including* a similar recent level, which protects against picking spots that were on a temporary spike. The comparison places tell us what "no camera" looks like over the same months. The result is a **ratio of ratios**:

> (after ÷ before, near cameras) ÷ (after ÷ before, at comparison places)

Below 1 = crashes fell more near the new cameras than at similar places without one.

**Data:** notebook 01's camera sites, plus a new download: every crash with any injury, 2018 to November 2026 (about 150,000). Main streets come from OpenStreetMap (the Chicagoland extract in `~/transit-access`), read with DuckDB.

**To run:** run notebook 01 first. Then **Run All** here (a few minutes, mostly the download).

Judgement calls are marked **Choice:**.
""")

code(r"""
import json, urllib.parse, urllib.request, warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
from pathlib import Path

import duckdb
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shapely

START, END = "2018-01-01", "2026-12-01"
PULLED = "2026-12-14"
NEAR = 400            # metres around a site or comparison place where crashes are counted
CLEAR = 800           # comparison places must be at least this far from any camera site
SPACING = 400         # candidate comparison places every this many metres along main streets
K = 5                 # comparison places per camera site
WARNING_DAYS = 30     # new cameras issue warnings, not tickets, for their first 30 days: left out
MATCH_RECENT = True   # match the 2025 sites on 2023-24 too (the two years right before they went live); see section 5
UTM = 26916
OSM = Path.home() / "transit-access" / "data" / "chicagoland.osm.pbf"

ROOT = Path.home() / "speed-cameras"
RAW, OUT, FIG, RES = ROOT / "data" / "raw", ROOT / "data", ROOT / "figures", ROOT / "results"
rng = np.random.default_rng(1)

def soql_paged(dataset, select, where, order, page=50000):
    rows, offset = [], 0
    while True:
        q = f"SELECT {select} WHERE {where} ORDER BY {order} LIMIT {page} OFFSET {offset}"
        url = f"https://data.cityofchicago.org/resource/{dataset}.json?" + urllib.parse.urlencode({"$query": q})
        part = json.loads(urllib.request.urlopen(url, timeout=300).read())
        rows += part
        print(f"  {len(rows):,} rows", end="\r")
        if len(part) < page:
            return pd.DataFrame(rows)
        offset += page
""")

md(r"""
## 1 · Load

Camera sites from notebook 01, and all injury crashes (any severity, so the counts are big enough to compare; KSI alone is often 1-2 a year near one site).
""")

code(r"""
sites = gpd.read_file(OUT / "camera_sites.gpkg")
sites["go_live_date"] = pd.to_datetime(sites.go_live_date)
ca = gpd.read_file(RAW / "community_areas.geojson").to_crs(UTM)
city = ca.union_all()

inj_file = RAW / f"injury_crashes_{PULLED}.csv"
if not inj_file.exists():
    soql_paged("85ca-t3if", "crash_record_id, crash_date, latitude, longitude, most_severe_injury, first_crash_type",
               f"crash_date >= '{START}' AND crash_date < '{END}' AND injuries_total > 0", "crash_record_id"
               ).to_csv(inj_file, index=False)
crashes = pd.read_csv(inj_file, parse_dates=["crash_date"]).dropna(subset=["latitude", "longitude"])
crashes = crashes[(crashes.latitude > 41.6) & (crashes.longitude < -87.5)]
crashes = gpd.GeoDataFrame(crashes, geometry=gpd.points_from_xy(crashes.longitude, crashes.latitude), crs=4326).to_crs(UTM)
crashes["ksi"] = crashes.most_severe_injury.isin(["FATAL", "INCAPACITATING INJURY"])
print(f"{len(crashes):,} injury crashes with a location, {crashes.ksi.sum():,} of them KSI")
""")

md(r"""
## 2 · Which camera sites to test

**Choice: only sites standing on their own.** A 2023 or 2025 site within 800 m of an older camera already had a camera's effect nearby before it went live, so its "before" isn't camera-free. Those are left out.
""")

code(r"""
new = sites[sites.batch.isin(["2023", "2025"])].copy()
older = sites[~sites.index.isin(new.index)]
def near_earlier(r):
    earlier = sites[(sites.go_live_date < r.go_live_date) & (sites.index != r.name)]
    return earlier.distance(r.geometry).min() < CLEAR if len(earlier) else False
new["near_older_camera"] = new.apply(near_earlier, axis=1)
treated = new[~new.near_older_camera].copy()
treated["place"] = "site_" + treated.index.astype(str)
print(new.groupby("batch").near_older_camera.agg(["size", "sum"]).rename(columns={"size": "new sites", "sum": "left out (older camera within 800 m)"}))
""")

md(r"""
## 3 · Candidate comparison places

Points every 400 m along Chicago's main streets (OpenStreetMap `primary`, `secondary` and `tertiary` roads; `trunk` roads such as Lake Shore Drive, and expressways, are left out). A candidate must be at least 800 m from **every** camera site, including the new ones, so cameras don't affect the comparison.

**Choice:** this doesn't check the legal rule that cameras sit near parks and schools. Most main-street spots in Chicago are near one or the other, and notebook 03 can test it properly.
""")

code(r"""
con = duckdb.connect()
con.sql("INSTALL spatial; LOAD spatial; SET enable_progress_bar = false;")
lines = con.sql(f'''
WITH w AS (
    SELECT id, tags['highway'] AS hw, unnest(refs) AS ref, unnest(generate_series(1, len(refs))) AS i
    FROM ST_ReadOSM('{OSM}') WHERE kind = 'way' AND tags['highway'] IN ('primary', 'secondary', 'tertiary')),
n AS (
    SELECT id, lat, lon FROM ST_ReadOSM('{OSM}')
    WHERE kind = 'node' AND lat BETWEEN 41.64 AND 42.03 AND lon BETWEEN -87.95 AND -87.52)
SELECT w.id, any_value(w.hw) AS hw, ST_AsWKB(ST_MakeLine(list(ST_Point(n.lon, n.lat) ORDER BY w.i))) AS wkb
FROM w JOIN n ON w.ref = n.id GROUP BY w.id HAVING count(*) >= 2
ORDER BY w.id   -- fixed order, so the candidate points (and the matches) are the same every run
''').df()
streets = gpd.GeoDataFrame(lines[["id", "hw"]], geometry=gpd.GeoSeries.from_wkb(lines.wkb.apply(bytes)), crs=4326).to_crs(UTM)
streets = streets[streets.intersects(city)]
print(f"{len(streets):,} main-street segments in Chicago, {streets.length.sum() / 1000:,.0f} km")

merged = shapely.line_merge(shapely.union_all(streets.geometry.values))
parts = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
pts = [ln.interpolate(d) for ln in parts for d in np.arange(SPACING / 2, ln.length, SPACING)]
cand = gpd.GeoDataFrame(geometry=pts, crs=UTM)
cand = cand[cand.within(city)]
# thin out points closer than ~300 m (where two streets' points crowd together)
cell = (cand.geometry.x // 300).astype(int).astype(str) + "_" + (cand.geometry.y // 300).astype(int).astype(str)
cand = cand[~cell.duplicated()]
dist = cand.geometry.apply(lambda p: sites.distance(p).min())
cand = cand[dist >= CLEAR].reset_index(drop=True)
cand["place"] = "cand_" + cand.index.astype(str)
print(f"{len(cand):,} candidate comparison places")
""")

md(r"""
## 4 · Count crashes around every place

For each camera site and candidate: injury crashes (and KSI crashes) within 400 m, by date.
""")

code(r"""
places = pd.concat([treated[["place", "geometry"]], cand[["place", "geometry"]]], ignore_index=True)
places = gpd.GeoDataFrame(places, crs=UTM)
circles = places.copy(); circles["geometry"] = places.buffer(NEAR)
hits = gpd.sjoin(crashes[["crash_date", "ksi", "geometry"]], circles, predicate="within")[["place", "crash_date", "ksi"]]
print(f"{len(hits):,} (crash, place) pairs")

def count(place_dates, lo, hi, col=None):
    h = hits[(hits.crash_date >= lo) & (hits.crash_date < hi)]
    if col: h = h[h[col]]
    return h.groupby("place").size().reindex(place_dates, fill_value=0)

# matching windows per batch: (whole before period, its last two years)
all_places = places.place
WINDOWS = {"2023": [("2018-01-01", "2023-01-01"), ("2021-01-01", "2023-01-01")],
           "2025": [("2018-01-01", "2025-01-01"), ("2023-01-01", "2025-01-01")] if MATCH_RECENT
                   else [("2018-01-01", "2023-01-01"), ("2021-01-01", "2023-01-01")]}
feat = {b: pd.DataFrame({f"{lo[:4]}-{int(hi[:4]) - 1}": count(all_places, lo, hi) for lo, hi in w})
        for b, w in WINDOWS.items()}
SUFFIX = "_recent" if MATCH_RECENT else ""
for b, w in WINDOWS.items():
    print(f"{b} sites matched on injury crashes in", " and ".join(f"{lo[:4]}-{int(hi[:4]) - 1}" for lo, hi in w))
""")

md(r"""
## 5 · Match each camera site to 5 comparison places

**Choice: matching on crash counts.** Each camera site gets the 5 candidates closest in (a) injury crashes over its whole "before" period and (b) injury crashes in the last two years of it:
- **2023 sites:** 2018-2022, and 2021-2022.
- **2025 sites** (with `MATCH_RECENT = True`): 2018-2024, and **2023-2024**, the two years right before they went live. The first run matched them on 2018-22 only, and the camera sites then rose faster than the comparison places in 2023-24: a sign the city put cameras where crashes had just gone up. Matching on 2023-24 picks comparison places that rose too, so both groups start from the same spike and regression to the mean affects both alike.

Counts are square-rooted first so big and small places are matched on the same footing. A candidate can serve more than one site.

The balance table checks that it worked: the two groups should look alike **before**. One trade-off: with `MATCH_RECENT`, the 2025 groups match in the years right before go-live by construction, so the chart's "do the lines move together before go-live" check is no longer an independent test for them. Set `MATCH_RECENT = False` to get the first run's version (saved under a different file name, so both can be compared at the end).
""")

code(r"""
cand_ids = cand.place.values
matches = []
for site, b in zip(treated.place, treated.batch):
    f = np.sqrt(feat[b])
    d = np.sqrt(((f.loc[cand_ids].values - f.loc[site].values) ** 2).sum(axis=1))
    for c in cand_ids[np.argsort(d, kind="stable")[:K]]:
        matches.append((site, c))
matches = pd.DataFrame(matches, columns=["site", "place"])
golive = treated.set_index("place").go_live_date
batch = treated.set_index("place").batch
matches["go_live"] = matches.site.map(golive)

def per_year(place, lo, hi, col=None):
    n = count(pd.Index([place]), lo, hi, col).iloc[0]
    return n / ((pd.Timestamp(hi) - pd.Timestamp(lo)).days / 365.25)

def balance_row(b):
    s = treated[treated.batch == b]
    m = matches[matches.site.isin(s.place)]
    rows = {}
    for label, lo, hi in [("2018-22", "2018-01-01", "2023-01-01"), ("2023 to go-live", "2023-01-01", None)]:
        if hi is None:
            if b == "2023": continue
            ts = [per_year(p, lo, g) for p, g in zip(s.place, s.go_live_date)]
            cs = [per_year(p, lo, g) for p, g in zip(m.place, m.go_live)]
        else:
            ts = [per_year(p, lo, hi) for p in s.place]
            cs = [per_year(p, lo, hi) for p in m.place]
        rows[f"camera sites, {label}"] = np.mean(ts)
        rows[f"comparison, {label}"] = np.mean(cs)
    return pd.Series(rows, name=f"{b} batch ({len(s)} sites)")

print("Injury crashes per year within 400 m, average per place:")
pd.concat([balance_row(b) for b in ["2023", "2025"]], axis=1).round(1)
""")

md(r"""
## 6 · Before vs after

**Before:** January 2018 up to the go-live date. **After:** from 30 days after go-live (the warning period) to the end of November 2026. A comparison place uses its camera site's dates.

The interval comes from a **bootstrap**: resample the camera sites (each with its 5 comparison places) 2,000 times and recompute. If the 95% interval includes 1, the data can't tell a camera effect from no effect.
""")

code(r"""
def rates(place, g, col=None):
    before = per_year(place, START, g, col)
    after = per_year(place, pd.Timestamp(g) + pd.Timedelta(days=WARNING_DAYS), END, col)
    return before, after

def ratio_of_ratios(per_site):
    # per_site: one row per camera site (repeats allowed, for the bootstrap)
    t_change = per_site.t_after.sum() / per_site.t_before.sum()
    c_change = per_site.c_after.sum() / per_site.c_before.sum()
    return t_change / c_change, t_change, c_change

out = []
for col, label in [(None, "injury crashes"), ("ksi", "KSI crashes")]:
    rows = []
    for s, g in golive.items():
        b, a = rates(s, g, col); rows.append((s, s, True, b, a))
    for s, p, g in matches[["site", "place", "go_live"]].itertuples(index=False):
        b, a = rates(p, g, col); rows.append((s, p, False, b, a))
    tab = pd.DataFrame(rows, columns=["site", "place", "is_site", "before", "after"])
    per_site = pd.concat([tab[tab.is_site].set_index("site")[["before", "after"]].add_prefix("t_"),
                          (tab[~tab.is_site].groupby("site")[["before", "after"]].sum() / K).add_prefix("c_")], axis=1)
    for b in ["2023", "2025", "both"]:
        s_list = list(golive.index) if b == "both" else list(batch[batch == b].index)
        ps = per_site.loc[s_list]
        rr, t_change, c_change = ratio_of_ratios(ps)
        boot = [ratio_of_ratios(ps.iloc[rng.integers(0, len(ps), len(ps))])[0] for _ in range(2000)]
        lo, hi = np.nanpercentile(boot, [2.5, 97.5])
        out.append({"outcome": label, "batch": b, "sites": len(s_list),
                    "near cameras: after/before": t_change, "comparison: after/before": c_change,
                    "ratio of ratios": rr, "95% interval": f"{lo:.2f} to {hi:.2f}"})
result = pd.DataFrame(out).set_index(["outcome", "batch"])
result.to_csv(RES / f"before_after{SUFFIX}.csv")
result.style.format({"near cameras: after/before": "{:.2f}", "comparison: after/before": "{:.2f}", "ratio of ratios": "{:.2f}"})
""")

md(r"""
**How to read it:** "after/before" of 0.80 means 20% fewer crashes per year after than before. The ratio of ratios divides the camera sites' change by the comparison places' change: 0.90 would mean crashes near cameras fell about 10% more than at similar places without one.

KSI numbers are small near any one site, so expect wide intervals there.
""")

md(r"""
**First run vs this one.** If both versions have been run, here they are side by side for the 2025 sites (2023 sites are matched the same way in both).
""")

code(r"""
files = {"matched on 2018-22": RES / "before_after.csv", "matched incl. 2023-24": RES / "before_after_recent.csv"}
have = {k: pd.read_csv(f).set_index(["outcome", "batch"]) for k, f in files.items() if f.exists()}
if len(have) == 2:
    both = pd.concat({k: v.loc[(slice(None), "2025"), ["ratio of ratios", "95% interval"]].droplevel("batch")
                      for k, v in have.items()}, axis=1)
    both.columns = [f"{k}: {c}" for k, c in both.columns]
    display(both.round(2))
else:
    print("only one version run so far:", list(have))
""")

md(r"""
## 7 · Chart: crashes by year around go-live

Average injury crashes per year, per place, lined up on each camera's go-live date. Year 0 is the first 12 months with the camera, year -1 the 12 months before it, and so on. Each group is shown as a share of its own average before go-live (= 100), so the two lines can be compared directly.

**What to look for:** before go-live the two lines should move together; that's the check that the comparison places are a fair stand-in. After go-live, a camera effect shows up as the blue line falling below the orange.

**Choice: whole years.** Quarterly counts swing with the seasons and with chance, which hides everything. Only complete 12-month periods are shown, and only those that at least half the sites have, so the 2025 cameras get just one "after" year.
""")

code(r"""
def yearly(place_go):
    cols = []
    for p, g in place_go:
        g = pd.Timestamp(g)
        h = hits[hits.place == p]
        yr = np.floor((h.crash_date - g).dt.days / 365.25).astype(int)
        first = int(np.ceil((pd.Timestamp(START) - g).days / 365.25))      # first complete year
        last = int(np.floor((pd.Timestamp(END) - g).days / 365.25)) - 1    # last complete year
        cols.append(yr.value_counts().reindex(range(first, last + 1), fill_value=0))
    df = pd.concat(cols, axis=1)
    return df.mean(axis=1), df.notna().sum(axis=1)

BLUE, ORANGE = "#257de0", "#f47230"
fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True)
for ax, b in zip(axes, ["2023", "2025"]):
    s_list = list(batch[batch == b].index)
    ts, tn = yearly([(s, golive[s]) for s in s_list])
    m = matches[matches.site.isin(s_list)]
    cs, _ = yearly(zip(m.place, m.go_live))
    keep = tn[tn >= len(s_list) / 2].index
    ts, cs = ts.reindex(keep), cs.reindex(keep)
    ts_i, cs_i = 100 * ts / ts[ts.index < 0].mean(), 100 * cs / cs[cs.index < 0].mean()
    ax.axvspan(-0.5, keep.max() + 0.5, color="#f3f3f3", lw=0)
    ax.text(-0.35, 0.02, "with camera", transform=ax.get_xaxis_transform(), fontsize=8, color="#666666")
    ax.axhline(100, color="#c8c8c8", lw=0.8)
    for y, col in [(cs_i, ORANGE), (ts_i, BLUE)]:
        ax.plot(y.index, y.values, color=col, lw=2, marker="o", markersize=6, markeredgecolor="white", markeredgewidth=1.5)
    # end labels, pushed apart if they'd overlap
    yt, yc = ts_i.values[-1], cs_i.values[-1]
    if abs(yt - yc) < 6:
        mid = (yt + yc) / 2; yt, yc = (mid + 3, mid - 3) if yt >= yc else (mid - 3, mid + 3)
    ax.text(keep.max() + 0.25, yt, "camera sites", color="#191919", fontsize=8.5, va="center")
    ax.text(keep.max() + 0.25, yc, "comparison", color="#191919", fontsize=8.5, va="center")
    ax.set_title(f"Cameras added in {b} ({len(s_list)} sites)", loc="left", fontsize=11, color="#191919")
    ax.set_xlabel("years from go-live (0 = first year with the camera)", fontsize=9, color="#666666")
    ax.set_xticks(list(keep))
    ax.set_xlim(keep.min() - 0.5, keep.max() + 1.6)
    for sp in ("top", "right"): ax.spines[sp].set_visible(False)
    ax.tick_params(labelsize=8, colors="#666666")
axes[0].set_ylabel("injury crashes per year\n(average before go-live = 100)", fontsize=9, color="#666666")
fig.suptitle("Injury crashes within 400 m, before and after a speed camera went live", x=0.01, ha="left",
             fontsize=13, color="#191919")
fig.text(0.01, -0.02, f"Each camera site vs {K} main-street places without a camera that had similar crash counts before it went live"
         + (" (2025 sites: including 2023-24). " if MATCH_RECENT else " (2018-22). ") +
         "Data: City of Chicago, OpenStreetMap.", fontsize=7.5, color="#666666")
fig.tight_layout()
fig.savefig(FIG / f"before_after_by_year{SUFFIX}.png", dpi=200, bbox_inches="tight")
plt.show()
""")

md(r"""
## 8 · Distance check: 200, 400 and 800 m

Everything above counts crashes within 400 m. If the cameras really prevent crashes, the effect should be **strongest close to the camera** and fade with distance: 200 m is mostly the camera's own block, 800 m takes in a lot of side streets and the stretch drivers have already sped back up on.

This redoes the counting, the matching and the before/after at each distance, for the same camera sites.

**Choice: comparison places get more room at 800 m.** An 800 m circle around a comparison place mustn't reach into a camera's 800 m circle, so at 800 m the candidates have to be at least 1,600 m from every camera site (at 200 and 400 m it's 800 m, as before). That leaves fewer candidates at 800 m, so its matches are looser.

The 400 m row repeats the main result; its interval can differ a little in the second decimal because the bootstrap draws different random samples.
""")

code(r"""
RADII = [200, 400, 800]
cand_dist = cand.geometry.apply(lambda p: sites.distance(p).min())

def per_site_rates(r):
    cands = cand[cand_dist >= max(CLEAR, 2 * r)]
    pl = gpd.GeoDataFrame(pd.concat([treated[["place", "geometry"]], cands[["place", "geometry"]]], ignore_index=True), crs=UTM)
    circ = pl.copy(); circ["geometry"] = pl.buffer(r)
    h = gpd.sjoin(crashes[["crash_date", "ksi", "geometry"]], circ, predicate="within")[["place", "crash_date", "ksi"]]

    def cnt(lo, hi):
        hh = h[(h.crash_date >= lo) & (h.crash_date < hi)]
        return hh.groupby("place").size().reindex(pl.place, fill_value=0)
    feats = {b: np.sqrt(pd.DataFrame({i: cnt(lo, hi) for i, (lo, hi) in enumerate(w)})) for b, w in WINDOWS.items()}

    ids, rows = cands.place.values, []
    for site, b, g in zip(treated.place, treated.batch, treated.go_live_date):
        f = feats[b]
        d = np.sqrt(((f.loc[ids].values - f.loc[site].values) ** 2).sum(axis=1))
        rows.append((site, site, True, b, g))
        rows += [(site, c, False, b, g) for c in ids[np.argsort(d, kind="stable")[:K]]]
    m = pd.DataFrame(rows, columns=["site", "place", "is_site", "batch", "go_live"])

    j = m.reset_index().merge(h, on="place", how="left")
    j["is_before"] = j.crash_date < j.go_live
    j["is_after"] = j.crash_date >= j.go_live + pd.Timedelta(days=WARNING_DAYS)
    yrs_before = (m.go_live - pd.Timestamp(START)).dt.days / 365.25
    yrs_after = (pd.Timestamp(END) - m.go_live - pd.Timedelta(days=WARNING_DAYS)).dt.days / 365.25
    out = {}
    for col, label in [(None, "injury crashes"), ("ksi", "KSI crashes")]:
        jj = j if col is None else j[j.ksi == True]
        mm = m.assign(before=jj[jj.is_before].groupby("index").size().reindex(m.index, fill_value=0) / yrs_before,
                      after=jj[jj.is_after].groupby("index").size().reindex(m.index, fill_value=0) / yrs_after)
        ps = pd.concat([mm[mm.is_site].set_index("site")[["before", "after"]].add_prefix("t_"),
                        (mm[~mm.is_site].groupby("site")[["before", "after"]].sum() / K).add_prefix("c_")], axis=1)
        ps["batch"] = mm[mm.is_site].set_index("site").batch
        out[label] = ps
    return out, len(cands)

rows = []
for r in RADII:
    rates_r, n_cand = per_site_rates(r)
    boot_rng = np.random.default_rng(1)
    for label, ps in rates_r.items():
        for b in ["2023", "2025", "both"]:
            sub = ps if b == "both" else ps[ps.batch == b]
            rr = ratio_of_ratios(sub)[0]
            boot = [ratio_of_ratios(sub.iloc[boot_rng.integers(0, len(sub), len(sub))])[0] for _ in range(2000)]
            lo, hi = np.nanpercentile(boot, [2.5, 97.5])
            rows.append({"radius": r, "outcome": label, "batch": b, "ratio": rr, "lo": lo, "hi": hi, "candidates": n_cand})
dist_check = pd.DataFrame(rows)
dist_check.to_csv(RES / f"distance_check{SUFFIX}.csv", index=False)

table = dist_check.assign(cell=lambda d: d.ratio.map("{:.2f}".format) + " (" + d.lo.map("{:.2f}".format) + " to "
                          + d.hi.map("{:.2f}".format) + ")")
print("Ratio of ratios (95% interval). Below 1 = fewer crashes near cameras than at comparison places.")
print("Candidates for comparison places:", dict(zip(dist_check.radius, dist_check.candidates)))
table.pivot(index=["outcome", "batch"], columns="radius", values="cell").rename(columns=lambda r: f"{r} m")
""")

code(r"""
fig, axes = plt.subplots(1, 2, figsize=(9, 3.8), sharey=True)
for ax, label in zip(axes, ["injury crashes", "KSI crashes"]):
    d = dist_check[(dist_check.outcome == label) & (dist_check.batch == "both")].reset_index(drop=True)
    x = np.arange(len(d))
    ax.axhline(1, color="#c8c8c8", lw=0.8)
    ax.text(-0.45, 1.005, "no difference", fontsize=8, color="#666666", ha="left", va="bottom")
    ax.vlines(x, d.lo, d.hi, color=BLUE, lw=2)
    ax.plot(x, d.ratio, "o", color=BLUE, markersize=8, markeredgecolor="white", markeredgewidth=1.5)
    for xi, v in zip(x, d.ratio):
        ax.text(xi + 0.1, v, f"{v:.2f}", fontsize=8.5, color="#191919", va="center")
    ax.set_xticks(x, [f"within {r} m" for r in d.radius])
    ax.set_xlim(-0.5, len(d) - 0.5)
    ax.set_title({"injury crashes": "All injury crashes", "KSI crashes": "Killed or seriously injured (KSI)"}[label], loc="left", fontsize=11, color="#191919")
    for sp in ("top", "right"): ax.spines[sp].set_visible(False)
    ax.tick_params(labelsize=8.5, colors="#666666")
axes[0].set_ylabel("ratio of ratios\n(below 1 = fewer crashes near cameras)", fontsize=9, color="#666666")
fig.suptitle(f"New speed cameras vs similar places without one, by distance ({len(treated)} sites, 2023 and 2025)",
             x=0.01, ha="left", fontsize=12, color="#191919")
fig.text(0.01, -0.03, "Dot: change near camera sites ÷ change at matched comparison places. Line: 95% bootstrap interval. "
         "Data: City of Chicago, OpenStreetMap.", fontsize=7.5, color="#666666")
fig.tight_layout()
fig.savefig(FIG / f"distance_check{SUFFIX}.png", dpi=200, bbox_inches="tight")
plt.show()
""")

md(r"""
## 9 · Save
""")

code(r"""
treated.drop(columns="near_older_camera").to_file(OUT / "tested_sites.gpkg", driver="GPKG")
cand.merge(matches[["place", "site"]], on="place").to_file(OUT / "comparison_places.gpkg", driver="GPKG")
print("saved", OUT / "tested_sites.gpkg", "and", OUT / "comparison_places.gpkg")
""")

md(r"""
## What's next

- **Map the matches** to sanity-check them: are the comparison places really similar streets (same width, same kind of neighborhood), or just similar crash counts?
- **Notebook 03 (where cameras can't go):** Illinois only allows these cameras within 1/8 mile of a park or school. Of the deadliest places from notebook 01, which are even eligible?
- **Speeding itself:** ticket counts per camera fall as drivers learn where it is. That's a separate measure of whether cameras change behaviour.
""")

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3 (geo)", "language": "python", "name": "python3"}},
      "nbformat": 4, "nbformat_minor": 5}
out = Path(__file__).resolve().parents[1] / "notebooks" / "02-before-after.ipynb"
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)
