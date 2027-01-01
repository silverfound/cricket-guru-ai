# Cricket Guru AI

Cricket Guru AI is a cricket match prediction engine for verified international and league formats. The research pipeline builds separate models for match outcomes, innings scores, and manual checkpoint forecasts.

## Supported match scope

- ODI internationals only
- T20 Internationals
- Verified T20 leagues
- The Hundred
- Men's and women's matches are modeled separately
- Test cricket and T10 are not mapped to another format or predicted by default

A prediction requires known teams, format, gender, and ground. Unknown or missing match identity is not silently guessed.

## Prediction layers

1. **Pre-toss winner probability** — team and format history, strict-prior Elo, recent form, head-to-head, venue and competition context.
2. **Post-toss winner probability** — the pre-toss context plus verified toss winner and decision.
3. **First-innings score forecast** — pre-toss and post-toss variants. The selected first batting team is oriented as team1; toss fields are excluded from the pre-toss variant.
4. **Second-innings score forecast** — uses the completed first-innings total available at chase start.
5. **Manual checkpoint forecast** — winning probability, future runs and future wickets from the current score, wickets, innings, target and legal-ball checkpoint.

Checkpoint schedule:

- T20 / T20I / verified T20 leagues: 6, 10, 15 and 20 overs
- ODI: 10, 20, 30, 40 and 50 overs
- The Hundred: 5, 10, 15 and 20 five-ball overs

The candidate checkpoint system is not a ball-by-ball predictor and does not ingest an external live score as a model input. Score and wicket updates are supplied at the supported manual checkpoints.

## Data and features

Finalized data is staged under `data/finalized/`, with regular match-ready and Hundred match-ready sources under `data/model_ready/`.

The research feature pipeline includes:

- Strict-prior team form over recent and longer windows
- Independently rebuilt Elo and head-to-head history
- Venue and competition history with backoff
- First- and second-innings batting history
- Team pace/spin performance context
- Match identity and gender separation
- Checkpoint states with batting-side-oriented team and ground context

All same-calendar-day matches are grouped before history updates, so one match on a date cannot leak into another match on that same date. Current-match outcomes and future targets are excluded from model inputs.

Player matchup datasets are retained as research inputs. A confirmed playing XI is not invented when the app has not supplied one.

## Training and evaluation

The isolated GitHub Actions workflow is the training path:

- `scripts/train_finalized_candidate.py --train`
- `scripts/train_score_forecast_candidate.py --train`
- `scripts/train_checkpoint_candidate.py --train`

Ordinary pushes run tests and readiness checks only. Candidate training requires the explicit training gate. Models and reports are written under `artifacts/candidates/`; previous candidate versions are archived separately.

Training uses chronological train/validation/final-holdout partitions. Feature variants, model configurations, Elo blend weights and venue-residual modes are selected on validation data. The final chronological holdout is reserved for final evaluation.

## Candidate runtime integration

On this isolated research branch, the homepage and backend now call the candidate runtime directly:

- `POST /candidate/predict` serves pre-toss and post-toss winner probabilities plus the selected first-innings total estimate.
- `POST /candidate/checkpoint` serves manual checkpoint win probability, future runs, and future wickets.
- Cricbuzz remains the primary match feed; ESPN remains the fallback. Feed metadata is mapped to explicit model category, gender, format, ground, competition, and match date. Unsupported or incomplete identity is not guessed.
- Checkpoint updates are manual and restricted to the supported legal-ball checkpoints. No ball-by-ball model predictions are made.
- Chronological holdout reliability gates can withhold weak winner or score estimates instead of presenting them as reliable.

Prediction accuracy tracking uses a separate `candidate_predictions_log.json` so records from the previous prediction engine are not mixed into candidate results.

## Production separation

This research branch is isolated. The candidate runtime is connected to the app only on this branch; `main` and the existing production files remain untouched until the complete integration and test suite pass. No deployment is performed from this work.
