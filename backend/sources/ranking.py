"""Currency leaderboard: every ECB reference currency ranked against one base.

One keyless Frankfurter call returns a year of daily rates for all
currencies. Python ranks them over three fixed windows (1 month, 6 months,
1 year): percentage change in the currency's value in the base currency, and
annualized volatility of its daily moves. Nothing is predicted and nothing
here is advice; the rows are the receipt.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Callable

import pandas as pd
from pydantic import BaseModel, Field, model_validator

WINDOWS = {"1 month": 1, "6 months": 6, "1 year": 12}
MIN_RETURNS = 5
PEGGED = {"HKD": "USD", "DKK": "EUR", "BGN": "EUR"}
NAMES = {
    "AUD": "Australian dollar", "BGN": "Bulgarian lev", "BRL": "Brazilian real",
    "CAD": "Canadian dollar", "CHF": "Swiss franc", "CNY": "Chinese yuan",
    "CZK": "Czech koruna", "DKK": "Danish krone", "EUR": "Euro",
    "GBP": "British pound", "HKD": "Hong Kong dollar", "HUF": "Hungarian forint",
    "IDR": "Indonesian rupiah", "ILS": "Israeli shekel", "INR": "Indian rupee",
    "ISK": "Icelandic krona", "JPY": "Japanese yen", "KRW": "South Korean won",
    "MXN": "Mexican peso", "MYR": "Malaysian ringgit", "NOK": "Norwegian krone",
    "NZD": "New Zealand dollar", "PHP": "Philippine peso", "PLN": "Polish zloty",
    "RON": "Romanian leu", "SEK": "Swedish krona", "SGD": "Singapore dollar",
    "THB": "Thai baht", "TRY": "Turkish lira", "USD": "US dollar",
    "ZAR": "South African rand",
}
COLUMNS = ["currency", "name", "window", "rank", "change_pct", "volatility_pct",
           "start_date", "end_date", "start_rate", "end_rate", "days"]


class RankParams(BaseModel):
    base: str = Field("USD", description="ISO currency code, 3 letters")

    @model_validator(mode="after")
    def checked(self):
        value = str(self.base).strip().upper()
        if not (len(value) == 3 and value.isalpha()):
            raise ValueError("base must be a 3-letter currency code.")
        object.__setattr__(self, "base", value)
        return self


def name_of(code: str) -> str:
    return NAMES.get(code, code)


def _months_back(day: date, months: int) -> date:
    return (pd.Timestamp(day) - pd.DateOffset(months=months)).date()


def rank_rates(rates: dict[str, dict[str, float]], base: str) -> list[list]:
    """Rows of COLUMNS from {date: {code: units of code per 1 base}}.

    change_pct: change in one unit's value in the base currency over the
    window, (start_rate / end_rate - 1) * 100, so a currency that now buys
    more of the base ranks higher. volatility_pct: standard deviation of daily
    log changes in that value, annualized with sqrt(252), in percent.
    """
    days = sorted(d for d in rates if isinstance(rates[d], dict))
    if not days:
        return []
    frame = pd.DataFrame({d: rates[d] for d in days}).T.sort_index()
    frame = frame.apply(pd.to_numeric, errors="coerce")
    frame = frame.loc[:, [c for c in frame.columns if c != base]]
    last = date.fromisoformat(days[-1])
    rows: list[list] = []
    for label, months in WINDOWS.items():
        target = _months_back(last, months)
        # The window starts on the last published day on or before the target,
        # so it always covers the full period.
        eligible = [d for d in days if date.fromisoformat(d) <= target]
        if not eligible:
            continue
        start = eligible[-1]
        part = frame.loc[start:days[-1]]
        scored = []
        for code in part.columns:
            series = part[code].dropna()
            series = series[series > 0]
            if len(series) < 2 or series.index[0] != start or series.index[-1] != days[-1]:
                continue
            first, final = float(series.iloc[0]), float(series.iloc[-1])
            change = (first / final - 1) * 100
            moves = [math.log(a / b) for a, b in zip(series.iloc[:-1], series.iloc[1:])]
            vol = None
            if len(moves) >= MIN_RETURNS:
                vol = float(pd.Series(moves).std(ddof=1) * math.sqrt(252) * 100)
            scored.append([code, name_of(code), label, change, vol, start, days[-1],
                           first, final, len(series)])
        scored.sort(key=lambda r: (-r[3], r[0]))
        for position, r in enumerate(scored, start=1):
            rows.append([r[0], r[1], r[2], position, round(r[3], 4),
                         None if r[4] is None else round(r[4], 4), *r[5:]])
    return rows


def fetch_ranking(params: dict, http: Callable):
    from sources import FetchResult, SourceFetchError, _guard_rows, _today, default_http_get

    p = RankParams.model_validate(params)
    end = _today()
    start = _months_back(end, 12) - timedelta(days=10)
    # Canonical host (no redirect hop); a year of every currency is ~100 kB and
    # takes several seconds upstream when not cached, so allow it longer.
    url = f"https://api.frankfurter.dev/v1/{start}..{end}?from={p.base}"
    status, body = http(url, timeout=45) if http is default_http_get else http(url)
    if status == 404:
        raise SourceFetchError(f"Frankfurter has no rates with {p.base} as the base currency.", 404)
    if status != 200 or not isinstance(body, dict) or not isinstance(body.get("rates"), dict):
        raise SourceFetchError(f"Frankfurter returned HTTP {status}.")
    rows = rank_rates(body["rates"], p.base)
    _guard_rows(rows, "ranked currencies")
    return FetchResult(
        columns=COLUMNS,
        rows=rows,
        units={"change_pct": "percent", "volatility_pct": "percent",
               "start_rate": f"units per {p.base}", "end_rate": f"units per {p.base}"},
        meta={"base": p.base, "url": url, "fetched_at": datetime.now(timezone.utc).isoformat(),
              "latest": rows[0][7] if rows else None},
        provenance={},
    )


def is_ranking(df: pd.DataFrame) -> bool:
    return {"currency", "window", "rank", "change_pct"}.issubset(df.columns)


def window_from(question: str | None) -> str:
    q = (question or "").lower()
    if any(w in q for w in ("6 month", "six month", "half a year", "half-year", "half year")):
        return "6 months"
    if any(w in q for w in ("year", "12 month", "twelve month", "annual")):
        return "1 year"
    return "1 month"


def leaderboard(df: pd.DataFrame, units: dict, question: str | None = None) -> dict:
    """The stored rows grouped by window, sorted by rank. No recomputation."""
    base = str(units.get("start_rate", "units per USD")).rsplit(" ", 1)[-1]
    windows = [w for w in WINDOWS if w in set(df["window"].astype(str))]
    by: dict[str, list[dict]] = {}
    for w in windows:
        part = df[df["window"].astype(str) == w].sort_values("rank")
        by[w] = [{
            "currency": str(r["currency"]),
            "name": str(r.get("name", r["currency"])),
            "rank": int(r["rank"]),
            "change_pct": float(r["change_pct"]),
            "volatility_pct": None if pd.isna(r.get("volatility_pct")) else float(r["volatility_pct"]),
            "start_date": str(r.get("start_date", "")),
            "end_date": str(r.get("end_date", "")),
            "pegged": PEGGED.get(str(r["currency"])) == base,
        } for r in part.to_dict("records")]
    wanted = window_from(question)
    default = wanted if wanted in by else (windows[0] if windows else None)
    return {"view": "leaderboard", "base": base, "base_name": name_of(base),
            "windows": windows, "window": default, "rows": by,
            "metric": "change_pct", "unit": "percent"}


def answer(df: pd.DataFrame, units: dict, question: str) -> dict:
    board = leaderboard(df, units, question)
    w = board["window"]
    rows = board["rows"].get(w) or []
    caveats = ["Not financial advice. These are past moves in ECB reference rates; they do not predict the next move."]
    if not rows:
        return {"status": "missing", "headline": "No currencies could be ranked over this window; fetch a longer range.",
                "result": None, "caveats": []}
    top, bottom = rows[0], rows[-1]
    span = {"1 month": "the past month", "6 months": "the past 6 months", "1 year": "the past year"}[w]
    base = board["base_name"]
    sign = lambda x: f"{x:+.2f}%".replace("-", "−")  # noqa: E731
    gained = [r for r in rows if r["change_pct"] > 0]
    headline = (f"Over {span}, the {top['name']} ({top['currency']}) did best against the {base}: "
                f"{sign(top['change_pct'])}. The {bottom['name']} did worst at {sign(bottom['change_pct'])}. "
                f"{len(gained)} of {len(rows)} currencies gained.")
    if any(r["pegged"] for r in rows):
        caveats.append("Pegged currencies (" + ", ".join(r["currency"] for r in rows if r["pegged"]) +
                       f") barely move against the {base} by design.")
    caveats.append("“Doing well” here means the biggest rise in value against the " + base +
                   ". Volatility shows how bumpy the ride was; a low number is not the same as safe.")
    return {"status": "answered", "headline": headline, "view": "leaderboard", "leaderboard": board,
            "suggestion": None, "unit": "percent", "group": "window", "result": None, "caveats": caveats}
