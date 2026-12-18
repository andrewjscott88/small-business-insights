# Small Business Insights

Compare a fictional shop's revenue with the local market for its sector. Choose a period, inspect the numbers behind the growth gap and download the rows used in the comparison. The app also shows a monthly demand survey and the latest year-end shop count.

**All data is synthetic.** The application generates its own stores, districts, classification codes, revenue, survey responses and business counts. It runs entirely on the local computer using the Python 3.12 standard library.

## Start

Run this command from the directory containing `app.py`.

```sh
python3 app.py
```

Open [the dashboard](http://127.0.0.1:8766/) and press Ctrl+C in the terminal to stop it. To use another port, run `python3 app.py serve --port 8866`. The server listens only on the loopback interface. Each startup rebuilds the same in-memory database. Browser links retain the selected store, window and end month.

## Explore the data

Choose **Compare** after changing the filters. Each point in the trend chart links to a monthly evidence row. **Download CSV** exports the selected period, including availability flags. The footer provides the full source panel.

| Store | Period | What to inspect |
| --- | --- | --- |
| [S01](http://127.0.0.1:8766/) | 12 months ending December 2026 | A slowdown starts in July. Revenue falls 8.26% while the local market grows 2.75%. |
| [S03](http://127.0.0.1:8766/?store=S03&months=6&end=2026-12) | 6 months ending December 2026 | The control shop tracks local growth. |
| [S10](http://127.0.0.1:8766/?store=S10&months=3&end=2026-05) | 3 months ending May 2026 | The spring slump appears across the selected window. |
| [S25](http://127.0.0.1:8766/?store=S25&months=12&end=2026-12) | 12 months ending December 2026 | March 2025 is missing from the market baseline. |
| [S54](http://127.0.0.1:8766/?store=S54&months=12&end=2026-12) | 12 months ending December 2026 | September 2026 market sales are withheld. Switch to three months to recover a complete comparison. |

## How it works

- `sample.py` generates 54 stores across three districts and three sectors. Six shop profiles in each group cover a slowdown, growth, a control, a weak spring, a winter lift and recovery. Seasonal factors vary by sector. The district benchmark is a separate synthetic series.
- `engine.py` validates and loads 4,365 observations from an in-memory CSV into SQLite in one transaction. Duplicate keys, missing rows, unknown codes, invalid dates, bad units and contradictory flags fail validation. The database becomes read-only after import. The January 2024 fictional code revision is a one-to-one mapping, and the evidence preserves the codes on both sides.
- `ui.py` renders the report, including an SVG chart and a detailed table. `style.css` is the only additional browser resource. `app.py` serves the pages and exports. No external service, package installer, or browser script is needed.

### Interpretation

Growth equals 100 times the change in total revenue divided by prior revenue. Each window is paired with the same calendar months one year earlier. This limits the effect of repeated seasonal patterns without fitting a seasonal adjustment model. The growth gap subtracts market growth from shop growth before rounding to two decimals. The unit is percentage points.

Revenue uses integer cents in the source and exports, and dollars on screen. A missing or withheld value invalidates the corresponding column total. A zero prior total makes that growth rate undefined. Other values remain visible. The latest annual count is the most recent December at or before the end month. Demand is the percentage of 100 fictitious survey respondents reporting higher demand that month. These two contextual measures do not enter the revenue calculation.

The panel spans January 2022 through December 2026. Available end months run from December 2023 through December 2026, so every window has a full prior-year period. This version uses a fixed synthetic schema. It does not ingest government tables, real sales records, or complex many-to-many industry revisions.

## Query and verify

```sh
python3 app.py export --store S01 --months 6 --end 2026-12 > comparison.csv
python3 -m unittest discover -v
```

The tests cover invalid input, measured zeros, missing cells, code changes, the revenue calculations, evidence links, CLI exports and loopback HTTP responses. A direct scan checks period totals for 810 selections independently of the database query.

| Local route | Response |
| --- | --- |
| `/api/health` | Readiness, synthetic marker and number of stores |
| `/api/report?store=S01&months=12&end=2026-12` | JSON totals, evidence rows and market context |
| `/evidence.csv?store=S01&months=12&end=2026-12` | Monthly comparison with source codes and status flags |
| `/sample.csv` | All generated observations in source format |

The report routes accept a store from `S01` to `S54`, a window of 3, 6 or 12 months and an end month in `YYYY-MM` format. Omitted fields select S01 and the last twelve months. Invalid selections return HTTP 400.
