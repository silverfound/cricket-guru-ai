import unittest

import pandas as pd

from scripts.train_finalized_candidate import (
    PRE_TOSS_FEATURES,
    POST_TOSS_FEATURES,
    HUNDRED_REGULAR_ONLY_FIELDS,
    chronological_split,
    chronological_train_validation_test_split,
    feature_columns,
    prepare_matrix,
    prepare_holdout_matrix,
    validate_feature_schema,
    validate_match_identity,
)


class FinalizedCandidatePipelineTests(unittest.TestCase):
    def test_match_identity_rejects_missing_format_gender_or_ground(self):
        valid = pd.DataFrame({
            "team1": ["India"], "team2": ["Australia"],
            "format": ["ODI"], "gender": ["male"], "venue": ["Ground X"],
        })
        validate_match_identity(valid, "regular")
        for field in ("format", "gender", "venue"):
            invalid = valid.copy()
            invalid.loc[0, field] = None
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, f"{field} identity"):
                    validate_match_identity(invalid, "regular")

    def test_explicit_unknown_ground_label_is_preserved(self):
        frame = pd.DataFrame({
            "team1": ["India"], "team2": ["Australia"],
            "format": ["T20I"], "gender": ["male"], "venue": ["Unknown"],
        })
        validate_match_identity(frame, "regular")

    def test_feature_groups_are_separate_and_safe(self):
        columns = PRE_TOSS_FEATURES + POST_TOSS_FEATURES + ["winner"]
        frame = pd.DataFrame(columns=columns)
        pre = feature_columns(frame, post_toss=False)
        post = feature_columns(frame, post_toss=True)

        self.assertEqual(pre, PRE_TOSS_FEATURES)
        self.assertEqual(post, PRE_TOSS_FEATURES + POST_TOSS_FEATURES)
        self.assertNotIn("winner", pre)
        self.assertNotIn("winner", post)

    def test_hundred_schema_excludes_only_seven_regular_history_fields(self):
        expected = [c for c in PRE_TOSS_FEATURES if c not in HUNDRED_REGULAR_ONLY_FIELDS]
        frame = pd.DataFrame(columns=expected + POST_TOSS_FEATURES)
        validate_feature_schema(frame, "hundred")
        self.assertEqual(feature_columns(frame, False), expected)

    def test_regular_schema_requires_all_audited_features(self):
        frame = pd.DataFrame(columns=PRE_TOSS_FEATURES + POST_TOSS_FEATURES)
        validate_feature_schema(frame, "regular")
        incomplete = frame.drop(columns=[PRE_TOSS_FEATURES[-1]])
        with self.assertRaisesRegex(ValueError, "schema incomplete"):
            validate_feature_schema(incomplete, "regular")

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

    def test_train_validation_test_are_chronological_and_disjoint(self):
        dates = pd.date_range("2020-01-01", periods=100, freq="D")
        frame = pd.DataFrame({
            "_parsed_date": dates,
            "match_id": [str(i) for i in range(100)],
            "target_team1_won": [i % 2 for i in range(100)],
        })
        train, validation, test, _, _ = chronological_train_validation_test_split(frame)
        self.assertEqual(len(train) + len(validation) + len(test), 100)
        self.assertLess(train["_parsed_date"].max(), validation["_parsed_date"].min())
        self.assertLess(validation["_parsed_date"].max(), test["_parsed_date"].min())

    def test_final_refit_uses_exact_validation_best_iteration_not_minimum_50(self):
        from scripts.train_finalized_candidate import evaluate_and_save
        import inspect
        source = inspect.getsource(evaluate_and_save)
        self.assertIn("n_estimators=max(1, best_iteration)", source)
        self.assertNotIn("max(50, best_iteration)", source)

    def test_holdout_matrix_returns_holdout_rows_not_training_rows(self):
        train = pd.DataFrame({"team1": ["India", "Australia"], "score": [1, 2]})
        holdout = pd.DataFrame({"team1": ["New Team", "Pakistan", "England"], "score": [3, 4, 5]})
        x_holdout = prepare_holdout_matrix(train, holdout, ["team1", "score"])
        self.assertEqual(len(x_holdout), len(holdout))
        self.assertEqual(x_holdout["score"].tolist(), [3, 4, 5])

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
