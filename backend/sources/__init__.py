"""Free source catalogue: pinned snapshots and keyless live fetches.

Every entry is deterministic: a fixed endpoint with validated parameters,
Python builds the table, and nothing in this module calls a model or pays
for anything. If a question fits no entry, the caller falls back to Monid
free search or the user's own text entry.
"""
from __future__ import annotations

from brain.timing import timed
import json
import re
import types
import typing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from fractions import Fraction
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import pandas as pd
from pydantic import BaseModel, Field, model_validator
from statsmodels.stats.proportion import proportion_confint

from evidence.football import (
    GRID_MAX,
    GRID_MIN,
    load_dataset as load_football,
    team_matches,
)

MAX_ROWS = 2000
TIMEOUT = 15.0
USER_AGENT = "Breakpoint-demo/1.0 (public statistics workbench, free-endpoint use)"


class SourceFetchError(RuntimeError):
    """Honest upstream or input failure, safe to show to the user."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def default_http_get(url: str, timeout: float = TIMEOUT) -> tuple[int, dict | None]:
    """Stdlib fetcher, same convention as the Monid client: (status, body|None)."""
    request = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.getcode()
            raw = response.read()
    except HTTPError as exc:
        try:
            body = json.loads(exc.read() or b"{}")
        except ValueError:
            body = None
        return exc.code, body
    except (URLError, OSError, TimeoutError) as exc:
        reason = getattr(exc, "reason", None) or exc.__class__.__name__
        raise SourceFetchError(f"Source request failed: {reason}") from exc
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


def _today() -> date:
    """UTC observation date shared by catalogue validation and question planning."""
    return datetime.now(timezone.utc).date()


def _month(value: str, what: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{4})-(\d{2})", value.strip())
    if not match:
        raise ValueError(f"{what} must be YYYY-MM.")
    year, month = int(match[1]), int(match[2])
    if not 1900 <= year <= 2100 or not 1 <= month <= 12:
        raise ValueError(f"{what} is not a plausible month.")
    return year, month


# ---------------------------------------------------------------------------
# Fetch parameters. Each model is tiny and strict; validation errors become
# honest 422s naming the exact field.
# ---------------------------------------------------------------------------


class _Range:
    """Shared date-range rules: sane span, nothing in the future, start first."""

    def __init__(self, max_days: int, what: str):
        self.max_days = max_days
        self.what = what

    def check(self, start: date, end: date):
        if start > end:
            raise ValueError("start must be on or before end.")
        if end > _today():
            raise ValueError(f"{self.what} cannot be in the future.")
        if (end - start).days > self.max_days:
            raise ValueError(f"The range is longer than the {self.max_days}-day cap for this source.")


CX = re.compile(r"^[A-Z]{3}$")


class FxParams(BaseModel):
    base: str = Field("EUR", description="ISO currency code, 3 letters")
    quote: str = Field("USD", description="ISO currency code, 3 letters")
    start: date
    end: date

    @model_validator(mode="after")
    def checked(self):
        for name in ("base", "quote"):
            value = str(getattr(self, name)).strip().upper()
            if not CX.fullmatch(value):
                raise ValueError(f"{name} must be a 3-letter currency code.")
            object.__setattr__(self, name, value)
        if self.base == self.quote:
            raise ValueError("base and quote must be different currencies.")
        _Range(1461, "The exchange-rate range").check(self.start, self.end)
        return self


class WeatherParams(BaseModel):
    place: str | None = Field(None, max_length=80)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    start: date
    end: date

    @model_validator(mode="after")
    def checked(self):
        if self.place:
            self.place = self.place.strip()
            if len(self.place) < 2:
                raise ValueError("place must name a city or region.")
        if not self.place and (self.latitude is None or self.longitude is None):
            raise ValueError("Give a place name or both a latitude and a longitude.")
        if self.place and (self.latitude is not None or self.longitude is not None):
            raise ValueError("Use place or coordinates, not both.")
        _Range(371, "The weather range").check(self.start, self.end)
        return self


class PageviewParams(BaseModel):
    article: str = Field(min_length=2, max_length=100)
    start: str = Field(description="First month, YYYY-MM")
    end: str = Field(description="Last month, YYYY-MM")

    @model_validator(mode="after")
    def checked(self):
        title = re.sub(r"\s+", " ", self.article.strip())
        if not re.fullmatch(r"[A-Za-z0-9._/()\- ]+", title):
            raise ValueError("article must be a Wikipedia page title (letters, numbers, spaces).")
        sy, sm = _month(self.start, "start")
        ey, em = _month(self.end, "end")
        if (sy, sm) > (ey, em):
            raise ValueError("start must be on or before end.")
        if (ey, em) > (_today().year, _today().month):
            raise ValueError("The pageviews range cannot be in the future (the API lags about a month).")
        if (ey * 12 + em) - (sy * 12 + sm) > 59:
            raise ValueError("The pageviews range is longer than the 60-month cap.")
        object.__setattr__(self, "article", title)
        return self


# ---------------------------------------------------------------------------
# Fetchers. Each takes (params-dict, http) and returns a FetchResult; http is
# injectable so tests never touch the network.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FetchResult:
    columns: list[str]
    rows: list[list]
    units: dict[str, str]
    meta: dict
    provenance: dict


def _guard_rows(rows, what):
    if not rows:
        raise SourceFetchError(f"No {what} were returned.", 404)
    if len(rows) > MAX_ROWS:
        raise SourceFetchError(f"The source returned more than {MAX_ROWS} rows; narrow the range.")
    return rows


def fetch_fx(params: dict, http: Callable) -> FetchResult:
    p = FxParams.model_validate(params)
    url = f"https://api.frankfurter.app/{p.start}..{p.end}?from={p.base}&to={p.quote}"
    status, body = http(url)
    if status == 404:
        raise SourceFetchError(
            f"Frankfurter has no data for {p.base}/{p.quote} (check the currency codes; the base and quote must both be supported).", 404)
    if status != 200 or not isinstance(body, dict):
        raise SourceFetchError(f"Frankfurter returned HTTP {status}.")
    rates = body.get("rates")
    rows = []
    if isinstance(rates, dict):
        for day in sorted(rates):
            value = rates[day].get(p.quote)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                rows.append([day, float(value), str(day[:4])])
    if not rows:
        raise SourceFetchError(
            "No reference rates were published in this range (the ECB publishes weekdays only; short or holiday-only ranges can be empty).", 404)
    _guard_rows(rows, "rates")
    return FetchResult(
        columns=["date", "rate", "year"],
        rows=rows,
        units={"rate": f"{p.quote} per {p.base}"},
        meta={"base": p.base, "quote": p.quote, "url": url, "fetched_at": datetime.now(timezone.utc).isoformat()},
        provenance={
            "publisher": "ECB reference rates, served by Frankfurter",
            "url": "https://frankfurter.app",
            "refresh": "daily reference rates, weekdays only",
            "license": "free, no key, no cost",
        },
    )


def fetch_weather(params: dict, http: Callable) -> FetchResult:
    p = WeatherParams.model_validate(params)
    location: dict = {}
    if p.place:
        gurl = f"https://geocoding-api.open-meteo.com/v1/search?name={quote(p.place)}&count=1&language=en&format=json"
        status, body = http(gurl)
        hits = body.get("results") if isinstance(body, dict) else None
        if status != 200 or not hits:
            raise SourceFetchError(f"No place named '{p.place}' was found.", 404)
        hit = hits[0]
        latitude, longitude = float(hit["latitude"]), float(hit["longitude"])
        location = {
            "name": hit.get("name"),
            "country_code": hit.get("country_code"),
            "admin1": hit.get("admin1"),
            "latitude": latitude,
            "longitude": longitude,
        }
    else:
        location = {"latitude": p.latitude, "longitude": p.longitude}
    url = (
        f"https://archive-api.open-meteo.com/v1/archive"
        f"?latitude={location['latitude']}&longitude={location['longitude']}"
        f"&start_date={p.start}&end_date={p.end}&timezone=UTC"
        f"&daily=temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum"
    )
    status, body = http(url)
    daily = body.get("daily") if isinstance(body, dict) else None
    times = daily.get("time") if isinstance(daily, dict) else None
    if status != 200 or not times:
        raise SourceFetchError(
            "Open-Meteo returned no archive data for this place and range (very recent days can lag in the archive).",
            404 if status in (404, 422) else 502,
        )
    keys = ["temperature_2m_mean", "temperature_2m_max", "temperature_2m_min", "precipitation_sum"]
    rows = []
    for i, day in enumerate(times):
        row = [day]
        for key in keys:
            values = daily.get(key) or []
            value = values[i] if i < len(values) else None
            row.append(None if value is None else float(value))
        row.append(day[:7])
        rows.append(row)
    _guard_rows(rows, "days")
    units = {
        "temperature_2m_mean": "celsius",
        "temperature_2m_max": "celsius",
        "temperature_2m_min": "celsius",
        "precipitation_sum": "millimeters",
    }
    return FetchResult(
        columns=["date"] + keys + ["month"],
        rows=rows,
        units=units,
        meta={"location": location, "url": url, "timezone": "UTC",
              "fetched_at": datetime.now(timezone.utc).isoformat()},
        provenance={
            "publisher": "Open-Meteo archive API (ERA5 reanalysis)",
            "url": "https://open-meteo.com",
            "refresh": "daily; the archive lags about a day",
            "license": "free for non-commercial use with attribution (CC BY 4.0)",
        },
    )


def fetch_pageviews(params: dict, http: Callable) -> FetchResult:
    p = PageviewParams.model_validate(params)
    title = p.article.replace(" ", "_").replace("/", "_")
    sy, sm = _month(p.start, "start")
    ey, em = _month(p.end, "end")
    url = (
        "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
        f"en.wikipedia/all-access/user/{quote(title)}/monthly/{sy:04d}{sm:02d}0100/{ey:04d}{em:02d}0100"
    )
    status, body = http(url)
    if status == 404:
        raise SourceFetchError(f"There is no en.wikipedia page with a title like '{p.article}'.", 404)
    if status != 200 or not isinstance(body, dict):
        raise SourceFetchError(f"The pageviews API returned HTTP {status}.")
    items = body.get("items")
    rows = []
    if isinstance(items, list):
        for item in items:
            ts = str(item.get("timestamp", ""))
            views = item.get("views")
            # Timestamps come back as YYYYMMDDHH for monthly per-article data.
            if re.fullmatch(r"\d{8,10}", ts) and isinstance(views, int):
                rows.append([ts[:4] + "-" + ts[4:6], views, ts[:4]])
    if not rows:
        raise SourceFetchError("The pageviews API returned no months in this range.", 404)
    _guard_rows(rows, "months")
    return FetchResult(
        columns=["month", "views", "year"],
        rows=rows,
        units={"views": "views per month"},
        meta={"title": p.article.replace(" ", "_"), "language": "en", "url": url,
              "fetched_at": datetime.now(timezone.utc).isoformat()},
        provenance={
            "publisher": "Wikimedia pageviews REST API (en.wikipedia, all access, user agents)",
            "url": "https://wikimedia.org/api/rest_v1/#/Pageviews",
            "refresh": "monthly; lags about a month",
            "license": "free, no key, no cost (CC0)",
        },
    )


def fetch_football(params: dict, http: Callable) -> FetchResult:
    if params:
        raise ValueError("The football entry takes no parameters; it is a pinned snapshot.")
    data = load_football()
    labels = {t["id"]: t["label"] for t in data["tiers"]}
    rows = [
        [m["match_id"], m["team"], labels[m["opponent_tier"]], float(m["share"]), int(bool(m["won"]))]
        for m in team_matches(data)
    ]
    _guard_rows(rows, "rows")
    return FetchResult(
        columns=["match_id", "team", "opponent_tier", "share", "won"],
        rows=rows,
        units={"share": "percent"},
        meta={},
        provenance={
            "publisher": "StatsBomb free dataset, Premier League 2015/16",
            "url": "https://github.com/hudl/open-data/tree/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb",
            "snapshot": "pinned upstream commit 4b73468fc5b0f1950f9f66fada70ad3a4f9327cb, imported into this repository",
            "refresh": "pinned snapshot; never re-fetched",
            "definitions": "share = a team's completed passes over both teams' completed passes, in percent; won = goals for > goals against; opponent tier = opponent's final-table tier (top 6 / middle 8 / bottom 6).",
            "license": "free for research/demo use per StatsBomb's terms",
        },
    )


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------

from sources import ranking as _ranking  # noqa: E402  (fetcher for fx-ranking)


@dataclass(frozen=True)
class Entry:
    id: str
    name: str
    domain: str
    kind: str  # "live" | "pinned"
    description: str
    schema: list[dict]
    primary: dict  # {"numeric": str, "group": str | None, "outcome": str | None}
    sufficiency: dict  # {"min_rows": int, "note": str}
    example: str
    params: type[BaseModel] | None
    fetch: Callable[[dict, Callable], FetchResult]
    shape: str | None = None


CENT = [
    Entry(
        id="fx-frankfurter",
        name="Currency exchange rates (Frankfurter)",
        domain="Money",
        kind="live",
        description="Daily ECB reference rates between two currencies: how many units of one currency one unit of the other bought on each business day.",
        schema=[
            {"name": "date", "kind": "category", "unit": None},
            {"name": "rate", "kind": "quantity", "unit": "quote per base"},
            {"name": "year", "kind": "category", "unit": None},
        ],
        primary={"numeric": "rate", "group": "year", "outcome": None},
        sufficiency={"min_rows": 5, "note": "at least 5 business days are needed for any trend statement"},
        example="Has the euro been weakening against the dollar over the past year?",
        params=FxParams,
        fetch=fetch_fx,
    ),
    Entry(
        id="fx-ranking",
        name="Currency leaderboard (Frankfurter)",
        domain="Money",
        kind="live",
        description="Every ECB reference currency ranked against one base currency over the past 1 month, 6 months and 1 year: change in value and how bumpy the ride was.",
        schema=[
            {"name": "currency", "kind": "category", "unit": None},
            {"name": "name", "kind": "category", "unit": None},
            {"name": "window", "kind": "category", "unit": None},
            {"name": "rank", "kind": "quantity", "unit": None},
            {"name": "change_pct", "kind": "quantity", "unit": "percent"},
            {"name": "volatility_pct", "kind": "quantity", "unit": "percent"},
            {"name": "start_date", "kind": "category", "unit": None},
            {"name": "end_date", "kind": "category", "unit": None},
            {"name": "start_rate", "kind": "quantity", "unit": "units per base"},
            {"name": "end_rate", "kind": "quantity", "unit": "units per base"},
            {"name": "days", "kind": "quantity", "unit": None},
        ],
        primary={"numeric": "change_pct", "group": "window", "outcome": None},
        sufficiency={"min_rows": 6, "note": "at least a few currencies per window are needed for a ranking"},
        example="Which currency is doing well right now?",
        params=_ranking.RankParams,
        fetch=_ranking.fetch_ranking,
    ),
    Entry(
        id="weather-open-meteo",
        name="Daily weather (Open-Meteo)",
        domain="Weather",
        kind="live",
        description="Daily mean/max/min temperature (Celsius) and precipitation (mm) for one place, from the ERA5 climate archive.",
        schema=[
            {"name": "date", "kind": "category", "unit": None},
            {"name": "temperature_2m_mean", "kind": "quantity", "unit": "celsius"},
            {"name": "temperature_2m_max", "kind": "quantity", "unit": "celsius"},
            {"name": "temperature_2m_min", "kind": "quantity", "unit": "celsius"},
            {"name": "precipitation_sum", "kind": "quantity", "unit": "millimeters"},
            {"name": "month", "kind": "category", "unit": None},
        ],
        primary={"numeric": "temperature_2m_mean", "group": "month", "outcome": None},
        sufficiency={"min_rows": 5, "note": "at least 5 days are needed for any trend statement"},
        example="How often does London's daily mean temperature stay above 20C, and does that vary by month?",
        params=WeatherParams,
        fetch=fetch_weather,
    ),
    Entry(
        id="wikipedia-pageviews",
        name="Wikipedia pageviews",
        domain="Attention",
        kind="live",
        description="Monthly unique-human pageviews of one English Wikipedia article.",
        schema=[
            {"name": "month", "kind": "category", "unit": None},
            {"name": "views", "kind": "quantity", "unit": "views per month"},
            {"name": "year", "kind": "category", "unit": None},
        ],
        primary={"numeric": "views", "group": "year", "outcome": None},
        sufficiency={"min_rows": 2, "note": "at least 2 months are needed for any trend statement"},
        example="Is interest in 'Artificial intelligence' on Wikipedia (English) growing, falling, or noisy by year?",
        params=PageviewParams,
        fetch=fetch_pageviews,
    ),
    Entry(
        id="football-pl-2015-16",
        name="Premier League 2015/16 match log (pinned)",
        domain="Sports",
        kind="pinned",
        description="One row per team per match for the full 2015/16 season: completed-pass share, whether the team won, and the opponent's final-table tier.",
        schema=[
            {"name": "match_id", "kind": "category", "unit": None},
            {"name": "team", "kind": "category", "unit": None},
            {"name": "opponent_tier", "kind": "category", "unit": None},
            {"name": "share", "kind": "quantity", "unit": "percent"},
            {"name": "won", "kind": "quantity", "unit": "binary 0/1"},
        ],
        primary={"numeric": "share", "group": "opponent_tier", "outcome": "won"},
        sufficiency={"min_rows": 760, "note": "all 760 team-matches of the season; a partial season cannot be compared across tiers"},
        example="Does holding a bigger pass share actually raise a team's win rate, and does that depend on who the opponent is?",
        params=None,
        fetch=fetch_football,
    ),
]

from .live import EXTRA, CREDITS  # noqa: E402
from . import public_data, sports  # noqa: E402,F401

CENT.extend(EXTRA)
entries: dict[str, Entry] = {entry.id: entry for entry in CENT}


PROVENANCE = {
    "fx-frankfurter": {
        "publisher": "ECB reference rates, served by Frankfurter",
        "url": "https://frankfurter.app",
        "refresh": "daily reference rates, weekdays only",
        "license": "free, no key, no cost",
    },
    "fx-ranking": {
        "publisher": "ECB reference rates, served by Frankfurter; ranked by Breakpoint",
        "url": "https://frankfurter.app",
        "refresh": "daily reference rates, weekdays only; ranked on each fetch",
        "definitions": "change_pct = change in one unit's value in the base currency over the window, (start rate / end rate - 1) x 100; volatility_pct = standard deviation of daily log changes, annualized with sqrt(252). Past moves only; not financial advice.",
        "license": "free, no key, no cost",
    },
    "weather-open-meteo": {
        "publisher": "Open-Meteo archive API (ERA5 reanalysis)",
        "url": "https://open-meteo.com",
        "refresh": "daily; the archive lags about a day",
        "license": "free for non-commercial use with attribution (CC BY 4.0)",
    },
    "wikipedia-pageviews": {
        "publisher": "Wikimedia pageviews REST API (en.wikipedia, all access, user agents)",
        "url": "https://wikimedia.org/api/rest_v1/#/Pageviews",
        "refresh": "monthly; lags about a month",
        "license": "free, no key, no cost (CC0)",
    },
    "football-pl-2015-16": {
        "publisher": "StatsBomb free dataset, Premier League 2015/16",
        "url": "https://github.com/hudl/open-data/tree/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb",
        "snapshot": "pinned upstream commit 4b73468fc5b0f1950f9f66fada70ad3a4f9327cb, imported into this repository",
        "refresh": "pinned snapshot; never re-fetched",
        "definitions": "share = a team's completed passes over both teams' completed passes, in percent; won = goals for > goals against; opponent tier = opponent's final-table tier (top 6 / middle 8 / bottom 6).",
        "license": "free for research/demo use per StatsBomb's terms",
    },
}
PROVENANCE.update(CREDITS)
_KIND = {str: "string", int: "number", float: "number", date: "date (YYYY-MM-DD)"}


def public(entry: Entry) -> dict:
    fields = []
    if entry.params is not None:
        for name, info in entry.params.model_fields.items():
            annotation = info.annotation
            origin = typing.get_origin(annotation)
            if origin in (typing.Union, types.UnionType):
                args = [a for a in typing.get_args(annotation) if a is not type(None)]
                optional = None in typing.get_args(annotation)
            else:
                args, optional = [annotation], False
            kind = " or ".join(_KIND.get(m, "text") for m in args)
            default = None
            if info.is_required() is False and info.default is not None:
                default = info.default
            fields.append({
                "name": name,
                "type": kind + (" (optional)" if optional else ""),
                "required": info.is_required(),
                "default": default,
            })
    return {
        "id": entry.id,
        "name": entry.name,
        "domain": entry.domain,
        "kind": entry.kind,
        "description": entry.description,
        "schema": entry.schema,
        "shape": entry.shape,
        "primary": entry.primary,
        "sufficiency": entry.sufficiency,
        "example": entry.example,
        "provenance": PROVENANCE[entry.id],
        "params": fields,
    }


def list_entries() -> list[dict]:
    return [public(entry) for entry in CENT]


def get_entry(entry_id: str) -> Entry | None:
    return entries.get(entry_id)


@timed("fetch_catalogue")
def fetch_entry(entry_id: str, params: dict, http: Callable) -> FetchResult:
    entry = entries.get(entry_id)
    if entry is None:
        raise LookupError("Unknown source")
    if entry.params is not None:
        entry.params.model_validate(params or {})
    else:
        if params:
            raise ValueError("This source takes no parameters.")
    return entry.fetch(params or {}, http)


# ---------------------------------------------------------------------------
# Sufficiency: "missing exactly X", no hand-waving.
# ---------------------------------------------------------------------------


def sufficiency(entry: Entry, df: pd.DataFrame) -> dict:
    missing = []
    for spec in entry.schema:
        if spec["name"] not in df.columns:
            missing.append(f"column '{spec['name']}' is absent")
    if len(df) < entry.sufficiency["min_rows"]:
        missing.append(f"only {len(df)} rows; {entry.sufficiency['note']}")
    ok = not missing
    return {"ok": ok, "n": int(len(df)), "required_rows": entry.sufficiency["min_rows"],
            "note": entry.sufficiency["note"], "missing": missing}


# ---------------------------------------------------------------------------
# The Breakpoint grid, generalized: a threshold on a numeric column splits
# the rows, and every split is scored exactly (Fraction counts, Wilson
# intervals). The client selects samples; a line crossing between samples
# is only an illustrative interpolation.
# ---------------------------------------------------------------------------

GRID_POINTS = 49


def _wilson(k: int, n: int):
    if n <= 0:
        return None, None
    lo, hi = proportion_confint(k, n, alpha=0.05, method="wilson")
    return float(lo), float(hi)


def build_grid(df: pd.DataFrame, numeric: str, group: str | None = None,
               outcome: str | None = None, lo: float | None = None,
               hi: float | None = None) -> dict:
    if numeric not in df.columns:
        raise ValueError(f"Unknown column '{numeric}'.")
    x = pd.to_numeric(df[numeric], errors="coerce")
    n = int(x.count())
    if n < 5:
        raise ValueError(f"'{numeric}' has only {n} numeric values; the grid needs at least 5.")
    if lo is None:
        lo = float(x.quantile(0.05))
    if hi is None:
        hi = float(x.quantile(0.95))
    if not hi > lo:
        spread = (float(x.max()) - float(x.min())) or 1.0
        lo, hi = float(x.min()) - spread / 2, float(x.max()) + spread / 2
    split_mask = x.notna()
    xv = x[split_mask]

    outcome_ok = False
    if outcome is not None:
        if outcome not in df.columns:
            raise ValueError(f"Unknown outcome column '{outcome}'.")
        oy = pd.to_numeric(df[outcome], errors="coerce").where(split_mask)
        if int(oy.count()) == 0 or set(oy.dropna().unique()) - {0.0, 1.0}:
            raise ValueError(f"'{outcome}' must contain only 0 and 1.")
        outcome_ok = True

    group_labels = None
    if group is not None:
        if group not in df.columns:
            raise ValueError(f"Unknown group column '{group}'.")
        gv = df[group].where(split_mask)
        labels = [str(v) for v in gv.dropna().unique()]
        if len(labels) < 2:
            raise ValueError(f"'{group}' needs at least 2 levels with data.")
        if len(labels) > 16:
            raise ValueError(f"'{group}' has {len(labels)} levels; the grid supports at most 16.")
        group_labels = labels
        group_series = gv.astype(str)

    step = (hi - lo) / (GRID_POINTS - 1)
    points = []
    for i in range(GRID_POINTS):
        t = lo + i * step
        mask = xv >= t
        above = int(mask.sum())
        below = n - above
        point = {
            "t": round(t, 10),
            "share_above": float(Fraction(above, n)),
            "share_below": float(Fraction(below, n)),
            "above": {"n": above},
            "below": {"n": below},
        }
        if outcome_ok:
            oa = oy[mask]
            ob = oy[~mask]
            ka = int(oa.sum())
            kb = int(ob.sum())
            na = int(oa.count())
            nb = int(ob.count())
            walo, wahig = _wilson(ka, na)
            wblo, wbhi = _wilson(kb, nb)
            point["above"]["rate"] = float(Fraction(ka, na)) if na else None
            point["above"]["ci"] = [walo, wahig]
            point["below"]["rate"] = float(Fraction(kb, nb)) if nb else None
            point["below"]["ci"] = [wblo, wbhi]
        if group_labels:
            groups = []
            for label in group_labels:
                gm = group_series == label
                gn = int(gm.sum())
                gitem = {"label": label, "n": gn}
                if gn:
                    gua = int((gm & mask).sum())
                    gitem["share_above"] = float(Fraction(gua, gn))
                    if outcome_ok:
                        goa = oy[gm & mask]
                        gna = int(goa.count())
                        gka = int(goa.sum())
                        gitem["rate_above"] = float(Fraction(gka, gna)) if gna else None
                groups.append(gitem)
            point["groups"] = groups
        points.append(point)

    crossing = None
    if outcome_ok:
        previous = None
        for index, point in enumerate(points):
            ra, rb = point["above"].get("rate"), point["below"].get("rate")
            if ra is None or rb is None:
                previous = None
                continue
            gap = ra - rb
            if abs(gap) < 1e-12:
                continue
            if previous is not None:
                prev_index, prev_gap = previous
                if prev_gap * gap < 0:
                    fraction = prev_gap / (prev_gap - gap)
                    crossing = round((prev_index + (index - prev_index) * fraction) / (len(points) - 1), 9)
                    break
            previous = (index, gap)
    return {
        "min": round(lo, 10),
        "max": round(hi, 10),
        "step": round(step, 12),
        "n": n,
        "numeric": numeric,
        "group": group,
        "outcome": outcome if outcome_ok else None,
        "crossing_weight": crossing,
        "points": points,
    }


def football_grid(df: pd.DataFrame) -> dict:
    """The football entry keeps the pinned 40-64 grid from the workbench."""
    return build_grid(df, "share", group="opponent_tier", outcome="won",
                      lo=GRID_MIN, hi=GRID_MAX)


# ---------------------------------------------------------------------------
# Profile + CSV
# ---------------------------------------------------------------------------


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False, na_rep="").encode("utf-8")


def headline(df: pd.DataFrame) -> dict:
    profile: dict = {"n": int(len(df)), "columns": {}}
    for name in df.columns:
        series = df[name]
        numeric = pd.to_numeric(series, errors="coerce")
        entry: dict = {"n": int(series.count()), "missing": int(series.isna().sum())}
        if int(numeric.count()) >= max(1, int(len(df) * 0.5)) and int(series.dropna().unique().size) >= 2:
            v = numeric.dropna()
            entry.update({
                "min": float(v.min()),
                "max": float(v.max()),
                "median": float(v.median()),
                "p10": float(v.quantile(0.10)),
                "p90": float(v.quantile(0.90)),
            })
            if set(v.unique()) <= {0.0, 1.0}:
                k = int(v.sum())
                lo, hi = _wilson(k, len(v))
                entry.update({"binary": True, "share": float(Fraction(k, len(v))), "ci": [lo, hi]})
            else:
                entry["numeric"] = True
        else:
            top = series.astype(str).str.strip().value_counts().head(8)
            entry["levels"] = [[str(k_), int(v_)] for k_, v_ in top.items()]
        profile["columns"][name] = entry
    return profile