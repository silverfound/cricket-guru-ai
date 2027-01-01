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


if __name__ == "__main__":
    unittest.main()
