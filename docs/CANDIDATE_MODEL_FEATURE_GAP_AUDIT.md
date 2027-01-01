# Candidate Prediction System — Feature Gap Audit

Audit date: 2027-01-01
Scope: candidate research branch only. This audit does not change main, production models, app routes, or model artifacts.

## Executive finding

The candidate system is not feature-complete for the intended prediction scope. Several important historical datasets already exist, but some are not integrated into the winner/checkpoint/score training pipelines or candidate inference. Other inputs (confirmed playing XI, current player availability, pitch, weather/dew) are not present as verified inputs in the current match feed. Do not claim these features are covered merely because a supporting CSV exists.

## Verified present and used

- Match identity and team context: format, gender, category, competition/event labels, teams, venue, source city, match date.
- Strict-prior team form, H2H, team strength/Elo, venue/competition/format scoring histories and team bowling history.
- Team-level batting/bowling performance against pace and spin, built from 3,434,806 deliveries; 18/18 validation checks passed.
- Toss context for post-toss models.
- Score forecast targets for first and second innings.
- Checkpoint state: innings, legal balls/checkpoint, score, wickets, balls remaining, run rate, target/runs to target.
- Regular and Hundred formats/genders are kept separate in the training groups.

## Existing datasets not yet proven to be integrated

1. `data/finalized/batter_bowler_matchup_v1/batter_bowler_historical_features_v1.csv`
   - 584,172 unique batter-bowler-match rows, no duplicates, no failed matches.
   - Same-date leakage prevention and format/gender separation reported PASS.
   - Current winner/checkpoint/score feature lists do not include individual batter-bowler interaction features.
2. `data/finalized/pace_spin_performance_v1/*`
   - Match-level player vs pace/spin performance is built and validated.
   - Current training integrates derived team-level pace/spin history, not confirmed-XI-specific player aggregation.
3. `data/finalized/player_activity_v1/*`
   - 2,299 active player records; activity registry exists.
   - Player identity is provisional (normalized name + gender).
4. `data/finalized/pace_spin_features_v1/active_player_pace_spin_v1.csv`
   - Active-player metadata rows exist for all 2,299 registry players; only 1,642/2,299 (71.42%) have a known PACE or SPIN class. 657 are UNKNOWN/MIXED.
5. `data/finalized/player_identity_manual_review_pending_v1/*`
   - 288 identity pairs still await manual decisions; zero merges approved.
   - Do not auto-merge identities or assume similarly named players are the same person.

## Read-only player dataset coverage audit (2027-01-01)

Exact `match_id` joins were run against the match-ready training cohorts. These figures measure historical dataset presence, not confirmed Playing XI coverage and not candidate-model feature use.

| Training cohort | Matches | Batter-bowler matchup | Batter pace/spin | Bowler pace/spin |
|---|---:|---:|---:|---:|
| Regular all genders/formats | 10,474 | 10,474 (100%) | 9,466 (90.38%) | 10,044 (95.89%) |
| Hundred all genders | 363 | 363 (100%) | 363 (100%) | 363 (100%) |

Regular coverage by gender/format:
- Female ODI (561 matches): matchup 100%, batter pace/spin 96.97%, bowler pace/spin 99.47%.
- Female T20 (1,192): matchup 100%, batter 98.99%, bowler 99.92%.
- Male ODI (2,385): matchup 100%, batter 72.54%, bowler 86.04%.
- Male T20 (6,336): matchup 100%, batter 94.89%, bowler 98.53%.
- Hundred Female (176) and Male (187): all three source datasets have 100% match-ID coverage.

Ground coverage:
- Regular player pace/spin data spans 297 grounds. Batter data has full match coverage at 153 grounds, partial coverage at 119, and zero coverage at 25. Bowler data has full coverage at 196 grounds, partial coverage at 87, and zero coverage at 14.
- All 8 Hundred grounds have 100% batter and bowler pace/spin match coverage.
- Batter-bowler matchup CSV has no venue field, so its venue-specific coverage cannot be certified from that file.

Historical pair depth:
- Regular batter-bowler source has 565,519 rows aligned to training matches; 259,402 rows (45.87%) have at least one prior pair match, covering 109,418 distinct batter-bowler name pairs.
- Hundred has 18,653 aligned rows; 5,747 (30.81%) have at least one prior pair match, covering 3,692 distinct pairs.
- The remaining rows have no prior pair history and must use a separately validated fallback/backoff or remain unknown; do not fabricate matchup history.

Identity/style:
- The active-player registry has 2,299 players. 1,642 (71.42%) have known PACE/SPIN style; 657 are UNKNOWN/MIXED.
- The 288 manual identity decisions remain pending, with zero approved merges. Name+gender keys remain provisional; no automatic merging is permitted.

Interpretation:
- The match-ID overlap is strong enough to justify research into player-level historical features, especially for Hundred and female cohorts. Male ODI batter pace/spin coverage is materially weaker and needs a coverage-aware gate.
- None of these match-level overlaps proves that a player was in a future fixture's confirmed XI. Current training feature lists still do not include individual batter-bowler features or confirmed-XI player aggregation; existing pace/spin features are team-level history.
- A confirmed-XI model therefore needs an exact, timestamped XI source and a separate pre-match feature contract. Until then, player-specific live inference must abstain rather than assume likely participants.

## Historical feature source/cutoff audit

A separate read-only reconstruction compared six exported Regular history fields with a strict previous-calendar-date rebuild:
- Exact match: `venue_first_innings_avg_before`, `venue_second_innings_avg_before`, and `venue_matches_before`.
- Not verified: `h2h_team1_win_pct_before`, `h2h_matches_before`, and `toss_choice_win_pct_before`. The provisional rebuild did not reproduce their exported values; this is not proof of leakage, but their source formula/scope remains unresolved.
- Raw Cricsheet JSON provenance was not present in the repository snapshot. The gated CatBoost ablation was therefore skipped; no CatBoost model was trained by this audit.
- The Hundred data was excluded from that Regular-only ablation and remains a separate research cohort.

## Missing or unverified live inputs

- Confirmed playing XI and substitutes, with source timestamp and player IDs.
- Squad/availability/injury/rotation status and verified replacements.
- Player role and batting-position expectations for the selected XI.
- Player recent form and player-vs-player matchup features aggregated for the actual XI.
- Pitch report/surface condition and used/new pitch status.
- Weather around match time: rain probability, temperature, humidity, wind/cloud cover; source and forecast timestamp.
- Dew likelihood/impact for the venue and match time.
- Boundary dimensions, day/night, home/away/neutral status, travel/rest context.
- Reliable match feed mapping for exact model category, gender, competition, venue and match date. Current scraper's basic match objects do not establish all of these as verified fields.
- Current API/UI integration: UI still calls legacy prediction routes; candidate routes are not the active app prediction path. Do not switch the UI until identity mapping and candidate reliability gates are complete.

## Model-quality blockers from existing holdout reports

- T20 League Female winner model underperforms the majority baseline; it must be gated/abstain until a new candidate demonstrates out-of-time improvement.
- Hundred winner holdout samples are small (36 female, 38 male); evidence is insufficient for production confidence.
- ODI first-innings score forecast does not beat the simple baseline in the reported holdout.
- Add reliability checks by format, gender, venue coverage, sample size, probability calibration, and missing-feature rate; no silent fallback to old models.

## Non-negotiable data and validation rules

- No inferred team, format, gender, ground, competition, date, player identity, XI, injury or pitch condition.
- Every feature must be available at the exact prediction timestamp. Pre-toss, post-toss, confirmed-XI and in-play models must have separate feature contracts.
- Rebuild historical features using strictly earlier dates; same-day matches must not leak into each other.
- Split by match and chronological date; preserve a locked untouched holdout for final evaluation.
- Report accuracy together with log loss, Brier score, AUC, calibration, confidence intervals/sample counts, and baselines.
- Score forecasts must be compared to a relevant venue/format baseline; checkpoint forecasts must be checked for monotonicity and legal-ball correctness.
- Ties, no-results, DLS/rain-affected, abandoned/incomplete matches, super overs, and non-standard formats need explicit outcome policies.
- Unknown ground/player/style must remain explicit unknowns; never silently substitute a different ground, player, gender, or format.

## Safe next implementation sequence

1. Read-only player coverage is now measured by exact match ID, gender, format, and venue. The next research step is to build player/confirmed-XI feature candidates from historical batter/bowler and pace/spin datasets, with strict-prior date rules. Require confirmed XI at inference; if absent, use a separately evaluated non-XI model rather than inventing a lineup.
3. Add verified external-data adapters for fixture metadata, XI/team news, pitch and weather only after source schemas and provenance are available. Missing inputs must remain missing and trigger explicit reliability downgrade/abstention.
3. Run feature ablations on chronological validation only, then refit selected candidates using the existing GitHub fast training workflow. Colab remains audit/research only.
4. Evaluate every format/gender/innings/checkpoint separately on the locked holdout and reject candidates that fail baseline/calibration/sample gates.
5. Only after passing all gates, propose isolated candidate-runtime integration. Keep main and old production models untouched until separately authorized.

## Current action

This file records the verified gap audit only. No production code, model artifact, main branch, or app backend/UI was modified as part of this audit.
