import unittest

from scripts.prepare_regular_checkpoint_states import (
    ScorecardMismatch,
    extract_match_checkpoint_rows,
)


def _delivery(total=1, extras=None, wickets=None):
    return {
        "runs": {"batter": total, "extras": 0, "total": total},
        "extras": extras or {},
        "wickets": wickets or [],
    }


class RegularCheckpointPreparationTests(unittest.TestCase):
    def test_t20_checkpoint_counts_legal_balls_not_wides_or_noballs(self):
        first = [_delivery(1) for _ in range(35)]
        first.append(_delivery(1, {"wides": 1}))
        first.append(_delivery(2))
        first.extend([_delivery(0, wickets=[{"kind": "bowled"}]) for _ in range(10)])
        second = [_delivery(0) for _ in range(35)]
        second.append(_delivery(1, {"noballs": 1}))
        second.append(_delivery(0, wickets=[{"kind": "bowled"}]))
        second.extend([_delivery(0, wickets=[{"kind": "bowled"}]) for _ in range(9)])
        raw = {
            "info": {
                "match_type": "T20",
                "gender": "male",
                "teams": ["A", "B"],
            },
            "innings": [
                {"team": "A", "overs": [{"over": 0, "deliveries": first}]},
                {"team": "B", "overs": [{"over": 0, "deliveries": second}]},
            ],
        }
        metadata = {
            "match_id": "12345",
            "date": "2024-01-01",
            "category": "T20I",
            "gender": "male",
            "venue": "Ground A",
            "competition": "International",
            "event_name": "Series",
            "team1": "A",
            "team2": "B",
            "winner": "A",
            "team1_batted_first": True,
            "first_innings_runs": 38,
            "second_innings_runs": 1,
        }
        rows = extract_match_checkpoint_rows(metadata, raw)
        self.assertEqual(len(rows), 2)
        first_state, second_state = rows
        self.assertEqual(first_state["checkpoint_balls"], 36)
        self.assertEqual(first_state["score"], 38)
        self.assertEqual(first_state["balls_remaining"], 84)
        self.assertEqual(first_state["batting_team_won"], 1)
        self.assertEqual(second_state["checkpoint_balls"], 36)
        self.assertEqual(second_state["score"], 1)
        self.assertEqual(second_state["wickets"], 1)
        self.assertEqual(second_state["target"], 39)
        self.assertEqual(second_state["runs_to_target"], 38)
        self.assertEqual(second_state["batting_team_won"], 0)


    def test_pre_and_post_penalty_runs_are_applied_at_the_correct_time(self):
        first = [_delivery(1) for _ in range(120)]
        first.extend([_delivery(0, wickets=[{"kind": "bowled"}]) for _ in range(10)])
        second = [_delivery(0) for _ in range(120)]
        second.extend([_delivery(0, wickets=[{"kind": "bowled"}]) for _ in range(10)])
        raw = {
            "info": {
                "match_type": "T20",
                "gender": "male",
                "teams": ["A", "B"],
                "outcome": {"winner": "A"},
            },
            "innings": [
                {
                    "team": "A",
                    "penalty_runs": {"pre": 2, "post": 5},
                    "overs": [{"over": 0, "deliveries": first}],
                },
                {
                    "team": "B",
                    "overs": [{"over": 0, "deliveries": second}],
                },
            ],
        }
        metadata = {
            "match_id": "penalty-1",
            "date": "2024-01-01",
            "category": "T20I",
            "gender": "male",
            "venue": "Ground A",
            "competition": "International",
            "event_name": "Series",
            "team1": "A",
            "team2": "B",
            "winner": "A",
            "team1_batted_first": True,
            "first_innings_runs": 127,
            "second_innings_runs": 0,
        }
        rows = extract_match_checkpoint_rows(metadata, raw)
        first_state, second_state = rows
        self.assertEqual(first_state["score"], 38)
        self.assertEqual(first_state["future_runs"], 89)
        self.assertEqual(second_state["target"], 128)


    def test_t20i_accepts_cricsheet_it20_match_type(self):
        deliveries = [_delivery(1) for _ in range(120)]
        raw = {
            "info": {
                "match_type": "IT20",
                "gender": "male",
                "teams": ["A", "B"],
                "outcome": {"winner": "A"},
            },
            "innings": [
                {"team": "A", "overs": [{"over": 0, "deliveries": deliveries}]},
                {"team": "B", "overs": [{"over": 0, "deliveries": deliveries}]},
            ],
        }
        metadata = {
            "match_id": "it20-1",
            "date": "2024-01-01",
            "category": "T20I",
            "gender": "male",
            "venue": "Ground A",
            "competition": "International",
            "event_name": "Series",
            "team1": "A",
            "team2": "B",
            "winner": "A",
            "first_innings_runs": 120,
            "second_innings_runs": 120,
            "team1_batted_first": True,
        }
        rows = extract_match_checkpoint_rows(metadata, raw)
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0]["format"], "T20I")

    def test_domestic_t20_league_does_not_accept_it20_type(self):
        raw = {
            "info": {"match_type": "IT20", "gender": "male", "teams": ["A", "B"]},
            "innings": [
                {"team": "A", "overs": []},
                {"team": "B", "overs": []},
            ],
        }
        metadata = {
            "match_id": "it20-league-1", "date": "2024-01-01",
            "category": "T20_LEAGUE", "gender": "male", "venue": "Ground A",
            "competition": "League", "event_name": "Season",
            "team1": "A", "team2": "B", "winner": "A",
        }
        with self.assertRaises(ValueError):
            extract_match_checkpoint_rows(metadata, raw)

    def test_super_over_innings_are_not_used(self):
        raw = {
            "info": {"match_type": "T20", "gender": "male", "teams": ["A", "B"]},
            "innings": [
                {"team": "A", "overs": [], "super_over": False},
                {"team": "B", "overs": [], "super_over": True},
            ],
        }
        metadata = {
            "match_id": "12345", "date": "2024-01-01", "category": "T20I",
            "gender": "male", "venue": "Ground A", "competition": "Cup",
            "event_name": "Final", "team1": "A", "team2": "B", "winner": "A",
        }
        self.assertEqual(extract_match_checkpoint_rows(metadata, raw), [])


    def test_scorecard_mismatch_is_classified_as_skippable_data_quality_issue(self):
        raw = {
            "info": {
                "match_type": "T20",
                "gender": "male",
                "teams": ["A", "B"],
                "outcome": {"winner": "A"},
            },
            "innings": [
                {"team": "A", "overs": [{"over": 0, "deliveries": (
                    [_delivery(1) for _ in range(36)]
                    + [_delivery(0, wickets=[{"kind": "bowled"}]) for _ in range(10)]
                )}]},
                {"team": "B", "overs": [{"over": 0, "deliveries": (
                    [_delivery(0) for _ in range(36)]
                    + [_delivery(0, wickets=[{"kind": "bowled"}]) for _ in range(10)]
                )}]},
            ],
        }
        metadata = {
            "match_id": "mismatch-1",
            "date": "2024-01-01",
            "category": "T20I",
            "gender": "male",
            "venue": "Ground A",
            "competition": "International",
            "event_name": "Series",
            "team1": "A",
            "team2": "B",
            "winner": "A",
            "team1_batted_first": True,
            "first_innings_runs": 41,
            "second_innings_runs": 0,
        }
        with self.assertRaisesRegex(ScorecardMismatch, "Scorecard mismatch"):
            extract_match_checkpoint_rows(metadata, raw)


if __name__ == "__main__":
    unittest.main()
