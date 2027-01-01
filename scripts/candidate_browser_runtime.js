/* Browser evaluator for exported LightGBM candidate tree models.
 * No server/API calls. Input feature rows must use the exported training schema.
 */
(function (root) {
  "use strict";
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
      goLeft = accepted.includes(code);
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
  root.CricketGuruBrowserModel = Object.freeze({ predict, getModel });
})(typeof window !== "undefined" ? window : globalThis);
