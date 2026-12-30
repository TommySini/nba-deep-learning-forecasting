"""Render the autoresearch dashboard from the experiment ledger, the cost ledger and the queue.

The page is self-contained (no network) so it can be published as a Paradev page:
    .venv/bin/python scripts/experiment_dashboard.py runs/experiments/dashboard.html
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cost_ledger import _totals  # noqa: E402

GROUPS = ("TRAIN", "TRAIN with reports", "DEV", "DEV with reports")
ARMS = (("off", "Statistics network"), ("on", "Stats + reports"), ("gb", "Gradient boosting"))
SERIES = (("off", "Statistics network"), ("gb", "Gradient boosting"), ("market", "Moneyline"))


def status(row):
    if row.get("uncommitted"):
        return "uncommitted"
    kept = subprocess.run(["git", "merge-base", "--is-ancestor", row["commit"], "HEAD"],
                          cwd=ROOT, capture_output=True).returncode == 0
    return "kept" if kept else "reverted"


def number(value):
    return "–" if value is None else f"{value:.5f}"


def scorecard(row):
    head = ("<tr><th>Group</th><th>Games</th>" + "".join(f"<th>{name}</th>" for _, name in ARMS)
            + "<th>Quoted games</th><th>Moneyline</th><th>Stats, quoted</th><th>Stats + reports, quoted</th></tr>")
    body = "".join(
        f"<tr><td>{group}</td><td>{s['games']:,}</td>"
        + "".join(f"<td>{number(s[key])}</td>" for key, _ in ARMS)
        + f"<td>{s['market_games']:,}</td><td>{number(s['market'])}</td>"
        + f"<td>{number(s.get('off_market_games'))}</td><td>{number(s['on_market_games'])}</td></tr>"
        for group in GROUPS if (s := row["scores"].get(group)))
    return f'<div class="wide"><table class="stack"><thead>{head}</thead><tbody>{body}</tbody></table></div>'


def pilot_panel(panel, expanded=False, *, archived=False):
    """Keep each report cohort separate and show uncertainty on the same DEV games."""
    counts = panel["games"]
    labels = panel.get("labels", {})
    columns = "".join(f"<th>{escape(labels.get(group, group))} ({counts[group]:,})</th>" for group in GROUPS)
    models = panel["models"]
    references = {"network_delta": "Lineup network · no prices", "preview_delta": "Ranked sentences · first 190 tokens",
                  "paired_delta": "Published stats",
                  "blend_delta": "Net rating blend + counts",
                  "previous_delta": "Blend + prior season", "market_delta": "Cutoff moneyline"}
    references = {key: label for key, label in references.items() if any(key in row for row in models.values())}
    for key, label in panel.get("controls", {}).items():
        if not key.endswith("_delta") or key in references:
            raise ValueError(f"Invalid comparison key {key}")
        references[key] = label
    options = []
    for key, label in references.items():
        if label not in models or any(key not in row for name, row in models.items() if name != label):
            raise ValueError(f"Incomplete paired comparisons against {label}")
        options.append(f'<option value="{escape(key)}">{escape(label)}</option>')
    selector = ('<label>Compare paired DEV scores with <select>' + "".join(options) + '</select></label>'
                if options else "")
    body = []
    for name, row in models.items():
        values = "".join(f"<td>{number(row.get(group))}</td>" for group in GROUPS)
        intervals = []
        for key, label in references.items():
            interval = "–"
            if name != label:
                delta = row[key]
                if delta["n"] != counts["DEV with reports"]:
                    raise ValueError(f"{name} uses different DEV games from the panel")
                lo, hi = delta["day_ci95"]
                interval = f"{delta['delta']:+.5f} [{lo:+.5f}, {hi:+.5f}]"
            intervals.append(f'<span data-ref="{escape(key)}"{"" if not intervals else " hidden"}>{interval}</span>')
        body.append(f'<tr><td>{escape(name)}</td>{values}<td>{"".join(intervals)}</td></tr>')
    dates = panel.get("dates", {}).get("DEV with reports")
    period = f'<span>{escape(" to ".join(dates))}</span>' if dates else ""
    state = " data-archived hidden" if archived else (" open" if expanded else "")
    prefix = "Earlier run · " if archived else ""
    interval = "simultaneous 95% intervals" if panel.get("simultaneous") else "95% interval"
    return (f'<details class="pilot"{state}>'
            f'<summary>{prefix}{escape(panel["title"])}{period}</summary><p class="lede">{escape(panel["note"])}</p>'
            f'{selector}<div class="wide"><table class="stack"><thead><tr><th>Model</th>{columns}'
            f'<th>Paired DEV change ({interval})</th></tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div></details>')


def queue():
    text = (ROOT / "docs/autoresearch.md").read_text().split("## Queue", 1)[1].split("\n## ", 1)[0]
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in text.splitlines() if line.startswith("|")]
    return [r for r in rows[2:] if len(r) == 3]  # skip header and separator


def budget():
    config = json.loads((ROOT / "config/writer_budget.json").read_text())
    ledger = json.loads((ROOT / config["ledger_path"]).read_text())
    open_calls = [(key, r["reservation_cents"], r["state"]) for key, r in ledger["calls"].items()
                  if r["state"] not in ("completed", "released")]
    return ledger["cap_cents"], _totals(ledger), open_calls


def render(rows, pilot=None):
    for row in rows:
        row["status"] = status(row)
    latest = rows[-1]
    kept = [r for r in rows if r["status"] == "kept"]
    published = [r for r in kept if r["split"] == "published"]
    tiles = []
    for key, name in ARMS:
        best = min(published, key=lambda r: r["scores"]["DEV"][key], default=None)
        if best:
            tiles.append((name, best["scores"]["DEV"][key], f"run {best['commit']}"))
    if published:
        tiles.append(("Moneyline at cutoff", published[-1]["scores"]["DEV"]["market"],
                      f"{published[-1]['scores']['DEV']['market_games']:,} quoted DEV games"))
    by_split = {}
    for r in kept:
        by_split[r["split"]] = r  # latest kept run of each partition
    comparison = "".join(
        f"<tr><td>{escape(split)}</td><td>{r['scores']['DEV']['games']:,}</td>"
        + "".join(f"<td>{number(r['scores']['DEV'][key])}</td>" for key, _ in ARMS)
        + f"<td>{number(r['scores']['DEV']['market'])}</td></tr>"
        for split, r in by_split.items())
    folds = next((r for r in reversed(kept) if "season folds" in r["split"]), None)
    chart = ([{"season": int(s), **{key: v[key] for key, _ in SERIES}} for s, v in folds["dev_by_season"].items()]
             if folds else [])
    season_rows = "".join(
        f"<tr><td>{p['season']}–{str(p['season'] + 1)[2:]}</td>"
        + "".join(f"<td>{number(p[key])}</td>" for key, _ in SERIES) + "</tr>" for p in chart)
    log = "".join(
        f"<tr><td>{escape(r['time'][:16].replace('T', ' '))}</td><td><code>{escape(r['commit'])}</code></td>"
        f"<td class='{r['status']}'>{r['status']}</td><td>{escape(r['split'])}</td><td>{escape(r['description'])}</td>"
        + "".join(f"<td>{number(r['scores']['DEV'][key])}</td>" for key, _ in ARMS)
        + f"<td>{number(r['scores']['DEV with reports']['on'])}</td></tr>"
        for r in reversed(rows))
    cap, totals, open_calls = budget()
    reserved = "".join(f"<li><code>{escape(k)}</code>: ${c / 100:.2f} reserved, state {escape(s)}</li>"
                       for k, c, s in open_calls)
    queue_rows = "".join(f"<tr><td class='q-{escape(s)}'>{escape(s)}</td><td>{escape(lane)}</td><td>{escape(idea)}</td></tr>"
                         for s, lane, idea in queue())
    tile_html = "".join(f"<div class='tile'><span class='label'>{escape(n)}</span><span class='value'>{v:.4f}</span>"
                        f"<span class='note'>{escape(note)}</span></div>" for n, v, note in tiles)
    updated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    data = json.dumps({"points": chart, "series": [{"key": k, "name": n} for k, n in SERIES]}).replace("</", "<\\/")
    panels = ""
    if pilot:
        panels = ('<h2>Local forecasting pilot</h2>'
                  f'<p class="lede">{escape(pilot["summary"])}</p>'
                  + "".join(pilot_panel(panel, expanded=i == 0) for i, panel in enumerate(pilot["panels"])))
    return PAGE.format(
        updated=updated, runs=len(rows), available=totals["available_for_new_calls_cents"] / 100, cap=cap / 100,
        tiles=tile_html, latest_description=escape(latest["description"]), latest_split=escape(latest["split"]),
        latest_commit=escape(latest["commit"]), latest_status=latest["status"], latest_hidden=latest.get("dev_reports_hidden_writer_seen", 0),
        scorecard=scorecard(latest), panels=panels, comparison=comparison, season_rows=season_rows,
        folds_split=escape(folds["split"]) if folds else "no season-shuffled run yet",
        log=log, completed=totals["completed_estimate_cents"] / 100, outstanding=totals["outstanding_reserved_cents"] / 100,
        reserved=reserved or "<li>None</li>", queue=queue_rows, data=data)


PAGE_START = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>NBA forecasting autoresearch</title>
<style>
:root {{ --sp-measure: 72ch; --s1: #257de0; --s2: #f47230; --s3: #00b894; }}
@media (prefers-color-scheme: dark) {{ :root {{ --s1: #338ced; --s2: #e76624; --s3: #00a888; }} }}
body {{ margin: 0; font-family: system-ui, sans-serif; line-height: 1.45;
  --sp-muted: #526276; --sp-surface: #f1f5f9; --sp-border: #d8e1ed;
  --sp-bg: white; --sp-text: #142333; --sp-radius: 8px; color: var(--sp-text); background: var(--sp-bg); }}
@media (prefers-color-scheme: dark) {{
  body {{ --sp-muted: #aab7c6; --sp-surface: #192635; --sp-border: #334356; --sp-bg: #0e1722; --sp-text: #f0f5fb; }}
}}
main {{ max-width: 1240px; margin: 0 auto; padding: 32px max(4vw, 16px) 64px; }}
h1 {{ font-size: clamp(30px, 4vw, 44px); line-height: 1.05; margin: 0 0 8px; }}
h2 {{ font-size: 21px; margin: 44px 0 6px; }}
.meta, .note, figcaption, .lede {{ color: var(--sp-muted); }}
.lede {{ max-width: var(--sp-measure); }}
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 24px 0 8px; }}
.tile {{ background: var(--sp-surface); border-radius: var(--sp-radius); padding: 14px 16px; display: grid; gap: 2px; min-width: 0; }}
.tile .value {{ font-size: 34px; font-weight: 650; font-variant-numeric: tabular-nums; }}
.label {{ font-size: 13px; color: var(--sp-muted); }}
.note {{ font-size: 13px; }}
.wide {{ overflow-x: auto; }}
.pilot {{ border-top: 1px solid var(--sp-border); padding: 14px 0; }}
.pilot summary {{ cursor: pointer; font-size: 17px; font-weight: 600; }}
.pilot summary span {{ font-size: 13px; margin-left: 14px; font-weight: 400; color: var(--sp-muted); }}
.pilot .lede {{ margin: 8px 0 16px; }}
.pilot label {{ font-size: 14px; display: block; margin-bottom: 10px; }}
.study-search {{ display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; margin: 18px 0; }}
.study-search input[type="search"] {{ flex: 1; min-width: min(215px, 100%); box-sizing: border-box; }}
.study-search output {{ color: var(--sp-muted); font-variant-numeric: tabular-nums; }}
.cuts {{ margin: 24px 0; border: 1px solid var(--sp-border); border-radius: var(--sp-radius); padding: 14px; }}
.cuts summary {{ cursor: pointer; font-weight: 650; }}
.cuts label {{ display: block; min-width: 0; font-size: 14px; }}
.cuts > label {{ margin-top: 1em; }}
.cut-chart {{ max-width: 720px; font-variant-numeric: tabular-nums; }}
.cut-row {{ display: grid; grid-template-columns: 6em 1fr 6em; align-items: center; padding: .35em 0; font-size: 14px; }}
.cut-row div {{ background: linear-gradient(to right, transparent calc(50% - 1px), var(--sp-muted) 50%, transparent calc(50% + 1px)), var(--sp-surface); }}
.cut-row i {{ display: block; height: .9em; }}
.cut-row output {{ text-align: right; }}
.study-search input[type="search"], .cuts select, .pilot select {{ color: inherit; background: var(--sp-surface); font: inherit; padding: 5px 8px;
  border: 1px solid var(--sp-border); border-radius: var(--sp-radius); max-width: 100%; }}
.pilot tbody tr:hover {{ background: var(--sp-surface); }}
.pilot td:nth-child(5) {{ background: var(--sp-surface); font-weight: 600; }}
@media (min-width: 641px) {{
  .pilot td:not(:first-child) {{ white-space: nowrap; }}
  .pilot td:not(:first-child), .pilot th:not(:first-child) {{ text-align: right; }}
}}
table {{ border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }}
th, td {{ text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--sp-border); vertical-align: top; }}
th {{ font-size: 13px; color: var(--sp-muted); font-weight: 600; }}
td.kept, td.q-done {{ font-weight: 600; }}
td.reverted, td.q-dropped {{ color: var(--sp-muted); text-decoration: line-through; }}
td.uncommitted, td.q-needs-approval {{ font-style: italic; }}
.chart {{ position: relative; margin-top: 12px; }}
.chart svg {{ width: 100%; height: 300px; display: block; overflow: visible; }}
.chart .grid line {{ stroke: var(--sp-border); stroke-width: 1; }}
.chart text {{ fill: var(--sp-muted); font-size: 12px; }}
.chart .end {{ fill: var(--sp-text); font-size: 12px; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 16px; font-size: 13px; margin-top: 4px; }}
.legend span::before {{ content: ""; display: inline-block; width: 14px; height: 3px; border-radius: 2px; margin-right: 6px; vertical-align: middle; background: var(--c); }}
.tip {{ position: absolute; pointer-events: none; background: var(--sp-bg); border: 1px solid var(--sp-border); border-radius: var(--sp-radius); padding: 8px 10px; font-size: 13px; min-width: 170px; }}
.tip b {{ font-variant-numeric: tabular-nums; }}
ul {{ padding-left: 20px; }}
@media (min-width: 360px) and (max-width: 640px) {{
  .tiles {{ grid-template-columns: 1fr 1fr; }}
  .tile {{ padding: 12px; }}
  .tile .value {{ font-size: 27px; }}
}}
@media (max-width: 640px) {{
  .pilot summary span {{ display: block; margin: 4px 0 0 18px; }}
  .pilot td:first-child {{ font-weight: 600; }}
  .stack thead {{ display: none; }}
  .stack tr {{ display: grid; padding-block: 8px; border-bottom: 1px solid var(--sp-border); }}
  .stack td {{ border: 0; padding: 3px 0; display: grid; grid-template-columns: 42% 1fr; gap: 8px; }}
  .stack td::before {{ content: attr(data-l); color: var(--sp-muted); font-size: 13px; }}
}}
</style>
</head>
<body class="auto">
<main>
"""

TABLE_CONTROLS = """
  const cuts = document.querySelector("details.cuts");
  if (cuts) {{
    const data = JSON.parse(cuts.dataset.costs);
    const [model, reference, group] = cuts.querySelectorAll("select");
    const signed = n => (n >= 0 ? "+" : "") + n.toFixed(5);
    const draw = () => {{
      for (const row of cuts.querySelectorAll("tbody tr:not([data-term])")) {{
        const scores = data[row.cells[0].textContent].results;
        const a = scores[model.value].score, b = scores[reference.value].score;
        row.cells[2].textContent = a.toFixed(5);
        row.cells[3].textContent = b.toFixed(5);
        row.cells[4].textContent = signed(a - b);
      }}
      const scores = data[group.value].results;
      const a = scores[model.value], b = scores[reference.value];
      const breakdown = cuts.querySelector(".components");
      if (breakdown) {{
        const weight = breakdown.querySelector("input").checked ? "balanced" : "ordinary";
        const bins = breakdown.querySelector("select").value;
        const first = a.components[weight], second = b.components[weight];
        for (const row of breakdown.querySelectorAll("[data-term]")) {{
          const key = row.dataset.term;
          const term = result => key === "score" ? result.score : result.bins[bins][key];
          const x = term(first), y = term(second);
          row.cells[1].textContent = x.toFixed(5);
          row.cells[2].textContent = y.toFixed(5);
          row.cells[3].textContent = signed(x - y);
        }}
      }}
      const shifts = a.costs.map((x, i) => x - b.costs[i]);
      const unit = 50 / Math.max(.00001, ...shifts.map(Math.abs));
      cuts.querySelectorAll(".cut-row").forEach((row, i) => {{
        const bar = row.querySelector("i"), amount = shifts[i];
        bar.style.backgroundColor = amount < 0 ? "var(--s1)" : "var(--s2)";
        bar.style.marginLeft = (50 + Math.min(0, amount * unit)) + "%";
        bar.style.width = (Math.abs(amount) * unit) + "%";
        row.querySelector("output").textContent = signed(amount);
      }});
      cuts.querySelector(".cut-chart p:last-child").textContent =
        "Total " + signed(a.score - b.score) + " · AUC " + a.auc.toFixed(3) + " vs " + b.auc.toFixed(3) +
        ". Higher AUC means the model ranks home wins above losses more often.";
    }};
    cuts.addEventListener("change", draw);
    draw();
  }}
  const search = document.querySelector("#panel-search");
  if (search) {{
    const count = document.querySelector("#panel-count");
    const history = document.querySelector("#show-archive");
    const panels = [...document.querySelectorAll("details.pilot")].map(panel => {{
      const labels = panel.querySelectorAll("summary, p, td:first-child");
      return [panel, [...labels].map(el => el.textContent).join(" ").toLowerCase()];
    }});
    const filter = () => {{
      const terms = search.value.toLowerCase().trim().split(/\\s+/);
      let n = 0, total = 0;
      for (const [panel, text] of panels) {{
        const visible = !panel.hasAttribute("data-archived") || history?.checked;
        if (visible) total++;
        panel.hidden = !visible || !terms.every(term => text.includes(term));
        if (!panel.hidden) n++;
      }}
      count.textContent = n ? n + " of " + total : "No matches";
    }};
    search.addEventListener("input", filter);
    history?.addEventListener("change", filter);
    filter();
  }}
  for (const select of document.querySelectorAll(".pilot select")) {{
    const intervals = select.closest(".pilot").querySelectorAll("[data-ref]");
    const compare = () => intervals.forEach(el => {{ el.hidden = el.dataset.ref !== select.value; }});
    select.addEventListener("change", compare);
    compare();
  }}
  for (const t of document.querySelectorAll("table.stack")) {{
    const names = [...t.tHead.rows[0].cells].map(c => c.textContent);
    for (const r of t.tBodies[0].rows) [...r.cells].forEach((c, i) => c.dataset.l = names[i] || "");
  }}
"""

PAGE = PAGE_START + """<h1>NBA forecasting autoresearch</h1>
<p class="meta">Updated {updated} · {runs} runs in the ledger · ${available:.2f} of the ${cap:.0f} compute cap available</p>
<p class="lede">Best kept DEV Brier on the published split. Lower is better. Compare against the moneyline on quoted games only.</p>
<div class="tiles">{tiles}</div>
{panels}

<h2>Latest run</h2>
<p><strong>{latest_description}</strong><br /><span class="meta">{latest_split} · commit <code>{latest_commit}</code> · {latest_status} · reports hidden for {latest_hidden} DEV games the writer trained on</span></p>
{scorecard}

<h2>Chronological versus season-shuffled DEV</h2>
<p class="lede">Latest kept run of each partition. Season folds score every 2012–2023 game once, out of fold.</p>
<div class="wide"><table class="stack"><thead><tr><th>Partition</th><th>DEV games</th><th>Statistics network</th><th>Stats + reports</th><th>Gradient boosting</th><th>Moneyline</th></tr></thead><tbody>{comparison}</tbody></table></div>

<h2>DEV Brier by season</h2>
<figure class="chart" id="chart">
<svg id="plot" role="img" aria-label="DEV Brier by season for the statistics network, gradient boosting and the moneyline"></svg>
<div class="tip" id="tip" hidden></div>
<div class="legend" id="legend"></div>
<figcaption>{folds_split}. Moneyline scored on its quoted games.</figcaption>
</figure>
<div class="wide"><table class="stack"><thead><tr><th>Season</th><th>Statistics network</th><th>Gradient boosting</th><th>Moneyline</th></tr></thead><tbody>{season_rows}</tbody></table></div>

<h2>Run log</h2>
<div class="wide"><table class="stack"><thead><tr><th>Time (UTC)</th><th>Commit</th><th>Status</th><th>Partition</th><th>Change</th><th>DEV stats</th><th>DEV stats + reports</th><th>DEV boosting</th><th>DEV with reports, stats + reports</th></tr></thead><tbody>{log}</tbody></table></div>

<h2>Compute budget</h2>
<p>The local ledger estimates ${completed:.2f} completed, ${outstanding:.2f} reserved and ${available:.2f} available after the $5 buffer. These estimates have not been reconciled with provider billing.</p>
<ul>{reserved}</ul>

<h2>Queue</h2>
<p class="lede">Edit the queue in <code>docs/autoresearch.md</code>. Paid work needs maintainer approval.</p>
<div class="wide"><table class="stack"><thead><tr><th>Status</th><th>Lane</th><th>Idea</th></tr></thead><tbody>{queue}</tbody></table></div>
</main>
<script type="application/json" id="data">{data}</script>
<script>
{{
""" + TABLE_CONTROLS + """  const data = JSON.parse(document.getElementById("data").textContent);
  const colors = ["var(--s1)", "var(--s2)", "var(--s3)"];
  const legend = document.getElementById("legend");
  data.series.forEach((s, i) => {{
    const item = document.createElement("span");
    item.textContent = s.name;
    item.style.setProperty("--c", colors[i]);
    legend.appendChild(item);
  }});
  const svg = document.getElementById("plot"), tip = document.getElementById("tip");
  const ns = "http://www.w3.org/2000/svg";
  const make = (tag, attrs, parent) => {{
    const el = document.createElementNS(ns, tag);
    for (const k in attrs) el.setAttribute(k, attrs[k]);
    parent.appendChild(el);
    return el;
  }};
  const draw = () => {{
    svg.replaceChildren();
    const pts = data.points;
    if (!pts.length) return;
    const w = svg.clientWidth, h = 300, m = {{ l: 52, r: 128, t: 12, b: 28 }};
    const values = pts.flatMap(p => data.series.map(s => p[s.key])).filter(v => v != null);
    const lo = Math.floor((Math.min(...values) - 0.004) * 200) / 200, hi = Math.ceil((Math.max(...values) + 0.004) * 200) / 200;
    const x = i => m.l + (pts.length === 1 ? 0 : i * (w - m.l - m.r) / (pts.length - 1));
    const y = v => m.t + (hi - v) / (hi - lo) * (h - m.t - m.b);
    const grid = make("g", {{ class: "grid" }}, svg);
    for (let v = lo; v <= hi + 1e-9; v += 0.01) {{
      make("line", {{ x1: m.l, x2: w - m.r, y1: y(v), y2: y(v) }}, grid);
      make("text", {{ x: m.l - 8, y: y(v) + 4, "text-anchor": "end" }}, svg).textContent = v.toFixed(2);
    }}
    pts.forEach((p, i) => {{
      if (pts.length > 8 && i % 2) return;
      make("text", {{ x: x(i), y: h - 6, "text-anchor": "middle" }}, svg).textContent = String(p.season);
    }});
    const ends = [];
    data.series.forEach((s, k) => {{
      const d = pts.map((p, i) => (i ? "L" : "M") + x(i) + " " + y(p[s.key])).join(" ");
      make("path", {{ d, fill: "none", stroke: colors[k], "stroke-width": 2, "stroke-linejoin": "round" }}, svg);
      ends.push({{ name: s.name, y: y(pts[pts.length - 1][s.key]) }});
    }});
    ends.sort((a, b) => a.y - b.y);
    for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 15);
    ends.forEach(e => make("text", {{ x: w - m.r + 8, y: e.y + 4, class: "end" }}, svg).textContent = e.name);
    const cross = make("line", {{ y1: m.t, y2: h - m.b, stroke: "var(--sp-muted)", "stroke-width": 1, visibility: "hidden" }}, svg);
    const hit = make("rect", {{ x: m.l, y: m.t, width: Math.max(0, w - m.l - m.r), height: h - m.t - m.b, fill: "transparent" }}, svg);
    const show = ev => {{
      const box = svg.getBoundingClientRect();
      const i = Math.max(0, Math.min(pts.length - 1, Math.round((ev.clientX - box.left - m.l) / ((w - m.l - m.r) / Math.max(1, pts.length - 1)))));
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
      tip.replaceChildren();
      const title = document.createElement("div");
      title.textContent = pts[i].season + "–" + String(pts[i].season + 1).slice(2);
      tip.appendChild(title);
      data.series.forEach(s => {{
        const line = document.createElement("div"), b = document.createElement("b");
        b.textContent = pts[i][s.key] == null ? "–" : pts[i][s.key].toFixed(5);
        line.append(b, " " + s.name);
        tip.appendChild(line);
      }});
      tip.hidden = false;
      const left = x(i) + 12 + 180 > w ? x(i) - 192 : x(i) + 12;
      tip.style.left = left + "px"; tip.style.top = m.t + "px";
    }};
    hit.addEventListener("pointermove", show);
    hit.addEventListener("pointerleave", () => {{ tip.hidden = true; cross.setAttribute("visibility", "hidden"); }});
  }};
  const resize = new ResizeObserver(draw);
  resize.observe(svg);
}}
</script>
</body>
</html>
"""


def preview_coverage(coverage):
    """Keep article availability separate from the encoder's text budget."""
    if not coverage:
        return ""
    rows = []
    for split in ("TRAIN", "DEV"):
        row = coverage[split]
        shared = row["shared"]
        clipped = row["clipped_selections"]
        retained = row["old_tokens"] / row["eligible_tokens"]
        rows.append(f'<tr><td>{split}</td><td>{shared:,} / {row["total"]:,}</td>'
                    f'<td>{row["median_tokens"]:,}</td><td>{clipped:,} / {shared:,}</td>'
                    f'<td>{retained:.1%}</td><td>{row["windows"]:,}</td></tr>')
    return ('<h2>How much text reached MiniLM?</h2>'
            '<p class="lede">The old method ranked up to 24 sentences and read 190 text tokens plus two special tokens. '
            'The full reading covers all screened text in order, using one or more windows per article. '
            'Token share compares the short reading with the full text across the same articles.</p>'
            '<div class="wide"><table class="stack"><thead><tr><th>Split</th><th>Shared previews</th>'
            '<th>Median tokens</th><th>Selections cut short</th><th>Old token share</th><th>Full reading windows</th>'
            '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>')


def threshold_panel(study):
    """Show exact Brier contributions on the same quoted games at every threshold."""
    costs = study.get("reasoning", {}).get("thresholds")
    if not costs:
        return ""
    data = {group: costs[group] for group in GROUPS}
    names = list(data["DEV"]["results"])
    if any(set(v["results"]) != set(names) for v in data.values()):
        raise ValueError("Missing models in threshold data")
    models = "".join(f'<option>{escape(name)}</option>' for name in names)
    groups = "".join(f'<option{" selected" if g == "DEV" else ""}>{g}</option>' for g in GROUPS)
    rows = "".join(f'<tr><td>{g}</td><td>{data[g]["n"]:,}</td><td></td><td></td><td></td></tr>' for g in GROUPS)
    bars = "".join(f'<div class="cut-row"><span>{i}–{i+20}%</span><div><i></i></div><output></output></div>'
                   for i in range(0, 100, 20))
    breakdown = ""
    if any("components" in row for v in data.values() for row in v["results"].values()):
        if any("components" not in row for v in data.values() for row in v["results"].values()):
            raise ValueError("Missing Brier components")
        terms = {"uncertainty": "Base uncertainty", "calibration": "+ Calibration error",
                 "resolution": "− Resolution", "within_bin": "+ Within bins", "score": "= Brier"}
        body = "".join(f'<tr data-term="{key}"><td>{text}</td><td></td><td></td><td></td></tr>'
                       for key, text in terms.items())
        breakdown = (
            '<section class="components"><h3>Calibration and resolution</h3>'
            '<p class="lede">Calibration error measures how far forecast probabilities are from actual home win '
            'rates in each bin. Higher resolution means the bins separate games with different win rates. '
            'Subtract the resolution row. The within-bin term keeps the total exact for unrounded forecasts.</p>'
            '<div class="study-search"><label>Probability bins <select><option>5</option>'
            '<option selected>10</option><option>20</option></select></label>'
            '<label><input type="checkbox"> Give home wins and losses equal total weight in this table</label></div>'
            '<div class="wide"><table class="stack"><thead><tr><th>Term</th><th>Forecast</th>'
            f'<th>Reference</th><th>Difference</th></tr></thead><tbody>{body}</tbody></table></div>'
            '<p class="note">Small bins can exaggerate calibration error and resolution. Change the number '
            'of bins to check stability. All calculations use the same fixed forecasts.</p></section>')
    return (f'<details class="cuts" data-costs="{escape(json.dumps(data))}">'
            '<summary>Where does the Brier gap come from?</summary>'
            '<p class="lede">Compare two forecasts on identical priced games. TRAIN shows 2022–23 forecasts from '
            'earlier seasons. Report groups require all three scouts for every reader shown.</p>'
            f'<div class="study-search"><label>Forecast <select>{models}</select></label>'
            '<label>Compare with <select><option>Moneyline</option><option>Lineups</option></select></label></div>'
            '<div class="wide"><table class="stack"><thead><tr><th>Group</th><th>Games</th><th>Forecast</th>'
            f'<th>Reference</th><th>Difference</th></tr></thead><tbody>{rows}</tbody></table></div>'
            f'<label>Explore decisions and calibration on <select>{groups}</select></label>'
            '<p class="lede">Each bar shows how much a range of decision thresholds contributes to the difference '
            'in Brier. Each threshold uses all the same games. For example, at 60% a forecast calls a home win '
            'only above 60%. A false home pick costs more than a missed home win at that threshold.</p>'
            f'<div class="cut-chart"><p class="note">← Forecast better · Reference better →</p>{bars}'
            f'<p class="note" aria-live="polite"></p></div>{breakdown}</details>')


def render_study(study):
    """A standalone TRAIN/DEV scorecard using the dashboard's matched-cohort tables."""
    tiles = "".join(f'<div class="tile"><span class="label">{escape(label)}</span>'
                    f'<span class="value">{number(value)}</span><span class="note">Quoted DEV · Brier</span></div>'
                    for label, value in study["highlights"].items())
    notes = "".join(f"<li>{escape(note)}</li>" for note in study["notes"])
    current = [panel for panel in study["panels"] if not panel.get("archived")]
    earlier = [panel for panel in study["panels"] if panel.get("archived")]
    archive = ('<label><input type="checkbox" id="show-archive"> Include earlier runs</label>'
               if current and earlier else "")
    panels = "".join(pilot_panel(panel, expanded=i == 0) for i, panel in enumerate(current or earlier))
    if archive:
        panels += "".join(pilot_panel(panel, archived=True) for panel in earlier)
    coverage = None if archive else study.get("preview_validation", {}).get("coverage")
    search = ('<div class="study-search"><label for="panel-search">Filter comparisons</label>'
              '<input id="panel-search" type="search" placeholder="Model, source or experiment" />'
              f'<output id="panel-count" for="panel-search" aria-live="polite"></output>{archive}</div>'
              if len(study["panels"]) > 1 else "")
    return (PAGE_START.format() + '<p class="meta">NBA FORECASTING &nbsp; / &nbsp; LOCAL EXPERIMENTS</p>'
            '<h1>What improves the forecast?</h1>'
            f'<p class="lede">{escape(study["summary"])}</p><div class="tiles">{tiles}</div>'
            f'<h2>Findings</h2><ul class="lede">{notes}</ul>'
            f'{preview_coverage(coverage)}{threshold_panel(study)}<h2>Matched games</h2>'
            '<p class="lede">Lower Brier scores are better. The last column shows the difference on the '
            'paired DEV games and a 95% interval from resampling game dates. Negative values favor the row. '
            'Use the selector in each table to change the comparison.</p>'
            f'{search}{panels}<h2>How to read these scores</h2><p class="lede">{escape(study["method"])}</p>'
            '</main><script>' + TABLE_CONTROLS.format() + '</script></body></html>')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ledger", type=Path, default=ROOT / "results/experiments.jsonl")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--pilot", type=Path, help="Include a local forecasting pilot with matched cohorts")
    view.add_argument("--study", type=Path, help="Show only the full-cohort study in a local results record")
    args = parser.parse_args()
    if args.study:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(render_study(json.loads(args.study.read_text())["full_cohort"]))
        return
    rows = [json.loads(line) for line in args.ledger.read_text().splitlines() if line.strip()]
    if not rows:
        raise SystemExit("The experiment ledger is empty")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(rows, json.loads(args.pilot.read_text()) if args.pilot else None))


if __name__ == "__main__":
    main()
