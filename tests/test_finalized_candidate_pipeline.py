import unittest

import pandas as pd

from scripts.train_finalized_candidate import (
    PRE_TOSS_FEATURES,
    POST_TOSS_FEATURES,
    chronological_split,
    feature_columns,
    prepare_matrix,
)


class FinalizedCandidatePipelineTests(unittest.TestCase):
    def test_feature_groups_are_separate_and_safe(self):
        columns = PRE_TOSS_FEATURES + POST_TOSS_FEATURES + ["winner"]
        frame = pd.DataFrame(columns=columns)
        pre = feature_columns(frame, post_toss=False)
        post = feature_columns(frame, post_toss=True)

        self.assertEqual(pre, PRE_TOSS_FEATURES)
        self.assertEqual(post, PRE_TOSS_FEATURES + POST_TOSS_FEATURES)
        self.assertNotIn("winner", pre)
        self.assertNotIn("winner", post)

    def test_hundred_uses_available_pre_toss_features_only(self):
        frame = pd.DataFrame(columns=PRE_TOSS_FEATURES[0:8] + POST_TOSS_FEATURES)
        selected = feature_columns(frame, post_toss=False)
        self.assertEqual(selected, PRE_TOSS_FEATURES[0:8])

    def test_chronological_split_keeps_same_date_together(self):
        frame = pd.DataFrame({
            "_parsed_date": pd.to_datetime([
                "2022-01-01", "2022-01-01", "2022-01-02",
                "2022-01-03", "2022-01-03",
            ]),
            "match_id": ["a", "b", "c", "d", "e"],
        })
        train, test, cutoff = chronological_split(frame, 0.60)
        self.assertEqual(str(cutoff.date()), "2022-01-03")
        self.assertEqual(len(train), 3)
        self.assertEqual(len(test), 2)
        self.assertLess(train["_parsed_date"].max(), test["_parsed_date"].min())

    def test_unseen_test_categories_become_missing(self):
        train = pd.DataFrame({
            "team1": ["India", "Australia"],
            "venue": ["Ground A", "Ground B"],
            "venue_matches_before": [5, 8],
        })
        test = pd.DataFrame({
            "team1": ["New Team"],
            "venue": ["New Ground"],
            "venue_matches_before": [2],
        })
        x_train, x_test, cat_cols = prepare_matrix(
            train, test, ["team1", "venue", "venue_matches_before"]
        )
        self.assertEqual(cat_cols, ["team1", "venue"])
        self.assertTrue(pd.isna(x_test.loc[0, "team1"]))
        self.assertTrue(pd.isna(x_test.loc[0, "venue"]))
        self.assertEqual(x_test.loc[0, "venue_matches_before"], 2)


if __name__ == "__main__":
    unittest.main()
