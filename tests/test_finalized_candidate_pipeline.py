import unittest

import numpy as np
import pandas as pd

from scripts.build_team_pace_spin_history import build_team_pace_spin_history

from scripts.train_finalized_candidate import (
    PRE_TOSS_FEATURES,
    POST_TOSS_FEATURES,
    QUARANTINED_V4_HISTORY_FEATURES,
    HUNDRED_HISTORY_FEATURES,
    HUNDRED_REGULAR_ONLY_FIELDS,
    add_hundred_prior_history_features,
    add_strict_prior_scoring_history,
    add_strict_prior_bowling_history,
    elo_probability_from_diff,
    select_elo_blend_weight,
    add_strict_prior_team_history_features,
    chronological_split,
    exclude_unsupported_results,
    orient_to_first_batting_team,
    chronological_train_validation_test_split,
    feature_columns,
    feature_variants,
    iter_training_groups,
    prepare_matrix,
    prepare_holdout_matrix,
    validate_feature_schema,
    validate_match_identity,
)


class FinalizedCandidatePipelineTests(unittest.TestCase):
    def test_team_pace_spin_history_is_strictly_prior_and_scoped(self):
        matches = pd.DataFrame({
            "match_id": ["m1", "m2", "m3", "m4", "m5"],
            "date": ["2024-01-01 09:00", "2024-01-01 18:00", "2024-01-02 09:00", "2024-01-02 15:00", "2024-01-02 21:00"],
            "gender": ["male", "male", "male", "female", "male"],
            "format": ["T20", "T20", "T20", "T20", "ODI"],
            "team1": ["A", "B", "A", "A", "A"],
            "team2": ["B", "A", "C", "D", "E"],
        })
        batter = pd.DataFrame([
            {"match_id":"m1","gender":"male","format":"T20","scope":"REGULAR",
             "opposition_team":"B","opposition_bowling_style":"PACE",
             "balls_faced":10,"runs":20,"dismissals":1},
        ])
        bowler = pd.DataFrame([
            {"match_id":"m1","gender":"male","format":"T20","scope":"REGULAR",
             "opposition_team":"B","bowling_style":"PACE",
             "balls":12,"runs_conceded":18,"wickets":2},
        ])
        result = build_team_pace_spin_history(matches, batter, bowler, "REGULAR")
        by_id = result.set_index("match_id")
        # Same-day matches do not see one another's performance.
        self.assertEqual(by_id.loc["m2", "team2_bat_matches_vs_pace_before"], 0)
        # Next day, team A sees only its previous-day batting and bowling record.
        self.assertEqual(by_id.loc["m3", "team1_bat_matches_vs_pace_before"], 1)
        self.assertEqual(by_id.loc["m3", "team1_bat_sr_vs_pace_before"], 200.0)
        self.assertEqual(by_id.loc["m3", "team1_bat_avg_vs_pace_before"], 20.0)
        self.assertEqual(by_id.loc["m3", "team1_bowl_economy_vs_pace_before"], 9.0)
        self.assertEqual(by_id.loc["m3", "team1_bowl_avg_vs_pace_before"], 9.0)
        # Same team history cannot cross gender or format boundaries.
        self.assertEqual(by_id.loc["m4", "team1_bat_matches_vs_pace_before"], 0)
        self.assertEqual(by_id.loc["m5", "team1_bat_matches_vs_pace_before"], 0)

    def test_strict_prior_bowling_history_is_date_gender_and_format_scoped(self):
        frame = pd.DataFrame({
            "_parsed_date": pd.to_datetime([
                "2024-01-01 09:00", "2024-01-01 18:00",
                "2024-01-02 09:00", "2024-01-02 18:00", "2024-01-02 21:00",
            ]),
            "category": ["T20_LEAGUE", "T20_LEAGUE", "T20_LEAGUE", "T20_LEAGUE", "T20_LEAGUE"],
            "format": ["T20", "T20", "T20", "T20", "ODI"],
            "gender": ["male", "male", "male", "female", "male"],
            "team1": ["A", "B", "A", "A", "A"],
            "team2": ["B", "A", "C", "D", "E"],
            "team1_batted_first": [True, False, True, True, True],
            "first_innings_runs": [100, 90, 120, 110, 130],
            "first_innings_wickets": [5, 8, 6, 7, 5],
            "first_innings_balls": [120, 120, 120, 120, 300],
            "second_innings_runs": [95, 100, 115, 105, 125],
            "second_innings_wickets": [7, 6, 4, 6, 4],
            "second_innings_balls": [120, 120, 120, 120, 300],
            "balls_per_over": [6, 6, 6, 6, 6],
        })
        result = add_strict_prior_bowling_history(frame)
        by_date = result.reset_index(drop=True)
        # Same-day fixtures do not see each other's bowling results.
        self.assertEqual(by_date.loc[1, "team1_bowling_matches_strict_before"], 0)
        self.assertEqual(by_date.loc[1, "team2_bowling_matches_strict_before"], 0)
        # A sees both completed previous-day T20 league matches, not the
        # same-day women's or ODI fixtures.
        self.assertEqual(by_date.loc[2, "team1_bowling_matches_strict_before"], 2)
        self.assertAlmostEqual(by_date.loc[2, "team1_bowling_average_strict_before"], 15.0)
        self.assertAlmostEqual(by_date.loc[2, "team1_bowling_economy_strict_before"], 4.875)
        self.assertAlmostEqual(by_date.loc[2, "team1_bowling_strike_rate_strict_before"], 240 / 13)
        self.assertEqual(by_date.loc[3, "team1_bowling_matches_strict_before"], 0)
        self.assertEqual(by_date.loc[4, "team1_bowling_matches_strict_before"], 0)

    def test_dls_and_tied_super_over_results_are_excluded(self):
        frame = pd.DataFrame({
            "match_id": ["dls", "tie", "normal", "super"],
            "outcome_method": ["D/L", "", "", "Super Over"],
            "first_innings_runs": [100, 150, 140, 150],
            "second_innings_runs": [80, 150, 135, 150],
        })
        cleaned, report = exclude_unsupported_results(frame)
        self.assertEqual(cleaned["match_id"].tolist(), ["normal"])
        self.assertEqual(report["dls_or_revised_target"], 2)
        self.assertEqual(report["tied_main_innings"], 1)

    def test_score_training_orientation_swaps_team_features_without_leakage(self):
        frame = pd.DataFrame({
            "team1": ["A", "B"],
            "team2": ["B", "A"],
            "team1_batted_first": [False, True],
            "team1_strength_before": [0.4, 0.7],
            "team2_strength_before": [0.8, 0.3],
            "team1_prior_matches_before": [2, 5],
            "team2_prior_matches_before": [7, 1],
            "team1_bat_sr_vs_pace_before": [100.0, 130.0],
            "team2_bat_sr_vs_pace_before": [120.0, 110.0],
            "h2h_team1_win_pct_before": [0.25, 0.75],
            "team1_elo_before": [1400.0, 1600.0],
            "team2_elo_before": [1600.0, 1400.0],
            "elo_diff_before": [-200.0, 200.0],
            "h2h_team1_win_pct_5_strict_before": [0.25, 0.75],
            "toss_win_team1": [1, 0],
            "toss_bat_team1": [1, 0],
            "toss_winner_batted_first": [True, False],
        })
        result = orient_to_first_batting_team(frame)
        self.assertEqual(result.loc[0, "team1"], "B")
        self.assertEqual(result.loc[0, "team2"], "A")
        self.assertEqual(result.loc[0, "team1_strength_before"], 0.8)
        self.assertEqual(result.loc[0, "team1_prior_matches_before"], 7)
        self.assertEqual(result.loc[0, "team1_bat_sr_vs_pace_before"], 120.0)
        self.assertEqual(result.loc[0, "h2h_team1_win_pct_before"], 0.75)
        self.assertEqual(result.loc[0, "elo_diff_before"], 200.0)
        self.assertEqual(result.loc[0, "h2h_team1_win_pct_5_strict_before"], 0.75)
        self.assertEqual(result.loc[0, "toss_win_team1"], 0)
        self.assertTrue(result["team1_batted_first"].all())
        # A row that already had team1 batting first is not inverted.
        self.assertEqual(result.loc[1, "team1"], "B")
        self.assertEqual(result.loc[1, "h2h_team1_win_pct_before"], 0.75)
        self.assertEqual(result.loc[1, "elo_diff_before"], 200.0)
        self.assertEqual(result.loc[1, "h2h_team1_win_pct_5_strict_before"], 0.75)

    def test_score_training_orientation_supports_second_innings_batting_side(self):
        frame = pd.DataFrame({
            "team1": ["A", "B"],
            "team2": ["B", "A"],
            "team1_batted_first": [1.0, 0.0],
            "team1_strength_before": [0.4, 0.7],
            "team2_strength_before": [0.8, 0.3],
            "h2h_team1_win_pct_before": [0.25, 0.75],
            "team1_elo_before": [1400.0, 1600.0],
            "team2_elo_before": [1600.0, 1400.0],
            "elo_diff_before": [-200.0, 200.0],
            "h2h_team1_win_pct_5_strict_before": [0.25, 0.75],
            "toss_win_team1": [1, 0],
            "toss_bat_team1": [1, 0],
        })
        result = orient_to_first_batting_team(frame, target_innings=2)
        self.assertEqual(result.loc[0, "team1"], "B")
        self.assertEqual(result.loc[0, "team2"], "A")
        self.assertEqual(result.loc[0, "team1_strength_before"], 0.8)
        self.assertEqual(result.loc[0, "h2h_team1_win_pct_before"], 0.75)
        self.assertEqual(result.loc[0, "elo_diff_before"], 200.0)
        self.assertEqual(result.loc[0, "h2h_team1_win_pct_5_strict_before"], 0.75)
        self.assertFalse(result["team1_batted_first"].any())
        self.assertEqual(result.loc[1, "team1"], "B")
        self.assertEqual(result.loc[1, "h2h_team1_win_pct_before"], 0.75)
        self.assertEqual(result.loc[1, "elo_diff_before"], 200.0)
        self.assertEqual(result.loc[1, "h2h_team1_win_pct_5_strict_before"], 0.75)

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

        expected_pre = [
            c for c in PRE_TOSS_FEATURES
            if c not in QUARANTINED_V4_HISTORY_FEATURES
        ]
        self.assertEqual(pre, expected_pre)
        self.assertEqual(post, expected_pre + POST_TOSS_FEATURES)
        self.assertTrue(set(pre).isdisjoint(QUARANTINED_V4_HISTORY_FEATURES))
        self.assertNotIn("winner", pre)
        self.assertNotIn("winner", post)

    def test_history_led_variant_drops_high_cardinality_labels_but_keeps_ground_priors(self):
        columns = feature_columns(
            pd.DataFrame(columns=PRE_TOSS_FEATURES + POST_TOSS_FEATURES),
            post_toss=False,
            dataset="regular",
        )
        variants = feature_variants(columns)
        history = variants["history_without_team_venue_labels"]
        self.assertNotIn("team1", history)
        self.assertNotIn("team2", history)
        self.assertNotIn("venue", history)
        self.assertNotIn("competition", history)
        self.assertIn("team1_strength_before", history)
        self.assertIn("team1_venue_win_pct_strict_before", history)
        self.assertNotIn("team1_bat_first_avg_before", history)
        self.assertIn("team1_bowling_average_strict_before", history)
        self.assertIn("venue_first_innings_avg_strict_before", history)
        self.assertIn("venue_matches_strict_before", history)
        low = variants["history_low_cardinality"]
        self.assertNotIn("league_category", low)
        self.assertNotIn("event_category", low)
        self.assertIn("venue_first_innings_avg_strict_before", low)

    def test_regular_training_groups_include_gender_separated_pooled_candidates(self):
        frame = pd.DataFrame({
            "category": ["ODI", "T20I", "T20_LEAGUE", "ODI"],
            "gender": ["male", "male", "male", "female"],
            "format": ["ODI", "T20I", "T20", "ODI"],
            "match_id": ["1", "2", "3", "4"],
        })
        groups = list(iter_training_groups(frame, "regular"))
        labels = [label for label, _ in groups]
        self.assertIn("regular_pooled_male", labels)
        self.assertIn("regular_pooled_female", labels)
        male = dict(groups)["regular_pooled_male"]
        self.assertEqual(len(male), 3)
        self.assertEqual(set(male["gender"]), {"male"})
        self.assertEqual(set(male["format"]), {"ODI", "T20I", "T20"})

    def test_hundred_schema_requires_rebuilt_prior_history_fields(self):
        safe_pre = [
            c for c in PRE_TOSS_FEATURES
            if c not in QUARANTINED_V4_HISTORY_FEATURES
        ]
        expected = list(dict.fromkeys(safe_pre + HUNDRED_HISTORY_FEATURES))
        frame = pd.DataFrame(columns=expected + POST_TOSS_FEATURES)
        validate_feature_schema(frame, "hundred")
        self.assertEqual(feature_columns(frame, False, "hundred"), expected)
        self.assertIn("h2h_team1_win_pct_before", expected)
        self.assertIn("venue_matches_before", expected)
        incomplete = frame.drop(columns=["team1_prior_matches_before"])
        with self.assertRaisesRegex(ValueError, "schema incomplete"):
            validate_feature_schema(incomplete, "hundred")

    def test_hundred_history_is_strictly_prior_date_and_gender_scoped(self):
        raw = pd.DataFrame({
            "_parsed_date": pd.to_datetime([
                "2024-07-01 09:00", "2024-07-01 18:00", "2024-07-02 09:00", "2024-07-02 18:00"
            ]),
            "format": ["100BALL"] * 4,
            "gender": ["male", "female", "male", "female"],
            "team1": ["A", "A", "A", "A"],
            "team2": ["B", "B", "B", "B"],
            "venue": ["Ground X"] * 4,
            "winner": ["A", "B", "A", "B"],
        })
        result = add_hundred_prior_history_features(raw)
        for feature in HUNDRED_HISTORY_FEATURES:
            self.assertEqual(str(result[feature].dtype), "float64")
        # Same-day matches cannot use each other's results.
        self.assertEqual(result.loc[0, "team1_strength_before"], 0.5)
        self.assertEqual(result.loc[1, "team1_strength_before"], 0.5)
        # Next-day history is isolated by gender and correctly oriented to team1.
        self.assertEqual(result.loc[2, "team1_strength_before"], 1.0)
        self.assertEqual(result.loc[2, "h2h_team1_win_pct_before"], 1.0)
        self.assertEqual(result.loc[2, "h2h_matches_before"], 1)
        self.assertEqual(result.loc[2, "venue_matches_before"], 1)
        self.assertEqual(result.loc[3, "team1_strength_before"], 0.0)
        self.assertEqual(result.loc[3, "h2h_team1_win_pct_before"], 0.0)
        self.assertEqual(result.loc[3, "venue_matches_before"], 1)

    def test_strict_prior_scoring_history_excludes_same_day_and_builds_ground_backoff(self):
        raw = pd.DataFrame({
            "_parsed_date": pd.to_datetime([
                "2024-01-01 09:00", "2024-01-01 18:00", "2024-01-02 12:00"
            ]),
            "format": ["T20"] * 3,
            "gender": ["male"] * 3,
            "category": ["T20_LEAGUE"] * 3,
            "competition": ["League A"] * 3,
            "venue": ["Ground X"] * 3,
            "team1": ["A", "C", "A"],
            "team2": ["B", "D", "C"],
            "team1_batted_first": [True, True, False],
            "first_innings_runs": [160, 180, 170],
            "second_innings_runs": [140, 150, 155],
        })
        result = add_strict_prior_scoring_history(raw)
        # Both first-day matches see zero prior matches, not one another.
        self.assertEqual(result.loc[0, "venue_matches_strict_before"], 0.0)
        self.assertEqual(result.loc[1, "venue_matches_strict_before"], 0.0)
        self.assertTrue(pd.isna(result.loc[0, "venue_first_innings_avg_strict_before"]))
        self.assertTrue(pd.isna(result.loc[1, "venue_second_innings_avg_strict_before"]))
        # The next day sees both completed prior matches at the ground.
        self.assertEqual(result.loc[2, "venue_matches_strict_before"], 2.0)
        self.assertEqual(result.loc[2, "venue_first_innings_avg_strict_before"], 170.0)
        self.assertEqual(result.loc[2, "venue_second_innings_avg_strict_before"], 145.0)
        self.assertEqual(result.loc[2, "venue_first_innings_avg_backoff_strict_before"], 170.0)
        # Team batting-first/second averages are oriented by the actual batting order.
        self.assertEqual(result.loc[2, "team1_bat_first_avg_strict_before"], 160.0)
        self.assertEqual(result.loc[2, "team2_bat_first_avg_strict_before"], 180.0)
        self.assertTrue(pd.isna(result.loc[2, "team1_bat_second_avg_strict_before"]))

    def test_hundred_history_skips_incomplete_inference_row(self):
        raw = pd.DataFrame({
            "_parsed_date": pd.to_datetime([
                "2024-01-01", "2024-01-02"
            ]),
            "format": ["100BALL", "100BALL"],
            "gender": ["male", "male"],
            "team1": ["A", "A"],
            "team2": ["B", "B"],
            "venue": ["Ground X", "Ground X"],
            "winner": ["A", np.nan],
        })
        result = add_hundred_prior_history_features(raw)
        self.assertEqual(result.loc[1, "team1_strength_before"], 1.0)
        self.assertEqual(result.loc[1, "team2_strength_before"], 0.0)
        self.assertEqual(result.loc[1, "h2h_team1_win_pct_before"], 1.0)
        self.assertEqual(result.loc[1, "h2h_matches_before"], 1.0)
        self.assertEqual(result.loc[1, "venue_matches_before"], 1.0)

    def test_hundred_training_groups_have_stable_gender_names(self):
        frame = pd.DataFrame({
            "gender": ["male", "female", "male", "female"],
            "category": ["THE_HUNDRED"] * 4,
        })
        groups = list(iter_training_groups(frame, "hundred"))
        self.assertEqual(
            [name for name, _ in groups],
            ["hundred_female", "hundred_male"],
        )
        self.assertEqual([len(group) for _, group in groups], [2, 2])

    def test_strict_team_form_h2h_venue_and_elo_use_prior_dates_only(self):
        raw = pd.DataFrame({
            "_parsed_date": pd.to_datetime([
                "2024-01-01", "2024-01-01", "2024-01-02"
            ]),
            "category": ["T20_LEAGUE"] * 3,
            "format": ["T20"] * 3,
            "gender": ["male"] * 3,
            "team1": ["A", "A", "A"],
            "team2": ["B", "C", "B"],
            "winner": ["A", "A", "B"],
            "venue": ["Ground X", "Ground Y", "Ground X"],
            "competition": ["League A"] * 3,
            "team1_batted_first": [True, True, False],
            "first_innings_runs": [160, 150, 170],
            "second_innings_runs": [140, 145, 155],
        })
        result = add_strict_prior_team_history_features(raw)

        # The second fixture on Jan 1 cannot see the first Jan 1 fixture.
        self.assertTrue(pd.isna(result.loc[1, "team1_recent_win_pct_5_strict_before"]))
        self.assertEqual(result.loc[1, "team1_elo_before"], 1500.0)
        self.assertEqual(result.loc[1, "h2h_matches_5_strict_before"], 0.0)
        self.assertEqual(result.loc[1, "team1_strength_before"], 0.5)
        self.assertEqual(result.loc[1, "team1_recent_form_5_before"], 0.5)
        self.assertEqual(result.loc[1, "h2h_team1_win_pct_before"], 0.5)
        self.assertEqual(result.loc[1, "h2h_matches_before"], 0.0)
        self.assertEqual(result.loc[1, "team1_prior_matches_before"], 0.0)

        # Jan 2 sees both prior wins for A, but only one prior head-to-head vs B.
        self.assertEqual(result.loc[2, "team1_recent_win_pct_5_strict_before"], 1.0)
        self.assertEqual(result.loc[2, "team1_strength_before"], 1.0)
        self.assertEqual(result.loc[2, "team2_strength_before"], 0.0)
        self.assertEqual(result.loc[2, "team1_recent_form_5_before"], 1.0)
        self.assertEqual(result.loc[2, "h2h_team1_win_pct_before"], 1.0)
        self.assertEqual(result.loc[2, "h2h_matches_before"], 1.0)
        self.assertEqual(result.loc[2, "venue_matches_before"], 1.0)
        self.assertEqual(result.loc[2, "team1_prior_matches_before"], 2.0)
        self.assertEqual(result.loc[2, "team2_prior_matches_before"], 1.0)
        self.assertEqual(result.loc[2, "team1_win_pct_3m_strict_before"], 1.0)
        self.assertEqual(result.loc[2, "team1_matches_3m_strict_before"], 2.0)
        self.assertEqual(result.loc[2, "team1_venue_win_pct_strict_before"], 1.0)
        self.assertEqual(result.loc[2, "team1_venue_matches_strict_before"], 1.0)
        self.assertEqual(result.loc[2, "team1_competition_win_pct_strict_before"], 1.0)
        self.assertEqual(result.loc[2, "team1_runs_for_avg_5_strict_before"], 155.0)
        self.assertEqual(result.loc[2, "team1_bat_first_win_pct_strict_before"], 1.0)
        self.assertEqual(result.loc[2, "h2h_team1_win_pct_5_strict_before"], 1.0)
        self.assertEqual(result.loc[2, "h2h_matches_5_strict_before"], 1.0)
        self.assertGreater(result.loc[2, "team1_elo_before"], 1500.0)
        self.assertLess(result.loc[2, "team2_elo_before"], 1500.0)


    def test_regular_schema_requires_all_audited_features(self):
        frame = pd.DataFrame(columns=PRE_TOSS_FEATURES + POST_TOSS_FEATURES)
        validate_feature_schema(frame, "regular")
        incomplete = frame.drop(columns=[PRE_TOSS_FEATURES[-1]])
        with self.assertRaisesRegex(ValueError, "schema incomplete"):
            validate_feature_schema(incomplete, "regular")

    def test_chronological_split_keeps_same_date_together(self):
        frame = pd.DataFrame({
            "_parsed_date": pd.to_datetime([
                "2022-01-01 09:00", "2022-01-01 18:00", "2022-01-02 09:00",
                "2022-01-03 09:00", "2022-01-03 18:00",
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
        self.assertIn('final_params["n_estimators"] = max(1, best_iteration)', source)
        self.assertIn("**final_params", source)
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


    def test_strict_prior_elo_probability_is_neutral_and_rating_monotonic(self):
        probabilities = elo_probability_from_diff(pd.Series([0.0, 400.0, -400.0]))
        self.assertAlmostEqual(probabilities[0], 0.5, places=8)
        self.assertGreater(probabilities[1], 0.9)
        self.assertLess(probabilities[2], 0.1)

    def test_elo_blend_weight_is_selected_from_validation_only(self):
        y = [1, 1, 0, 0]
        elo = [0.9, 0.8, 0.2, 0.1]
        bad_model = [0.1, 0.2, 0.8, 0.9]
        good_model = [0.95, 0.9, 0.1, 0.05]
        elo_weight, _ = select_elo_blend_weight(y, bad_model, elo)
        model_weight, _ = select_elo_blend_weight(y, good_model, elo)
        self.assertEqual(elo_weight, 0.0)
        self.assertEqual(model_weight, 1.0)


if __name__ == "__main__":
    unittest.main()
