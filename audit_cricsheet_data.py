"""Audit Cricsheet source quality before any model training.

Produces a compact JSON report and exits non-zero for structurally unsafe source data.
Does not alter model artifacts or production code.
"""
import collections
import glob
import json
import os
from datetime import date

DATA_DIR = "data/cricsheet"
REPORT = "research_candidate/data_quality_report.json"


def main():
    files = sorted(glob.glob(os.path.join(DATA_DIR, "*.json")))
    counts = collections.Counter()
    formats = collections.Counter()
    years = collections.Counter()
    venues = collections.Counter()
    gender = collections.Counter()
    bad_examples = collections.defaultdict(list)
    seen_ids = set()
    seen_fingerprints = set()

    for path in files:
        counts["files_seen"] += 1
        mid = os.path.basename(path).removesuffix(".json")
        if mid in seen_ids:
            counts["duplicate_file_ids"] += 1
        seen_ids.add(mid)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            counts["invalid_json"] += 1
            continue

        info = data.get("info") or {}
        teams = info.get("teams") or []
        outcome = info.get("outcome") or {}
        winner = outcome.get("winner")
        dates = info.get("dates") or []
        venue = info.get("venue")
        match_type = str(info.get("match_type") or "").upper()
        gender_value = str(info.get("gender") or "unknown").lower()
        toss = info.get("toss") or {}
        innings = data.get("innings") or []

        gender[gender_value] += 1
        formats[match_type or "MISSING"] += 1
        valid_teams = (
            isinstance(teams, list) and len(teams) == 2
            and all(isinstance(t, str) and t.strip() for t in teams)
            and teams[0] != teams[1]
        )
        if not valid_teams:
            counts["invalid_team_identity"] += 1
            if len(bad_examples["invalid_team_identity"]) < 5:
                bad_examples["invalid_team_identity"].append(mid)
        if winner and (not valid_teams or winner not in teams):
            counts["winner_not_in_teams"] += 1
            if len(bad_examples["winner_not_in_teams"]) < 5:
                bad_examples["winner_not_in_teams"].append(mid)
        if valid_teams and dates:
            event = info.get("event") or {}
            event_name = event.get("name", "") if isinstance(event, dict) else ""
            fingerprint = (str(dates[0]), tuple(sorted(teams)), str(venue or "").strip().lower(), match_type, str(event_name))
            if fingerprint in seen_fingerprints:
                counts["duplicate_match_fingerprints"] += 1
                if len(bad_examples["duplicate_match_fingerprints"]) < 5:
                    bad_examples["duplicate_match_fingerprints"].append(mid)
            seen_fingerprints.add(fingerprint)
        if not winner:
            counts["no_winner_or_no_result"] += 1
        if not dates:
            counts["missing_date"] += 1
        else:
            try:
                parsed = date.fromisoformat(str(dates[0]))
                years[str(parsed.year)] += 1
            except Exception:
                counts["invalid_date"] += 1
                if len(bad_examples["invalid_date"]) < 5: bad_examples["invalid_date"].append(mid)
        if not venue or not str(venue).strip():
            counts["missing_venue"] += 1
        else:
            venues[str(venue).strip()] += 1
        if toss.get("winner") not in teams or toss.get("decision") not in ("bat", "bowl"):
            counts["missing_or_invalid_toss"] += 1
        if not isinstance(innings, list) or len(innings) < 2:
            counts["fewer_than_two_innings"] += 1
        else:
            innings_teams = [inn.get("team") for inn in innings if isinstance(inn, dict)]
            if not valid_teams or any(team not in teams for team in innings_teams):
                counts["innings_team_identity_errors"] += 1
            if len(set(innings_teams)) < 2:
                counts["innings_do_not_cover_both_teams"] += 1
        if winner and isinstance(teams, list) and len(teams) == 2 and winner in teams:
            counts["completed_winner_matches"] += 1
        counts["deliveries"] += sum(
            len(over.get("deliveries") or [])
            for inn in innings if isinstance(inn, dict)
            for over in (inn.get("overs") or []) if isinstance(over, dict)
        )

    total = counts["files_seen"]
    critical = (
        counts["invalid_json"] + counts["invalid_team_identity"]
        + counts["winner_not_in_teams"] + counts["invalid_date"]
        + counts["innings_team_identity_errors"] + counts["innings_do_not_cover_both_teams"]
    )
    report = {
        "source": "Cricsheet JSON archives (ODI, T20, The Hundred)",
        "files_seen": total,
        "completed_winner_matches": counts["completed_winner_matches"],
        "counts": dict(counts),
        "format_raw_counts": dict(formats),
        "gender_counts": dict(gender),
        "year_counts": dict(sorted(years.items())),
        "distinct_venues": len(venues),
        "top_venues": venues.most_common(15),
        "critical_record_errors": critical,
        "examples": dict(bad_examples),
        "training_gate": "pass" if total > 0 and critical == 0 else "fail",
        "notes": [
            "Missing toss is measured separately; it must not be silently imputed for pre-toss predictions.",
            "Raw match_type counts are retained so T20I, T20 domestic and Hundred scope can be checked.",
            "Training excludes records with missing/invalid dates, invalid toss, invalid winner/team identity, or unusable innings.",
            "Duplicate fingerprints are flagged for review; venue/event names can legitimately repeat across separate matches.",
            "This audit validates source structure and identity, not whether Cricsheet covers every real-world match."
        ]
    }
    os.makedirs("research_candidate", exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("DATA QUALITY AUDIT")
    print(f"Files: {total} | completed winner matches: {counts['completed_winner_matches']} | deliveries: {counts['deliveries']}")
    print(f"Critical errors: {critical} | missing/invalid toss: {counts['missing_or_invalid_toss']} | missing venue: {counts['missing_venue']}")
    print(f"Formats: {dict(formats)} | gender: {dict(gender)} | years: {dict(sorted(years.items()))}")
    print(f"Training gate: {report['training_gate']} | report: {REPORT}")
    if report["training_gate"] != "pass":
        raise SystemExit("Data quality gate failed; model training blocked.")


if __name__ == "__main__":
    main()
