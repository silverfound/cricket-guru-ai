import unittest

import pandas as pd

from scripts.train_finalized_candidate import (
    PRE_TOSS_FEATURES, POST_TOSS_FEATURES,
)
from scripts.train_score_forecast_candidate import (
    _feature_list, chronological_regression_split,
)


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
