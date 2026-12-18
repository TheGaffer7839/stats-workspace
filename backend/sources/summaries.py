"""Direct descriptive answers on the stored catalogue rows. No inference or model calls."""

import re

import pandas as pd


def summary(headline, frame, *notes):
    sample = frame.head(10).astype(object)
    return {
        "status": "answered",
        "result": None,
        "group": None,
        "view": "summary",
        "suggestion": None,
        "headline": headline,
        "caveats": list(notes),
        "table": {
            "columns": list(frame.columns),
            "rows": sample.where(sample.notna(), None).values.tolist(),
        },
    }


def describe(df, q):
    # Only apply catalogue-specific wording to a full registered table.
    from .live import EXTRA

    if df.empty or not any(
        list(df.columns) == [c["name"] for c in e.schema] for e in EXTRA
    ):
        return
    q = q.lower()
    if {"home_win_pct", "home_conceded", "team", "league", "through"} <= set(df):
        league = df.league.iloc[0]
        side = "away" if "away" in q else "home" if "home" in q else ""
        when = df.through.max()
        if side and re.search(r"conced|allowed|against", q):
            key = side + "_conceded"
            low = not re.search("most|highest", q)
            ordered = df[df[side + "_played"] > 0].sort_values(key, ascending=low)
            if ordered.empty:
                return
            leaders = ordered[ordered[key] == ordered[key].iloc[0]]
            label = "fewest" if low else "most"
            details = ", ".join(
                f"{r.team} ({r[side + '_played']} matches)"
                for _, r in leaders.iterrows()
            )
            return summary(
                f"{details} conceded the {label} {side} goals in {league}: {leaders[key].iloc[0]} through {when}.",
                ordered[["team", side + "_played", key]],
                "Totals depend on the number of matches played.",
            )
        if not re.search("standings|record|wins|best|worst|table|ranking", q):
            return
        prefix = side + "_" if side else ""
        key = prefix + ("wins" if "wins" in q else "win_pct")
        if not side and df.points.notna().any() and "wins" not in q:
            key = "points"
        ordered = df.dropna(subset=[key]).sort_values(
            key, ascending=bool(re.search("worst|fewest", q))
        )
        if ordered.empty:
            return
        top = ordered[key].iloc[0]
        leaders = ordered[ordered[key] == top]
        names = ", ".join(leaders.team)
        cols = ["team", prefix + "wins", prefix + "losses", prefix + "draws", key]
        if key.endswith("_pct"):
            names = ", ".join(
                f"{r.team} ({r[prefix + 'wins']}–{r[prefix + 'losses']})"
                for _, r in leaders.iterrows()
            )
            headline = f"{names} ranked first by {league} {side} win percentage at {top:.1f}% through {when}."
            if re.search("worst|fewest", q):
                headline = headline.replace("first", "last")
        else:
            position = "last" if re.search("worst|fewest", q) else "first"
            headline = f"{names} ranked {position} with {top:g} {key.replace('_', ' ')} through {when}."
        return summary(
            headline,
            ordered[list(dict.fromkeys(cols))],
            "Regular season only. Home and away follow the schedule designation.",
        )
    if {
        "player",
        "season",
        "points",
        "assists",
        "blocks",
        "rebounds",
        "games",
        "steals",
    } <= set(df) and df.player.nunique() == 2:
        metrics = ["points", "assists", "rebounds", "blocks", "steals"]
        rows = []
        for name, g in df.groupby("player"):
            rows.append(
                [name, int(g.games.sum())]
                + [round((g[k] * g.games).sum() / g.games.sum(), 2) for k in metrics]
            )
        table = pd.DataFrame(rows, columns=["player", "games"] + metrics)
        a, b = table.iloc[0], table.iloc[1]
        span = (
            f"{df.season.min()} to {df.season.max()}"
            if df.season.nunique() > 1
            else df.season.iloc[0]
        )
        headline = f"{span}: {a.player} vs {b.player} per game — "
        headline += ", ".join(f"{a[k]:.2f} vs {b[k]:.2f} {k}" for k in metrics) + "."
        if "worse" in q or "better" in q:
            headline = (
                "The comparison is mixed. " + headline
                if any(a[k] > b[k] for k in metrics)
                and any(a[k] < b[k] for k in metrics)
                else headline
            )
        return summary(
            headline,
            table,
            "Weighted by regular-season games played. These measures do not define an overall winner.",
        )
    if {"player", "season", "games"} <= set(df):
        for metric in (
            "home_runs",
            "passing_yards",
            "rushing_yards",
            "receiving_yards",
            "sacks",
            "interceptions",
            "goals",
            "points",
            "assists",
            "rebounds",
            "blocks",
            "steals",
        ):
            if (
                metric in df
                and metric.replace("_", " ") in q
                and df[metric].notna().any()
            ):
                ordered = df.dropna(subset=[metric]).sort_values(
                    metric, ascending=False
                )
                top = ordered.iloc[0]
                per_game = " per game" if "rebounds" in df else ""
                return summary(
                    f"{top.player} recorded {top[metric]:,.3f}".rstrip("0").rstrip(".")
                    + f" {metric.replace('_', ' ')}{per_game} in the season starting {top.season}.",
                    ordered[["player", "season", "games", metric]],
                    "Highest reported line in this sample. Playing time and coverage vary.",
                )
    if {"barcode", "product", "sugars"} <= set(df) and "sugar" in q:
        ordered = df.dropna(subset=["sugars"]).sort_values(
            "sugars", ascending="least" in q
        )
        if not ordered.empty:
            top = ordered.iloc[0]
            return summary(
                f"{top['product']} reports {top.sugars:g} g of sugar per 100 g or 100 ml.",
                ordered,
                "Open Food Facts. Compare like portions. Missing sugar values excluded.",
            )
    if {"artist", "first_release", "album"} <= set(df):
        return summary(
            f"{df.artist.iloc[0]} has {len(df)} dated album groups in this sample.",
            df.sort_values("first_release", ascending=False),
            "MusicBrainz sample of up to 100 groups before excluding secondary types. Not a complete discography.",
        )
    if {"item", "property", "label", "value"} <= set(df):
        return summary(
            f"Wikidata returned {len(df)} property values for {df.item.nunique()} items.",
            df[["label", "property", "value"]],
            "Direct claims only. Units and date qualifiers are not resolved. At most 200 facts.",
        )
    if {"country", "arrivals", "year"} <= set(df):
        ordered = df.sort_values("arrivals", ascending=False)
        top = ordered.iloc[0]
        return summary(
            f"{top.country} led with {top.arrivals:g} million international tourist arrivals in {top.year}.",
            ordered,
            "UN Tourism via Wikipedia. Arrivals count trips, not unique people.",
        )
    if {"country", "iso3", "indicator", "unit", "value"} <= set(df):
        ordered = df.sort_values(
            "value", ascending=bool(re.search("smallest|lowest|least", q))
        )
        named = ordered[
            ordered.country.apply(
                lambda n: bool(re.search(r"\b" + re.escape(str(n).lower()) + r"\b", q))
            )
        ]
        if not named.empty:
            ordered = named
        r = ordered.iloc[0]
        return summary(
            f"{r.country} reported {r.value:,.2f} {r.unit} for {r.indicator} in {r.year}.",
            ordered,
            "World Bank reporting economies only, excluding aggregates and missing data.",
        )
    if {"symbol", "asset", "market_cap", "price"} <= set(df):
        match = df[
            df.apply(
                lambda r: any(
                    re.search(r"\b" + re.escape(str(n).lower()) + r"\b", q)
                    for n in (r.asset, r.symbol)
                ),
                axis=1,
            )
        ]
        table = (
            match if not match.empty else df.sort_values("market_cap", ascending=False)
        )
        top = table.iloc[0]
        return summary(
            f"{top.asset}: US${top.price:,} per unit and US${top.market_cap:,} in market value.",
            table,
            "Data provided by CoinGecko — https://www.coingecko.com/en/api. Snapshot, not financial advice.",
        )
