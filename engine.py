"""Validate the synthetic panel, normalize source codes, and compute matched reports."""

import csv
import io
import sqlite3
from dataclasses import asdict
from decimal import Decimal, ROUND_HALF_UP

from sample import CODES, DISTRICTS, ENDS, MONTHS, SECTORS, STORES, WINDOWS, observations, shift

FIELDS = ("metric", "area", "code", "period", "value", "status")
SCHEMA = """
CREATE TABLE observation (
    metric TEXT NOT NULL,
    area TEXT NOT NULL,
    sector TEXT NOT NULL,
    period TEXT NOT NULL,
    value INTEGER,
    status TEXT NOT NULL,
    source_code TEXT NOT NULL,
    PRIMARY KEY (metric, area, sector, period)
) WITHOUT ROWID;
"""


def synth_csv():
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(FIELDS)
    writer.writerows(observations())
    stream.seek(0)
    return stream


def normalize(row):
    metric, area, code, ym, raw, status = row
    if ym not in MONTHS:
        raise ValueError("Unknown period")
    if metric == "shop":
        if area not in STORES or code:
            raise ValueError("Invalid store identifier")
        sector = STORES[area].sector
    elif metric in ("market", "demand", "shops"):
        revision = CODES[int(ym >= "2024-01")]
        if area not in DISTRICTS or code not in revision:
            raise ValueError("Invalid area or code revision")
        if metric == "shops" and not ym.endswith("-12"):
            raise ValueError("Annual counts must use the December observation")
        sector = SECTORS[revision.index(code)]
    else:
        raise ValueError("Unknown measure")

    if status == "reported":
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 15:
            raise ValueError("Expected a nonnegative integer with at most 15 digits")
        value = int(raw)
        if metric == "demand" and value > 100:
            raise ValueError("Demand percentages cannot exceed 100")
    elif status in ("missing", "withheld") and raw == "":
        value = None
    else:
        raise ValueError("Invalid availability flag or value")
    return metric, area, sector, ym, value, status, code


def build_database(stream=None):
    """Atomically ingest a rectangular panel. Missing cells require explicit flags."""
    reader = csv.reader(stream if stream is not None else synth_csv(), strict=True)
    if tuple(next(reader, [])) != FIELDS:
        raise ValueError("Invalid source header")
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    try:
        db.execute(SCHEMA)
        with db:
            for row in reader:
                try:
                    db.execute("INSERT INTO observation VALUES(?,?,?,?,?,?,?)", normalize(row))
                except (ValueError, sqlite3.IntegrityError) as exc:
                    raise ValueError(f"Source line {reader.line_num} failed validation ({exc})") from exc
            areas = len(DISTRICTS) * len(SECTORS)
            expected = len(MONTHS) * (len(STORES) + 2 * areas) + areas * (len(MONTHS) // 12)
            # Valid keys are finite, distinct and checked. This count implies full coverage.
            if db.execute("SELECT COUNT(*) FROM observation").fetchone()[0] != expected:
                raise ValueError("Incomplete panel. Flag missing observations explicitly.")
        db.execute("PRAGMA query_only=ON")
        return db
    except Exception:
        db.close()
        raise


def growth(current, prior):
    if current is None or prior in (None, 0):
        return None
    return Decimal(current - prior) * 100 / Decimal(prior)


def rounded(value):
    if value is None:
        return None
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) or 0.0


def change_pair(row, key):
    return growth(row[key + "_now"], row[key + "_base"])


def changes(row):
    store, market = change_pair(row, "store"), change_pair(row, "market")
    gap = store - market if store is not None and market is not None else None
    return {"store_pct": rounded(store), "market_pct": rounded(market), "gap_pp": rounded(gap)}


def report(db, store="S01", end=ENDS[-1], months=12):
    if store not in STORES or end not in ENDS or months not in WINDOWS:
        raise ValueError("Select a listed store, end month and comparison window.")
    shop = STORES[store]
    start = shift(end, 1 - months)
    first = shift(start, -12)
    records = db.execute(
        """SELECT * FROM observation
           WHERE sector = ? AND period BETWEEN ? AND ?
           AND ((metric='shop' AND area=?) OR (metric!='shop' AND area=?))""",
        (shop.sector, first, end, store, shop.district),
    )
    by_key = {(r["metric"], r["period"]): r for r in records}
    rows = []
    for i in range(months):
        month = shift(start, i)
        base = shift(month, -12)
        pair = {"month": month, "base_month": base}
        for suffix, ym in (("now", month), ("base", base)):
            pair[f"code_{suffix}"] = by_key["market", ym]["source_code"]
            for category, metric in (("store", "shop"), ("market", "market")):
                observation = by_key[metric, ym]
                pair[f"{category}_{suffix}"] = observation["value"]
                pair[f"{category}_{suffix}_status"] = observation["status"]
        rows.append({**pair, **changes(pair)})
    totals = {}
    for key in ("store_now", "store_base", "market_now", "market_base"):
        values = [row[key] for row in rows]
        totals[key] = None if None in values else sum(values)
    totals.update(changes(totals))
    count_period = end if end.endswith("-12") else f"{int(end[:4]) - 1}-12"
    survey = dict(by_key["demand", end])
    establishments = dict(by_key["shops", count_period])
    complete = sum(all(r[k] is not None for k in (
        "store_now", "store_base", "market_now", "market_base"
    )) for r in rows)
    return {
        "synthetic": True, "store": asdict(shop), "start": start, "end": end,
        "months": months, "complete": complete, "totals": totals, "rows": rows,
        "demand": survey, "establishments": establishments,
    }


def export_csv(data):
    """Retain source status, concepts and code revisions in the evidence download."""
    stream = io.StringIO(newline="")
    context = {
        "store_id": data["store"]["code"], "sector": data["store"]["sector"],
        "district": data["store"]["district"], "synthetic": "yes", "revenue_unit": "cents",
    }
    writer = csv.DictWriter(stream, fieldnames=[*context, *data["rows"][0]])
    writer.writeheader()
    for row in data["rows"]:
        writer.writerow({**context, **row})
    return stream.getvalue()
