#!/usr/bin/env python3
"""Check a scene decision card against its shotlist.

Verifies structure and references only: known contract version, shots that
exist, must-keep events that keep every shot they need, observed edits that name
their source, and artistic approval that names a reviewer and evidence.
It cannot judge whether a decision is good. It writes nothing and runs nothing.

Usage: check_scene.py CARD.json --shotlist SHOTLIST.json [--json] [--strict]
Exit code 0 = no errors (warnings allowed), 1 = errors found, 2 = bad input.
Standard library only.
"""
import argparse
from collections import Counter
from pathlib import Path
import sys

from core.validation import canonical_json_dumps, read_json
from schema_check import issues

SCHEMA = Path(__file__).resolve().parent.parent / "schemas" / "scene-decision.schema.json"
CRAFT_FIELDS = ("new_information", "feeling", "reaction", "cut_on")


def check_scene(card, shotlist):
    errors, warnings = [], []

    def add(bucket, code, shot_id, message):
        bucket.append({"code": code, "shot_id": shot_id, "message": message})

    for path, _kind, message in issues(card, read_json(SCHEMA)):
        code = "UNKNOWN_CONTRACT" if path == ("contract_version",) else "BAD_CARD"
        add(errors, code, None, f"{'.'.join(map(str, path)) or 'card'}: {message}")
    plan = shotlist.get("shots") if isinstance(shotlist, dict) else None
    if not isinstance(plan, list):
        add(errors, "BAD_SHOTLIST", None, "shotlist has no shots list")
    if errors:
        return errors, warnings

    known = {s.get("shot_id") for s in plan if isinstance(s, dict)}
    counts = Counter(s["shot_id"] for s in card["shots"])
    for sid, n in counts.items():
        if n > 1:
            add(errors, "DUPLICATE_SHOT", sid, "shot has more than one decision")
    used = [(s["shot_id"], "shots") for s in card["shots"]]
    used += [(sid, "rhythm") for p in card["intent"]["rhythm"] for sid in p["shot_ids"]]
    used += [(sid, "must_events") for e in card["must_events"] for sid in e["shot_ids"]]
    used += [(e["shot_id"], "edit_plan") for e in card.get("edit_plan", [])]
    for sid, where in dict.fromkeys(used):
        if sid not in known:
            add(errors, "UNKNOWN_SHOT", sid, f"{where} names a shot missing from the shotlist")
        elif sid not in counts:
            add(errors, "UNDECIDED_SHOT", sid, f"{where} names a shot with no decision")

    dropped = {s["shot_id"] for s in card["shots"] if s["delete_test"] == "drop"}
    for event in card["must_events"]:
        for sid in event["shot_ids"]:
            if sid in dropped:
                add(errors, "EVENT_LOST", sid, f"must-keep event '{event['event_id']}' needs this shot, but it is dropped")
    if all(r["method"] == card["montage"]["method"] for r in card["montage"]["rejected"]):
        add(errors, "NO_ALTERNATIVE", None, "rejected montage methods repeat the chosen one")

    for edit in card.get("edit_plan", []):
        if edit["out_s"] <= edit["in_s"]:
            add(errors, "BAD_RANGE", edit["shot_id"], "out_s must be after in_s")
        if (edit["state"] == "observed") != (edit["time_source"] == "measured"):
            add(errors, "BAD_TIME_SOURCE", edit["shot_id"], "observed timing is measured; planned timing is not")
        if edit["state"] == "observed" and "source_sha256" not in edit:
            add(errors, "NO_SOURCE", edit["shot_id"], "observed timecodes need source_sha256")
        if edit["state"] == "planned" and "source_sha256" in edit:
            add(errors, "PLANNED_WITH_SOURCE", edit["shot_id"], "planned timing cannot claim a source")

    review = card["review"]
    if review["status"] == "PASS" and not (review.get("reviewer") and review.get("evidence")):
        add(errors, "UNPROVEN_PASS", None, "PASS needs a reviewer and timecoded evidence")

    for field in CRAFT_FIELDS:
        repeats = Counter(" ".join(s[field].lower().split()) for s in card["shots"])
        for text, n in repeats.items():
            if n > 1:
                add(warnings, "BOILERPLATE", None, f"{field} is identical in {n} shots: '{text[:60]}'")
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("card")
    parser.add_argument("--shotlist", required=True)
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    try:
        card, shotlist = read_json(Path(args.card)), read_json(Path(args.shotlist))
    except (OSError, ValueError, RecursionError) as exc:
        print(f"cannot read input: {exc}", file=sys.stderr)
        return 2
    errors, warnings = check_scene(card, shotlist)
    if args.json:
        sys.stdout.buffer.write((canonical_json_dumps({"errors": errors, "warnings": warnings}) + "\n").encode())
    else:
        for label, rows in (("ERROR", errors), ("WARN ", warnings)):
            for row in rows:
                print(f"{label} [{row['code']}] {row['shot_id']}: {row['message']}")
        print(f"{len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors or (args.strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
