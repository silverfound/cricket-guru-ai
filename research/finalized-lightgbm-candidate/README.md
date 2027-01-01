# Finalized-data LightGBM candidate pipeline

This is an isolated research pipeline. It does not modify `train_model.py`, `model.py`, `models/`, the existing production training workflow, or the default branch.

## Preserved training engine

The existing LightGBM algorithm and model settings are preserved:

- LightGBM `LGBMClassifier`
- 350 estimators for evaluation, with early stopping after 30 rounds
- learning rate 0.04, max depth 6, 31 leaves
- subsample 0.8, column sample 0.8
- random state 42, one worker
- recency weights: 3.5 for 2023+, 2.0 for 2020–2022, otherwise 1.0
- final candidate refit uses the best validation iteration

No alternative estimator, feature encoder, or training framework is substituted.

## Required model-ready inputs

- `data/model_ready/regular/match_winner_model_ready_v4.csv` — audited 10,474 rows
- `data/model_ready/hundred/hundred_match_model_ready_v2.csv` — audited 363 rows

The Hundred route remains separate and uses only its own available audited fields. No Regular-only history fields are fabricated or copied into Hundred.

## Feature stages

Each dataset has separate variants:

- `pre_toss`: audited pre-toss fields only
- `post_toss`: the same pre-toss fields plus the five audited toss fields

Legacy fields with unverified provenance are excluded. Target and post-match outcome fields are forbidden as model inputs. Missing historical values remain missing for LightGBM's native missing-value handling.

## Evaluation safeguards

- Chronological train/validation/test partitions; all matches on the same date remain together.
- Latest 20% is a final holdout test set.
- Early stopping uses only the validation partition, never the final holdout test.
- The holdout is scored once after model selection.
- Reports include accuracy, log loss, Brier score, AUC, baseline metrics, best iteration, date boundaries, and feature importance.
- Each partition must contain both target classes; otherwise the run stops rather than publishing misleading metrics.

## Execution and safety

A push to this research branch runs unit tests and readiness checks first. Only if both pass does the workflow train the four isolated candidates. Artifacts are uploaded to GitHub Actions and are not written into `models/`.

Manual local readiness-only command:

```bash
python scripts/train_finalized_candidate.py
```

Explicit local candidate training command:

```bash
python scripts/train_finalized_candidate.py --train
```

Production integration is a separate later decision after reviewing all four holdout reports. No production model or live application file is changed by this pipeline.
