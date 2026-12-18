"""Match supported domains and measures. Resolve entities against real source rows."""

import re
import time
from functools import lru_cache

from . import sports
from .live import EXTRA, SourceFetchError, default_http_get, records
from .names import mentions

LEAGUES = {
    **{k: k for k in sports.SOURCES if k != "football"},
    **{k: "football" for k in sports.EU},
}
TEAM = r"\b(teams?|clubs?|standings|records?|wins?|losses|draws?|won|lost|home(?! runs?)|away|road|conced\w*|allowed|against|table)\b"
GAMES = r"\b(results?|scores?|fixtures?|games?|matches)\b"
PLAYER = r"\b(players?|scorers?|skaters?|batters?|batting|quarterbacks?|strikers?|per game)\b"
COMPARE = r"\b(versus|vs|compared? to|than|between|compare|comparison)\b"
RANK = r"\b(top|bottom|highest|lowest|biggest|largest|smallest|least|most|fewest|best|worst|leads?|leaders?|rank\w*|standings|table|which|what team|who)\b"
LOW = r"\b(lowest|least|fewest|smallest|bottom|minimum|worst|lower|less|fewer)\b"
TRAVEL = r"\b(tourists?|tourism|tourist arrivals?|international arrivals?|international visitors?|visited|inbound travel)\b"
ALIASES = {
    "points": r"ppg|scoring",
    "goals": r"scorers?",
    "home_runs": r"homers?|hr",
    "solo_tackles": r"tackles?",
    "rebounds": r"rpg",
    "assists": r"apg",
}


def measure(q, columns):
    hits = []
    for col in columns:
        phrase = col.replace("_", " ").removesuffix("s")
        pattern = rf"\b(?:{phrase}s?|{ALIASES.get(col, '(?!)')})\b"
        m = re.search(pattern, q.replace("-", " "), re.IGNORECASE)
        if m:
            hits.append((m.start(), -len(col), col))
    return min(hits)[2] if hits else None


def league_names(q):
    return [
        k
        for k in LEAGUES
        if re.search(r"\b" + re.escape(k) + r"\b", q, re.IGNORECASE)
        or (
            k in sports.EU
            and re.search(r"\b" + re.escape(sports.EU[k][2]) + r"\b", q, re.IGNORECASE)
        )
    ]


def _roster(http, league, year, kind):
    if kind == "team":
        table = sports.standings({"league": league, "season": year}, http)
        return [r[2] for r in table.rows]
    if league == "NBA":
        return [
            f"{r['firstName']} {r['lastName']}"
            for r in records(http, sports.K + sports.NBA + "Players.csv")
        ]
    if league == "NFL":
        return [
            r["player_display_name"]
            for r in records(
                http, sports.NFL + f"stats_player/stats_player_reg_{year}.csv"
            )
        ]
    if league == "MLB":
        return [r["name"] for r in records(http, sports.K + sports.MLB + "batting.csv")]
    if league == "NHL":
        return [r["name"] for r in records(http, sports.K + sports.NHL + "players.csv")]
    return [r[0] for r in sports.soccer({"league": league, "season": year}, http).rows]


@lru_cache(maxsize=40)
def _live_names(league, year, kind, period):
    return _roster(default_http_get, league, year, kind)


def resolve(q, http, leagues, kind, year):
    if http is None:
        return None
    candidates = []
    for league in leagues:
        y = year or sports.current(league)
        if not sports.current(league) - 3 <= y <= sports.current(league):
            continue
        try:
            values = (
                _live_names(league, y, kind, int(time.monotonic() // 3600))
                if http is default_http_get
                else _roster(http, league, y, kind)
            )
        except SourceFetchError:
            continue
        names = mentions(q, values, kind)
        if names and (
            len(names) >= 2
            or not re.search(r"\b(vs|versus|than|and|or)\b", q, re.IGNORECASE)
        ):
            candidates.append((league, names))
    return candidates[0] if len(candidates) == 1 else None


def sport_route(q, http=None):
    def has(p):
        return re.search(p, q, re.IGNORECASE)

    explicit = league_names(q)
    if len(explicit) > 1:
        return
    year = has(r"\b20\d\d\b")
    year = int(year[0]) if year else None
    fields = {
        e.id: [
            s["name"]
            for s in e.schema
            if s["kind"] == "quantity" and s["name"] != "games"
        ]
        for e in EXTRA
        if e.id.endswith("-players")
    }
    metric = measure(q, {c for cols in fields.values() for c in cols})
    team = has(TEAM)
    players = (
        has(PLAYER)
        or (metric and not team)
        or (not team and has(COMPARE) and has(r"\bseasons?\b"))
    )
    if (
        not explicit
        and has(r"\b(vs|versus)\b")
        and not team
        and re.search(r"\b[A-Z][\w’-]+ [A-Z][\w’-]+\b", q)
        and not has(r"\b(price|cost|plan|subscription|currency|exchange)\b")
    ):
        players = True
    if not (players or team or has(GAMES) or (explicit and has(COMPARE))):
        return
    if not explicit and not (
        players
        or metric
        or has(
            r"\b(seasons?|records?|players?|standings|rebounds?|assists?|goals?|touchdowns?|home runs?|away|road)\b"
        )
    ):
        return
    if not explicit and has(r"\b(world cup|ipl|weather|heat|rain|delays?)\b"):
        return
    if not team and explicit and has(COMPARE):
        players = True
    window = has(r"\b(?:last|past|previous)\s+(\d+|two|three)\s+seasons?\b")
    multi = {e.id for e in EXTRA if e.params and "seasons" in e.params.model_fields}
    eligible = [
        k
        for k, s in LEAGUES.items()
        if (not players or not metric or metric in fields[s.lower() + "-players"])
        and (not players or not window or s.lower() + "-players" in multi)
    ]
    names = []
    if explicit:
        league = explicit[0]
        if league not in eligible:
            return
    else:
        match = resolve(q, http, eligible, "player" if players else "team", year)
        if not match:
            return
        league, names = match
    current = sports.current(league)
    y = year or current - int(bool(has(r"\b(?:last|previous|past) season\b")))
    if not current - 3 <= y <= current:
        return
    if players:
        key = LEAGUES[league].lower() + "-players"
        params = {"season": y}
        if window:
            count = int({"two": "2", "three": "3"}.get(window[1].lower(), window[1]))
            if not 1 <= count <= 3:
                return
            params.update(
                season=y - int(not year and not has("including this")), seasons=count
            )
        if league == "NBA" and names:
            params["players"] = ",".join(names)
        if league in sports.EU:
            params["league"] = league
        if league == "NFL" and has("defens|sacks|tackles|interceptions"):
            params["unit"] = "defense"
        return key, params
    params = {"league": league, "season": y}
    if has(GAMES) and not has(
        r"\b(records?|standings|won|lost|wins?|conced\w*|allowed)\b"
    ):
        if not names and http is not None:
            match = resolve(q, http, [league], "team", y)
            if match:
                names = match[1]
        if names:
            params["team"] = ",".join(names)
        return "team-results", params
    return "league-standings", params
