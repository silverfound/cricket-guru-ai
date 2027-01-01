"""Build the static production prediction snapshot on GitHub Actions.

Render is treated strictly as the Cricbuzz data source. All model inference in
this script runs on the ephemeral GitHub Actions runner.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from candidate_runtime import predict_match

OUTPUT = ROOT / "docs" / "data" / "matches.json"
DEFAULT_DATA_URL = "https://cricket-guru-ai.onrender.com/matches"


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


def _fetch_render_data() -> dict[str, Any]:
    url = (os.environ.get("CRICKET_GURU_DATA_URL") or DEFAULT_DATA_URL).strip()
    response = requests.get(url, timeout=(10, 45), headers={"Accept": "application/json"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("tabs"), dict):
        raise ValueError("Render data endpoint did not return the expected tabs object.")
    return payload


def _enrich_group(matches: list[dict[str, Any]], *, predict: bool) -> list[dict[str, Any]]:
    output = []
    for source in matches:
        item = dict(source)
        item.pop("candidate_prediction", None)
        if not predict:
            output.append(item)
            continue
        model_payload = _prediction_payload(item)
        if model_payload is None:
            item["candidate_prediction"] = {
                "status": "unavailable",
                "reason": "Strict match identity is incomplete or this match format is unsupported.",
            }
        else:
            try:
                item["candidate_prediction"] = predict_match(model_payload)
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
    raw = _fetch_render_data()
    tabs = raw["tabs"]
    now = datetime.now(timezone.utc)
    upcoming_limit = now + timedelta(hours=24)

    live = tabs.get("live") or []
    upcoming = []
    for match in tabs.get("upcoming") or []:
        start = _parse_start(match.get("startDate"))
        if start is not None and now <= start <= upcoming_limit:
            upcoming.append(match)

    # Finished matches remain visible, but are deliberately never sent to inference.
    finished = tabs.get("finished") or []

    result = {
        "schema_version": 1,
        "generated_at": now.isoformat(),
        "source": "Render data-only endpoint (Cricbuzz primary)",
        "prediction_engine": "existing Cricket Guru AI candidate runtime on GitHub Actions",
        "tabs": {
            "live": _enrich_group(live, predict=True),
            "upcoming": _enrich_group(upcoming, predict=True),
            "finished": _enrich_group(finished, predict=False),
        },
        "counts": {
            "live": len(live),
            "upcoming": len(upcoming),
            "finished": len(finished),
        },
    }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(OUTPUT)
    print(
        "Published snapshot:",
        f"live={len(live)}",
        f"upcoming_24h={len(upcoming)}",
        f"finished={len(finished)}",
        f"path={OUTPUT.relative_to(ROOT)}",
    )


if __name__ == "__main__":
    main()
