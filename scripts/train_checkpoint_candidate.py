"""Train isolated checkpoint win-probability and remaining-runs candidates.

Hundred checkpoint rows are already finalized in data/finalized/. Regular ODI,
T20I and league checkpoint rows can be added at
data/finalized/regular_checkpoint_states_final.csv after a one-time Cricsheet
state extraction. All splits are date-based and keep every row from a match date
in one partition. Outputs never touch production models/.
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.train_finalized_candidate import (
    chronological_split, recency_weight, load_and_validate, feature_columns,
    orient_to_first_batting_team, CATEGORICAL_FEATURES,
)

HUNDRED_PATH = Path("data/finalized/hundred_checkpoint_states_final.csv")
REGULAR_PATH = Path("data/finalized/regular_checkpoint_states_final.csv")
OUTPUT_ROOT = Path("artifacts/candidates/checkpoint-models")
REGULAR_MATCH_READY = Path("data/model_ready/regular/match_winner_model_ready_v4.csv")
HUNDRED_MATCH_READY = Path("data/model_ready/hundred/hundred_match_model_ready_v2.csv")

BASE_CATEGORICAL = [
    "format", "gender", "venue", "competition", "event_name",
    "batting_team", "bowling_team",
]
BASE_NUMERIC = [
    "innings", "checkpoint_balls", "score", "wickets", "balls_remaining",
    "run_rate", "target", "runs_to_target",
]
CONTEXT_CATEGORICAL = ["category", "event_category", "league_category", "source_city", "toss_decision"]
HIGH_CARDINALITY_CONTEXT = {
    "venue", "competition", "event_name", "batting_team", "bowling_team", "source_city",
}
CATEGORICAL = BASE_CATEGORICAL + CONTEXT_CATEGORICAL
NUMERIC = BASE_NUMERIC
FORBIDDEN = {
    "match_id", "date", "winner", "batting_team_won",
    "innings_final_score", "innings_final_wickets", "future_runs", "future_wickets",
    "runs_to_target_actual", "outcome_method",
}


def prepare_checkpoint_matrix(train, other, features=None):
    features = list(features or (CATEGORICAL + NUMERIC))
    candidate_cats = [
        c for c in features
        if c in CATEGORICAL and c in train.columns and c in other.columns
        and train[c].notna().any()
    ]
    candidate_nums = [
        c for c in features
        if c not in CATEGORICAL and c in train.columns and c in other.columns
        and train[c].notna().any()
    ]
    selected = candidate_cats + candidate_nums
    x_train = train[selected].copy()
    x_other = other[selected].copy()
    cat_cols = list(candidate_cats)
    for col in cat_cols:
        categories = pd.Index(x_train[col].dropna().astype(str).unique())
        train_values = x_train[col].astype("string")
        other_values = x_other[col].astype("string")
        x_train[col] = pd.Categorical(train_values, categories=categories)
        x_other[col] = pd.Categorical(
            other_values.where(other_values.isin(categories), pd.NA),
            categories=categories,
        )
    for col in candidate_nums:
        x_train[col] = pd.to_numeric(x_train[col], errors="coerce")
        x_other[col] = pd.to_numeric(x_other[col], errors="coerce")
    return x_train, x_other, cat_cols


def _normalize_match_id(value):
    text = str(value).strip()
    return text[:-2] if text.endswith(".0") else text


def attach_match_context_features(states, dataset):
    """Attach audited pre-match histories oriented to the batting side per innings."""
    match_path = HUNDRED_MATCH_READY if dataset == "hundred" else REGULAR_MATCH_READY
    matches = load_and_validate(match_path, dataset).copy()
    matches["match_id"] = matches["match_id"].map(_normalize_match_id)
    if matches["match_id"].duplicated().any():
        raise ValueError(f"{dataset}: match-ready context has duplicate match_id values.")

    safe_columns = feature_columns(matches, post_toss=True, dataset=dataset)
    excluded = {
        "format", "gender", "competition", "event_name", "venue",
        "team1", "team2", "winner", "match_id", "date",
    }
    context_columns = [c for c in safe_columns if c not in excluded]
    context_columns = [
        c for c in context_columns
        if c in CONTEXT_CATEGORICAL or c not in CATEGORICAL_FEATURES
    ]

    context_frames = []
    for innings_number in (1, 2):
        oriented = orient_to_first_batting_team(matches, target_innings=innings_number)
        oriented["innings"] = innings_number
        oriented["match_id"] = oriented["match_id"].map(_normalize_match_id)
        oriented["__batting_context"] = oriented["team1"].astype(str)
        oriented["__bowling_context"] = oriented["team2"].astype(str)
        keep = ["match_id", "innings", "__batting_context", "__bowling_context"] + context_columns
        context_frames.append(oriented[keep])
    context = pd.concat(context_frames, ignore_index=True)
    if context.duplicated(["match_id", "innings"]).any():
        raise ValueError(f"{dataset}: duplicate match/innings context rows.")

    out = states.copy()
    out["match_id"] = out["match_id"].map(_normalize_match_id)
    out = out.merge(context, on=["match_id", "innings"], how="left", validate="many_to_one")
    missing_context = out["__batting_context"].isna()
    missing_matches = int(out.loc[missing_context, "match_id"].nunique())
    total_matches = int(out["match_id"].nunique())
    if total_matches and missing_matches / total_matches > 0.02:
        raise ValueError(
            f"{dataset}: match-context coverage too low; "
            f"missing_matches={missing_matches}/{total_matches}"
        )
    for state_col, context_col in (
        ("batting_team", "__batting_context"),
        ("bowling_team", "__bowling_context"),
    ):
        left = out[state_col].astype("string").str.strip().str.casefold()
        right = out[context_col].astype("string").str.strip().str.casefold()
        mismatch = (~missing_context) & left.ne(right)
        if mismatch.any():
            sample = out.loc[mismatch, ["match_id", state_col, context_col]].head(5).to_dict("records")
            raise ValueError(f"{dataset}: checkpoint batting identity mismatch: {sample}")

    out = out.drop(columns=["__batting_context", "__bowling_context"])
    model_features = list(dict.fromkeys(BASE_CATEGORICAL + BASE_NUMERIC + context_columns))
    model_features = [
        c for c in model_features if c in out.columns and out[c].notna().any()
    ]
    report = {
        "context_features": context_columns,
        "context_missing_matches": missing_matches,
        "context_total_matches": total_matches,
        "context_coverage": float((total_matches - missing_matches) / total_matches) if total_matches else 0.0,
    }
    return out, model_features, report


def load_checkpoint_states(path, expected_format=None):
    if not path.is_file():
        raise FileNotFoundError(f"Checkpoint-state dataset missing: {path}")
    df = pd.read_csv(path)
    if expected_format == "THE_HUNDRED" and "format" not in df.columns:
        df["format"] = "THE_HUNDRED"
    required = {
        "match_id", "date", "format", "gender", "venue", "competition", "event_name",
        "innings", "batting_team", "bowling_team", "checkpoint_balls",
        "score", "wickets", "balls_remaining", "run_rate",
        "batting_team_won", "future_runs", "future_wickets",
    }
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"{path}: missing checkpoint columns: {missing}")
    if df.columns.duplicated().any():
        raise ValueError(f"{path}: duplicate columns.")
    df = df.copy()
    df["_parsed_date"] = pd.to_datetime(df["date"], errors="coerce")
    if df["_parsed_date"].isna().any():
        raise ValueError(f"{path}: invalid checkpoint dates.")
    if df[["match_id", "gender", "venue", "competition", "event_name", "batting_team", "bowling_team"]].isna().any().any():
        raise ValueError(f"{path}: missing match identity.")
    if df["match_id"].astype("string").str.strip().eq("").any():
        raise ValueError(f"{path}: blank match_id.")
    if df.groupby("match_id")["_parsed_date"].nunique().gt(1).any():
        raise ValueError(f"{path}: one match_id has multiple dates.")
    for col in ["innings", "checkpoint_balls", "score", "wickets", "balls_remaining",
                "run_rate", "target", "runs_to_target", "future_runs", "future_wickets"]:
        if col not in df.columns:
            df[col] = np.nan
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["batting_team_won"] = (
        df["batting_team_won"].astype(str).str.strip().str.lower()
        .map({"true": 1, "false": 0, "1": 1, "0": 0})
    )
    if df["batting_team_won"].isna().any():
        raise ValueError(f"{path}: invalid batting_team_won labels.")
    if df["innings"].isna().any() or not df["innings"].isin([1, 2]).all():
        raise ValueError(f"{path}: innings must be 1 or 2.")
    if df[["future_runs", "future_wickets"]].isna().any().any():
        raise ValueError(f"{path}: future-run/wicket targets are missing.")
    if (df[["future_runs", "future_wickets"]] < 0).any().any():
        raise ValueError(f"{path}: future-run/wicket targets cannot be negative.")
    if df.duplicated(["match_id", "innings", "checkpoint_balls"]).any():
        raise ValueError(f"{path}: duplicate match/innings/checkpoint rows.")
    if (df["checkpoint_balls"] <= 0).any():
        raise ValueError(f"{path}: checkpoint_balls must be positive.")
    return df.sort_values(["_parsed_date", "match_id", "innings", "checkpoint_balls"]).reset_index(drop=True)


def _match_id_key(value):
    key = str(value).strip()
    return key[:-2] if key.endswith(".0") and key[:-2].isdigit() else key


def _team_key(value):
    return " ".join(str(value).strip().casefold().split())


def _numeric_or_nan(value):
    return pd.to_numeric(value, errors="coerce")


def _bool_or_nan(value):
    if pd.isna(value):
        return np.nan
    return 1.0 if str(value).strip().lower() in {"true", "1", "yes", "y"} else 0.0


def orient_checkpoint_context(states, matches, selected_features, categorical_features):
    """Attach strictly-prior match context, oriented to the batting/bowling sides."""
    identity = {"match_id", "date", "format", "gender", "venue", "competition", "event_name", "team1", "team2"}
    selected = list(selected_features)
    selected_set = set(selected)
    context_cats = []
    context_nums = []

    for feature in selected:
        if feature in identity:
            continue
        if feature == "team1_batted_first":
            context_nums.append("batting_batted_first")
        elif feature == "toss_win_team1":
            context_nums.append("batting_won_toss")
        elif feature == "toss_bat_team1":
            context_nums.append("batting_chose_to_bat")
        elif feature == "h2h_team1_win_pct_before":
            context_nums.append("batting_h2h_win_pct_before")
        elif feature.startswith("team1_") and feature != "team1_batted_first":
            partner = "team2_" + feature[len("team1_"):]
            if partner in selected_set:
                suffix = feature[len("team1_"):]
                context_nums.extend([f"batting_{suffix}", f"bowling_{suffix}"])
        elif feature.startswith("team2_"):
            continue
        elif feature in categorical_features:
            context_cats.append(feature)
        else:
            context_nums.append(feature)

    context_cats = list(dict.fromkeys(context_cats))
    context_nums = list(dict.fromkeys(context_nums))
    context_columns = context_cats + context_nums

    match_frame = matches.copy()
    match_frame["_context_match_id"] = match_frame["match_id"].map(_match_id_key)
    if match_frame["_context_match_id"].duplicated().any():
        raise ValueError("Match context contains duplicate match_id values.")
    match_lookup = match_frame.set_index("_context_match_id", drop=False)
    context_rows = []
    missing_ids = set()

    for _, state in states.iterrows():
        match_key = _match_id_key(state["match_id"])
        if match_key not in match_lookup.index:
            missing_ids.add(match_key)
            context_rows.append({column: np.nan for column in context_columns})
            continue

        match = match_lookup.loc[match_key]
        team1_key = _team_key(match["team1"])
        team2_key = _team_key(match["team2"])
        batting_key = _team_key(state["batting_team"])
        bowling_key = _team_key(state["bowling_team"])
        if batting_key == team1_key and bowling_key == team2_key:
            batting_is_team1 = True
        elif batting_key == team2_key and bowling_key == team1_key:
            batting_is_team1 = False
        else:
            raise ValueError(
                f"Checkpoint team identity mismatch for match {match_key}: "
                f"batting/bowling={state['batting_team']}/{state['bowling_team']} "
                f"match={match['team1']}/{match['team2']}."
            )

        context = {}
        for feature in selected:
            if feature in identity:
                continue
            if feature == "team1_batted_first":
                value = _bool_or_nan(match.get(feature))
                context["batting_batted_first"] = (
                    value if batting_is_team1 or pd.isna(value) else 1.0 - value
                )
            elif feature == "toss_win_team1":
                value = _numeric_or_nan(match.get(feature))
                context["batting_won_toss"] = (
                    value if batting_is_team1 or pd.isna(value) else 1.0 - value
                )
            elif feature == "toss_bat_team1":
                value = _numeric_or_nan(match.get(feature))
                context["batting_chose_to_bat"] = (
                    value if batting_is_team1 or pd.isna(value) else 1.0 - value
                )
            elif feature == "h2h_team1_win_pct_before":
                value = _numeric_or_nan(match.get(feature))
                context["batting_h2h_win_pct_before"] = (
                    value if batting_is_team1 or pd.isna(value) else 1.0 - value
                )
            elif feature.startswith("team1_") and feature != "team1_batted_first":
                partner = "team2_" + feature[len("team1_"):]
                if partner in selected_set:
                    suffix = feature[len("team1_"):]
                    first_value = match.get(feature, np.nan)
                    second_value = match.get(partner, np.nan)
                    context[f"batting_{suffix}"] = first_value if batting_is_team1 else second_value
                    context[f"bowling_{suffix}"] = second_value if batting_is_team1 else first_value
            elif feature.startswith("team2_"):
                continue
            else:
                context[feature] = match.get(feature, np.nan)
        context_rows.append(context)

    total_matches = int(states["match_id"].map(_match_id_key).nunique())
    missing_fraction = len(missing_ids) / max(1, total_matches)
    if missing_fraction > 0.01:
        raise ValueError(
            f"Checkpoint match-context coverage too low: {len(missing_ids)}/{total_matches} "
            f"matches missing ({missing_fraction:.2%}); maximum allowed is 1%."
        )

    context_frame = pd.DataFrame(context_rows, index=states.index)
    collisions = sorted(set(context_frame.columns) & set(states.columns))
    if collisions:
        raise ValueError(f"Checkpoint context columns collide with state columns: {collisions}")
    enriched = pd.concat([states.copy(), context_frame], axis=1)
    report = {
        "matches": total_matches,
        "matched_matches": total_matches - len(missing_ids),
        "missing_matches": len(missing_ids),
        "context_categorical_features": context_cats,
        "context_numeric_features": context_nums,
    }
    return enriched, context_cats, context_nums, report


def add_checkpoint_match_context(states, dataset):
    from scripts.train_finalized_candidate import (
        CATEGORICAL_FEATURES,
        HUNDRED_PATH as MATCH_HUNDRED_PATH,
        REGULAR_PATH as MATCH_REGULAR_PATH,
        feature_columns,
        load_and_validate,
        validate_feature_schema,
    )
    label = "hundred" if dataset == "hundred" else "regular"
    match_path = MATCH_HUNDRED_PATH if label == "hundred" else MATCH_REGULAR_PATH
    matches = load_and_validate(match_path, label)
    validate_feature_schema(matches, label)
    selected = feature_columns(matches, post_toss=True, dataset=label)
    enriched, context_cats, context_nums, report = orient_checkpoint_context(
        states, matches, selected, CATEGORICAL_FEATURES
    )
    print(
        f"{dataset}_match_context: matched={report['matched_matches']}/"
        f"{report['matches']} matches; features={len(context_cats) + len(context_nums)}"
    )
    return enriched, context_cats, context_nums, report


def chronological_checkpoint_split(df):
    train_val, test, test_cutoff = chronological_split(df, 0.80)
    train, validation, validation_cutoff = chronological_split(train_val, 0.85)
    if train["_parsed_date"].max() >= validation["_parsed_date"].min():
        raise AssertionError("Checkpoint train/validation date leakage.")
    if validation["_parsed_date"].max() >= test["_parsed_date"].min():
        raise AssertionError("Checkpoint validation/test date leakage.")
    # A match must never cross a partition, even if source dates were malformed.
    ids = [set(x["match_id"]) for x in (train, validation, test)]
    if ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2]:
        raise AssertionError("A checkpoint match crosses chronological partitions.")
    return train, validation, test, validation_cutoff, test_cutoff


def _fit_group(group, group_name, train_models, features):
    import lightgbm as lgb
    from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score
    from sklearn.metrics import mean_absolute_error, mean_squared_error

    if len(group) < 120:
        raise ValueError(f"{group_name}: only {len(group)} checkpoint states; minimum 120.")
    train, validation, test, val_cutoff, test_cutoff = chronological_checkpoint_split(group)
    features = [c for c in features if c in group.columns and group[c].notna().any()]
    x_train, x_val, cat_cols = prepare_checkpoint_matrix(train, validation, features)
    development = pd.concat([train, validation]).sort_values(
        ["_parsed_date", "match_id", "innings", "checkpoint_balls"], kind="mergesort"
    )
    x_dev, _, dev_cat_cols = prepare_checkpoint_matrix(development, development, features)
    _, x_test, _ = prepare_checkpoint_matrix(development, test, features)

    report = {
        "group": group_name,
        "rows": int(len(group)),
        "matches": int(group["match_id"].nunique()),
        "train_rows": int(len(train)),
        "validation_rows": int(len(validation)),
        "test_rows": int(len(test)),
        "train_last_date": str(train["_parsed_date"].max().date()),
        "validation_first_date": str(validation["_parsed_date"].min().date()),
        "test_first_date": str(test["_parsed_date"].min().date()),
        "validation_cutoff": str(pd.Timestamp(val_cutoff).date()),
        "test_cutoff": str(pd.Timestamp(test_cutoff).date()),
        "features": list(x_train.columns),
        "by_checkpoint": {},
        "by_innings": {},
        "models": {},
    }

    classifier = lgb.LGBMClassifier(
        n_estimators=350, learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1,
    )
    classifier.fit(
        x_train, train["batting_team_won"].astype(int),
        sample_weight=recency_weight(train["_parsed_date"]),
        eval_set=[(x_val, validation["batting_team_won"].astype(int))],
        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
        categorical_feature=cat_cols,
    )
    best = int(classifier.best_iteration_ or 350)
    final_classifier = lgb.LGBMClassifier(
        n_estimators=max(1, best), learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1,
    )
    final_classifier.fit(
        x_dev, development["batting_team_won"].astype(int),
        sample_weight=recency_weight(development["_parsed_date"]),
        categorical_feature=dev_cat_cols,
    )
    probability = final_classifier.predict_proba(x_test)[:, 1]
    pred = (probability >= 0.5).astype(int)
    actual = test["batting_team_won"].astype(int)
    report["models"]["batting_team_win_probability"] = {
        "best_iteration": best,
        "holdout": {
            "accuracy": float(accuracy_score(actual, pred)),
            "log_loss": float(log_loss(actual, probability, labels=[0, 1])),
            "brier": float(brier_score_loss(actual, probability)),
            "auc": (float(roc_auc_score(actual, probability)) if actual.nunique() == 2 else None),
        },
    }
    final_reg_models = {}

    for target in ("future_runs", "future_wickets"):
        usable_train = train[target].notna()
        usable_val = validation[target].notna()
        usable_dev = development[target].notna()
        usable_test = test[target].notna()
        if min(int(usable_train.sum()), int(usable_val.sum()), int(usable_test.sum())) < 30:
            raise ValueError(f"{group_name}/{target}: insufficient non-null train/validation/test rows.")
        reg = lgb.LGBMRegressor(
            objective="regression_l1", n_estimators=350, learning_rate=0.04,
            max_depth=6, num_leaves=31, subsample=0.8, colsample_bytree=0.8,
            random_state=42, n_jobs=1, verbose=-1,
        )
        reg.fit(
            x_train.loc[usable_train], train.loc[usable_train, target].astype(float),
            sample_weight=recency_weight(train.loc[usable_train, "_parsed_date"]),
            eval_set=[(x_val.loc[usable_val], validation.loc[usable_val, target].astype(float))],
            eval_metric="l1",
            callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
            categorical_feature=cat_cols,
        )
        best_reg = int(reg.best_iteration_ or 350)
        final_reg = lgb.LGBMRegressor(
            objective="regression_l1", n_estimators=max(1, best_reg),
            learning_rate=0.04, max_depth=6, num_leaves=31,
            subsample=0.8, colsample_bytree=0.8, random_state=42,
            n_jobs=1, verbose=-1,
        )
        final_reg.fit(
            x_dev.loc[usable_dev], development.loc[usable_dev, target].astype(float),
            sample_weight=recency_weight(development.loc[usable_dev, "_parsed_date"]),
            categorical_feature=dev_cat_cols,
        )
        p = np.maximum(0.0, final_reg.predict(x_test.loc[usable_test]))
        y = test.loc[usable_test, target].astype(float)
        baseline = np.full(len(y), float(development.loc[usable_dev, target].mean()))
        final_reg_models[target] = final_reg
        report["models"][target] = {
            "best_iteration": best_reg,
            "holdout": {
                "mae": float(mean_absolute_error(y, p)),
                "rmse": float(np.sqrt(mean_squared_error(y, p))),
                "baseline_mae": float(mean_absolute_error(y, baseline)),
                "baseline_rmse": float(np.sqrt(mean_squared_error(y, baseline))),
            },
        }

    for key, frame in (
        ("by_checkpoint", test.groupby("checkpoint_balls", dropna=False)),
        ("by_innings", test.groupby("innings", dropna=False)),
    ):
        for value, part in frame:
            report[key][str(value)] = {
                "rows": int(len(part)),
                "matches": int(part["match_id"].nunique()),
                "batting_team_win_rate": float(part["batting_team_won"].mean()),
                "future_runs_mae_baseline": float(
                    mean_absolute_error(
                        part["future_runs"].dropna(),
                        np.full(part["future_runs"].notna().sum(),
                                float(development["future_runs"].mean()))
                    )
                ) if part["future_runs"].notna().any() else None,
            }

    if train_models:
        out = OUTPUT_ROOT / group_name
        out.mkdir(parents=True, exist_ok=True)
        for name, model in [
            ("batting_team_win_probability", final_classifier),
            *final_reg_models.items(),
        ]:
            with (out / f"{name}.pkl").open("wb") as handle:
                pickle.dump(model, handle)
        (out / "metadata.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hundred-csv", type=Path, default=HUNDRED_PATH)
    parser.add_argument("--regular-csv", type=Path, default=REGULAR_PATH)
    parser.add_argument("--train", action="store_true")
    args = parser.parse_args()

    global CATEGORICAL, NUMERIC
    datasets = []
    context_cats = set()
    context_nums = set()
    hundred = load_checkpoint_states(args.hundred_csv, "THE_HUNDRED")
    hundred, h_cats, h_nums, _ = add_checkpoint_match_context(hundred, "hundred")
    context_cats.update(h_cats)
    context_nums.update(h_nums)
    allowed_hundred = {25, 50, 75, 100}
    if not set(hundred["checkpoint_balls"].astype(int)).issubset(allowed_hundred):
        raise ValueError("Hundred data contains checkpoints outside 25/50/75/100 legal balls.")
    if set(hundred["checkpoint_balls"].astype(int)) != allowed_hundred:
        raise ValueError("Hundred dataset is missing one or more required checkpoints.")
    datasets.append(("hundred", hundred))

    if args.regular_csv.is_file():
        regular = load_checkpoint_states(args.regular_csv)
        regular, r_cats, r_nums, _ = add_checkpoint_match_context(regular, "regular")
        context_cats.update(r_cats)
        context_nums.update(r_nums)
        required_by_format = {
            "ODI": {60, 120, 180, 240, 300},
            "T20I": {36, 60, 90, 120},
            "T20_LEAGUE": {36, 60, 90, 120},
        }
        for fmt, expected in required_by_format.items():
            rows = regular.loc[regular["format"].astype(str).eq(fmt)]
            actual = set(rows["checkpoint_balls"].astype(int))
            if rows.empty or not expected.issubset(actual) or not actual.issubset(expected):
                raise ValueError(
                    f"Regular checkpoint dataset has invalid/missing {fmt} checkpoints; "
                    f"expected={sorted(expected)} actual={sorted(actual)}"
                )
        datasets.append(("regular", regular))
    else:
        print(f"REGULAR_CHECKPOINT_DATA_MISSING: {args.regular_csv}")

    CATEGORICAL = list(dict.fromkeys(BASE_CATEGORICAL + sorted(context_cats)))
    NUMERIC = list(dict.fromkeys(BASE_NUMERIC + sorted(context_nums)))
    for index, (dataset_name, frame) in enumerate(datasets):
        for column in context_cats | context_nums:
            if column not in frame.columns:
                frame[column] = np.nan
        datasets[index] = (dataset_name, frame)

    reports = []
    for dataset_name, frame in datasets:
        frame, model_features, context_report = attach_match_context_features(frame, dataset_name)
        print(
            f"{dataset_name}: context_coverage={context_report['context_coverage']:.4f}; "
            f"missing_context_matches={context_report['context_missing_matches']}; "
            f"context_features={len(context_report['context_features'])}"
        )
        group_cols = ["gender", "innings"] if dataset_name == "hundred" else ["format", "gender", "innings"]
        for key, group in frame.groupby(group_cols, sort=True):
            parts = key if isinstance(key, tuple) else (key,)
            label = dataset_name + "_" + "_".join(str(x).lower() for x in parts)
            if not args.train:
                train, validation, test, _, _ = chronological_checkpoint_split(group)
                print(
                    f"{label}: states={len(group)}; matches={group['match_id'].nunique()}; "
                    f"features={len(model_features)}; "
                    f"train/validation/test={len(train)}/{len(validation)}/{len(test)}"
                )
                continue
            report = _fit_group(group.copy(), label, True, model_features)
            report["context"] = context_report
            reports.append(report)
            print(
                f"{label}: states={report['rows']}; matches={report['matches']}; "
                f"win_accuracy={report['models']['batting_team_win_probability']['holdout']['accuracy']:.4f}; "
                f"future_runs_MAE={report['models']['future_runs']['holdout']['mae']:.3f}"
            )
    if args.train:
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        (OUTPUT_ROOT / "training_report.json").write_text(
            json.dumps(reports, indent=2), encoding="utf-8"
        )
    else:
        print("CHECKPOINT READINESS ONLY: no model fit and no candidate artifacts written.")
    print(f"Checkpoint datasets evaluated: {len(datasets)}; regular_ready={args.regular_csv.is_file()}")


if __name__ == "__main__":
    main()
