# Cricket Guru AI

Cricket Guru AI is a cricket match prediction engine for verified international and league formats.

## Supported formats
- ODI internationals only
- T20 Internationals and verified T20 leagues
- The Hundred
- Men's and women's matches modeled separately
- Test and T10 are not mapped to another format

A prediction requires known teams, format, gender and ground. Unknown match identity is not guessed.

## Prediction layers
- Pre-toss and verified post-toss win probability
- First-innings score forecast
- Manual checkpoint forecasts through the existing candidate runtime

Checkpoints: T20/T20I/leagues at 6, 10, 15 and 20 overs; ODI at 10, 20, 30, 40 and 50 overs; The Hundred at 25, 50, 75 and 100 legal balls. This is not a ball-by-ball predictor. DLS/revised-target and Super Over cases are withheld.

## Production architecture
- `main` is the only production branch.
- GitHub Pages serves **main branch root** (`/`) using `index.html`.
- `data/matches.json` is the static feed consumed by the Pages frontend.
- `.github/workflows/production-predictions.yml` runs every five minutes and can be manually dispatched.
- The workflow reads Cricbuzz-derived match data from the Render data-only service, runs the already-trained inference runtime on GitHub Actions, then commits the refreshed JSON to `main/data/matches.json`.
- The workflow does not train models, modify trained model artifacts, or use the GitHub Pages deployment API.
- Render remains data-only; model inference runs on the GitHub Actions runner.
- Google Apps Script is not configured now. It is only a fallback if GitHub's five-minute schedule proves unreliable.

## Data source
Cricbuzz is the primary source for fixtures, teams, format, competition, ground, date/time, toss, live score, scorecards and commentary. Bench/substitute information is ignored. Production access must comply with the source's permitted access terms.

## Model and validation safety
Production refreshes only load existing trained candidate artifacts. They do not retrain or compare against retired legacy models. `.github/workflows/validate-production-predictions.yml` performs compile, integration and inference smoke checks without training. The APK workflow remains separate until its app URL migration is completed.
