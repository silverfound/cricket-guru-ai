"""Read-only technical probe for direct Cricbuzz access from GitHub Actions.

This does not run predictions, train models, publish production data, or alter model files.
It makes a small number of requests and writes a diagnostic JSON report.
The main-branch workflow also runs this probe when this script changes.
"""
from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

import requests

# Make the repository root importable when this script is executed by path
# (python scripts/probe_cricbuzz_github.py) in GitHub Actions.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from scraper import (
    CRICBUZZ_HEADERS,
    enrich_cricbuzz_match,
    is_valid_match,
    parse_next_flight,
)

LIST_URLS = [
    "https://www.cricbuzz.com/cricket-match/live-scores",
    "https://www.cricbuzz.com/cricket-schedule/upcoming-series/international",
    "https://www.cricbuzz.com/cricket-schedule/upcoming-series/league",
]


def main() -> None:
    report = {
        "source": "Cricbuzz",
        "test_scope": "direct GitHub Actions runner access; no Render; no predictions; no training",
        "listing_endpoints": {},
        "parsed_match_count": 0,
        "sample_enrichment": [],
        "verdict": "inconclusive",
    }
    matches = []
    seen = set()

    for url in LIST_URLS:
        try:
            response = requests.get(url, headers=CRICBUZZ_HEADERS, timeout=(10, 25))
            endpoint = {"http_status": response.status_code, "bytes": len(response.content)}
            report["listing_endpoints"][url] = endpoint
            if response.ok:
                parsed = [m for m in parse_next_flight(response.text) if is_valid_match(m)]
                endpoint["parsed_valid_matches"] = len(parsed)
                for match in parsed:
                    mid = str(match.get("id") or "")
                    if mid and mid not in seen:
                        seen.add(mid)
                        matches.append(match)
        except Exception as exc:
            report["listing_endpoints"][url] = {
                "error": f"{type(exc).__name__}: {str(exc)[:180]}"
            }

    report["parsed_match_count"] = len(matches)

    # Enrich a maximum of six representative matches to keep the probe lightweight.
    ordered = sorted(
        matches,
        key=lambda m: (
            0 if m.get("category") == "live" else
            1 if m.get("category") == "upcoming" else 2
        )
    )[:6]

    for match in ordered:
        try:
            enriched = enrich_cricbuzz_match(dict(match))
            scorecards = enriched.get("scorecards") or []
            commentary = enriched.get("commentary") or []
            live = enriched.get("live_state") or {}
            report["sample_enrichment"].append({
                "match_id": str(enriched.get("id") or ""),
                "category": enriched.get("category"),
                "format": enriched.get("format"),
                "teams_present": bool(enriched.get("team1") and enriched.get("team2")),
                "ground_present": bool(enriched.get("venue")),
                "competition_present": bool(enriched.get("league")),
                "start_date_present": bool(enriched.get("startDate")),
                "details_status": enriched.get("details_status", "not_returned"),
                "toss_present": bool(enriched.get("toss_winner") and enriched.get("toss_decision")),
                "playing_xi_available": bool(enriched.get("playing_xi_available")),
                "playing_xi_count": len(enriched.get("playing_xi") or []),
                "playing_xi_http_status": enriched.get("playing_xi_http_status"),
                "pitch_report_available": bool(enriched.get("pitch_report_available")),
                "pitch_report_http_status": enriched.get("pitch_report_http_status"),
                "current_score_available": bool(enriched.get("current_score")),
                "current_score": enriched.get("current_score"),
                "live_score_present": bool(live),
                "scorecard_innings": len(scorecards),
                "commentary_entries": len(commentary),
                "result_present": bool(enriched.get("match_result")),
            })
        except Exception as exc:
            report["sample_enrichment"].append({
                "match_id": str(match.get("id") or ""),
                "error": f"{type(exc).__name__}: {str(exc)[:180]}",
            })

    statuses = Counter(x.get("details_status", "error") for x in report["sample_enrichment"])
    report["enrichment_status_counts"] = dict(statuses)
    report["samples_checked"] = len(report["sample_enrichment"])
    successful_listings = sum(
        1 for value in report["listing_endpoints"].values()
        if value.get("http_status") == 200
    )

    if successful_listings and matches and report["samples_checked"]:
        report["verdict"] = "direct_access_and_match_parsing_worked; completeness_requires_live_fixture_validation"
    elif successful_listings:
        report["verdict"] = "cricbuzz_reachable_but_no_valid_matches_parsed_in_this_run"
    else:
        report["verdict"] = "direct_access_failed_from_github_actions_runner"

    output = Path("cricbuzz_probe_report.json")
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
