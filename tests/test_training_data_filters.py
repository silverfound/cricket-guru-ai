import json
import os
import tempfile
import unittest

from train_model import load_cricsheet_matches


def match_record(**overrides):
    info = {
        "dates": ["2025-01-01"],
        "teams": ["A", "B"],
        "venue": "Test Ground",
        "match_type": "T20",
        "toss": {"winner": "A", "decision": "bat"},
        "outcome": {"winner": "A"},
    }
    info.update(overrides.pop("info", {}))
    record = {
        "info": info,
        "innings": [
            {"team": "A", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 10}}]}]},
            {"team": "B", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 8}}]}]},
        ],
    }
    record.update(overrides)
    return record


class TrainingDataFilterTests(unittest.TestCase):
    def test_2024_to_2026_have_highest_recency_weight(self):
        from train_model import recency_weight
        self.assertEqual(recency_weight("2024-01-01"), 5.0)
        self.assertEqual(recency_weight("2025-06-01"), 5.0)
        self.assertEqual(recency_weight("2026-12-20"), 5.0)

    def test_older_data_has_lower_recency_weight(self):
        from train_model import recency_weight
        self.assertEqual(recency_weight("2023-12-31"), 2.0)
        self.assertEqual(recency_weight("2021-01-01"), 1.25)
        self.assertEqual(recency_weight("2019-01-01"), 1.0)
    def test_accepts_valid_completed_match(self):
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, "valid.json"), "w", encoding="utf-8") as f:
                json.dump(match_record(), f)
            matches = load_cricsheet_matches(directory)
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches.iloc[0]["team1_won"], 1)
            self.assertEqual(matches.iloc[0]["date"], "2025-01-01")

    def test_rejects_missing_toss_instead_of_fabricating_it(self):
        record = match_record()
        record["info"].pop("toss")
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, "missing_toss.json"), "w", encoding="utf-8") as f:
                json.dump(record, f)
            self.assertTrue(load_cricsheet_matches(directory).empty)

    def test_rejects_winner_outside_match_teams(self):
        record = match_record(info={"outcome": {"winner": "C"}})
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, "bad_winner.json"), "w", encoding="utf-8") as f:
                json.dump(record, f)
            self.assertTrue(load_cricsheet_matches(directory).empty)

    def test_rejects_missing_date(self):
        record = match_record(info={"dates": []})
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, "missing_date.json"), "w", encoding="utf-8") as f:
                json.dump(record, f)
            self.assertTrue(load_cricsheet_matches(directory).empty)

    def test_rejects_innings_with_unknown_team(self):
        record = match_record()
        record["innings"][1]["team"] = "C"
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, "bad_innings.json"), "w", encoding="utf-8") as f:
                json.dump(record, f)
            self.assertTrue(load_cricsheet_matches(directory).empty)


if __name__ == "__main__":
    unittest.main()
