# Finalized-data LightGBM candidate pipeline

This is an isolated research pipeline. It does not modify train_model.py, model.py, models/, or the existing training workflow.

## Preserved training engine

The candidate trainer preserves the existing LightGBM settings from train_model.py:

- 350 estimators for evaluation
- learning rate 0.04, max depth 6, 31 leaves
- subsample 0.8, column sample 0.8
- random state 42, one worker
- chronological 80/20 row boundary, with complete dates kept together
- early stopping after 30 rounds
- existing recency weights: 3.5 for 2023+, 2.0 for 2020–2022, otherwise 1.0

The candidate code uses train-only categorical vocabularies; unseen test categories become missing. Native LightGBM missing-value handling is retained. It does not fit encoders on the test set.

## Required model-ready inputs

The eight files currently under data/finalized/ are the original source datasets, not the enriched V4/V2 match-ready tables used in the Colab audits. The model-ready CSVs must be staged at these paths before readiness checks or training can run:

- data/model_ready/regular/match_winner_model_ready_v4.csv
- data/model_ready/hundred/hundred_match_model_ready_v2.csv

Expected row counts from the completed audits: Regular 10,474; Hundred 363.

## Feature stages

Each dataset gets separate candidate variants:

- pre_toss: available audited pre-toss features only
- post_toss: the same pre-toss features plus the five audited post-toss fields

The Hundred feature list is the intersection with its own schema; missing Regular-only history fields are not fabricated or copied across formats. Legacy features whose provenance is not independently established are not included.

## Safety and execution

Running without --train performs input/readiness validation only and writes no model artifacts. Candidate training requires the explicit --train flag. If later run, all artifacts go under artifacts/candidates/finalized-lightgbm/; never under models/.

Readiness command:
python scripts/train_finalized_candidate.py

Explicit candidate training command (not run as part of this preparation):
python scripts/train_finalized_candidate.py --train

The current preparation does not start training, change production artifacts, or change the default branch.
