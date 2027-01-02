/* Browser evaluator for exported LightGBM candidate tree models.
 * No server/API calls. Input feature rows must use the exported training schema.
 */
(function (root) {
  "use strict";
  function roundEven(value, digits) {
    const scale = Math.pow(10, digits || 0);
    const scaled = value * scale;
    const floor = Math.floor(scaled);
    const fraction = scaled - floor;
    let rounded;
    if (Math.abs(fraction - 0.5) < 1e-10) rounded = floor % 2 === 0 ? floor : floor + 1;
    else rounded = Math.round(scaled);
    return rounded / scale;
  }
  function sigmoid(x) {
    if (x >= 0) { const z = Math.exp(-x); return 1 / (1 + z); }
    const z = Math.exp(x); return z / (1 + z);
  }
  function isMissing(v) { return v === null || v === undefined || (typeof v === "number" && Number.isNaN(v)); }
  function categoryCode(value, levels) {
    if (isMissing(value)) return -1;
    const i = levels.findIndex(x => String(x) === String(value));
    return i < 0 ? -1 : i;
  }
  function walk(node, row, model) {
    if (Object.prototype.hasOwnProperty.call(node, "leaf_value")) return Number(node.leaf_value);
    const feature = model.features[node.split_feature];
    const value = row[feature];
    const missing = isMissing(value);
    let goLeft;
    if (missing) goLeft = !!node.default_left;
    else if (String(node.decision_type || "").includes("||")) {
      const levels = model.categorical_levels[model.categorical_features.indexOf(feature)] || [];
      const code = categoryCode(value, levels);
      const accepted = String(node.threshold).split("||").map(Number);
      goLeft = code < 0 ? !!node.default_left : accepted.includes(code);
    } else {
      const n = Number(value);
      goLeft = Number.isFinite(n) ? (node.decision_type === "<=" ? n <= Number(node.threshold) : n === Number(node.threshold)) : !!node.default_left;
    }
    return walk(goLeft ? node.left_child : node.right_child, row, model);
  }
  function predictRaw(model, row) {
    let total = 0;
    for (const tree of model.tree_info) total += walk(tree.tree_structure, row, model);
    return model.average_output && model.tree_info.length ? total / model.tree_info.length : total;
  }
  function predict(model, row) {
    const raw = predictRaw(model, row);
    if (model.objective.includes("binary")) {
      const p = sigmoid(raw * (model.sigmoid || 1));
      return { raw, probability: p };
    }
    return { raw, value: raw };
  }
  function getModel(bundle, path) {
    const model = bundle && bundle.models && bundle.models[path];
    if (!model) throw new Error("Browser model missing: " + path);
    return model;
  }

  function featureRow(model, row) {
    const out = {};
    for (const name of model.features) {
      let value = row[name];
      if (model.categorical_features.includes(name) && !isMissing(value)) {
        const levels = model.categorical_levels[model.categorical_features.indexOf(name)] || [];
        if (!levels.some(x => String(x) === String(value))) value = null;
      } else if (!isMissing(value)) {
        value = Number(value);
        if (!Number.isFinite(value)) value = null;
      }
      out[name] = value;
    }
    return out;
  }
  function groupName(context) {
    return context.category === "THE_HUNDRED"
      ? "hundred_" + context.gender
      : "regular_" + context.category.toLowerCase() + "_" + context.gender;
  }
  function orientScoreRow(source, innings) {
    const row = Object.assign({}, source);
    const first = Number(row.team1_batted_first) === 1 || row.team1_batted_first === true;
    const swap = innings === 1 ? !first : first;
    if (swap) {
      const pairs = [["team1", "team2"]];
      for (const key of Object.keys(row)) {
        if (key.startsWith("team1_") && Object.prototype.hasOwnProperty.call(row, "team2_" + key.slice(6))) {
          pairs.push([key, "team2_" + key.slice(6)]);
        }
      }
      for (const [a, b] of pairs) { const tmp = row[a]; row[a] = row[b]; row[b] = tmp; }
      for (const key of Object.keys(row)) {
        if (key === "h2h_team1_win_pct_before" || key.startsWith("h2h_team1_win_pct_")) {
          const n = Number(row[key]); row[key] = Number.isFinite(n) ? 1 - n : null;
        }
      }
      if (row.elo_diff_before != null) row.elo_diff_before = -Number(row.elo_diff_before);
      for (const key of ["toss_win_team1", "toss_bat_team1"]) {
        if (row[key] != null) row[key] = 1 - Number(row[key]);
      }
    }
    row.team1_batted_first = innings === 1;
    return row;
  }
  function resolvePreMatchPrediction(match) {
    const result = match && match.candidate_prediction && match.candidate_prediction.winner_pre_toss;
    if (!result || result.available) return result || null;
    const holdout = result.holdout || {};
    const candidateLogLoss = Number(holdout.log_loss);
    const eloLogLoss = Number(holdout.elo_baseline_log_loss);
    const eloProbability = Number(result.elo_team1_probability_pct);
    const hasValidatedEloFallback = holdout.log_loss != null &&
      holdout.elo_baseline_log_loss != null &&
      Number.isFinite(candidateLogLoss) && Number.isFinite(eloLogLoss) &&
      eloLogLoss < candidateLogLoss &&
      result.elo_team1_probability_pct != null &&
      Number.isFinite(eloProbability) && eloProbability >= 0 && eloProbability <= 100;
    if (!hasValidatedEloFallback) return result;
    return Object.assign({}, result, {
      available: true,
      team1: result.team1 || match.team1,
      team2: result.team2 || match.team2,
      team1_win_probability_pct: roundEven(eloProbability, 1),
      team2_win_probability_pct: roundEven(100 - eloProbability, 1),
      confidence: "Elo baseline · validated fallback",
      source: "elo_baseline",
      reason: ""
    });
  }
  function inferMatch(bundle, context, tossWinner, tossDecision) {
    const key = String(tossWinner).trim().toLowerCase() + "|" + tossDecision;
    const scenario = context.scenarios[key];
    if (!scenario) throw new Error("Toss scenario feature context is unavailable.");
    const group = groupName(context);
    const prePath = "finalized-lightgbm/exact-best-iteration/" + group + "/pre_toss/candidate_model.pkl";
    const postPath = "finalized-lightgbm/exact-best-iteration/" + group + "/post_toss/candidate_model.pkl";
    const winnerPath = tossWinner && tossDecision ? postPath : prePath;
    const winnerModel = getModel(bundle, winnerPath);
    const winnerRow = tossWinner && tossDecision ? scenario.match_row : context.pre_toss_row;
    const winnerResult = predict(winnerModel, featureRow(winnerModel, winnerRow));
    const winnerMeta = winnerModel.metadata || {};
    const eloDiff = Number(winnerRow.elo_diff_before || 0);
    const eloP = 1 / (1 + Math.pow(10, -eloDiff / 400));
    const weight = Number(winnerMeta.elo_blend_model_weight ?? 1);
    const holdout = winnerMeta.elo_baseline_holdout || {};
    const references = [winnerMeta.baseline_log_loss, holdout.log_loss].filter(v => v != null && Number.isFinite(Number(v))).map(Number);
    const reliableWinner = winnerMeta.auc != null && winnerMeta.log_loss != null && references.length &&
      Number(winnerMeta.auc) >= 0.55 && Number(winnerMeta.log_loss) <= Math.min(...references) + 1e-9;
    const team1p = reliableWinner ? (weight * winnerResult.probability + (1 - weight) * eloP) : null;
    const batting = scenario.first_innings_batting_team;
    const innings = 1;
    const scoreTarget = "first_innings_runs";
    const scorePath = "score-forecast/" + group + "/" + (tossWinner && tossDecision ? "post_toss" : "pre_toss") + "/" + scoreTarget + "/candidate_model.pkl";
    const scoreModel = bundle.models[scorePath];
    let score = null;
    if (scoreModel) {
      const oriented = orientScoreRow(scenario.match_row, 1);
      const pred = predict(scoreModel, featureRow(scoreModel, oriented)).value;
      const meta = scoreModel.metadata || {}, h = meta.holdout || {}, vb = meta.venue_baseline_holdout || {};
      const baseline = [h.baseline_mae, vb.mae].filter(v => v != null && Number(v) > 0).map(Number);
      const ref = baseline.length ? Math.min(...baseline) : null;
      const improvement = ref && h.mae != null ? (ref - Number(h.mae)) / ref : null;
      if (improvement != null && improvement >= 0.03) {
        const residual = !!meta.residual_mode;
        const base = meta.baseline_feature ? Number(oriented[meta.baseline_feature]) : Number(meta.baseline_fallback_value || 0);
        score = { available: true, batting_team: batting, projected_total: roundEven(Math.max(0, pred + (residual ? (Number.isFinite(base) ? base : 0) : 0)), 0), confidence: improvement >= 0.1 ? "high" : "moderate" };
      }
    }
    const checkpointForecasts = score && score.available
      ? Object.entries(context.checkpoint_progression || {}).map(([balls, profile]) => ({
          checkpoint_balls: Number(balls),
          projected_score: roundEven(score.projected_total * Number(profile.fraction), 0),
          sample_count: profile.sample_count,
          source: profile.source
        }))
      : [];
    return {
      checkpoint_forecasts: checkpointForecasts,
      winner: { available: !!reliableWinner, team1: context.team1, team2: context.team2,
        team1_win_probability_pct: reliableWinner ? roundEven(team1p * 100, 1) : null,
        team2_win_probability_pct: reliableWinner ? roundEven((1-team1p) * 100, 1) : null,
        confidence: reliableWinner && winnerMeta.auc >= 0.75 ? "high" : reliableWinner ? "moderate" : "low" },
      first_innings_batting_team: batting, first_innings_score: score,
      scenario, group
    };
  }
  function inferCheckpoint(bundle, context, scenarioResult, innings, checkpointBalls, score, wickets, target) {
    const fmt = context.format_type;
    const maxBalls = fmt === "ODI" ? 300 : fmt === "100BALL" ? 100 : 120;
    const bpo = fmt === "100BALL" ? 5 : 6;
    const batting = innings === 1 ? scenarioResult.first_innings_batting_team :
      (scenarioResult.first_innings_batting_team === context.team1 ? context.team2 : context.team1);
    const bowling = batting === context.team1 ? context.team2 : context.team1;
    const row = Object.assign({}, scenarioResult.scenario.checkpoint_context[String(innings)]);
    Object.assign(row, { innings, batting_team: batting, bowling_team: bowling,
      checkpoint_balls: checkpointBalls, score, wickets,
      balls_remaining: Math.max(0, maxBalls-checkpointBalls),
      run_rate: checkpointBalls ? score/(checkpointBalls/bpo) : 0,
      target: innings === 2 ? Number(target) : null,
      runs_to_target: innings === 2 ? Math.max(0, Number(target)-score) : null });
    const suffix = context.category === "THE_HUNDRED" ? "hundred_" + context.gender + "_" + innings :
      "regular_" + context.category.toLowerCase() + "_" + context.gender + "_" + innings;
    const base = "checkpoint-models/" + suffix + "/";
    const winModel = getModel(bundle, base + "batting_team_win_probability.pkl");
    const runsModel = getModel(bundle, base + "future_runs.pkl");
    const wicketsModel = getModel(bundle, base + "future_wickets.pkl");
    const win = predict(winModel, featureRow(winModel, row)).probability;
    const futureRuns = Math.max(0, predict(runsModel, featureRow(runsModel, row)).value);
    const futureWickets = Math.max(0, Math.min(10-wickets, predict(wicketsModel, featureRow(wicketsModel, row)).value));
    const reports = winModel.metadata.models || {};
    const holdout = (reports.batting_team_win_probability || {}).holdout || {};
    const reliable = holdout.auc != null && holdout.accuracy != null && Number(holdout.auc) >= 0.60 && Number(holdout.accuracy) >= 0.55;
    return { available: true, win_probability_available: !!reliable, innings,
      checkpoint_balls: checkpointBalls, batting_team: batting, bowling_team: bowling,
      batting_team_win_probability_pct: reliable ? roundEven(win*100, 1) : null,
      bowling_team_win_probability_pct: reliable ? roundEven((1-win)*100, 1) : null,
      future_runs: roundEven(futureRuns, 1), future_wickets: roundEven(futureWickets, 1),
      projected_innings_total: roundEven(score+futureRuns, 1) };
  }
  function inferChaseStart(bundle, context, scenarioResult, target) {
    const firstCheckpoint = context.format_type === "ODI" ? 60 : context.format_type === "100BALL" ? 25 : 36;
    const profile = (context.chase_checkpoint_profile || {})[String(firstCheckpoint)];
    if (!profile) return null;
    const result = inferCheckpoint(
      bundle, context, scenarioResult, 2, firstCheckpoint,
      Number(profile.median_score), Number(profile.median_wickets), Number(target)
    );
    return Object.assign({}, result, {
      estimated_checkpoint_balls: firstCheckpoint,
      estimated_score: Number(profile.median_score),
      estimated_wickets: Number(profile.median_wickets),
      profile_sample_count: profile.sample_count,
      profile_source: profile.source
    });
  }
  root.CricketGuruBrowserModel = Object.freeze({ predict, getModel, inferMatch, inferCheckpoint, inferChaseStart, resolvePreMatchPrediction });
})(typeof window !== "undefined" ? window : globalThis);
