"""Reproducible fictional retail panel. No external files or services are required."""

from dataclasses import dataclass

DISTRICTS = ("Juniper Bay", "Alder Vale", "Hollow Ridge")
SECTORS = ("Home goods", "Bookshops", "Outdoor gear")
# Two fictitious classifications. The 2024 update is a one-to-one renumbering.
CODES = (("H01", "B03", "O07"), ("R10", "R15", "R27"))
NAMES = (
    ("Mallow & Moss", "Paper Cider", "North Pine"),
    ("Wild Laurel", "Copper Page", "Camp Hollow"),
    ("Pale Birch", "Little Quill", "Blue Peak"),
    ("Linen Leaf", "Turn the Page", "Tall Spruce"),
    ("Yellow Fig", "Fine Print", "Pine & Pitch"),
    ("Field Glass", "Quiet Ink", "Skytrail"),
)
PROFILES = ("lag", "growth", "steady", "soft spring", "winter lift", "recovery")
START, STOP = 2022, 2027
WINDOWS = (3, 6, 12)
SEASON = (
    (76, 78, 93, 92, 104, 100, 89, 90, 94, 109, 152, 177),
    (94, 82, 85, 88, 93, 105, 91, 129, 133, 88, 112, 149),
    (56, 61, 88, 115, 132, 149, 143, 125, 95, 81, 94, 102),
)


def shift(month, delta):
    year, number = map(int, month.split("-"))
    new_year, offset = divmod(12 * year + number - 1 + delta, 12)
    return f"{new_year:04d}-{offset + 1:02d}"


MONTHS = tuple(f"{y}-{m:02d}" for y in range(START, STOP) for m in range(1, 13))
ENDS = MONTHS[23:]


@dataclass(frozen=True)
class Store:
    code: str
    name: str
    district: str
    sector: str
    profile: str


def catalog():
    """Repeat imaginary retail brands across three independent areas."""
    for d, area in enumerate(DISTRICTS):
        for s, sector in enumerate(SECTORS):
            for p, names in enumerate(NAMES):
                key = f"S{d * 18 + s * 6 + p + 1:02d}"
                yield Store(key, names[s], area, sector, PROFILES[p])


STORES = {shop.code: shop for shop in catalog()}


def effect(profile, month):
    """Planted changes to store revenue only, in hundredths of baseline."""
    if profile == "lag" and month >= "2026-07":
        return 81
    if profile == "growth" and month >= "2026-04":
        return 118
    if profile == "soft spring" and "2026-03" <= month <= "2026-05":
        return 74
    if profile == "winter lift" and month >= "2026-11":
        return 137
    if profile == "recovery" and "2025-04" <= month <= "2025-09":
        return 80
    return 100


def market_series(d, s, ym):
    y, m = map(int, ym.split("-"))
    annual = 100 + (3 + s + d) * (y - START)
    # Integer model keeps every cent reproducible across platforms.
    base = (6400 + 500 * s + 750 * d) * 10_000
    return base * SEASON[s][m - 1] * annual // 10_000


def observations():
    """Yield all source rows, including explicit withheld and missing cells."""
    for shop in STORES.values():
        d = DISTRICTS.index(shop.district)
        s = SECTORS.index(shop.sector)
        p = PROFILES.index(shop.profile)
        for i, ym in enumerate(MONTHS):
            unit = market_series(d, s, ym)
            jitter = 0 if p == 2 else ((i * 17 + p * 11 + s) % 7 - 3)
            cents = unit * (52 + 7 * p) * (100 + jitter) * effect(shop.profile, ym)
            yield "shop", shop.code, "", ym, cents // 10_000_000, "reported"
    for d, district in enumerate(DISTRICTS):
        for s, sector in enumerate(SECTORS):
            for i, ym in enumerate(MONTHS):
                code = CODES[int(ym >= "2024-01")][s]
                status = "reported"
                if d == 2 and s == 2 and ym == "2026-09":
                    status = "withheld"
                if d == 1 and s == 1 and ym == "2025-03":
                    status = "missing"
                sales = market_series(d, s, ym) if status == "reported" else None
                yield "market", district, code, ym, sales, status
                hidden = d == 0 and s == 2 and ym.endswith("-12")
                demand = 41 + ((i * 7 + d * 5 + s * 17) % 29)
                yield ("demand", district, code, ym, None if hidden else demand,
                       "withheld" if hidden else "reported")
                if ym.endswith("-12"):
                    hidden = s == 1 and d == 2
                    count = 176 + 6 * d + 8 * s + 3 * (i // 12)
                    yield ("shops", district, code, ym, None if hidden else count,
                           "withheld" if hidden else "reported")
