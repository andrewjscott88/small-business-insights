"""Accessible server-rendered report with linked SVG trends and evidence."""

from calendar import month_abbr
from html import escape
from urllib.parse import urlencode

from sample import CODES, DISTRICTS, ENDS, SECTORS, STORES, WINDOWS


def month(ym):
    return f"{month_abbr[int(ym[-2:])]} {ym[:4]}"


def money(cents, status="unavailable"):
    if cents is None:
        return f'<span class="flag">{status.capitalize()}</span>'
    return f"${cents // 100:,}.{cents % 100:02d}"


def rate(n, unit="%"):
    if n is None:
        return "—"
    return (f"{n:+.2f}" if n else "0.00").replace("-", "−") + unit


def style(n):
    if n is None or n == 0:
        return ""
    return "positive" if n > 0 else "negative"


def conclusion(data):
    gap = data["totals"]["gap_pp"]
    if gap is None:
        if data["complete"] < data["months"]:
            return "The comparison is incomplete. Check the flagged months below."
        return "A prior total is zero, so a growth comparison is unavailable."
    if gap == 0:
        return "Store and local market growth matched to two decimal places."
    direction = "ahead of" if gap > 0 else "behind"
    return f"Store growth ran {abs(gap):.2f} percentage points {direction} the local market."


def option(value, label, active):
    selected = " selected" if value == active else ""
    return f'<option value="{value}"{selected}>{escape(label)}</option>'


def filters(data):
    stores = []
    for area in DISTRICTS:
        stores.append(f'<optgroup label="{area}">')
        for store in STORES.values():
            if store.district == area:
                label = f"{store.code} · {store.name}"
                stores.append(option(store.code, label, data["store"]["code"]))
        stores.append("</optgroup>")
    ends = "".join(option(end, month(end), data["end"]) for end in reversed(ENDS))
    size = "".join(option(n, f"{n} months", data["months"]) for n in WINDOWS)
    return f"""
    <form action="/" method="get">
      <label>Store<select name="store">{''.join(stores)}</select></label>
      <label>Window<select name="months">{size}</select></label>
      <label>Ending<select name="end">{ends}</select></label>
      <button type="submit">Compare <span aria-hidden="true">→</span></button>
    </form>"""


def chart(rows):
    series = ("store_pct", "market_pct")
    values = [r[k] for r in rows for k in series if r[k] is not None]
    step = 5
    magnitude = max([1, *map(abs, values)])
    while step * 2 < magnitude:
        step = (step + 5) if step < 30 else (step * 2)

    def x(i):
        return 75 + 621 * i / (len(rows) - 1)

    def y(v):
        return 116 - 46 * v / step

    parts = ['<svg class="trend" viewBox="0 0 732 252" role="group" '
             'aria-label="Monthly revenue change from one year earlier. Select a point for its evidence.">']
    for level in range(-2, 3):
        val = level * step
        ypos = y(val)
        emphasis = "zero" if val == 0 else "gridline"
        parts.append(f'<path class="{emphasis}" d="M75 {ypos}H696"/>'
                     f'<text text-anchor="end" x="65" y="{ypos + 4}">{val}%</text>')
    for i, row in enumerate(rows):
        label = month(row["month"]).split()[0]
        label_class = "compact-hide" if len(rows) == 12 and i % 2 == 1 else "month"
        parts.append(f'<text class="{label_class}" x="{x(i):.1f}" y="237" text-anchor="middle">{label}</text>')
    for key, category in (("market_pct", "market"), ("store_pct", "store")):
        pen = "M"
        line = []
        for i, r in enumerate(rows):
            if r[key] is None:
                pen = "M"
                continue
            line.append(f"{pen}{x(i):.1f} {y(r[key]):.1f}")
            pen = "L"
        if line:
            parts.append(f'<path class="line {category}" d="{" ".join(line)}"/>')
    for i, r in enumerate(rows):
        label = f'{month(r["month"])} · Store {rate(r["store_pct"])} · Market {rate(r["market_pct"])}'
        parts.append(f'<a href="#month-{r["month"]}" aria-label="{label}"><title>{label}</title>')
        for key, category in (("market_pct", "market"), ("store_pct", "store")):
            if r[key] is not None:
                parts.append(f'<circle class="{category}" cx="{x(i):.1f}" cy="{y(r[key]):.1f}" r="4"/>')
        parts.append(f'<rect x="{x(i) - 20:.1f}" y="12" width="40" height="208"/></a>')
    return "".join(parts) + "</svg>"


def evidence_row(row):
    values = []
    for key in ("store_now", "store_base", "market_now", "market_base"):
        values.append(f'<td>{money(row[key], row[key + "_status"])}</td>')
    return f"""
    <tr id="month-{row['month']}" tabindex="-1">
      <th scope="row">{month(row['month'])}<small>vs {month(row['base_month'])}</small></th>
      {''.join(values)}
      <td>{rate(row['store_pct'])}</td><td>{rate(row['market_pct'])}</td>
      <td class="{style(row['gap_pp'])}">{rate(row['gap_pp'], ' pp')}</td>
      <td>{row['code_now']} / {row['code_base']}</td>
    </tr>"""


def context_card(title, obs, units, explanation):
    value = obs["value"]
    label = f"{value}{units}" if value is not None else obs["status"].capitalize()
    return f"""
    <div class="context-stat">
      <div><span>{title}</span><strong>{label}</strong></div>
      <p>{explanation}</p>
      <small>{month(obs["period"])} · {obs["source_code"]} · {obs["status"].capitalize()}</small>
    </div>"""


def render(data):
    shop = data["store"]
    total = data["totals"]
    district = shop["district"]
    sector = shop["sector"]
    prior = data["rows"][0]["base_month"]
    query = urlencode(dict(store=shop["code"], end=data["end"], months=data["months"]))
    periods = f'{month(data["start"])} – {month(data["end"])}'
    prior_periods = f'{month(prior)} – {month(data["rows"][-1]["base_month"])}'
    body = "".join(evidence_row(row) for row in data["rows"])
    sum_cells = "".join(f"<td>{money(total[k])}</td>" for k in
                        ("store_now", "store_base", "market_now", "market_base"))
    demand = context_card("Stronger demand", data["demand"], "%",
                          "Share of 100 shops reporting higher demand than a month earlier.")
    shops = context_card("Local establishments", data["establishments"], "",
                         "Shops in this sector at the latest completed year-end.")
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(shop["name"])} · Small Business Insights</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
<header><div class="wrap top">
  <a href="/" class="brand"><svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true">
    <path d="M1 30V19h7v11zm11 0V10h7v20zm11 0V2h7v28z" fill="currentColor"/>
    </svg> Small Business Insights</a>
  <nav><a href="#evidence">Evidence</a><a href="#methods">Methods</a></nav>
  <span class="badge">Synthetic data</span>
</div></header>
<main class="wrap">
  <section class="toolbar" aria-label="Report selection">
    <div><span class="eyebrow">{district} &nbsp; / &nbsp; {sector}</span>
    <h1>{escape(shop["name"])}</h1></div>{filters(data)}
  </section>
  <section class="panel summary" aria-label="Comparison totals">
    <div class="period"><strong>{periods}</strong> <span>compared with {prior_periods}</span></div>
    <div class="metrics">
      <div><span>Store revenue</span><b>{money(total["store_now"])}</b></div>
      <div><span>Store growth</span><b class="{style(total['store_pct'])}">{rate(total['store_pct'])}</b></div>
      <div><span>Market growth</span><b>{rate(total['market_pct'])}</b></div>
      <div><span>Growth gap</span><b class="{style(total['gap_pp'])}">{rate(total['gap_pp'], ' pp')}</b></div>
    </div>
    <div class="story"><span>{conclusion(data)}</span><a href="#evidence">See the numbers ↓</a></div>
  </section>
  <div class="split">
    <section class="panel chart">
      <div class="titlebar"><h2>Revenue trend</h2>
        <div class="legend"><span>Store</span><span>Local market</span></div></div>
      <p>Each month compared with the same month a year earlier</p>
      <div class="scroll" tabindex="0" role="region" aria-label="Interactive trend chart">
        {chart(data["rows"])}
      </div>
      <div class="caption">Select a month to inspect its sales. Gaps mark unavailable rates.</div>
    </section>
    <section class="panel context">
      <h2>Market context</h2>
      <p>{sector} in {district}</p>
      {demand}{shops}
    </section>
  </div>
  <section class="panel evidence" id="evidence">
    <div class="titlebar"><div><h2>Monthly evidence</h2>
      <p>{data['complete']} of {data['months']} pairs complete · Figures in dollars</p></div>
      <a class="download" href="/evidence.csv?{escape(query)}" download>Download CSV ↓</a></div>
    <div class="scroll" tabindex="0" role="region" aria-label="Monthly evidence data">
    <table>
      <thead><tr><th scope="col">Period</th><th scope="col">Store</th><th scope="col">Prior store</th>
        <th scope="col">Market</th><th scope="col">Prior market</th><th scope="col">Store Δ</th>
        <th scope="col">Market Δ</th><th scope="col">Gap</th><th scope="col">Code / prior</th></tr></thead>
      <tbody>{body}</tbody>
      <tfoot><tr><th scope="row">Total</th>{sum_cells}<td>{rate(total['store_pct'])}</td>
        <td>{rate(total['market_pct'])}</td><td>{rate(total['gap_pp'], ' pp')}</td><td>—</td></tr></tfoot>
    </table></div>
  </section>
  <section id="methods"><h2>How to read this report</h2>
    <div class="notes">
      <div><h3>Like-for-like growth</h3>
      <p>Period growth divides the change in total sales by the prior year's total. Matching the same months
      reduces seasonal effects. No separate seasonal adjustment is applied.</p></div>
      <div><h3>Local benchmark</h3>
      <p>Each shop is compared with an independently generated sales series for its district and sector.
      The gap subtracts market growth from store growth before rounding, in percentage points (pp).</p></div>
      <div><h3>Coverage and revisions</h3>
      <p>A missing or withheld cell prevents totals for its column. A zero baseline has no growth rate.
      This sector changed from {CODES[0][SECTORS.index(sector)]} to {CODES[1][SECTORS.index(sector)]}
      in January 2024. Both codes represent the same sector.</p></div>
    </div>
    <footer>All businesses, places, codes, survey responses and sales figures are fictional.
      <a href="/sample.csv" download>Download full sample ↓</a></footer>
  </section>
</main></body></html>"""
