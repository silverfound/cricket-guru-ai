import unittest

import pandas as pd

from scripts.train_finalized_candidate import (
    PRE_TOSS_FEATURES, POST_TOSS_FEATURES,
)
from scripts.train_score_forecast_candidate import (
    _feature_list, add_symmetric_team_features, chronological_regression_split,
)
from scripts.train_finalized_candidate import orient_to_first_batting_team


class ScoreForecastPipelineTests(unittest.TestCase):
    def test_first_innings_score_does_not_use_match_result_or_innings_target(self):
        frame = pd.DataFrame(columns=PRE_TOSS_FEATURES + POST_TOSS_FEATURES + [
            "first_innings_runs", "second_innings_runs", "winner",
        ])
        pre = _feature_list(frame, "regular", "pre_toss", "first_innings_runs")
        post = _feature_list(frame, "regular", "post_toss", "first_innings_runs")
        self.assertNotIn("first_innings_runs", pre)
        self.assertNotIn("first_innings_runs", post)
        self.assertNotIn("second_innings_runs", pre)
        self.assertNotIn("winner", pre)
        self.assertNotIn("winner", post)

    def test_second_innings_may_use_completed_first_innings_total_only(self):
        frame = pd.DataFrame(columns=PRE_TOSS_FEATURES + POST_TOSS_FEATURES + [
            "first_innings_runs", "second_innings_runs", "winner",
        ])
        columns = _feature_list(frame, "regular", "post_toss", "second_innings_runs")
        self.assertIn("first_innings_runs", columns)
        self.assertNotIn("second_innings_runs", columns)
        self.assertNotIn("winner", columns)

    def test_pre_toss_score_features_keep_batting_side_and_verified_history(self):
        frame = pd.DataFrame(columns=PRE_TOSS_FEATURES + POST_TOSS_FEATURES + [
            "first_innings_runs", "second_innings_runs", "winner",
        ])
        pre = _feature_list(frame, "regular", "pre_toss", "first_innings_runs")
        self.assertIn("team1", pre)
        self.assertIn("team2", pre)
        self.assertIn("venue", pre)
        self.assertIn("team1_elo_before", pre)
        self.assertIn("team2_elo_before", pre)
        self.assertIn("elo_diff_before", pre)
        self.assertIn("h2h_team1_win_pct_5_strict_before", pre)
        self.assertNotIn("h2h_team1_win_pct_before", pre)
        self.assertNotIn("toss_decision", pre)

        regular = add_symmetric_team_features(pd.DataFrame({
            "team1_strength_before": [0.7],
            "team2_strength_before": [0.4],
        }))
        self.assertIn("team_pair_strength_before_mean", regular.columns)
        self.assertIn("team_pair_strength_before_absdiff", regular.columns)

        hundred = add_symmetric_team_features(pd.DataFrame({
            "team1_strength_before": [0.7],
            "team2_strength_before": [0.4],
            "team1_prior_matches_before": [5],
            "team2_prior_matches_before": [4],
            "h2h_team1_win_pct_before": [0.8],
        }))
        self.assertIn("h2h_imbalance_before", hundred.columns)
        self.assertAlmostEqual(hundred.loc[0, "h2h_imbalance_before"], 0.3)

    def test_pre_toss_score_orients_team1_to_selected_first_batting_side(self):
        frame = pd.DataFrame({
            "team1": ["A"], "team2": ["B"], "team1_batted_first": [False],
            "team1_strength_before": [0.4], "team2_strength_before": [0.8],
            "team1_elo_before": [1400.0], "team2_elo_before": [1600.0],
            "elo_diff_before": [-200.0],
            "h2h_team1_win_pct_5_strict_before": [0.2],
        })
        result = orient_to_first_batting_team(frame, target_innings=1)
        self.assertEqual(result.loc[0, "team1"], "B")
        self.assertEqual(result.loc[0, "team1_strength_before"], 0.8)
        self.assertEqual(result.loc[0, "elo_diff_before"], 200.0)
        self.assertAlmostEqual(result.loc[0, "h2h_team1_win_pct_5_strict_before"], 0.8)

    def test_score_artifact_paths_are_target_specific(self):
        from scripts.train_score_forecast_candidate import score_artifact_dir

        first = score_artifact_dir(
            "regular_t20i_male", "post_toss", "first_innings_runs"
        )
        second = score_artifact_dir(
            "regular_t20i_male", "post_toss", "second_innings_runs"
        )
        self.assertNotEqual(first, second)
        self.assertEqual(first.name, "first_innings_runs")
        self.assertEqual(second.name, "second_innings_runs")

    def test_score_split_is_strictly_chronological(self):
        frame = pd.DataFrame({
            "_parsed_date": pd.date_range("2020-01-01", periods=100, freq="D"),
            "match_id": [str(i) for i in range(100)],
        })
        train, validation, test, _, _ = chronological_regression_split(frame)
        self.assertLess(train["_parsed_date"].max(), validation["_parsed_date"].min())
        self.assertLess(validation["_parsed_date"].max(), test["_parsed_date"].min())
        self.assertEqual(len(train) + len(validation) + len(test), 100)


if __name__ == "__main__":
    unittest.main()
