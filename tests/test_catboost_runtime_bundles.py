import unittest
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

ROOT = Path("artifacts/candidates/production-style-catboost")

class TestCatBoostRuntimeBundles(unittest.TestCase):
    def test_pre_and_post_toss_bundles_load_and_predict(self):
        for stage in ("pre_toss", "post_toss"):
            path = ROOT / stage / "model_bundle.joblib"
            self.assertTrue(path.is_file(), f"missing {path}")
            bundle = joblib.load(path)
            self.assertEqual(bundle["artifact_type"], "isolated_cricket_match_winner_catboost_bundle")
            self.assertEqual(bundle["stage"], stage)
            cols = bundle["feature_columns"]
            cats = bundle["categorical_features"]
            self.assertTrue(cols)
            self.assertTrue(set(cats).issubset(cols))
            sample = pd.DataFrame([{c: ("__RUNTIME_TEST__" if c in cats else np.nan) for c in cols}])
            raw = bundle["model"].predict_proba(sample)[:, 1]
            calibrated = bundle["calibrator"].predict_proba(
                np.log(np.clip(raw, 1e-6, 1-1e-6) / (1-np.clip(raw, 1e-6, 1-1e-6))).reshape(-1, 1)
            )[:, 1]
            self.assertEqual(raw.shape, (1,))
            self.assertEqual(calibrated.shape, (1,))
            self.assertTrue(np.isfinite(raw).all())
            self.assertTrue(np.isfinite(calibrated).all())
            self.assertTrue(((raw >= 0) & (raw <= 1)).all())
            self.assertTrue(((calibrated >= 0) & (calibrated <= 1)).all())

if __name__ == "__main__":
    unittest.main()
