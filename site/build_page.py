"""Build the bergstromgis.com page for the speed cameras post from draft/post.md.

Reuses the site's nav, hero, sidebar and footer from an existing case-study page so they
stay identical, converts the draft's small Markdown subset to HTML, and drops the dark
figures (from make_figures.py) in where the draft has [MAP: ...] / [CHART: ...] lines.

Writes into the gis-portfolio repo; commit and push are done separately.
Run:  ~/miniconda3/envs/geo/bin/python site/build_page.py
"""
import html
import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SITE = Path.home() / "gis-portfolio" / "docs"
TEMPLATE = SITE / "work" / "chicagoland-parking.html"
SLUG = "chicago-speed-cameras"
PAGE = SITE / "work" / f"{SLUG}.html"
ASSETS = SITE / SLUG
CARD = SITE / "images" / f"{SLUG}.jpg"
URL = f"https://bergstromgis.com/work/{SLUG}.html"
REPO = "https://github.com/dulcetberg/chicago-speed-cameras"
FIG = ROOT / "figures"

DESCRIPTION = ("Since 2018, 1,157 people have been killed in Chicago crashes. The city's speed cameras mostly miss "
               "the deadliest streets on the West Side, even though state law would allow cameras there. New "
               "cameras show signs of cutting serious crashes nearby, and 28% of deaths happen when no camera may run.")
OG_ALT = ("Dark map of Chicago divided into hexagons shaded blue by the number of serious crashes, brightest "
          "downtown and on the West Side, with orange dots for speed cameras. Several of the brightest West Side "
          "hexagons are outlined and have no camera.")

FIGURES = {
    "[MAP: KSI CRASHES]": ("ksi_map_dark.png", "01-ksi-map.webp", "",
        "Map of Chicago in hexagons shaded from dark to light blue by the number of crashes that killed or "
        "seriously injured someone since 2018, with orange dots for the 173 speed camera sites. The brightest "
        "hexagons are downtown and on the West Side around Garfield Park; the outlined West Side hexagons, among "
        "the worst in the city, have no camera nearby.",
        "Crashes that killed or seriously injured someone, 2018 to November 2026, in hexagons of about 0.74 km². "
        "Outlined: places in the city's worst 25 with no camera within 700 m."),
    "[CHART: DISTANCE CHECK]": ("distance_check_dark.png", "02-distance-check.webp", "wide",
        "Two dot-and-line charts comparing crashes near 42 new speed cameras with similar places without one. "
        "For all injury crashes the ratio is 0.88 within 200 m, 0.94 within 400 m and 1.00 within 800 m. For "
        "killed or seriously injured it is 0.69, 0.83 and 0.88. Every 95% interval crosses 1.",
        "Below 1 means crashes fell more near the new cameras than at the comparison places. The lines are 95% "
        "intervals, and every one still includes no difference."),
    "[MAP: SAFETY ZONES]": ("safety_zones_dark.png", "03-safety-zones.webp", "",
        "Map of Chicago with the legal speed camera safety zones around schools and parks shaded warm grey, "
        "covering most of the city, and serious crashes as dots: blue inside or probably inside a zone, orange "
        "outside every zone (clustered downtown), grey on Lake Shore Drive.",
        "Safety zones are within 1/8 mile of school grounds or Park District land; the darker band is a generous "
        "allowance for the law's next-intersection rule."),
}

STYLE = """<style>
  /* Page-local only. Every colour is a brand.css token. */
  .project-body figure { margin: 2rem 0 0.6rem; }
  .project-body figure img { display: block; width: 100%; height: auto; }
  .project-body figure.wide { max-width: none; width: min(100%, 1000px); }
  .project-body figcaption { font-size: 0.8rem; color: var(--text-muted); margin-top: 0.9rem; line-height: 1.55; max-width: 640px; }
  .figures { display: grid; grid-template-columns: repeat(4, 1fr); gap: 1px; background: var(--rule);
    border: 1px solid var(--rule); margin: 0 0 2rem; }
  .figures div { background: var(--bg-raised); padding: 1rem; }
  .figures b { display: block; font-family: var(--font-heading); font-size: 1.5rem; font-weight: 600;
    color: var(--text); font-variant-numeric: tabular-nums; }
  .figures span { display: block; font-size: 0.66rem; letter-spacing: 0.07em; text-transform: uppercase;
    color: var(--text-muted); margin-top: 0.35rem; line-height: 1.4; }
  @media (max-width: 720px) { .figures { grid-template-columns: repeat(2, 1fr); } }
</style>"""

STATS = [("17,502", "Crashes that killed or seriously injured someone since 2018"),
         ("1,157", "People killed in those crashes"),
         ("17%", "Fewer serious crashes near new cameras than expected (not yet conclusive)"),
         ("28%", "Of deaths happen late at night, when no camera may legally run")]


# ---------- tiny Markdown subset ----------
def inline(text):
    t = html.escape(text, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    t = re.sub(r"(https?://[^\s<)]+)", r'<a href="\1">\1</a>', t)
    return t


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def body_html(md):
    lines, i, out = md.split("\n"), 0, []
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln or ln.startswith("# ") or ln.startswith("*Subtitle:*") or ln.startswith("*Stats row:*"):
            i += 1
        elif ln in FIGURES:
            _, src, cls, alt, cap = FIGURES[ln]
            w, h = Image.open(ASSETS / src).size
            out.append(f'<figure class="{cls}"><a href="../{SLUG}/{src}" title="Open full size">'
                       f'<img src="../{SLUG}/{src}" width="{w}" height="{h}" loading="lazy" '
                       f'alt="{html.escape(alt)}"></a><figcaption>{inline(cap)} Click to open full size.'
                       f'</figcaption></figure>')
            i += 1
        elif ln.startswith("## "):
            head = ln[3:].strip()
            out.append(f'<h2 id="{slugify(head)}">{inline(head)}</h2>')
            i += 1
        elif ln.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(lines[i][2:].strip()); i += 1
            out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>")
        else:
            j = i
            while j < len(lines) and lines[j].strip() and not lines[j].startswith(("#", "- ", "[")):
                j += 1
            out.append(f"<p>{inline(' '.join(x.strip() for x in lines[i:j]))}</p>")
            i = j
    return "\n".join(out)


def field(md, label):
    m = re.search(rf"^\*{label}:\*\s*(.+)$", md, re.M)
    return m.group(1).strip()


# ---------- assets ----------
def build_assets():
    ASSETS.mkdir(exist_ok=True)
    for png, webp, *_ in FIGURES.values():
        Image.open(FIG / png).convert("RGB").save(ASSETS / webp, quality=88)
    hero = Image.open(FIG / "hero_dark.png").convert("RGB").resize((1200, 630), Image.LANCZOS)
    hero.save(ASSETS / "00-hero.webp", quality=88)
    hero.save(CARD, quality=88)


def build():
    md = (ROOT / "draft" / "post.md").read_text()
    title = re.search(r"^# (.+)$", md, re.M).group(1).strip()
    subtitle = field(md, "Subtitle")
    stats_row = [s.strip() for s in field(md, "Stats row").split("·")]

    build_assets()
    t = TEMPLATE.read_text()

    # <head>: title + social metadata, page-local style
    t_title = html.escape(title, quote=False)
    meta = f"""<title>{t_title} &mdash; Brian Bergstrom</title>
<meta name="description" content="{html.escape(DESCRIPTION)}">
<link rel="canonical" href="{URL}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Brian Bergstrom">
<meta property="og:title" content="{t_title} &mdash; Brian Bergstrom">
<meta property="og:description" content="{html.escape(DESCRIPTION)}">
<meta property="og:image" content="https://bergstromgis.com/images/{SLUG}.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{html.escape(OG_ALT)}">
<meta property="og:url" content="{URL}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{t_title} &mdash; Brian Bergstrom">
<meta name="twitter:description" content="{html.escape(DESCRIPTION)}">
<meta name="twitter:image" content="https://bergstromgis.com/images/{SLUG}.jpg">"""
    t = re.sub(r"<title>.*?<meta name=\"twitter:image\"[^>]*>", lambda _: meta, t, count=1, flags=re.S)
    t = re.sub(r"<style>.*?</style>", lambda _: STYLE, t, count=1, flags=re.S)
    # the parking page's SVG colour filter isn't used here
    t = re.sub(r'<svg width="0" height="0" style="position:absolute" aria-hidden="true">.*?</svg>\n\n',
               "", t, count=1, flags=re.S)

    stats = "".join(f'<span class="stat">{html.escape(s)}</span>' for s in stats_row)
    figures = "".join(f"<div><b>{b}</b><span>{s}</span></div>" for b, s in STATS)
    middle = f"""<a class="breadcrumb" href="../work-personal.html">&larr; Back to personal work</a>

    <header class="project-header">
      <span class="tag tag-personal">Personal &mdash; Data story</span>
      <h1>{t_title}</h1>
      <p class="subtitle">{inline(subtitle)}</p>
      <div class="meta-row">
        {stats}
      </div>
    </header>
  </div>

  <div class="project-hero-media">
    <div class="media-inner">
      <img src="../{SLUG}/00-hero.webp" width="1200" height="630" alt="{html.escape(OG_ALT)}">
    </div>
  </div>

  <div class="project-body">
    <div class="figures">{figures}</div>
{body_html(md)}

    <div class="evidence-panel">
      <p>The three notebooks and the figure script are in the repo, from the crash and camera downloads to
      the matched before-and-after comparison, the safety-zone map and the figures.</p>
      <a class="btn btn-outline" href="{REPO}" target="_blank" rel="noopener">
        View the code <span class="visually-hidden">(opens in a new tab)</span>
      </a>
    </div>
  </div>
    </div>

    <aside class="blog-sidebar\""""
    a = t.index('<a class="breadcrumb"')
    b = t.index('<aside class="blog-sidebar"') + len('<aside class="blog-sidebar"')
    t = t[:a] + middle + t[b:]

    PAGE.write_text(t)
    print(f"wrote {PAGE} ({len(t):,} bytes) and {len(list(ASSETS.iterdir()))} assets")


if __name__ == "__main__":
    build()
