"""Render the dashboard screenshots in docs/images/dashboard from Power BI Desktop's File > Export > Export to PDF.

Usage, from the repository root:  python scripts/render_dashboard_screenshots.py <exported.pdf>

Finds each of the 7 report pages in the PDF by its title (the hidden Checks page, if exported, is ignored), renders
it at one image pixel per report pixel, crops the 24-pixel margin the export adds, replaces the PNGs and writes the
folder's README with the PDF's SHA-256. Needs pypdfium2 and Pillow (not project dependencies: a documentation tool,
Phase 12b)."""
import hashlib, io, re, subprocess, sys
from pathlib import Path

try:
    import pypdfium2 as pdfium
except ImportError:
    sys.exit("needs pypdfium2 and Pillow: pip install pypdfium2 pillow")

PAGES = [("01_executive.png", "Executive", "Whendoregionalcross-dockhubsbeatdirectshipping"),
         ("02_demand_forecast.png", "Demand & forecast", "Demand&forecast:howmuchvolume"),
         ("03_current_network.png", "Current network", "Currentnetwork:howdirectshipping"),
         ("04_network_design.png", "Network design", "Networkdesignat100"),
         ("05_scenario_risk.png", "Scenario & risk", "Scenario&risk:howrobust"),
         ("06_sensitivity_explorer.png", "Sensitivity explorer", "Sensitivityexplorer:"),
         ("07_recommendations.png", "Recommendations", "Recommendations:whattodo")]
MARGIN = 24  # Power BI's PDF export adds a 24-pixel margin on every side

pdf_path = Path(sys.argv[1])
raw = pdf_path.read_bytes()
sha = hashlib.sha256(raw).hexdigest()
doc = pdfium.PdfDocument(raw)
texts = []
for i in range(len(doc)):
    t = doc[i].get_textpage().get_text_range().replace("Power BI Desktop", "")
    texts.append(re.sub(r"\s+", "", t))
found = {}
for name, page, key in PAGES:
    hits = [i for i, t in enumerate(texts) if key in t]
    if len(hits) != 1:
        print(f"FAIL: page '{page}' found {len(hits)} times in the PDF (expected once)")
        sys.exit(1)
    found[name] = hits[0]
for i in range(len(doc)):
    if i not in found.values():
        print(f"ignored PDF page {i + 1} (not one of the 7 report pages; the hidden Checks page if it was exported)")

images = {}
for name, page, _ in PAGES:
    im = doc[found[name]].render(scale=96 / 72).to_pil().convert("RGB")
    w_pt, h_pt = doc[found[name]].get_size()
    w, h = round(w_pt * 96 / 72 - 2 * MARGIN), round(h_pt * 96 / 72 - 2 * MARGIN)
    im = im.crop((MARGIN, MARGIN, MARGIN + w, MARGIN + h))
    if im.width != 1920 or not (1078 <= im.height <= 1082 or 1148 <= im.height <= 1152):
        print(f"FAIL: {page} is {im.width}x{im.height} after cropping (expected 1920x1080, or about 1920x1150 for Network design)")
        sys.exit(1)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    images[name] = (buf.getvalue(), im.size, page)

out = Path("docs/images/dashboard")
out.mkdir(parents=True, exist_ok=True)
for f in sorted(out.glob("*.png")):
    if f.name not in images:
        f.unlink()
        print(f"removed {f.as_posix()}")
for name, (data, size, page) in images.items():
    (out / name).write_bytes(data)
    print(f"wrote   {(out / name).as_posix()}  {size[0]}x{size[1]}  ({page}, PDF page {found[name] + 1})")

head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
X = "\u00d7"
rows = "\n".join(f"| `{n}` | {p} | {s[0]} {X} {s[1]} |" for n, (_, s, p) in images.items())
readme = f"""# Dashboard screenshots

The seven pages of the Power BI report `powerbi/hubnet_dashboard.pbip` (Phase 12 and 12b), in page order. They are
pictures of the report for readers without Power BI; the report itself, its measures and their checks are in
`powerbi/` and `powerbi/measures.md`.

| File | Page | Size, px |
|---|---|---|
{rows}

Network design is taller than the other pages (about 1150 px instead of 1080) to leave room for the page buttons below
its charts. The hidden page Checks (the measure reconciliation table) is not shown.

## How they were made

1. Power BI Desktop, report at commit `{head}`, data refreshed from the frozen runs (`model.final_run`), slicers at
   their saved state: Network design on `S01_base`, Demand & forecast on region `ALL`, Sensitivity explorer on
   Hub rent ({X} base).
2. File > Export > Export to PDF. The PDF is not committed; its SHA-256 was `{sha}`.
3. Each page rendered with pypdfium2 at 96/72 scale (one report pixel per image pixel) and cropped by the
   {MARGIN}-pixel margin the export adds on every side, by `scripts/render_dashboard_screenshots.py`.

## What the numbers are

Every page and visual carries its evidence class: [Observed] (the Olist base year as recorded), [Modeled] (a fitted
model scored on held-out data), [Forecast] (the design-year demand) or [Scenario] (a hypothetical case, such as
100{X} volume). The 100{X} results are what the network model recommends if volume were 100 times the design-year
volume (the base year grown by the forecast), not an observed outcome, and not advice about Olist's network today.

The figures are aggregates derived from the Brazilian E-Commerce Public Dataset by Olist (CC BY-NC-SA 4.0); no raw
records are shown. Like the rest of this repository's derived material, they are shared under the same licence,
for non-commercial use, with attribution.
"""
(out / "README.md").write_text(readme, encoding="utf-8", newline="\n")
print(f"wrote   {(out / 'README.md').as_posix()}")
print(f"PDF sha256 {sha}")
