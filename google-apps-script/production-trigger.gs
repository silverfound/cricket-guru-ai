/**
 * Starts the Cricket Guru AI production-predictions workflow.
 *
 * Store a fine-grained GitHub token in Apps Script:
 * Project Settings -> Script properties -> GITHUB_TOKEN
 * Required repository permissions: Actions (read and write).
 */
const CRICKET_GURU_OWNER = "silverfound";
const CRICKET_GURU_REPO = "cricket-guru-ai";
const CRICKET_GURU_WORKFLOW = "production-predictions.yml";
const CRICKET_GURU_REF = "main";
const CRICKET_GURU_HANDLER = "triggerCricketGuruProduction";

function triggerCricketGuruProduction() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;

  try {
    const token = PropertiesService.getScriptProperties().getProperty("GITHUB_TOKEN");
    if (!token) throw new Error("Missing GITHUB_TOKEN in Script Properties.");

    const base = "https://api.github.com/repos/" +
      CRICKET_GURU_OWNER + "/" + CRICKET_GURU_REPO;
    const headers = {
      Authorization: "Bearer " + token,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28"
    };

    // Do not queue another prediction run while one is already active.
    const runsResponse = UrlFetchApp.fetch(
      base + "/actions/workflows/" + CRICKET_GURU_WORKFLOW +
      "/runs?branch=" + encodeURIComponent(CRICKET_GURU_REF) + "&per_page=10",
      { method: "get", headers: headers, muteHttpExceptions: true }
    );
    if (runsResponse.getResponseCode() !== 200) {
      throw new Error("GitHub workflow status check failed: " +
        runsResponse.getResponseCode() + " " + runsResponse.getContentText());
    }

    const runs = JSON.parse(runsResponse.getContentText()).workflow_runs || [];
    const active = runs.some(function (run) {
      return run.head_branch === CRICKET_GURU_REF &&
        ["queued", "in_progress", "waiting", "requested"].indexOf(run.status) >= 0;
    });
    if (active) {
      console.log("Skipped: a production prediction run is already active.");
      return;
    }

    const dispatchResponse = UrlFetchApp.fetch(
      base + "/actions/workflows/" + CRICKET_GURU_WORKFLOW + "/dispatches",
      {
        method: "post",
        headers: headers,
        contentType: "application/json",
        payload: JSON.stringify({ ref: CRICKET_GURU_REF }),
        muteHttpExceptions: true
      }
    );
    if (dispatchResponse.getResponseCode() !== 204) {
      throw new Error("GitHub workflow dispatch failed: " +
        dispatchResponse.getResponseCode() + " " +
        dispatchResponse.getContentText());
    }
    console.log("Production prediction workflow dispatched.");
  } finally {
    lock.releaseLock();
  }
}

/**
 * Run once manually after adding GITHUB_TOKEN to Script Properties.
 * Replaces this script's existing trigger with a one-minute trigger.
 */
function installOneMinuteProductionTrigger() {
  ScriptApp.getProjectTriggers().forEach(function (trigger) {
    if (trigger.getHandlerFunction() === CRICKET_GURU_HANDLER) {
      ScriptApp.deleteTrigger(trigger);
    }
  });
  ScriptApp.newTrigger(CRICKET_GURU_HANDLER).timeBased().everyMinutes(1).create();
}
