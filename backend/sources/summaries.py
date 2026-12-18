"""Direct descriptive answers on the stored catalogue rows. No inference or model calls."""

import re

import pandas as pd

from .intent import LOW, RANK, measure
from .names import mentions
from .sports import EU, SHOTS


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


def missing(reason):
    return {"status": "missing", "result": None, "headline": reason, "caveats": []}


def select_entities(df, q, kind):
    codes = dict(zip(df.iso3, df.country)) if "iso3" in df else {}
    if kind == "team":
        codes = {v.split(" (")[-1][:-1]: v for v in df.team if v.endswith(")")}
    names = mentions(q, df[kind], kind, codes)
    if names is None:
        return missing(
            f"Use the full {kind} name as listed in this table. The name is ambiguous."
        )
    pair = re.search(r"\b(vs|versus|between|than|against|and|or)\b", q, re.IGNORECASE)
    if (
        names
        and pair
        and len(names) < 2
        and not re.search(r"\b(goals|runs|points) against\b", q, re.IGNORECASE)
    ):
        return missing(
            f"Both requested {kind} names must be present in the selected table."
        )
    if not names:
        if (
            kind == "country"
            and "arrivals" in df
            and not re.search(RANK, q, re.IGNORECASE)
        ):
            return missing(
                "This destination table only covers the published top ten. The requested country is not listed."
            )
        if not re.search(RANK, q, re.IGNORECASE) or re.search(
            r"\b(vs|versus|between|than)\b", q, re.IGNORECASE
        ):
            return missing(
                f"No matching {kind} found. Check the name, season and table coverage."
            )
        return df, False
    return df[df[kind].isin(names)], True


def report(df, q, kind, key, cols, unit, period, note):
    selected = select_entities(df, q, kind)
    if isinstance(selected, dict):
        return selected
    rows, named = selected
    low = bool(re.search(LOW, q, re.IGNORECASE))
    ranked = rows.dropna(subset=[key]).sort_values(key, ascending=low)
    if ranked.empty or (named and len(rows) != len(ranked)):
        return missing("The requested measure is unavailable for these rows.")
    display = ranked if named else ranked[ranked[key] == ranked[key].iloc[0]]
    metric = key.replace("_", " ").replace("win pct", "win percentage")

    def line(r):
        label = r[kind]
        if kind == "team":
            prefix = (
                key.split("_")[0] + "_" if key.startswith(("home_", "away_")) else ""
            )
            if key.endswith("win_pct"):
                label += (
                    f" ({r[prefix + 'wins']}–{r[prefix + 'losses']}"
                    + (f", {r[prefix + 'draws']} draws" if r[prefix + "draws"] else "")
                    + ")"
                )
            elif key.endswith("conceded"):
                label += f" ({r[prefix + 'played']} matches)"
        value = f"{r[key]:,.3f}".rstrip("0").rstrip(".")
        return f"{label} {value} {unit}".strip()

    description = "; ".join(line(r) for _, r in display.head(10).iterrows())
    title = metric if key != "value" else str(ranked.iloc[0].indicator)
    if key.endswith("conceded"):
        title = title.replace(
            "conceded", "goals conceded" if unit == "goals" else "score conceded"
        )
    prefix = "" if named else "Lowest " if low else "Highest "
    text = f"{prefix}{title} ({period}): {description}."
    if len(display) > 10:
        text += f" Showing 10 of {len(display)}."
    return summary(text, ranked[list(dict.fromkeys([kind, key, *cols]))], note)


def sports_answer(df, question):
    q = question.lower()
    if "home_win_pct" in df:
        side = (
            "away_"
            if re.search(r"\b(away|road)\b", q)
            else "home_"
            if "home" in q
            else ""
        )
        metric = measure(q, ["losses", "draws", "wins", "played"])
        if re.search(r"conced|allowed|against|scored|goals for", q):
            what = "conceded" if re.search("conced|allowed|against", q) else "scored"
            if not side:
                df = df.assign(**{what: df["home_" + what] + df["away_" + what]})
            key = side + what
        elif (metric or re.search(r"\b(won|lost)\b", q)) and not re.search(
            "win (percentage|rate)", q
        ):
            key = side + (metric or ("wins" if "won" in q else "losses"))
        elif re.search(
            "record|percentage|win rate|best|worst|standings|rank|table|points", q
        ):
            key = (
                "points"
                if not side
                and df.points.notna().any()
                and not re.search("percentage|win rate", q)
                else side + "win_pct"
            )
        else:
            return missing(
                "Choose a standings measure such as wins, losses, points scored or win percentage."
            )
        league = df.league.iloc[0]
        unit = (
            "%"
            if key.endswith("pct")
            else (
                "goals"
                if league in EU or league == "NHL"
                else "runs"
                if league == "MLB"
                else "points"
            )
            if key.endswith(("scored", "conceded"))
            else ""
        )
        return report(
            df,
            question,
            "team",
            key,
            [side + c for c in ("played", "wins", "draws", "losses")],
            unit,
            f"{league} through {df.through.max()}",
            "Regular season. Home and away follow schedule designations. Totals depend on games played.",
        )
    if "player" in df:
        metrics = [
            c
            for c in df.select_dtypes(include="number")
            if c not in ("season", "games")
        ]
        key = measure(q, metrics)
        if not key and "games" in q:
            key = "games"
        span = (
            str(df.season.min())
            if df.season.nunique() == 1
            else f"{df.season.min()} to {df.season.max()}"
        )
        per_game = "rebounds" in df
        if per_game:
            averages = [
                m
                for m in metrics
                if not m.endswith(("_made", "_attempts", "_percentage"))
            ]
            totals = df[averages].mul(df.games, axis=0).groupby(df.player).sum()
            games = df.groupby("player").games.sum()
            pooled = totals.div(games, axis=0).round(2).assign(games=games)
            for shot in SHOTS:
                made, attempts = shot + "_made", shot + "_attempts"
                pooled[[made, attempts]] = df.groupby("player")[[made, attempts]].sum()
                pooled[shot + "_percentage"] = (
                    100 * pooled[made] / pooled[attempts].where(pooled[attempts] > 0)
                )
            df = pooled.reset_index()
            metrics = averages
        if key:
            if key.endswith("_percentage"):
                shot = key.removesuffix("_percentage")
                return report(
                    df,
                    question,
                    "player",
                    key,
                    ["games", shot + "_made", shot + "_attempts"],
                    "%",
                    span,
                    "All players with attempts included. Small samples can tie at 100%. No official qualification filter.",
                )
            return report(
                df,
                q,
                "player",
                key,
                ["games"] + (["team"] if "team" in df else []),
                "per game" if per_game and key in metrics else "",
                span,
                "Regular-season sample. Compare playing time and coverage alongside totals.",
            )
        selected = select_entities(df, q, "player")
        if isinstance(selected, dict):
            return selected
        rows, named = selected
        if not named:
            return missing(
                "Choose a player or a reported measure: " + ", ".join(metrics) + "."
            )
        details = "; ".join(
            f"{r.player}: "
            + ", ".join(
                f"{r[k]:g} {k.replace('_', ' ')}" for k in metrics if pd.notna(r[k])
            )
            for _, r in rows.head(5).iterrows()
        )
        return summary(
            f"{span} {'per game' if per_game else 'totals'} — {details}.",
            rows,
            "These measures do not define a single overall winner. Per-game figures are weighted by games played.",
        )
    if {"home_score", "away_score"} <= set(df):
        options = set(df.home) | set(df.away)
        teams = mentions(question, options, "team")
        if teams is None or (not teams and re.search(r"\bfor\b", q)):
            return missing("Use a unique team name from this league.")
        if teams:
            df = df[df.home.isin(teams) | df.away.isin(teams)]
        rows = df.sort_values("date", ascending=False)
        return summary(
            f"{len(rows)} completed games through {rows.date.max()}.",
            rows,
            "Latest results first.",
        )


def describe(df, q):
    # Only apply catalogue-specific wording to a full registered table.
    from .live import EXTRA

    if df.empty or not any(
        list(df.columns) == [c["name"] for c in e.schema] for e in EXTRA
    ):
        return
    if "league" in df or "player" in df:
        return sports_answer(df, q)
    if "country" in df:
        travel = "arrivals" in df
        return report(
            df,
            q,
            "country",
            "arrivals" if travel else "value",
            ["year"],
            "million arrivals" if travel else df.unit.iloc[0],
            df.year.iloc[0],
            "UN Tourism via Wikipedia. Only the published top destinations are covered. Arrivals count trips."
            if travel
            else "World Bank reporting economies only, excluding aggregates and missing data.",
        )
    q = q.lower()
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
