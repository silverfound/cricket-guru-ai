import tempfile
import unittest
from pathlib import Path

import pandas as pd

from scripts.train_checkpoint_candidate import (
    CATEGORICAL,
    NUMERIC,
    FORBIDDEN,
    chronological_checkpoint_split,
    load_checkpoint_states,
    prepare_checkpoint_matrix,
)


class CheckpointCandidatePipelineTests(unittest.TestCase):
    def test_feature_schema_excludes_result_and_future_targets(self):
        self.assertFalse(set(CATEGORICAL + NUMERIC) & FORBIDDEN)
        self.assertNotIn("batting_team_won", CATEGORICAL + NUMERIC)
        self.assertNotIn("future_runs", CATEGORICAL + NUMERIC)
        self.assertNotIn("future_wickets", CATEGORICAL + NUMERIC)
        self.assertNotIn("innings_final_score", CATEGORICAL + NUMERIC)

    def test_checkpoint_loader_normalizes_boolean_target_and_keeps_identity(self):
        frame = pd.DataFrame({
            "match_id": ["m1", "m2"],
            "date": ["2024-01-01", "2024-01-02"],
            "format": ["THE_HUNDRED", "THE_HUNDRED"],
            "gender": ["female", "male"],
            "venue": ["Ground A", "Ground B"],
            "competition": ["The Hundred", "The Hundred"],
            "event_name": ["Season", "Season"],
            "innings": [1, 2],
            "batting_team": ["A", "B"],
            "bowling_team": ["B", "A"],
            "checkpoint_balls": [25, 50],
            "score": [40, 55],
            "wickets": [1, 2],
            "balls_remaining": [75, 50],
            "run_rate": [9.6, 6.6],
            "batting_team_won": ["True", "False"],
            "future_runs": [110, 30],
            "future_wickets": [8, 3],
        })
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "states.csv"
            frame.to_csv(path, index=False)
            loaded = load_checkpoint_states(path)
        self.assertEqual(loaded["batting_team_won"].tolist(), [1, 0])
        self.assertEqual(loaded["format"].tolist(), ["THE_HUNDRED", "THE_HUNDRED"])
        self.assertEqual(loaded["match_id"].tolist(), ["m1", "m2"])


    def test_checkpoint_context_is_oriented_to_batting_side(self):
        from scripts.train_checkpoint_candidate import orient_checkpoint_context

        states = pd.DataFrame([
            {"match_id": "m1", "batting_team": "A", "bowling_team": "B"},
            {"match_id": "m1", "batting_team": "B", "bowling_team": "A"},
        ])
        matches = pd.DataFrame([{
            "match_id": "m1",
            "team1": "A",
            "team2": "B",
            "team1_strength_before": 82.0,
            "team2_strength_before": 71.0,
            "team1_recent_form_5_before": 0.8,
            "team2_recent_form_5_before": 0.4,
            "team1_batted_first": True,
            "toss_win_team1": 1,
            "toss_bat_team1": 1,
            "toss_decision": "bat",
            "toss_winner_batted_first": 1,
            "h2h_team1_win_pct_before": 0.7,
            "h2h_matches_before": 10,
            "venue_first_innings_avg_strict_before": 164.0,
            "category": "T20I",
        }])
        selected = [
            "team1_strength_before", "team2_strength_before",
            "team1_recent_form_5_before", "team2_recent_form_5_before",
            "team1_batted_first", "toss_win_team1", "toss_bat_team1",
            "toss_decision", "toss_winner_batted_first",
            "h2h_team1_win_pct_before", "h2h_matches_before",
            "venue_first_innings_avg_strict_before", "category",
        ]
        enriched, cat_cols, num_cols, report = orient_checkpoint_context(
            states, matches, selected, {"toss_decision", "category"}
        )
        self.assertEqual(enriched.loc[0, "batting_strength_before"], 82.0)
        self.assertEqual(enriched.loc[0, "bowling_strength_before"], 71.0)
        self.assertEqual(enriched.loc[1, "batting_strength_before"], 71.0)
        self.assertEqual(enriched.loc[1, "bowling_strength_before"], 82.0)
        self.assertEqual(enriched.loc[0, "batting_won_toss"], 1.0)
        self.assertEqual(enriched.loc[1, "batting_won_toss"], 0.0)
        self.assertEqual(enriched.loc[0, "batting_batted_first"], 1.0)
        self.assertEqual(enriched.loc[1, "batting_batted_first"], 0.0)
        self.assertAlmostEqual(enriched.loc[1, "batting_h2h_win_pct_before"], 0.3)
        self.assertEqual(enriched.loc[0, "venue_first_innings_avg_strict_before"], 164.0)
        self.assertIn("category", cat_cols)
        self.assertIn("batting_strength_before", num_cols)
        self.assertEqual(report["missing_matches"], 0)
        self.assertNotIn("winner", enriched.columns)

    def test_checkpoint_context_rejects_team_identity_mismatch(self):
        from scripts.train_checkpoint_candidate import orient_checkpoint_context

        states = pd.DataFrame([{
            "match_id": "m1", "batting_team": "Unknown", "bowling_team": "B"
        }])
        matches = pd.DataFrame([{"match_id": "m1", "team1": "A", "team2": "B"}])
        with self.assertRaisesRegex(ValueError, "team identity mismatch"):
            orient_checkpoint_context(states, matches, ["team1_strength_before", "team2_strength_before"], set())

    def test_chronological_split_keeps_all_states_for_a_match_together(self):
        frame = pd.DataFrame({
            "match_id": ["a", "a", "b", "c", "c", "d"],
            "_parsed_date": pd.to_datetime([
                "2024-01-01", "2024-01-01", "2024-01-02",
                "2024-01-03", "2024-01-03", "2024-01-04",
            ]),
        })
        train, validation, test, _, _ = chronological_checkpoint_split(frame)
        partitions = [set(x.match_id) for x in (train, validation, test)]
        self.assertFalse(partitions[0] & partitions[1])
        self.assertFalse(partitions[0] & partitions[2])
        self.assertFalse(partitions[1] & partitions[2])
        self.assertLess(train._parsed_date.max(), validation._parsed_date.min())
        self.assertLess(validation._parsed_date.max(), test._parsed_date.min())

    def test_checkpoint_matrix_uses_training_categories_only(self):
        train = pd.DataFrame({
            "format": ["ODI", "ODI"], "gender": ["male", "male"],
            "venue": ["Ground A", "Ground B"], "competition": ["Cup", "Cup"],
            "event_name": ["Final", "Group"], "batting_team": ["A", "B"],
            "bowling_team": ["B", "A"], "innings": [1, 2],
            "checkpoint_balls": [60, 120], "score": [50, 100],
            "wickets": [2, 4], "balls_remaining": [240, 180],
            "run_rate": [5.0, 5.0], "target": [None, 150],
            "runs_to_target": [None, 50],
        })
        other = train.iloc[[0]].copy()
        other["venue"] = "Unseen Ground"
        x_train, x_other, cat_cols = prepare_checkpoint_matrix(train, other)
        self.assertIn("venue", cat_cols)
        self.assertTrue(pd.isna(x_other.iloc[0]["venue"]))
        self.assertEqual(len(x_train), 2)


    def test_finalized_regular_checkpoint_dataset_covers_all_required_formats(self):
        path = Path("data/finalized/regular_checkpoint_states_final.csv")
        self.assertTrue(path.is_file(), "Regular ODI/T20 checkpoint dataset must be present before training.")
        frame = pd.read_csv(path)
        expected = {
            "ODI": {60, 120, 180, 240, 300},
            "T20I": {36, 60, 90, 120},
            "T20_LEAGUE": {36, 60, 90, 120},
        }
        self.assertEqual(set(frame["format"].astype(str)), set(expected))
        self.assertFalse(frame.duplicated(["match_id", "innings", "checkpoint_balls"]).any())
        self.assertTrue(frame["gender"].isin(["male", "female"]).all())
        self.assertFalse(frame[["match_id", "date", "venue", "batting_team", "bowling_team"]].isna().any().any())
        for fmt, checkpoints in expected.items():
            subset = frame.loc[frame["format"].astype(str).eq(fmt)]
            self.assertTrue(checkpoints.issubset(set(subset["checkpoint_balls"].astype(int))))
            self.assertTrue(set(subset["checkpoint_balls"].astype(int)).issubset(checkpoints))


if __name__ == "__main__":
    unittest.main()
