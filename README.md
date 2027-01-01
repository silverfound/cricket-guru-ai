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
4. **Manual checkpoint forecast** — winning probability, future runs and future wickets from the current score, wickets, innings, target and legal-ball checkpoint.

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

## App integration and production model

The app homepage and match cards use the candidate runtime only:

- `POST /candidate/predict` serves pre-toss and post-toss winner probabilities plus first-innings score forecasts.
- `POST /candidate/checkpoint` serves manual checkpoint forecasts from the entered score, wickets, innings, target and legal balls.
- Legacy `/predict` and `/project` routes are retired. The old `model.py`, `train_model.py`, `models/` artifacts and legacy training workflow are removed from the active system.
- Cricbuzz is the primary match-data source; ESPN is only a fallback. Match status is passed through so DLS/revised-target, rain-affected and Super Over matches are withheld.
- Winner probabilities are shown only when the candidate beats both the chronological prior baseline and Elo on the untouched holdout. Elo ratings and baseline probability remain visible separately.
- Score forecasts are shown only when they beat the strongest available chronological mean/venue baseline by at least 3%. Unreliable checkpoint win probabilities are withheld while independently validated future-runs/wickets outputs may still be shown.

## Training and cutover

The isolated GitHub Actions workflow is the sole model-training path. Normal pushes run tests and readiness checks only; training requires an explicit `workflow_dispatch` approval or the approved marker commit. The same workflow supports both the research branch and `main`, and persists new artifacts only to the branch on which it ran.

Production deployment is not performed by this workflow.


## Production execution architecture

Production inference is separated from the Render data service:

- Render exposes Cricbuzz-derived match data only through `/matches` and `/live`; it does not import candidate model runtime code or calculate predictions.
- `.github/workflows/production-predictions.yml` runs the existing trained Cricket Guru AI models on a GitHub Actions runner. It supports both a five-minute schedule and `workflow_dispatch` for an external Google Apps Script trigger.
- The workflow publishes a static snapshot to GitHub Pages at `data/matches.json`. Live matches receive current predictions; upcoming matches are limited to the next 24 hours; finished matches are retained without predictions.
- No training command is run by this workflow. It only loads the already-trained candidate artifacts.
- The app's static Pages integration and browser-side manual checkpoint prediction are a separate app-integration step; this workflow does not change model artifacts or train new models.


### Google Apps Script trigger

- Create a standalone Google Apps Script project and paste `google-apps-script/production-trigger.gs`.
- Add a fine-grained GitHub token as Script Property `GITHUB_TOKEN` (repository Actions read/write permission; never commit the token).
- Run `installOneMinuteProductionTrigger()` once. The trigger checks for an active run before dispatching, so it does not intentionally queue duplicate work.
- Apps Script time triggers are best-effort, not an exact real-time clock. GitHub Actions queue time and execution time also apply.
- The workflow's five-minute schedule remains a fallback until the one-minute external trigger is configured and verified.
