import unittest

import pandas as pd

from scripts.train_checkpoint_candidates import (
    checkpoint_feature_columns,
    chronological_state_split,
    parse_binary_target,
)


class CheckpointCandidatePipelineTests(unittest.TestCase):
    def test_boolean_targets_are_normalized(self):
        values = pd.Series(["True", "False", "1", "0", "yes", "no"])
        self.assertEqual(parse_binary_target(values).tolist(), [1, 0, 1, 0, 1, 0])

    def test_checkpoint_features_exclude_result_and_future_targets(self):
        frame = pd.DataFrame({
            "venue": ["Ground A"],
            "competition": ["The Hundred"],
            "event_name": ["Season"],
            "batting_team": ["A"],
            "bowling_team": ["B"],
            "checkpoint_balls": [25],
            "score": [40],
            "wickets": [1],
            "balls_remaining": [75],
            "run_rate": [9.6],
            "target": [None],
            "runs_to_target": [None],
            "batting_team_won": [True],
            "winner": ["A"],
            "innings_final_score": [150],
            "future_runs": [110],
            "future_wickets": [8],
        })
        columns = checkpoint_feature_columns(frame)
        self.assertIn("score", columns)
        self.assertIn("checkpoint_balls", columns)
        self.assertNotIn("batting_team_won", columns)
        self.assertNotIn("winner", columns)
        self.assertNotIn("future_runs", columns)
        self.assertNotIn("future_wickets", columns)
        self.assertNotIn("innings_final_score", columns)

    def test_chronological_split_keeps_all_states_for_a_match_together(self):
        frame = pd.DataFrame({
            "match_id": ["a", "a", "b", "c", "c", "d"],
            "_parsed_date": pd.to_datetime([
                "2024-01-01", "2024-01-01", "2024-01-02",
                "2024-01-03", "2024-01-03", "2024-01-04",
            ]),
        })
        earlier, later, _ = chronological_state_split(frame, 0.60)
        self.assertFalse(set(earlier.match_id) & set(later.match_id))
        self.assertLess(earlier._parsed_date.max(), later._parsed_date.min())

if __name__ == "__main__":
    unittest.main()
