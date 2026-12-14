# Chicago's Speed Cameras Mostly Miss Its Deadliest Streets

Where Chicago's crashes kill or seriously injure people, where its 209 speed cameras are, whether the cameras added in 2023 and 2025 made their streets safer, and whether Illinois law would let the city put a camera where people are dying.

Write-up: https://bergstromgis.com/work/chicago-speed-cameras.html

| Finding | |
|---|---|
| Crashes that killed or seriously injured someone (KSI), 2018 to November 2026 | 17,502 |
| People killed in them | 1,157 |
| KSI crashes within 400 m of a running camera / share of city land that close | 10.9% / 12.1% |
| Top-25 worst places with no camera within 700 m | 13 |
| Change in KSI crashes near the 42 new camera sites vs matched places (95% interval) | 17% fewer (37% fewer to 6% more) |
| KSI crashes inside a legal safety zone / probably inside | 49% / 35% |
| Deaths between midnight and 5am, when no camera may legally run | 28% |

## Data

- **Crashes, cameras, tickets, parks, community areas:** City of Chicago Data Portal: Traffic Crashes - Crashes (`85ca-t3if`), Speed Camera Locations (`4i42-qv3h`), Speed Camera Violations (`hhkd-xvj4`), CPD_Parks (`ejsh-fztr`), Community Areas (`igwz-8jzy`). Downloaded December 14, 2026.
- **School grounds and main streets:** © OpenStreetMap contributors.
- **Law:** 625 ILCS 5/11-208.8, as amended through Public Act 104-787 (effective August 7, 2026).

The downloads aren't in this repo because of their size. The notebooks fetch them into `data/`.

## How it works

Run the notebooks in order in JupyterLab (Run All). Each one saves what the next one needs.

1. `notebooks/01-cameras-and-crashes.ipynb` downloads the crashes and cameras, groups cameras within 100 m into 173 sites, and counts KSI crashes per H3 hexagon (resolution 8) to find the worst places and which of them have no camera.
2. `notebooks/02-before-after.ipynb` compares crashes before and after the 2023 and 2025 camera batches. Each new site (skipping those within 800 m of an older camera) is matched with 5 places on main streets with a similar crash history, and the result is a ratio of ratios with a site-level bootstrap. It also checks how the effect changes at 200, 400 and 800 m.
3. `notebooks/03-camera-eligibility.ipynb` draws the legal safety zones (1/8 mile from school grounds or Park District land, plus a 200 m allowance for the next-intersection rule), excludes Lake Shore Drive and the expressways, and checks which crashes fall inside a zone and inside the hours a camera may run.
4. `make_figures.py` draws the dark figures for the write-up from the saved results.

`.tools/` holds the scripts that generate the notebooks, and `site/` holds the script that builds the page on bergstromgis.com.

## Caveats

Counts, not rates: there's no adjustment for traffic volume. Distances are straight lines. The safety zones are approximations, using OpenStreetMap school grounds instead of legal property lines. About 1% of crashes have no location, and expressway crashes are mostly handled by the Illinois State Police and aren't in this data. The before-and-after results are early: every 95% interval still includes no effect.

Map and analysis by Brian Bergstrom.
