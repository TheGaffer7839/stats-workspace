import copy
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from fastapi.testclient import TestClient

from api import create_app
from evidence.football import (
    analyze_threshold,
    build_grid,
    football_evidence,
    load_dataset,
    team_matches,
    validate_dataset,
)


class FootballDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_dataset()
        cls.rows = team_matches(cls.data)

    def test_pack_counts_and_provenance(self):
        dataset = self.data["dataset"]
        self.assertEqual(len(self.data["matches"]), 380)
        self.assertEqual(len(self.data["teams"]), 20)
        self.assertEqual(len(self.rows), 760)
        self.assertEqual(dataset["match_count"], 380)
        self.assertEqual(dataset["team_match_count"], 760)
        self.assertEqual(dataset["source"], "StatsBomb Open Data")
        self.assertEqual(dataset["competition"], "Premier League")
        self.assertEqual(dataset["season"], "2015/16")
        self.assertEqual(dataset["source_commit"], "4b73468fc5b0f1950f9f66fada70ad3a4f9327cb")
        self.assertEqual(len(dataset["source_sha256"]["matches"]), 64)
        self.assertEqual(len(dataset["source_sha256"]["events"]), 64)
        self.assertTrue(all(team["played"] == 38 for team in self.data["teams"]))

    def test_final_table_ranks_and_tiers(self):
        teams = self.data["teams"]
        self.assertEqual([team["name"] for team in teams[:2]], ["Leicester City", "Arsenal"])
        self.assertEqual(teams[-1]["name"], "Aston Villa")
        self.assertEqual((teams[0]["points"], teams[0]["goal_difference"], teams[0]["tier"]), (81, 32, 0))
        self.assertEqual([team["tier"] for team in teams[5:8]], [0, 1, 1])
        self.assertEqual([team["tier"] for team in teams[13:16]], [1, 2, 2])
        self.assertEqual(sorted(team["points"] for team in teams)[-1], 81)
        self.assertEqual(sum(team["points"] for team in teams), 1033)

    def test_equal_tier_rate_at_fifty_percent(self):
        point = analyze_threshold(self.data, 50.0, self.rows)
        self.assertEqual((point["above"]["n"], point["above"]["wins"]), (382, 142))
        self.assertEqual((point["below"]["n"], point["below"]["wins"]), (378, 131))
        self.assertAlmostEqual(point["above"]["rate"], 142 / 382, places=15)
        self.assertAlmostEqual(point["below"]["rate"], 131 / 378, places=15)
        self.assertAlmostEqual(point["raw_gap"], 142 / 382 - 131 / 378, places=15)
        self.assertGreater(point["raw_gap"], 0)
        self.assertAlmostEqual(point["equal"]["above"], 0.33268295714731244, places=15)
        self.assertAlmostEqual(point["equal"]["below"], 0.37246619458539987, places=15)
        self.assertAlmostEqual(point["equal"]["gap"], -0.039783237438087454, places=15)
        self.assertLess(point["raw_gap"] * point["equal"]["gap"], 0)
        self.assertAlmostEqual(point["crossing_weight"], 0.387480339495997, places=15)
        # Blending the two endpoints at the crossing weight ties the rates.
        raw, equal = point["raw_gap"], point["equal"]["gap"]
        self.assertAlmostEqual(raw + point["crossing_weight"] * (equal - raw), 0.0, places=15)

    def test_opponent_tier_breakdown_at_fifty_percent(self):
        point = analyze_threshold(self.data, 50.0, self.rows)
        tiers = point["tiers"]
        self.assertEqual([t["label"] for t in tiers], ["Top 6", "Middle 8", "Bottom 6"])
        self.assertEqual(
            [(t["above"]["n"], t["above"]["wins"], t["below"]["n"], t["below"]["wins"]) for t in tiers],
            [(78, 10, 150, 37), (153, 50, 151, 55), (151, 82, 77, 39)],
        )
        self.assertAlmostEqual(tiers[0]["gap"], 10 / 78 - 37 / 150, places=15)
        self.assertAlmostEqual(tiers[1]["gap"], 50 / 153 - 55 / 151, places=15)
        self.assertAlmostEqual(tiers[2]["gap"], 82 / 151 - 39 / 77, places=15)
        # The raw grouping faces far more bottom-six opponents than the below group.
        self.assertEqual([t["above"]["n"] for t in tiers], [78, 153, 151])
        self.assertEqual([t["below"]["n"] for t in tiers], [150, 151, 77])

    def test_cutoff_slider_grid_is_complete(self):
        grid = build_grid(self.data)
        self.assertEqual((grid["min"], grid["max"], grid["step"]), (40.0, 64.0, 0.5))
        self.assertEqual(len(grid["points"]), 49)
        self.assertEqual([p["threshold"] for p in grid["points"][:3]], [40.0, 40.5, 41.0])
        self.assertEqual(grid["points"][-1]["threshold"], 64.0)
        for point in grid["points"]:
            self.assertIsNotNone(point["equal"])
            self.assertEqual(point["above"]["n"] + point["below"]["n"], 760)
            self.assertEqual(sum(t["above"]["n"] for t in point["tiers"]), point["above"]["n"])
            self.assertEqual(sum(t["below"]["n"] for t in point["tiers"]), point["below"]["n"])
            self.assertTrue(all(t["above"]["n"] > 0 and t["below"]["n"] > 0 for t in point["tiers"]))
            self.assertAlmostEqual(
                sum(t["above"]["wins"] for t in point["tiers"]) / point["above"]["n"],
                point["above"]["wins"] / point["above"]["n"],
                places=15,
            )
        smallest_cell = min(
            min(t["above"]["n"], t["below"]["n"]) for p in grid["points"] for t in p["tiers"]
        )
        self.assertEqual(smallest_cell, 21)

    def test_hundred_percent_cutoff_reverses_both_raw_and_adjusted(self):
        grid = build_grid(self.data)
        at_sixty = grid["points"][40]  # 40 + 40 * 0.5 = 60.0
        self.assertEqual(at_sixty["threshold"], 60.0)
        self.assertEqual((at_sixty["above"]["n"], at_sixty["above"]["wins"]), (183, 64))
        self.assertEqual((at_sixty["below"]["n"], at_sixty["below"]["wins"]), (577, 209))
        self.assertAlmostEqual(at_sixty["raw_gap"], 64 / 183 - 209 / 577, places=15)
        self.assertLess(at_sixty["raw_gap"], 0)
        self.assertLess(at_sixty["equal"]["gap"], 0)
        self.assertIsNone(at_sixty["crossing_weight"])
        at_forty = grid["points"][0]
        self.assertGreater(at_forty["raw_gap"], 0)
        self.assertLess(at_forty["equal"]["gap"], 0)
        self.assertAlmostEqual(at_forty["crossing_weight"], 0.3294710403395195, places=15)
        at_forty_two_half = grid["points"][5]  # 42.5
        self.assertEqual(at_forty_two_half["threshold"], 42.5)
        self.assertGreater(at_forty_two_half["equal"]["gap"], 0)
        self.assertIsNone(at_forty_two_half["crossing_weight"])

    def test_cutoff_includes_exact_boundary(self):
        rows = [
            {"match_id": 1, "team": "A", "opponent_tier": 0, "share": Fraction(50), "won": True},
            {"match_id": 2, "team": "A", "opponent_tier": 0, "share": Fraction(40), "won": False},
            {"match_id": 3, "team": "A", "opponent_tier": 1, "share": Fraction(60), "won": True},
            {"match_id": 4, "team": "A", "opponent_tier": 1, "share": Fraction(40), "won": True},
            {"match_id": 5, "team": "A", "opponent_tier": 2, "share": Fraction(50), "won": False},
            {"match_id": 6, "team": "A", "opponent_tier": 2, "share": Fraction(30), "won": False},
        ]
        point = analyze_threshold(self.data, 50.0, rows)
        self.assertEqual((point["above"]["n"], point["above"]["wins"]), (3, 2))
        self.assertEqual((point["below"]["n"], point["below"]["wins"]), (3, 1))
        self.assertEqual(
            [(t["above"]["n"], t["below"]["n"]) for t in point["tiers"]],
            [(1, 1), (1, 1), (1, 1)],
        )
        self.assertAlmostEqual(point["equal"]["above"], 2 / 3, places=15)
        self.assertAlmostEqual(point["equal"]["below"], 1 / 3, places=15)
        self.assertIsNone(point["crossing_weight"])

    def test_missing_tier_cell_skips_adjustment(self):
        rows = [
            {"match_id": 1, "team": "A", "opponent_tier": 0, "share": Fraction(60), "won": True},
            {"match_id": 2, "team": "A", "opponent_tier": 0, "share": Fraction(40), "won": False},
        ]
        point = analyze_threshold(self.data, 50.0, rows)
        self.assertEqual(point["above"]["n"], 1)
        self.assertIsNone(point["tiers"][1]["above"]["rate"])
        self.assertIsNone(point["equal"])
        self.assertIsNone(point["crossing_weight"])

    def test_empty_groups_rejected(self):
        with self.assertRaises(ValueError):
            analyze_threshold(self.data, 5.0, self.rows)
        with self.assertRaises(ValueError):
            analyze_threshold(self.data, 100.0, self.rows)

    def test_malformed_packs_rejected(self):
        validate_dataset(self.data)
        broken = copy.deepcopy(self.data)
        broken["schema"] = 2
        with self.assertRaises(ValueError):
            validate_dataset(broken)
        broken = copy.deepcopy(self.data)
        broken["teams"][0]["tier"] = 2
        with self.assertRaises(ValueError):
            validate_dataset(broken)
        broken = copy.deepcopy(self.data)
        broken["matches"][0]["away"] = 99
        with self.assertRaises(ValueError):
            validate_dataset(broken)
        broken = copy.deepcopy(self.data)
        broken["matches"][0]["home_completed_passes"] = -1
        with self.assertRaises(ValueError):
            validate_dataset(broken)
        broken = copy.deepcopy(self.data)
        broken["matches"][0]["home_completed_passes"] = 0
        broken["matches"][0]["away_completed_passes"] = 0
        with self.assertRaises(ValueError):
            validate_dataset(broken)


class FootballEndpointTests(unittest.TestCase):
    def test_football_evidence_route(self):
        expected = football_evidence()
        self.assertEqual(set(expected), {"dataset", "tiers", "grid"})
        self.assertEqual([tier["label"] for tier in expected["tiers"]], ["Top 6", "Middle 8", "Bottom 6"])
        self.assertEqual(len(expected["grid"]["points"]), 49)
        self.assertNotIn("matches", expected)
        self.assertNotIn("teams", expected)
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp) / "stats.db")
            with TestClient(app) as client:
                response = client.get("/evidence/football")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), expected)


if __name__ == "__main__":
    unittest.main()
