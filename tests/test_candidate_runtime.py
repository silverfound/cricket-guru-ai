import unittest

import pandas as pd

from candidate_runtime import _raw_history, _resolve_historical_venue, predict_checkpoint, predict_match


class CandidateRuntimeTests(unittest.TestCase):
    @staticmethod
    def _sample_payload(category, gender):
        history = _raw_history("hundred" if category == "THE_HUNDRED" else "regular")
        rows = history.loc[
            history["category"].astype(str).eq(category)
            & history["gender"].astype(str).str.lower().eq(gender)
        ]
        if rows.empty:
            raise AssertionError(f"No audited sample rows for {category}/{gender}.")
        sample = rows.iloc[-1]
        max_date = pd.to_datetime(rows["date"], errors="coerce").max()
        match_date = (max_date + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        def clean(value, default="UNMAPPED"):
            return default if pd.isna(value) or not str(value).strip() else str(value).strip()

        return {
            "team1": str(sample["team1"]),
            "team2": str(sample["team2"]),
            "category": category,
            "gender": gender,
            "format_type": {"ODI": "ODI", "T20I": "T20I", "T20_LEAGUE": "T20", "THE_HUNDRED": "100BALL"}[category],
            "venue": str(sample["venue"]),
            "competition": clean(sample.get("competition")),
            "event_name": clean(sample.get("event_name")),
            "source_city": clean(sample.get("source_city"), ""),
            "match_date": match_date,
            "first_innings_batting_team": str(sample["team1"]),
        }

    def test_ground_city_suffix_resolves_only_to_a_known_historical_ground(self):
        history = pd.DataFrame({
            "venue": ["Trent Bridge", "Lord's", "Lord's"],
            "source_city": ["Nottingham", "London", "St John's"],
        })
        self.assertEqual(
            _resolve_historical_venue(history, "Trent Bridge, Nottingham", "Nottingham"),
            "Trent Bridge",
        )
        self.assertEqual(
            _resolve_historical_venue(history, "Lord's, London", "London"),
            "Lord's",
        )
        self.assertEqual(
            _resolve_historical_venue(history, "Unknown Ground, City", "City"),
            "Unknown Ground, City",
        )
        self.assertEqual(
            _resolve_historical_venue(history, "Lord's, Unknown City", "Unknown City"),
            "Lord's, Unknown City",
        )

    def test_candidate_winner_and_first_innings_score_inference(self):
        payload = self._sample_payload("T20_LEAGUE", "male")
        result = predict_match(payload)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["winner_pre_toss"]["available"])
        self.assertTrue(result["first_innings_score"]["available"])
        self.assertGreaterEqual(result["winner_pre_toss"]["team1_win_probability_pct"], 0)
        self.assertLessEqual(result["winner_pre_toss"]["team1_win_probability_pct"], 100)
        self.assertGreater(result["first_innings_score"]["projected_total"], 0)

    def test_manual_checkpoint_inference(self):
        payload = self._sample_payload("T20_LEAGUE", "male")
        payload.update({
            "innings": 1,
            "batting_team": payload["team1"],
            "bowling_team": payload["team2"],
            "checkpoint_balls": 36,
            "score": 48,
            "wickets": 2,
        })
        result = predict_checkpoint(payload)
        self.assertTrue(result["available"])
        self.assertGreaterEqual(result["future_runs"], 0)
        self.assertGreaterEqual(result["future_wickets"], 0)
        self.assertEqual(result["projected_innings_total"], round(48 + result["future_runs"], 1))

    def test_winner_runtime_loads_for_every_supported_format_and_gender(self):
        for category in ("ODI", "T20I", "T20_LEAGUE", "THE_HUNDRED"):
            for gender in ("male", "female"):
                with self.subTest(category=category, gender=gender):
                    payload = self._sample_payload(category, gender)
                    result = predict_match(payload)
                    self.assertEqual(result["status"], "ok")
                    self.assertIn("winner_pre_toss", result)
                    self.assertIn("first_innings_score", result)

    def test_checkpoint_runtime_loads_for_every_supported_format_and_gender(self):
        for category in ("ODI", "T20I", "T20_LEAGUE", "THE_HUNDRED"):
            checkpoint = 60 if category == "ODI" else 25 if category == "THE_HUNDRED" else 36
            for gender in ("male", "female"):
                with self.subTest(category=category, gender=gender):
                    payload = self._sample_payload(category, gender)
                    payload.update({
                        "innings": 1, "batting_team": payload["team1"],
                        "bowling_team": payload["team2"], "checkpoint_balls": checkpoint,
                        "score": 50, "wickets": 2,
                    })
                    result = predict_checkpoint(payload)
                    self.assertTrue(result["available"])
                    self.assertIn("win_probability_available", result)
                    self.assertGreaterEqual(result["future_runs"], 0)

    def test_checkpoint_can_withhold_unreliable_win_probability(self):
        payload = self._sample_payload("THE_HUNDRED", "male")
        payload.update({
            "innings": 1, "batting_team": payload["team1"],
            "bowling_team": payload["team2"], "checkpoint_balls": 25,
            "score": 35, "wickets": 2,
        })
        result = predict_checkpoint(payload)
        self.assertTrue(result["available"])
        self.assertFalse(result["win_probability_available"])
        self.assertIsNone(result["batting_team_win_probability_pct"])
        self.assertGreaterEqual(result["future_runs"], 0)

    def test_score_forecast_abstains_when_it_does_not_beat_holdout_baseline(self):
        payload = self._sample_payload("THE_HUNDRED", "female")
        result = predict_match(payload)
        self.assertFalse(result["first_innings_score"]["available"])
        self.assertIsNone(result["first_innings_score"]["projected_total"])

    def test_winner_model_abstains_when_elo_is_better(self):
        payload = self._sample_payload("ODI", "male")
        result = predict_match(payload)
        self.assertFalse(result["winner_pre_toss"]["available"])
        self.assertIsNone(result["winner_pre_toss"]["team1_win_probability_pct"])
        self.assertIsNotNone(result["winner_pre_toss"]["elo_team1_probability_pct"])

    def test_score_forecast_abstains_when_venue_baseline_is_better(self):
        payload = self._sample_payload("THE_HUNDRED", "male")
        result = predict_match(payload)
        self.assertFalse(result["first_innings_score"]["available"])
        self.assertIsNone(result["first_innings_score"]["projected_total"])

    def test_dls_and_super_over_matches_are_rejected(self):
        for status in ("DLS method applied", "Super Over"):
            payload = self._sample_payload("ODI", "male")
            payload["status"] = status
            with self.subTest(status=status):
                with self.assertRaisesRegex(ValueError, "DLS/revised-target"):
                    predict_match(payload)

    def test_dls_and_super_over_states_are_rejected(self):
        payload = self._sample_payload("ODI", "male")
        payload["status"] = "DLS revised target"
        with self.assertRaisesRegex(ValueError, "DLS/revised-target"):
            predict_match(payload)
        payload["status"] = ""
        payload["state"] = "Match tied - Super Over"
        with self.assertRaisesRegex(ValueError, "DLS/revised-target"):
            predict_checkpoint({
                **payload, "innings": 1, "batting_team": payload["team1"],
                "bowling_team": payload["team2"], "checkpoint_balls": 60,
                "score": 55, "wickets": 2,
            })

    def test_missing_ground_is_rejected(self):
        payload = self._sample_payload("ODI", "male")
        payload["venue"] = ""
        with self.assertRaises(ValueError):
            predict_match(payload)

    def test_ten_over_format_is_not_defaulted_to_t20(self):
        payload = self._sample_payload("T20_LEAGUE", "male")
        payload["format_type"] = "T10"
        with self.assertRaises(ValueError):
            predict_match(payload)


if __name__ == "__main__":
    unittest.main()
