"""Build a production snapshot directly from Cricbuzz on GitHub Actions.

Only the existing trained inference runtime is loaded. No training or model-file
writes are performed. If Cricbuzz fails, the previous snapshot is preserved.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from candidate_runtime import build_browser_feature_context, predict_match
from scraper import fetch_all_matches, get_debug

OUTPUT = ROOT / "data" / "matches.json"


def _norm(value: Any) -> str:
    return str(value or "").strip().casefold()


def _parse_start(value: Any):
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        number = int(raw)
        if number > 10**11:
            return datetime.fromtimestamp(number / 1000, tz=timezone.utc)
        if number > 10**9:
            return datetime.fromtimestamp(number, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _prediction_payload(match: dict[str, Any]) -> dict[str, Any] | None:
    category = match.get("model_category")
    gender = match.get("model_gender")
    fmt = match.get("model_format")
    match_date = match.get("model_match_date")
    venue = match.get("venue")
    team1, team2 = match.get("team1"), match.get("team2")
    if not all((category, gender, fmt, match_date, venue, team1, team2)):
        return None

    toss_winner = match.get("toss_winner")
    toss_decision = str(match.get("toss_decision") or "").strip().lower()
    if toss_decision in {"field", "bowl", "chase"}:
        toss_decision = "bowl"
    if toss_winner not in (team1, team2) or toss_decision not in {"bat", "bowl"}:
        toss_winner, toss_decision = None, None

    first_batting = match.get("first_innings_batting_team")
    if toss_winner and not first_batting:
        first_batting = toss_winner if toss_decision == "bat" else (
            team2 if _norm(toss_winner) == _norm(team1) else team1
        )

    payload = {
        "team1": team1,
        "team2": team2,
        "category": category,
        "gender": gender,
        "format_type": fmt,
        "venue": venue,
        "match_date": match_date,
        "competition": match.get("competition") or match.get("league") or "UNMAPPED",
        "event_name": match.get("event_name") or match.get("title") or "UNMAPPED",
        "source_city": match.get("source_city") or None,
        "description": match.get("match_result") or "",
        "status": match.get("status") or "",
        "state": match.get("state") or "",
    }
    if first_batting:
        payload["first_innings_batting_team"] = first_batting
    if toss_winner:
        payload["toss_winner"] = toss_winner
        payload["toss_decision"] = toss_decision
    return payload


def _fetch_source_tabs() -> dict[str, list[dict[str, Any]]]:
    matches = fetch_all_matches(force=True)
    debug = get_debug()
    listing_urls = (
        "https://www.cricbuzz.com/cricket-match/live-scores",
        "https://www.cricbuzz.com/cricket-schedule/upcoming-series/international",
        "https://www.cricbuzz.com/cricket-schedule/upcoming-series/league",
    )
    failed_urls = [url for url in listing_urls if debug.get(url) != 200]
    if failed_urls:
        raise RuntimeError(
            "One or more Cricbuzz listing feeds failed; refusing to publish a partial snapshot. "
            f"Failed: {failed_urls}; statuses: {debug}"
        )
    if not matches:
        raise RuntimeError(f"Cricbuzz returned no valid matches; last good snapshot preserved. Statuses: {debug}")
    return {
        key: [match for match in matches if match.get("category") == key]
        for key in ("live", "upcoming", "finished")
    }


def _enrich_group(matches: list[dict[str, Any]], predict: bool) -> list[dict[str, Any]]:
    output = []
    for source in matches:
        item = dict(source)
        item.pop("candidate_prediction", None)
        if not predict:
            output.append(item)
            continue
        payload = _prediction_payload(item)
        if payload is None:
            item["candidate_prediction"] = {
                "status": "unavailable",
                "reason": "Strict match identity is incomplete or this match format is unsupported.",
            }
        else:
            try:
                item["candidate_prediction"] = predict_match(payload)
                item["candidate_browser_context"] = build_browser_feature_context(payload)
            except (ValueError, FileNotFoundError) as exc:
                item["candidate_prediction"] = {"status": "unavailable", "reason": str(exc)}
            except Exception as exc:
                print(f"Prediction unavailable for {item.get('id')}: {type(exc).__name__}: {exc}")
                item["candidate_prediction"] = {
                    "status": "unavailable",
                    "reason": "Candidate prediction could not be calculated on this refresh.",
                }
        output.append(item)
    return output


def main() -> None:
    tabs = _fetch_source_tabs()
    now = datetime.now(timezone.utc)
    limit = now + timedelta(hours=24)
    upcoming = []
    for match in tabs["upcoming"]:
        start = _parse_start(match.get("startDate"))
        if start is not None and now <= start <= limit:
            upcoming.append(match)

    result = {
        "schema_version": 1,
        "generated_at": now.isoformat(),
        "source": "Cricbuzz direct via GitHub Actions",
        "prediction_engine": "existing trained Cricket Guru AI runtime on GitHub Actions",
        "tabs": {
            "live": _enrich_group(tabs["live"], True),
            "upcoming": _enrich_group(upcoming, True),
            "finished": _enrich_group(tabs["finished"], False),
        },
        "counts": {
            "live": len(tabs["live"]),
            "upcoming": len(upcoming),
            "finished": len(tabs["finished"]),
        },
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(OUTPUT)
    print(
        "Built direct-Cricbuzz snapshot: "
        f"live={len(tabs['live'])} upcoming_24h={len(upcoming)} finished={len(tabs['finished'])}"
    )


if __name__ == "__main__":
    main()
