#!/usr/bin/env python3
"""Build the pinned StatsBomb Premier League 2015/16 football evidence pack.

The pack is derived only from public StatsBomb Open Data (hudl/open-data) at a
pinned commit: the competition 2 / season 27 matches file plus the 380 match
event files. Nothing is hand-entered or synthetically generated.

Download mode (reproducible from the pinned commit):
    python backend/scripts/build_football_data.py --cache-dir var/football-cache

Local mode (already-downloaded raw files):
    python backend/scripts/build_football_data.py \
        --matches /tmp/sb_pl1516.json --events-dir /tmp/sb_ev_pl

The recorded events digest is sha256 over sorted lines
    "{match_id}:{sha256(event_file_bytes)}\\n".
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

REPO = "hudl/open-data"
COMMIT = "4b73468fc5b0f1950f9f66fada70ad3a4f9327cb"
COMPETITION_ID, SEASON_ID = 2, 27
EXPECTED_MATCHES = 380
TIERS = (
    {"id": 0, "label": "Top 6", "ranks": "1-6", "rank_min": 1, "rank_max": 6},
    {"id": 1, "label": "Middle 8", "ranks": "7-14", "rank_min": 7, "rank_max": 14},
    {"id": 2, "label": "Bottom 6", "ranks": "15-20", "rank_min": 15, "rank_max": 20},
)
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "evidence" / "data" / "pl_2015_16_football.json"
URLS = (
    "https://cdn.jsdelivr.net/gh/{repo}@{commit}/{path}",
    "https://raw.githubusercontent.com/{repo}/{commit}/{path}",
)


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def tier_for(rank: int) -> int:
    for tier in TIERS:
        if tier["rank_min"] <= rank <= tier["rank_max"]:
            return tier["id"]
    raise ValueError(f"Rank outside league: {rank}")


def download(rel_path: str) -> bytes:
    last = None
    for url_template in URLS:
        url = url_template.format(repo=REPO, commit=COMMIT, path=rel_path)
        for attempt in range(3):
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "breakpoint-evidence-pack/1.0"})
                with urllib.request.urlopen(request, timeout=90) as response:
                    raw = response.read()
                json.loads(raw)
                return raw
            except Exception as exc:  # network truncation, timeout, 5xx, bad JSON
                last = exc
                time.sleep(1 + attempt)
    raise RuntimeError(f"Could not download {rel_path}: {last}")


def cached(cache_dir: Path, rel_path: str) -> bytes:
    target = cache_dir / rel_path
    if target.exists() and target.stat().st_size > 0:
        return target.read_bytes()
    raw = download(rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return raw


def load_raw(matches_arg, events_dir_arg, cache_dir_arg):
    if matches_arg and events_dir_arg:
        matches_raw = Path(matches_arg).read_bytes()
        events_local = {p.stem: p.read_bytes() for p in Path(events_dir_arg).glob("*.json")}
        if len(events_local) < EXPECTED_MATCHES:
            raise ValueError(f"Expected {EXPECTED_MATCHES} event files, found {len(events_local)}")
        return matches_raw, events_local
    if not cache_dir_arg:
        raise ValueError("Provide --cache-dir, or both --matches and --events-dir")
    cache = Path(cache_dir_arg)
    matches_raw = cached(cache, f"data/matches/{COMPETITION_ID}/{SEASON_ID}.json")
    ids = [str(m["match_id"]) for m in json.loads(matches_raw)]
    events = {}

    def fetch(match_id):
        return match_id, cached(cache, f"data/events/{match_id}.json")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for match_id, raw in pool.map(fetch, ids):
            events[match_id] = raw
    return matches_raw, events


def build_pack(matches_raw: bytes, events_raw: dict[str, bytes]) -> dict:
    matches = json.loads(matches_raw)
    if len(matches) != EXPECTED_MATCHES:
        raise ValueError(f"Expected {EXPECTED_MATCHES} matches, found {len(matches)}")
    rows = []
    stat = defaultdict(lambda: {"played": 0, "goals_for": 0, "goals_against": 0, "points": 0})
    for match in matches:
        comp = match["competition"]["competition_id"]
        season = match["season"]["season_id"]
        if (comp, season) != (COMPETITION_ID, SEASON_ID):
            raise ValueError(f"Unexpected competition/season {comp}/{season}")
        match_id = str(match["match_id"])
        raw = events_raw.get(match_id)
        if raw is None:
            raise ValueError(f"Missing event file for match {match_id}")
        events = json.loads(raw)
        home = match["home_team"]["home_team_name"]
        away = match["away_team"]["away_team_name"]
        completed = defaultdict(int)
        for event in events:
            if event.get("type", {}).get("name") != "Pass":
                continue
            if (event.get("pass") or {}).get("outcome") is not None:
                continue  # StatsBomb records an outcome only on non-completed passes
            team = (event.get("team") or {}).get("name")
            if team:
                completed[team] += 1
        home_passes, away_passes = completed[home], completed[away]
        if home_passes + away_passes <= 0:
            raise ValueError(f"No completed passes for match {match_id}")
        home_goals, away_goals = int(match["home_score"]), int(match["away_score"])
        rows.append({
            "id": int(match["match_id"]),
            "date": match["match_date"],
            "home": home,
            "away": away,
            "home_goals": home_goals,
            "away_goals": away_goals,
            "home_completed_passes": home_passes,
            "away_completed_passes": away_passes,
        })
        for team, opponent, goals, conceded in (
            (home, away, home_goals, away_goals),
            (away, home, away_goals, home_goals),
        ):
            bucket = stat[team]
            bucket["played"] += 1
            bucket["goals_for"] += goals
            bucket["goals_against"] += conceded
            bucket["points"] += 3 if goals > conceded else 1 if goals == conceded else 0

    if len(stat) != 20 or any(bucket["played"] != 38 for bucket in stat.values()):
        raise ValueError("Expected 20 teams with 38 matches each")

    def table_key(team):
        bucket = stat[team]
        return (
            -bucket["points"],
            -(bucket["goals_for"] - bucket["goals_against"]),
            -bucket["goals_for"],
            team,
        )

    ordered = sorted(stat, key=table_key)
    rank = {team: index + 1 for index, team in enumerate(ordered)}
    team_ids = {team: index for index, team in enumerate(ordered)}
    teams = []
    for team in ordered:
        bucket = stat[team]
        teams.append({
            "id": team_ids[team],
            "name": team,
            "rank": rank[team],
            "tier": tier_for(rank[team]),
            "played": bucket["played"],
            "points": bucket["points"],
            "goals_for": bucket["goals_for"],
            "goals_against": bucket["goals_against"],
            "goal_difference": bucket["goals_for"] - bucket["goals_against"],
        })
    output_matches = sorted(
        (
            {
                "id": row["id"],
                "date": row["date"],
                "home": team_ids[row["home"]],
                "away": team_ids[row["away"]],
                "home_goals": row["home_goals"],
                "away_goals": row["away_goals"],
                "home_completed_passes": row["home_completed_passes"],
                "away_completed_passes": row["away_completed_passes"],
            }
            for row in rows
        ),
        key=lambda row: (row["date"], row["id"]),
    )

    digest = hashlib.sha256()
    for match_id in sorted(events_raw, key=int):
        digest.update(f"{match_id}:{sha256(events_raw[match_id])}\n".encode())
    built_at = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return {
        "schema": 1,
        "dataset": {
            "id": "statsbomb-premier-league-2015-16",
            "title": "Premier League 2015/16 match pass-share log",
            "competition": "Premier League",
            "season": "2015/16",
            "competition_id": COMPETITION_ID,
            "season_id": SEASON_ID,
            "match_count": len(output_matches),
            "team_match_count": len(output_matches) * 2,
            "metric": "Completed-pass share",
            "metric_definition": "A team's share of both teams' completed passes in a match, used as a proxy for possession. A completed pass is a StatsBomb Pass event with no pass.outcome.",
            "outcome_definition": "A win is goals_for > goals_against; draws are not wins.",
            "tier_definition": "Opponent tier is the opponent's final league-table rank: Top 6 (1-6), Middle 8 (7-14), Bottom 6 (15-20). Table ordered by points, goal difference, goals scored, then team name.",
            "source": "StatsBomb Open Data",
            "source_repo": f"https://github.com/{REPO}",
            "source_commit": COMMIT,
            "source_files": [
                f"data/matches/{COMPETITION_ID}/{SEASON_ID}.json",
                f"data/events/{{match_id}}.json ({len(output_matches)} files)",
            ],
            "attribution": "Data source: StatsBomb. Open data used under the StatsBomb Open Data terms for research and analysis.",
            "terms_url": f"https://github.com/{REPO}#terms--conditions",
            "media_pack_url": "https://statsbomb.com/media-pack/",
            "source_sha256": {"matches": sha256(matches_raw), "events": digest.hexdigest()},
            "builder": "backend/scripts/build_football_data.py",
            "built_at": built_at,
        },
        "tiers": [dict(tier, id=tier["id"]) for tier in TIERS],
        "teams": teams,
        "matches": output_matches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--matches", help="Local matches JSON (competition 2, season 27)")
    parser.add_argument("--events-dir", help="Directory containing <match_id>.json event files")
    parser.add_argument("--cache-dir", help="Download cache directory for the pinned raw commit")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output evidence pack path")
    args = parser.parse_args()
    try:
        matches_raw, events_raw = load_raw(args.matches, args.events_dir, args.cache_dir)
        pack = build_pack(matches_raw, events_raw)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(pack, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size:,} bytes): {len(pack['matches'])} matches, {len(pack['teams'])} teams")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
