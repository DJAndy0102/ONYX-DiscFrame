#!/usr/bin/env python3
"""Initialize a onyx-discframe project folder with resume state.

Creates: project.json, state.json, DECISIONS.md, QC_LOG.md, shotlist.json
(empty skeleton), and ledger.json, asset-registry.json and directories assets/ characters/ scenes/ shots/ audio/ edit/
delivery/. Re-running on an existing project reports current state instead of
overwriting (resume support).

Usage: init_project.py --name my-film [--out DIR] [--genre live_action]
       [--target-duration 50] [--budget 100]
Standard library only.
"""
import argparse
import unicodedata
import json
import os
import sys
from datetime import datetime, timezone

DIRS = ["characters", "scenes", "shots", "audio", "edit", "delivery"]
STAGES = ["parse", "character_lock", "geography", "storyboard", "validate",
          "prompts", "generate", "qc", "edit_sound", "continuity_provenance", "deliver"]


def ensure_layout(root):
    os.makedirs(os.path.join(root, "assets"), exist_ok=True)
    ledger = {key: {} for key in ("characters", "wardrobe", "props", "scenes",
                                  "time", "story", "screen_geography", "sound")}
    ledger["provenance"] = []
    for filename, payload in (("ledger.json", ledger), ("asset-registry.json", {"assets": []})):
        path = os.path.join(root, filename)
        try:
            with open(path, "x", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
        except FileExistsError:
            if not os.path.isfile(path):
                raise


def init_project(name, out, genre="live_action", target_duration=None, budget=None):
    if (not isinstance(name, str) or not name.strip() or name in (".", "..")
            or any(c in "/\\:" or unicodedata.category(c) == "Cc" for c in name)):
        raise ValueError("name must be a single project folder name")
    root = os.path.join(out, name)
    state_path = os.path.join(root, "state.json")
    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as fh:
            state = json.load(fh)
        if (not isinstance(state, dict) or type(state.get("stage_index")) is not int
                or not 0 <= state["stage_index"] < len(STAGES)
                or state.get("stage") != STAGES[state["stage_index"]]
                or not isinstance(state.get("shots", {}), dict)):
            raise ValueError("invalid state.json: check stage, stage_index and shots before resuming")
        ensure_layout(root)
        return root, state, False
    for d in DIRS:
        os.makedirs(os.path.join(root, d), exist_ok=True)
    ensure_layout(root)
    now = datetime.now(timezone.utc).isoformat()
    project = {
        "name": name, "genre": genre, "target_duration_s": target_duration,
        "budget_ceiling": budget, "max_retries_per_shot": 3,
        "main_screen_direction": "left_to_right", "axis_side": None,
        "created_at": now,
    }
    state = {
        "project": name, "stage_index": 0, "stage": STAGES[0],
        "shots": {}, "spent": 0.0, "updated_at": now,
        "note": "Update stage_index as stages complete; per-shot entries hold "
                "status, version, attempts, cost, selected_take for resume.",
    }
    shotlist = {"project": {k: project[k] for k in
                            ("name", "genre", "target_duration_s", "budget_ceiling",
                             "max_retries_per_shot", "main_screen_direction",
                             "axis_side")},
                "shots": []}
    for fname, payload in (("project.json", project), ("state.json", state),
                           ("shotlist.json", shotlist)):
        with open(os.path.join(root, fname), "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
    for fname, title in (("DECISIONS.md", "Decisions (defaults chosen without asking)"),
                         ("QC_LOG.md", "QC log (failures, retries, fixes)")):
        with open(os.path.join(root, fname), "w", encoding="utf-8") as fh:
            fh.write(f"# {title}\n\n")
    return root, state, True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--out", default=".")
    parser.add_argument("--genre", default="live_action")
    parser.add_argument("--target-duration", type=float, default=None)
    parser.add_argument("--budget", type=float, default=None)
    args = parser.parse_args(argv)
    try:
        root, state, created = init_project(args.name, args.out, args.genre,
                                            args.target_duration, args.budget)
    except (OSError, ValueError) as exc:
        print(f"cannot initialize: {exc}", file=sys.stderr)
        return 2
    print(f"{'created' if created else 'resuming'} project at {root}")
    print(f"stage: {state['stage']} (index {state['stage_index']}/{len(STAGES) - 1}), "
          f"shots tracked: {len(state.get('shots', {}))}, spent: {state.get('spent', 0)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
