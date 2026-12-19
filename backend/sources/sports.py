"""Regular-season results and descriptive splits. Season is the starting year."""

import csv
import io
import zipfile
from collections import Counter, defaultdict
from datetime import date

from pydantic import Field

from .live import Params, SourceFetchError, get, numbers, records, register
from .names import mentions, normalize

EU = {
    "EPL": ("ENG_1_premier-league", "en.1", "Premier League"),
    "La Liga": ("ESP_1_la-liga", "es.1", "La Liga"),
    "Bundesliga": ("GER_1_bundesliga", "de.1", "Bundesliga"),
    "Serie A": ("ITA_1_serie-a", "it.1", "Serie A"),
    "Ligue 1": ("FRA_1_ligue-1", "fr.1", "Ligue 1"),
}
K = "https://api.kaggle.com/v1/datasets/download/"
NBA = "eoinamoore/historical-nba-data-and-player-box-scores/"
NHL = "nightlydata/nhl-analytics-open-data/"
MLB = "nightlydata/mlb-analytics-open-data/"
NFL = "https://github.com/nflverse/nflverse-data/releases/download/"
MATCH = "https://raw.githubusercontent.com/oladeeayo/open-matchday/master/data/"
CC = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), adapted"
KWEB = "https://www.kaggle.com/datasets/"
SOURCES = {
    "NBA": ("Eoin A Moore, Historical NBA data", KWEB + NBA, "CC0"),
    "NFL": (
        "nflverse, schedules and player statistics",
        "https://github.com/nflverse/nflverse-data",
        CC,
    ),
    "MLB": ("NightlyData, Dugout Nightly", KWEB + MLB, CC),
    "NHL": ("NightlyData, Puck Nightly", KWEB + NHL, CC),
    "football": (
        "open-matchday (current), openfootball (archive)",
        "https://github.com/oladeeayo/open-matchday",
        "Non-commercial dashboards with attribution. Historical results CC0 github.com/openfootball/football.json",
    ),
}


def current(league):
    today = date.today()
    return today.year - int(
        today.month < {"NBA": 10, "NHL": 9, "NFL": 9, "MLB": 3}.get(league, 8)
    )


class Season(Params):
    season: int = Field(default=0, ge=0, le=2100)


class Soccer(Season):
    league: str = "EPL"


class Games(Season):
    league: str = "NBA"
    team: str = Field(default="", max_length=64)


class Players(Season):
    players: str = Field(default="", max_length=140)
    seasons: int = Field(default=1, ge=1, le=3)


def year(p, league):
    y = p.season or current(league)
    if not current(league) - 3 <= y <= current(league):
        raise SourceFetchError(
            "Use the current season or one of the previous three (start year).", 422
        )
    return y


RETRO = (
    "The information used here was obtained free of charge from and is copyrighted by "
    'Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".'
)


def retro(http, y):
    url = f"https://www.retrosheet.org/downloads/{y}/{y}csvs.zip"
    return zipfile.ZipFile(io.BytesIO(get(http, url, binary=True, limit=20_000_000)))


def files(archive, y, table):
    name = f"{y}{table}.csv"
    if archive.getinfo(name).file_size > 50_000_000:
        raise SourceFetchError("Retrosheet member exceeds the size limit.")
    with archive.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"))


def old_batting(http, y):
    with retro(http, y) as archive:
        names = {
            r["id"]: r["first"] + " " + r["last"]
            for r in files(archive, y, "allplayers")
        }
        totals = defaultdict(Counter)
        dates = {}
        for r in files(archive, y, "batting"):
            if r["gametype"] != "regular" or r["stattype"] != "value":
                continue
            k = r["id"], r["team"]
            dates[k] = max(dates.get(k, ""), date.fromisoformat(r["date"]).isoformat())
            totals[k]["games"] += 1
            for key in ("b_h", "b_hr", "b_rbi"):
                totals[k][key] += int(r[key] or 0)
    rows = [
        [names[k[0]], k[1], y, dates[k], c["games"], c["b_h"], c["b_hr"], c["b_rbi"]]
        for k, c in totals.items()
    ]
    return rows, max(dates.values(), default=None), {"notice": RETRO}


def game_rows(http, league, y):
    """Yield date, host, visitor, home score, away score, overtime loss counts for NHL."""
    if league in EU:
        directory, code, _ = EU[league]
        if y == current(league):
            for r in records(
                http, f"{MATCH}{directory}/results_{y % 100:02d}{(y + 1) % 100:02d}.csv"
            ):
                if r["ft_home"] and r["ft_away"]:
                    yield (
                        r["date"],
                        r["home"],
                        r["away"],
                        int(r["ft_home"]),
                        int(r["ft_away"]),
                        False,
                    )
        else:
            url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{y}-{(y + 1) % 100:02d}/{code}.json"
            for r in get(http, url)["matches"]:
                score = r.get("score")
                if isinstance(score, dict):
                    score = score.get("ft")
                if score:
                    yield r["date"], r["team1"], r["team2"], *score, False
    elif league == "NBA":
        for r in records(http, K + NBA + "Games.csv", limit=14_000_000):
            d = r["gameDateTimeEst"][:10]
            if (
                f"{y}-09" <= d < f"{y + 1}-07"
                and r["gameId"].zfill(10).startswith("002")
                and r["winner"]
            ):
                yield (
                    d,
                    r["hometeamCity"] + " " + r["hometeamName"],
                    r["awayteamCity"] + " " + r["awayteamName"],
                    int(float(r["homeScore"])),
                    int(float(r["awayScore"])),
                    False,
                )
    elif league == "NFL":
        for r in records(http, NFL + "schedules/games.csv"):
            if (
                r["game_type"] == "REG"
                and r["season"] == str(y)
                and r["home_score"]
                and r["away_score"]
            ):
                yield (
                    r["gameday"],
                    r["home_team"],
                    r["away_team"],
                    int(r["home_score"]),
                    int(r["away_score"]),
                    False,
                )
    elif league == "MLB" and y < current("MLB"):
        with retro(http, y) as archive:
            for r in files(archive, y, "gameinfo"):
                if r["gametype"] == "regular":
                    yield (
                        date.fromisoformat(r["date"]).isoformat(),
                        r["hometeam"],
                        r["visteam"],
                        int(r["hruns"]),
                        int(r["vruns"]),
                        False,
                    )
    elif league == "NHL" and y <= 2024:
        for r in records(http, K + "flynn28/nhl-games-database/data.csv"):
            if (
                r["Type"] == "Regular Season"
                and f"{y}-09" <= r["Date"] < f"{y + 1}-07"
                and r["HomeGoals"]
                and r["AwayGoals"]
            ):
                yield (
                    r["Date"],
                    r["Home"],
                    r["Away"],
                    int(float(r["HomeGoals"])),
                    int(float(r["AwayGoals"])),
                    r["Result"] != "Full Time",
                )
    elif league == "NHL" and y == 2025:
        for r in records(
            http, K + "minmaxer/nhl-closing-odds-2025-26/nhl_2025_26_closing_odds.csv"
        ):
            if r["season_type"] == "regular":
                yield (
                    r["date_et"],
                    r["home_team"],
                    r["away_team"],
                    int(r["home_score"]),
                    int(r["away_score"]),
                    r["overtime"] == "True",
                )
    elif league in ("MLB", "NHL"):
        for r in records(http, K + (MLB if league == "MLB" else NHL) + "games.csv"):
            d = r["date"]
            if (
                r["game_type"] == ("R" if league == "MLB" else "2")
                and int(d[:4]) - (league == "NHL" and d[5:7] < "08") == y
            ):
                yield (
                    d,
                    r["home"],
                    r["away"],
                    int(r["home_score"]),
                    int(r["away_score"]),
                    r.get("ending", "REG") != "REG",
                )
    else:
        raise SourceFetchError("Unknown league.", 422)


def games(p, http, standings):
    league = p.league
    y = year(p, league)
    played = sorted(
        g for g in game_rows(http, league, y) if g[0] <= date.today().isoformat()
    )
    if not played:
        raise SourceFetchError(
            f"No completed regular season games available for {league} {y}.", 404
        )
    meta = {
        "league": league,
        "season": y,
        "source": SOURCES["football" if league in EU else league][0],
    }
    if league == "MLB" and y < current(league):
        meta.update(source="Retrosheet", notice=RETRO)
    if league in EU and y < current(league):
        meta.update(
            source="openfootball", url="https://github.com/openfootball/football.json"
        )
    elif league == "NHL" and y < current(league):
        path = (
            "flynn28/nhl-games-database"
            if y <= 2024
            else "minmaxer/nhl-closing-odds-2025-26"
        )
        meta.update(source=path, url=KWEB + path)
    elif league == "MLB" and y < current(league):
        meta.update(url="https://www.retrosheet.org/")
    else:
        meta.update(url=SOURCES["football" if league in EU else league][1])
    codes = {}
    if league == "NFL" or (league in ("NHL", "MLB") and y == current(league)):
        football = league == "NFL"
        url = (
            NFL + "teams/teams_colors_logos.csv"
            if football
            else K + (NHL if league == "NHL" else MLB) + "teams.csv"
        )
        for row in records(http, url):
            code = row["team_abbr" if football else "team"]
            codes[code] = row["team_name" if football else "name"] + " (" + code + ")"
        played = [
            (d, codes.get(a, a), codes.get(b, b), x, z, ot)
            for d, a, b, x, z, ot in played
        ]
    if not standings:
        options = {name for game in played for name in game[1:3]}
        teams = mentions(p.team, options, "team", codes) if p.team else []
        if p.team and not teams:
            raise SourceFetchError("Team not found or ambiguous in these results.", 422)
        selected = [g for g in played if not teams or all(t in g[1:3] for t in teams)]
        if len(selected) > 2000:
            raise SourceFetchError("Select a team to fit the 2,000 game limit.", 422)
        return (
            [[league, y, d, a, b, x, z] for d, a, b, x, z, _ in selected],
            max((g[0] for g in selected), default=None),
            meta,
        )
    stats = defaultdict(Counter)
    for d, a, b, x, z, ot in played:
        for side, name, s, t in [("home", a, x, z), ("away", b, z, x)]:
            c = stats[name]
            c[side + "_played"] += 1
            c[
                side + "_wins"
                if s > t
                else side + "_draws"
                if s == t
                else side + "_losses"
            ] += 1
            c[side + "_scored"] += s
            c[side + "_conceded"] += t
            c["points"] += (
                3 * (s > t) + (s == t)
                if league in EU
                else 2 * (s > t) + int(ot and s < t)
            )
    rows = []
    for team, c in stats.items():
        for name in ("wins", "draws", "losses", "played", "scored", "conceded"):
            c[name] = c["home_" + name] + c["away_" + name]
        for side in ("home_", "away_", ""):
            n = c[side + "played"]
            c[side + "win_pct"] = (
                100
                * (c[side + "wins"] + 0.5 * c[side + "draws"] * (league == "NFL"))
                / n
                if n
                else None
            )
        if league not in EU and league != "NHL":
            c["points"] = None
        rows.append([league, y, team, played[-1][0]] + [c[k] for k in STATS])
    return (
        sorted(rows, key=lambda r: -(r[4] if r[4] is not None else r[5])),
        played[-1][0],
        meta,
    )


STATS = {
    "points": "points",
    "win_pct": "percent",
    **numbers("played wins draws losses scored conceded"),
}
for side in ("home", "away"):
    STATS.update(
        {
            side + "_" + k: "count"
            for k in ["played", "wins", "draws", "losses", "scored", "conceded"]
        }
    )
    STATS[side + "_win_pct"] = "percent"

CREDIT = (
    RETRO
    + " NHL through 2024 flynn28 CC BY 4.0 https://www.kaggle.com/datasets/flynn28/nhl-games-database; "
    + "; ".join(f"{p} {url} ({lic})" for p, url, lic in SOURCES.values())
    + "; NHL 2025 minmaxer CC BY 4.0 https://www.kaggle.com/datasets/minmaxer/nhl-closing-odds-2025-26"
)


class Table(Season):
    league: str = "NBA"


@register(
    "league-standings",
    "League standings and home/away splits",
    "Sports",
    "NBA, NFL, NHL, MLB, EPL, La Liga, Bundesliga, Serie A or Ligue 1. Season start year (0 = current). Results only, no sanctions or postseason tiebreaks.",
    "rankings",
    "league season team through",
    STATS,
    "home_win_pct",
    "Which NBA team has the best home record this season?",
    Table,
    "Eoin Moore, nflverse, NightlyData, open-matchday and openfootball",
    KWEB + NBA,
    CREDIT,
    2,
)
def standings(p, http):
    return games(p, http, True)


@register(
    "team-results",
    "Team results",
    "Sports",
    "Regular-season final scores. Optional team name or abbreviation. MLB requires a team for full seasons.",
    "events",
    "league season date home away",
    numbers("home_score away_score"),
    "home_score",
    "Show NBA team results this season",
    Games,
    "Eoin Moore, nflverse, NightlyData, open-matchday and openfootball",
    KWEB + NBA,
    CREDIT,
)
def results(p, http):
    return games(p, http, False)


SHOTS = {
    "free_throw": "freeThrows",
    "field_goal": "fieldGoals",
    "three_point": "threePointers",
}


@register(
    "nba-players",
    "NBA players by season",
    "Sports",
    "One row per NBA player-season. Per-game averages for points/rebounds/assists/blocks/steals/turnovers; season totals (count) for shot made/attempts; shooting percentages. Comma-separated names, ending season's start year, up to three seasons.",
    "entities",
    "player season through",
    {
        "games": "games",
        **numbers("points rebounds assists blocks steals turnovers", "per game"),
        **{
            name + "_" + kind: unit
            for name in SHOTS
            for kind, unit in [
                ("made", "count"),
                ("attempts", "count"),
                ("percentage", "percent"),
            ]
        },
    },
    "points",
    "Which NBA player leads in rebounds this season?",
    Players,
    *SOURCES["NBA"],
)
def nba(p, http):
    last = year(p, "NBA")
    first = last - p.seasons + 1
    if first < current("NBA") - 3:
        raise SourceFetchError("Only the most recent four seasons are available.", 422)
    names = {normalize(v) for v in p.players.split(",") if v.strip()}
    totals = defaultdict(Counter)
    dates = {}
    fields = ("points", "reboundsTotal", "assists", "blocks", "steals", "turnovers")
    # The file is newest first. Require proof we reached the prior season.
    # Regular season IDs start with 002. This includes qualifying Cup games
    # (labelled separately in 2023) but not the 006 Cup final.
    for r in records(
        http, K + NBA + "PlayerStatistics.csv", limit=44_000_000, prefix=True
    ):
        d = r["gameDateTimeEst"][:10]
        y = int(d[:4]) - int(d[5:7] < "09")
        if y < first:
            break
        name = r["firstName"] + " " + r["lastName"]
        if (
            y > last
            or not r["gameId"].zfill(10).startswith("002")
            or not float(r["numMinutes"] or 0) > 0
        ):
            continue
        if names and normalize(name) not in names:
            continue
        key = (name, y)
        totals[key]["n"] += 1
        dates[key] = max(dates.get(key, ""), d)
        for shot in SHOTS.values():
            for suffix in ("Made", "Attempted"):
                totals[key][shot + suffix] += int(float(r[shot + suffix]))
        for k in fields:
            totals[key][k] += int(float(r[k]))
    else:
        raise SourceFetchError(
            "Incomplete NBA history; the requested window was not fully downloaded."
        )
    if names and names != {normalize(k[0]) for k in totals}:
        raise SourceFetchError(
            "No matching regular season lines for one or more player names.", 404
        )
    rows = [
        [name, f"{y}-{(y + 1) % 100:02d}", dates[name, y], c["n"]]
        + [c[k] / c["n"] for k in fields]
        + [
            v
            for shot in SHOTS.values()
            for v in (
                c[shot + "Made"],
                c[shot + "Attempted"],
                100 * c[shot + "Made"] / c[shot + "Attempted"]
                if c[shot + "Attempted"]
                else None,
            )
        ]
        for (name, y), c in sorted(totals.items())
    ]
    if names and any(
        len({yr for name, yr in totals if normalize(name) == n}) != p.seasons
        for n in names
    ):
        raise SourceFetchError(
            "Not all selected players have observations in every requested season.", 422
        )
    return rows, max(dates.values(), default=None), {"start": first, "end": last}


class NFLUnit(Season):
    unit: str = Field(default="offense", pattern=r"^(offense|defense)$")


@register(
    "nfl-players",
    "NFL player statistics",
    "Sports",
    "Regular season by player, choose offense (QB/RB/WR/TE) or defense (DB/DL/LB).",
    "entities",
    "player team season",
    {
        "games": "games",
        **numbers("passing_yards rushing_yards receiving_yards", "yards"),
        **numbers(
            "solo_tackles sacks interceptions passing_touchdowns rushing_touchdowns receiving_touchdowns"
        ),
    },
    "passing_yards",
    "NFL player passing yards this season",
    NFLUnit,
    *SOURCES["NFL"],
)
def nfl(p, http):
    y = year(p, "NFL")
    url = NFL + f"stats_player/stats_player_reg_{y}.csv"
    rows = [
        [r["player_display_name"], r["recent_team"], y]
        + [
            float(r[k]) if r[k] else None
            for k in (
                "games",
                "passing_yards",
                "rushing_yards",
                "receiving_yards",
                "def_tackles_solo",
                "def_sacks",
                "def_interceptions",
                "passing_tds",
                "rushing_tds",
                "receiving_tds",
            )
        ]
        for r in records(http, url)
        if r["position_group"]
        in (("QB", "WR", "TE", "RB") if p.unit == "offense" else ("DB", "DL", "LB"))
        and r["season"] == str(y)
        and r["season_type"] == "REG"
        and r["games"]
    ]
    return rows, str(y), {"url": url, "unit": p.unit}


@register(
    "football-players",
    "European football player stats",
    "Sports",
    "One row per player and club in the five major leagues. Season start year.",
    "entities",
    "player team league season position",
    numbers("games starts minutes goals assists penalties shots shots_on_target "
            "yellow_cards red_cards tackles_won interceptions"),
    "goals",
    "Premier League player goals this season",
    Soccer,
    "Hubert Sidorowicz (FBref player tables)",
    KWEB + "hubertsidorowicz/football-players-stats-2026-2027",
    "MIT license, original dataset authors",
)
def soccer(p, http):
    if p.league not in EU:
        raise SourceFetchError("Use EPL, Bundesliga, La Liga, Serie A or Ligue 1.", 422)
    y = year(p, p.league)
    url = (
        K
        + f"hubertsidorowicz/football-players-stats-{y}-{y + 1}/players_data_light-{y}_{y + 1}.csv"
    )
    # Every upstream count we can tabulate as-is; absent columns stay empty.
    keys = ("MP", "Starts", "Min", "Gls", "Ast", "PK", "Sh", "SoT", "CrdY", "CrdR", "TklW", "Int")
    rows = [
        [r["Player"], r["Squad"], p.league, y, r.get("Pos") or None]
        + [int(float(r[k])) if r.get(k) else None for k in keys]
        for r in records(http, url)
        if r["Comp"].endswith(EU[p.league][2])
    ]
    return rows, f"{y}-{(y + 1) % 100:02d}", {"url": url}


def player_logs(http, url, group, y, metrics):
    totals = defaultdict(Counter)
    dates = {}
    for r in records(http, url):
        d = r["date"]
        if (
            r["game_type"] != group
            or int(d[:4]) - (group == "2" and d[5:7] < "08") != y
        ):
            continue
        k = r["player_id"], r["name"], r["team"]
        dates[k] = max(dates.get(k, ""), d)
        totals[k]["n"] += 1
        for field in metrics:
            totals[k][field] += int(r[field])
    rows = [
        [k[1], k[2], y, dates[k], c["n"]] + [c[f] for f in metrics]
        for k, c in totals.items()
    ]
    return rows, max(dates.values(), default=None), {"url": url}


@register(
    "nhl-players",
    "NHL skater statistics",
    "Sports",
    "Regular-season skater totals by team. Past seasons cover only the published era comparison sample.",
    "entities",
    "player team season through",
    numbers("games goals assists points"),
    "goals",
    "NHL player goals this season",
    Season,
    *SOURCES["NHL"],
)
def hockey(p, http):
    y = year(p, "NHL")
    if y == current("NHL"):
        return player_logs(
            http, K + NHL + "skater-games.csv", "2", y, ("goals", "assists", "points")
        )
    url = K + NHL + "era-adjusted-seasons.csv"
    rows = [
        [r["name"], r["teams"], y, None]
        + [int(r[k]) for k in ("gp", "goals", "assists", "points")]
        for r in records(http, url)
        if r["season"] == f"{y}{y + 1}"
    ]
    return rows, f"{y}-{y + 1}", {"sample": "era comparison players only"}


@register(
    "mlb-players",
    "MLB batting statistics",
    "Sports",
    "Regular season batting totals by player and team.",
    "entities",
    "player team season through",
    numbers("games hits home_runs rbi"),
    "home_runs",
    "MLB player home runs this season",
    Season,
    "Dugout Nightly and Retrosheet",
    KWEB + MLB,
    CC + " " + RETRO,
)
def baseball(p, http):
    if year(p, "MLB") < current("MLB"):
        return old_batting(http, year(p, "MLB"))
    return player_logs(
        http, K + MLB + "batter-game-logs.csv", "R", year(p, "MLB"), ("h", "hr", "rbi")
    )
