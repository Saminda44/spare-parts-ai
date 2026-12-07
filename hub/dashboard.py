"""Render the marts as one static HTML dashboard (no server, no JavaScript libraries).

    python -m hub.dashboard --run run        # writes run/dashboard.html

Charts are inline SVG built here; a few lines of script add hover tooltips.
Each chart has a table view underneath, so nothing depends on colour alone.
"""

from __future__ import annotations

import argparse
import html
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

REPOS = [
    ("Layer 0 · Data", "spare-parts-ml-data-pipeline", "Raw SAP extracts → bronze → silver → gold, with data-quality checks and supersession chains."),
    ("Layer 1 · Analytics", "spare-parts-ai", "This hub: runs the chain, builds the SQL KPI marts, renders this dashboard."),
    ("Layer 2 · ML", "catalogue-pdf-llm-extraction", "Parts catalogue PDFs → validated part table (geometry first, LLM fallback) + part search."),
    ("Layer 2 · ML", "parts-text-classification", "Part type from short descriptions: weak supervision → label model → calibrated classifier."),
    ("Layer 2 · ML", "vehicle-parc-forecasting", "Unit sales forecast + bike survival → bikes on the road by age → parts demand driver."),
    ("Layer 2 · ML", "intermittent-demand-forecasting", "Croston/SBA/TSB, LightGBM, GRU with rolling-origin backtest; ABC–XYZ–FSN segments."),
    ("Layer 2 · ML", "inventory-simulation-optimisation", "Fill-rate buffers tested in a Monte Carlo simulator with uncertainty; monthly order proposal."),
    ("Layer 2 · ML", "inventory-rl", "Gymnasium environment; DQN written from scratch and PPO against a tuned (s,S) policy."),
    ("Layer 2 · ML", "forecast-monitoring-mlops", "Drift detection, shadow challenger, MLflow registry, FastAPI, data-quality quarantine."),
]
GITHUB = "https://github.com/Saminda44/"

CSS = """
.viz-root{color-scheme:light;--surface-0:#f6f6f4;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666666;
--grid:#e4e4e4;--series-1:#257de0;--series-2:#f47230;--good:#008a17;--bad:#d92d20;--warn:#b35c00;
--seq-1:#cce3fd;--seq-2:#9dc8f7;--seq-3:#6aabf1;--seq-4:#338ced;--seq-5:#2370cd;--seq-6:#1757ac;--seq-7:#0e3d7e}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-0:#111111;
--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#2e2e2e;--series-1:#338ced;--series-2:#e76624;
--good:#0aac23;--bad:#f26b5e;--warn:#e0a030}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-0:#111111;--surface-1:#191919;--text-primary:#efefef;
--text-secondary:#9c9c9c;--grid:#2e2e2e;--series-1:#338ced;--series-2:#e76624;--good:#0aac23;--bad:#f26b5e;--warn:#e0a030}
*{box-sizing:border-box}body{margin:0}
.viz-root{background:var(--surface-0);color:var(--text-primary);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
min-height:100vh;padding:28px 20px 60px}
.wrap{max-width:1180px;margin:0 auto}
h1{font-size:24px;margin:0 0 4px}h2{font-size:16px;margin:0 0 2px}
.sub{color:var(--text-secondary);margin:0 0 20px}.note{color:var(--text-secondary);font-size:12.5px;margin:2px 0 12px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:16px}
.tile{background:var(--surface-1);border-radius:10px;padding:14px 16px}
.tile .k{color:var(--text-secondary);font-size:12.5px}.tile .v{font-size:26px;font-weight:600;font-variant-numeric:tabular-nums;margin-top:2px}
.tile .d{color:var(--text-secondary);font-size:12px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(520px,1fr));gap:16px;margin-bottom:16px}
.card{background:var(--surface-1);border-radius:10px;padding:16px 18px;margin-bottom:16px;overflow:hidden}
.grid2 .card{margin-bottom:0}
svg{display:block;width:100%;height:auto}svg text{fill:var(--text-secondary);font-size:11px}
.gl{stroke:var(--grid);stroke-width:1}.ax{stroke:var(--text-secondary);stroke-width:1}
details{margin-top:8px}summary{cursor:pointer;color:var(--text-secondary);font-size:12.5px}
table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
th,td{padding:5px 8px;border-bottom:1px solid var(--grid);text-align:left}th{color:var(--text-secondary);font-weight:500}
td.n,th.n{text-align:right}
.ok{color:var(--good);font-weight:600}.fail{color:var(--bad);font-weight:600}.warn{color:var(--warn);font-weight:600}
.repos{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px}
.repo{border:1px solid var(--grid);border-radius:8px;padding:10px 12px;text-decoration:none;color:inherit;display:block}
.repo:hover{border-color:var(--series-1)}.repo .l{color:var(--text-secondary);font-size:11.5px}.repo .t{font-weight:600;margin:2px 0}
.repo .x{color:var(--text-secondary);font-size:12.5px}
#tip{position:fixed;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--grid);
border-radius:6px;padding:6px 9px;font-size:12px;box-shadow:0 2px 10px rgba(0,0,0,.15);display:none;max-width:280px;white-space:pre-line}
.hit{fill:transparent}.hit:hover+.mk,.mk:hover{opacity:.8}
"""

SCRIPT = """
const tip=document.getElementById('tip');
document.querySelectorAll('[data-tip]').forEach(el=>{
 el.addEventListener('mousemove',e=>{tip.textContent=el.dataset.tip;tip.style.display='block';
  const x=Math.min(e.clientX+14,window.innerWidth-tip.offsetWidth-8);tip.style.left=x+'px';tip.style.top=(e.clientY+14)+'px'});
 el.addEventListener('mouseleave',()=>tip.style.display='none');});
"""


def esc(x) -> str:
    return html.escape(str(x))


def money(v: float) -> str:
    v = float(v)
    for unit, div in (("M", 1e6), ("k", 1e3)):
        if abs(v) >= div:
            return f"{v / div:,.1f}{unit}"
    return f"{v:,.0f}"


PCT = lambda v: f"{v:.1%}"


def table(df: pd.DataFrame, numeric: set[str] | None = None, limit: int | None = None, fmt: dict | None = None) -> str:
    numeric = numeric or {c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])}
    fmt = fmt or {}
    rows = df.head(limit) if limit else df
    head = "".join(f'<th class="{"n" if c in numeric else ""}">{esc(c)}</th>' for c in df.columns)
    body = []
    for _, r in rows.iterrows():
        cells = []
        for c in df.columns:
            v = r[c]
            if c in fmt and pd.notna(v):
                v = fmt[c](v)
            elif isinstance(v, float):
                v = f"{v:,.4f}" if abs(v) < 1 and v != 0 else f"{v:,.0f}"
            cells.append(f'<td class="{"n" if c in numeric else ""}">{esc(v)}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def nice_max(v: float) -> float:
    if v <= 0:
        return 1.0
    import math
    p = 10 ** math.floor(math.log10(v))
    for m in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if v <= m * p:
            return m * p
    return 10 * p


def line_chart(x_labels: list[str], y: list[float], y_fmt, y_min: float | None = None, y_max: float | None = None, tips: list[str] | None = None,
               ref: float | None = None, ref_label: str = "") -> str:
    W, H, L, R, T, B = 640, 240, 48, 12, 12, 28
    lo = y_min if y_min is not None else 0.0
    hi = max(y) if y else 1.0
    hi = y_max if y_max is not None else (lo + (hi - lo) * 1.08 if y_min is not None else nice_max(hi))
    n = len(y)
    px = lambda i: L + (W - L - R) * (i / max(n - 1, 1))
    py = lambda v: T + (H - T - B) * (1 - (v - lo) / (hi - lo))
    out = [f'<svg viewBox="0 0 {W} {H}" role="img">']
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        out.append(f'<line class="gl" x1="{L}" x2="{W - R}" y1="{py(v):.1f}" y2="{py(v):.1f}"/>'
                   f'<text x="{L - 6}" y="{py(v) + 4:.1f}" text-anchor="end">{esc(y_fmt(v))}</text>')
    step = max(1, n // 8)
    for i in range(0, n, step):
        out.append(f'<text x="{px(i):.1f}" y="{H - 8}" text-anchor="middle">{esc(x_labels[i])}</text>')
    if ref is not None:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{py(ref):.1f}" y2="{py(ref):.1f}" stroke="var(--text-secondary)" '
                   f'stroke-dasharray="4 4"/><text x="{W - R}" y="{py(ref) - 5:.1f}" text-anchor="end">{esc(ref_label)}</text>')
    pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(y))
    out.append(f'<polyline points="{pts}" fill="none" stroke="var(--series-1)" stroke-width="2" stroke-linejoin="round"/>')
    band = (W - L - R) / max(n - 1, 1)
    for i, v in enumerate(y):
        t = tips[i] if tips else f"{x_labels[i]}: {y_fmt(v)}"
        out.append(f'<g data-tip="{esc(t)}"><rect class="hit" x="{px(i) - band / 2:.1f}" y="{T}" width="{band:.1f}" '
                   f'height="{H - T - B}"/><circle cx="{px(i):.1f}" cy="{py(v):.1f}" r="3" fill="var(--series-1)"/></g>')
    out.append("</svg>")
    return "".join(out)


def hbar_chart(labels: list[str], values: list[float], fmt, tips: list[str] | None = None, color: str = "var(--series-1)") -> str:
    W, row, L, R, T = 640, 24, 210, 70, 4
    H = T + row * len(values) + 4
    hi = nice_max(max(values) if values else 1)
    out = [f'<svg viewBox="0 0 {W} {H}" role="img">']
    for i, (lab, v) in enumerate(zip(labels, values, strict=True)):
        y = T + i * row
        w = (W - L - R) * v / hi
        t = tips[i] if tips else f"{lab}: {fmt(v)}"
        short = lab if len(lab) <= 32 else lab[:31] + "…"
        out.append(f'<g data-tip="{esc(t)}"><rect class="hit" x="0" y="{y}" width="{W}" height="{row}"/>'
                   f'<text x="{L - 8}" y="{y + 16}" text-anchor="end" style="fill:var(--text-primary)">{esc(short)}</text>'
                   f'<rect x="{L}" y="{y + 5}" width="{max(w, 1):.1f}" height="{row - 10}" rx="3" fill="{color}"/>'
                   f'<text x="{L + w + 6:.1f}" y="{y + 16}">{esc(fmt(v))}</text></g>')
    out.append("</svg>")
    return "".join(out)


def vbar_chart(labels: list[str], values: list[float], fmt, tips: list[str] | None = None) -> str:
    W, H, L, R, T, B = 640, 220, 48, 8, 10, 26
    hi = nice_max(max(values) if values else 1)
    n = len(values)
    band = (W - L - R) / max(n, 1)
    bw = max(band - 2, 1)
    py = lambda v: T + (H - T - B) * (1 - v / hi)
    out = [f'<svg viewBox="0 0 {W} {H}" role="img">']
    for k in range(5):
        v = hi * k / 4
        out.append(f'<line class="gl" x1="{L}" x2="{W - R}" y1="{py(v):.1f}" y2="{py(v):.1f}"/>'
                   f'<text x="{L - 6}" y="{py(v) + 4:.1f}" text-anchor="end">{esc(fmt(v))}</text>')
    step = max(1, n // 12)
    for i, v in enumerate(values):
        x = L + i * band + 1
        t = tips[i] if tips else f"{labels[i]}: {fmt(v)}"
        out.append(f'<g data-tip="{esc(t)}"><rect class="hit" x="{x:.1f}" y="{T}" width="{band:.1f}" height="{H - T - B}"/>'
                   f'<rect x="{x:.1f}" y="{py(v):.1f}" width="{bw:.1f}" height="{max(py(0) - py(v), 0.5):.1f}" rx="2" '
                   f'fill="var(--series-1)"/></g>')
        if i % step == 0:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{H - 8}" text-anchor="middle">{esc(labels[i])}</text>')
    out.append("</svg>")
    return "".join(out)


def heat_table(df: pd.DataFrame) -> str:
    rows, cols = ["A", "B", "C"], ["X", "Y", "Z"]
    hi = df["value_12m"].max() or 1
    cell = {(r.abc, r.xyz): r for r in df.itertuples()}
    out = ['<table><thead><tr><th></th>' + "".join(f'<th class="n">{c}</th>' for c in cols) + "</tr></thead><tbody>"]
    for a in rows:
        out.append(f"<tr><th>{a}</th>")
        for x in cols:
            r = cell.get((a, x))
            if r is None:
                out.append('<td class="n">–</td>')
                continue
            step = 1 + int(6 * r.value_12m / hi)
            ink = "#ffffff" if step >= 4 else "#191919"
            out.append(f'<td class="n" style="background:var(--seq-{min(step, 7)});color:{ink}" '
                       f'data-tip="{esc(f"{a}{x}: {r.parts} parts, demand value {money(r.value_12m)} (12 months)")}">'
                       f"{r.parts} parts<br>{money(r.value_12m)}</td>")
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def build(run: Path) -> Path:
    m = {p.stem: pd.read_csv(p) for p in (run / "marts").glob("mart_*.csv")}
    feats = run / "features"
    comp = pd.read_csv(feats / "comparison.csv") if (feats / "comparison.csv").exists() else None
    log = json.loads((run / "run_log.json").read_text()) if (run / "run_log.json").exists() else {}

    fm = m["mart_fulfilment_monthly"].copy()
    fm["label"] = pd.to_datetime(fm["month"]).dt.strftime("%b %y")
    last12 = fm.tail(12)
    fill12 = last12["units_confirmed"].sum() / last12["units_ordered"].sum()
    prev12 = fm.iloc[-24:-12]
    fill_prev = prev12["units_confirmed"].sum() / prev12["units_ordered"].sum() if len(prev12) else float("nan")
    lost12 = last12["lost_value"].sum()
    op = m["mart_order_plan"]
    q = m["mart_quality"]
    q_fail = q[(~q["passed"].astype(bool)) & (q["severity"] == "error")]
    fleet = m["mart_fleet_by_age"].groupby("age", as_index=False)["uio"].sum()
    fleet = fleet[fleet["uio"] > 0]

    tiles = [
        ("Fill rate, last 12 months", f"{fill12:.1%}", f"previous 12 months {fill_prev:.1%}"),
        ("Lost sales value, 12 months", money(lost12), "ordered but not confirmed"),
        ("Order proposal this month", money(op["order_value"].sum()), f"{int(op['parts_to_order'].sum())} parts to order"),
        ("Bikes on the road", f"{fleet['uio'].sum():,.0f}", "base survival scenario"),
        ("Quality checks", f"{len(q) - len(q_fail)}/{len(q)}", f"{len(q_fail)} error checks failed → rows quarantined"),
    ]
    tiles_html = "".join(f'<div class="tile"><div class="k">{esc(k)}</div><div class="v">{esc(v)}</div>'
                         f'<div class="d">{esc(d)}</div></div>' for k, v, d in tiles)

    fill_svg = line_chart(fm["label"].tolist(), fm["fill_rate"].tolist(), lambda v: f"{v:.0%}", y_min=0.8, y_max=1.0,
                          tips=[f"{r.label}\nfill rate {r.fill_rate:.1%}\nordered {r.units_ordered:,.0f} · lost {r.units_lost:,.0f}"
                                for r in fm.itertuples()])
    lost = m["mart_lost_sales_parts"].head(10)
    lost_svg = hbar_chart([f"{r.Material} {r.description}" for r in lost.itertuples()], lost["lost_value"].tolist(), money,
                          tips=[f"{r.Material} — {r.description}\n{r.abc}{r.xyz}-{r.fsn} · {r.part_type}\n"
                                f"{r.units_lost:,.0f} units lost · {money(r.lost_value)}" for r in lost.itertuples()],
                          color="var(--series-2)")
    by_type = op.groupby("part_type", as_index=False)[["order_value", "parts_to_order"]].sum().sort_values("order_value", ascending=False)
    plan_svg = hbar_chart(by_type["part_type"].tolist(), by_type["order_value"].tolist(), money,
                          tips=[f"{r.part_type}: {money(r.order_value)} · {int(r.parts_to_order)} parts" for r in by_type.itertuples()])
    fleet_svg = vbar_chart([str(a) for a in fleet["age"]], fleet["uio"].tolist(), lambda v: f"{v:,.0f}",
                           tips=[f"age {r.age} years: {r.uio:,.0f} bikes" for r in fleet.itertuples()])
    dealers = m["mart_dealer_performance"]

    q_rows = []
    for r in q.itertuples():
        status = '<span class="ok">✓ pass</span>' if r.passed else (
            '<span class="fail">✕ fail</span>' if r.severity == "error" else '<span class="warn">! warn</span>')
        q_rows.append(f"<tr><td>{status}</td><td>{esc(r.table)}</td><td>{esc(r.check)}</td>"
                      f'<td class="n">{r.failed_rows:,}</td><td class="n">{r.total_rows:,}</td></tr>')
    q_html = ('<table><thead><tr><th>status</th><th>table</th><th>check</th><th class="n">failed rows</th>'
              f'<th class="n">rows</th></tr></thead><tbody>{"".join(q_rows)}</tbody></table>')

    policy_html = ""
    if comp is not None:
        cols = [c for c in ["rule", "stock_value", "fill_all", "fill_A", "fill_B", "fill_C"] if c in comp.columns]
        c2 = comp[cols].copy()
        c2["stock_value"] = c2["stock_value"].map(money)
        for c in cols[2:]:
            c2[c] = c2[c].map(PCT)
        policy_html = (f'<div class="card"><h2>Stocking rules compared in the simulator</h2><p class="note">'
                       f'From inventory-simulation-optimisation: stock value and simulated fill rate per rule.</p>'
                       f'{table(c2, numeric={"stock_value", "fill_all", "fill_A", "fill_B", "fill_C"})}</div>')

    repos = "".join(f'<a class="repo" href="{GITHUB}{name}" target="_blank" rel="noopener"><div class="l">{esc(layer)}</div>'
                    f'<div class="t">{esc(name)}</div><div class="x">{esc(desc)}</div></a>' for layer, name, desc in REPOS)
    mode = log.get("mode", "demo")
    built = datetime.now().strftime("%Y-%m-%d %H:%M")

    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Spare Parts AI — dashboard</title>
<style>{CSS}</style></head><body><div class="viz-root"><div class="wrap">
<h1>Spare Parts AI — parts operations dashboard</h1>
<p class="sub">Built {esc(built)} from the pipeline's gold tables and the ML projects' feature tables · mode: {esc(mode)}
{" · synthetic demo data, not real business figures" if mode == "demo" else ""}</p>
<div class="tiles">{tiles_html}</div>
<div class="grid2">
<div class="card"><h2>Fill rate by month</h2><p class="note">Units confirmed ÷ units ordered by dealers (sales lines only).</p>
{fill_svg}<details><summary>Table view</summary>{table(fm[["month", "units_ordered", "units_confirmed", "units_lost", "fill_rate", "lost_value"]], fmt={"fill_rate": PCT, "lost_value": money})}</details></div>
<div class="card"><h2>Top 10 parts by lost sales value</h2><p class="note">Last 12 months, with ABC–XYZ–FSN segment and predicted part type.</p>
{lost_svg}<details><summary>Table view</summary>{table(lost, fmt={"lost_value": money})}</details></div>
<div class="card"><h2>Order proposal by part type</h2><p class="note">Order value this month: buffers from the optimiser, part types from the classifier.</p>
{plan_svg}<details><summary>Table view (by type and ABC)</summary>{table(op, fmt={"order_value": money})}</details></div>
<div class="card"><h2>Bikes on the road by age</h2><p class="note">Units in operation from vehicle-parc-forecasting (base survival scenario).</p>
{fleet_svg}<details><summary>Table view</summary>{table(fleet)}</details></div>
</div>
<div class="grid2">
<div class="card"><h2>ABC × XYZ</h2><p class="note">Parts and 12-month demand value per cell (non-moving parts excluded). Darker = more value.</p>
{heat_table(m["mart_abc_xyz"])}</div>
<div class="card"><h2>Dealers by ordered value</h2><p class="note">Last 12 months; rank within province.</p>
{table(dealers[["dealer_name", "province", "order_lines", "ordered_value", "fill_rate", "lost_value", "rank_in_province"]].rename(columns={"dealer_name": "dealer", "order_lines": "lines", "ordered_value": "ordered", "fill_rate": "fill", "lost_value": "lost", "rank_in_province": "rank"}), limit=10, fmt={"ordered": money, "fill": PCT, "lost": money})}</div>
</div>
{policy_html}
<div class="card"><h2>Data quality</h2><p class="note">Checks on the gold tables from spare-parts-ml-data-pipeline. Failed error checks quarantine rows before modelling.</p>{q_html}</div>
<div class="card"><h2>Projects</h2><p class="note">Each project runs on its own; they connect through the gold tables and feat_* hand-off files.</p>
<div class="repos">{repos}</div></div>
</div></div><div id="tip"></div><script>{SCRIPT}</script></body></html>"""
    out = run / "dashboard.html"
    out.write_text(page, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("run"))
    args = parser.parse_args(argv)
    print(build(args.run))


if __name__ == "__main__":
    main()
