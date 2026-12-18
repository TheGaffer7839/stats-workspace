"""Deterministic analysis for the curated StatsBomb football evidence pack.

The browser never recomputes group statistics: this module builds every cutoff
point once from the pinned match log, and the frontend only blends the raw and
tier-equal rates for the adjustment slider.

Definitions:
- Completed-pass share: a team's completed passes divided by both teams'
  completed passes in the match, expressed in percent. A completed pass is a
  StatsBomb Pass event with no pass.outcome.
- Win: goals_for > goals_against (draws are not wins).
- Opponent tier: opponent's final league-table tier (Top 6 / Middle 8 /
  Bottom 6). Tier-equal rates average the three tier-specific win rates.
"""
from __future__ import annotations

import json
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent / "data" / "pl_2015_16_football.json"
GRID_MIN = 40.0
GRID_MAX = 64.0
GRID_STEP = 0.5
TEAM_COUNT = 20
MATCH_COUNT = 380


def _exact(value) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Cutoff must be a number.")
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError("Cutoff must be finite.")
    return Fraction(Decimal(str(value)))


def validate_dataset(data) -> None:
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("Unsupported football evidence pack.")
    teams, matches, tiers = data.get("teams"), data.get("matches"), data.get("tiers")
    if not isinstance(teams, list) or len(teams) != TEAM_COUNT:
        raise ValueError("Football pack must contain 20 teams.")
    if not isinstance(matches, list) or len(matches) != MATCH_COUNT:
        raise ValueError("Football pack must contain 380 matches.")
    if not isinstance(tiers, list) or [t.get("id") for t in tiers if isinstance(t, dict)] != [0, 1, 2]:
        raise ValueError("Football pack must define three opponent tiers.")
    ids, ranks = set(), set()
    for team in teams:
        if not isinstance(team, dict) or not isinstance(team.get("name"), str) or not team["name"]:
            raise ValueError("Invalid team in football pack.")
        for key in ("id", "rank", "tier"):
            if type(team.get(key)) is not int:
                raise ValueError("Invalid team field in football pack.")
        if not 0 <= team["id"] < TEAM_COUNT or team["id"] in ids or team["tier"] not in (0, 1, 2):
            raise ValueError("Invalid team identity in football pack.")
        if not 1 <= team["rank"] <= TEAM_COUNT or team["rank"] in ranks:
            raise ValueError("Invalid team rank in football pack.")
        expected_tier = 0 if team["rank"] <= 6 else 1 if team["rank"] <= 14 else 2
        if team["tier"] != expected_tier:
            raise ValueError("Team tier disagrees with rank.")
        ids.add(team["id"])
        ranks.add(team["rank"])
    for match in matches:
        if not isinstance(match, dict):
            raise ValueError("Invalid match in football pack.")
        for key in ("home", "away"):
            if type(match.get(key)) is not int or match[key] not in ids:
                raise ValueError("Unknown team id in football pack.")
        if match["home"] == match["away"]:
            raise ValueError("A team cannot play itself.")
        for key in ("home_goals", "away_goals", "home_completed_passes", "away_completed_passes"):
            if type(match.get(key)) is not int or match[key] < 0:
                raise ValueError("Invalid match count in football pack.")
        if match["home_completed_passes"] + match["away_completed_passes"] <= 0:
            raise ValueError("Match has no completed passes.")


def load_dataset(path=None) -> dict:
    target = Path(path) if path is not None else DATA_PATH
    data = json.loads(target.read_text(encoding="utf-8"))
    validate_dataset(data)
    return data


def team_matches(data: dict) -> list[dict]:
    """Expand the 380 matches into 760 team-match observations (share in %)."""
    validate_dataset(data)
    rows = []
    for match in data["matches"]:
        home, away = data["teams"][match["home"]], data["teams"][match["away"]]
        total = match["home_completed_passes"] + match["away_completed_passes"]
        sides = (
            (home, away, match["home_completed_passes"], match["home_goals"], match["away_goals"]),
            (away, home, match["away_completed_passes"], match["away_goals"], match["home_goals"]),
        )
        for team, opponent, passes, goals, conceded in sides:
            rows.append({
                "match_id": match["id"],
                "team": team["name"],
                "opponent_tier": opponent["tier"],
                "share": Fraction(passes * 100, total),
                "won": goals > conceded,
            })
    return rows


def _exact_rate(rows: list[dict]):
    if not rows:
        return None
    return Fraction(sum(1 for row in rows if row["won"]), len(rows))


def _cell(rows: list[dict]) -> dict:
    wins = sum(1 for row in rows if row["won"])
    return {"n": len(rows), "wins": wins, "rate": float(Fraction(wins, len(rows))) if rows else None}


def analyze_threshold(data: dict, threshold: float, rows: list[dict] | None = None) -> dict:
    """Summarize above/below cutoffs as played and with equal opponent tiers."""
    cutoff = _exact(threshold)
    rows = rows if rows is not None else team_matches(data)
    above_rows = [row for row in rows if row["share"] >= cutoff]
    below_rows = [row for row in rows if row["share"] < cutoff]
    if not above_rows or not below_rows:
        raise ValueError("Cutoff leaves an empty group.")

    raw_above, raw_below = _exact_rate(above_rows), _exact_rate(below_rows)
    tiers = []
    complete = True
    for tier in data["tiers"]:
        above_cell = _cell([row for row in above_rows if row["opponent_tier"] == tier["id"]])
        below_cell = _cell([row for row in below_rows if row["opponent_tier"] == tier["id"]])
        gap = None
        if above_cell["n"] and below_cell["n"]:
            gap = float(
                Fraction(above_cell["wins"], above_cell["n"])
                - Fraction(below_cell["wins"], below_cell["n"])
            )
        else:
            complete = False
        tiers.append({
            "id": tier["id"],
            "label": tier["label"],
            "above": above_cell,
            "below": below_cell,
            "gap": gap,
        })

    raw_gap = raw_above - raw_below
    equal = None
    crossing = None
    if complete:
        equal_above = sum(
            (Fraction(tier["above"]["wins"], tier["above"]["n"]) for tier in tiers), Fraction(0)
        ) / len(tiers)
        equal_below = sum(
            (Fraction(tier["below"]["wins"], tier["below"]["n"]) for tier in tiers), Fraction(0)
        ) / len(tiers)
        equal_gap = equal_above - equal_below
        equal = {
            "above": float(equal_above),
            "below": float(equal_below),
            "gap": float(equal_gap),
        }
        if raw_gap * equal_gap < 0:
            crossing = float(raw_gap / (raw_gap - equal_gap))

    return {
        "threshold": float(threshold),
        "above": _cell(above_rows),
        "below": _cell(below_rows),
        "raw_gap": float(raw_gap),
        "tiers": tiers,
        "equal": equal,
        "crossing_weight": crossing,
    }


def build_grid(data: dict, lo=GRID_MIN, hi=GRID_MAX, step=GRID_STEP) -> dict:
    """Evaluate every cutoff on the slider grid; every tier cell must be non-empty."""
    if step <= 0 or hi <= lo:
        raise ValueError("Invalid cutoff grid.")
    span = (hi - lo) / step
    if abs(span - round(span)) > 1e-9:
        raise ValueError("Grid step must divide the range.")
    rows = team_matches(data)
    points = []
    for index in range(int(round(span)) + 1):
        threshold = round(lo + index * step, 6)
        point = analyze_threshold(data, threshold, rows)
        if point["equal"] is None:
            raise ValueError(f"Opponent tier cell is empty at cutoff {threshold}.")
        points.append(point)
    return {"min": float(lo), "max": float(hi), "step": float(step), "points": points}


def football_evidence(path=None) -> dict:
    """Response payload for GET /evidence/football (provenance + precomputed grid)."""
    data = load_dataset(path)
    return {
        "dataset": data["dataset"],
        "tiers": [{"id": t["id"], "label": t["label"], "ranks": t["ranks"]} for t in data["tiers"]],
        "grid": build_grid(data),
    }
