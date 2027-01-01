import unittest

import pandas as pd

from candidate_runtime import _raw_history, predict_checkpoint, predict_match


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
            "format_type": str(sample["format"]),
            "venue": str(sample["venue"]),
            "competition": clean(sample.get("competition")),
            "event_name": clean(sample.get("event_name")),
            "source_city": clean(sample.get("source_city"), ""),
            "match_date": match_date,
            "first_innings_batting_team": str(sample["team1"]),
        }

    def test_candidate_winner_and_first_innings_score_inference(self):
        payload = self._sample_payload("ODI", "male")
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
