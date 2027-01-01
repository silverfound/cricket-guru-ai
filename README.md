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
- GitHub Pages serves the `main` branch root (`index.html`).
- `data/matches.json` is the static feed used by the website and Android WebView.
- `.github/workflows/production-predictions.yml` runs every five minutes on GitHub Actions.
- The workflow fetches match listings and match-centre data directly from Cricbuzz, runs inference using the already-trained candidate runtime on GitHub Actions, and commits the refreshed JSON snapshot to `main`.
- Production publishing does not use Render, ESPN fallback, an external scheduler, or an always-on data server. The Render service is retained temporarily as a rollback fallback until its external UptimeRobot monitor is disabled and retirement is confirmed.
- If Cricbuzz listings fail or parsing returns no valid matches, publishing fails safely and preserves the last good snapshot.
- The Android WebView opens the GitHub Pages website.

## Data source
Cricbuzz is the sole production match-data source for fixtures, teams, format, competition, ground, date/time, toss, live score and scorecards. Confirmed Playing XI is read from Cricbuzz squad pages when published. Pitch reports remain optional and are not guaranteed by the currently verified endpoint. Bench/substitute data and commentary are not fetched.
## Model and validation safety
Production refreshes only load existing trained candidate artifacts. They do not retrain or compare against retired legacy models. `.github/workflows/validate-production-predictions.yml` performs compile, integration and inference smoke checks without training. The APK WebView now opens GitHub Pages. `.github/workflows/build_apk.yml` rebuilds the APK when that workflow changes and also supports manual dispatch.
