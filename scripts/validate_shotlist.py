#!/usr/bin/env python3
"""Deterministic shotlist validation for the onyx-discframe skill.

Checks the hard rules that can be verified without generating anything:
space fusion, axis crossing, screen-direction flips, entry/exit continuity,
teleporting between locations, identity-block drift, shot duration,
one-action/one-move discipline, retry and budget gates. Also checks timed-beat
structure, reference-asset binding against the registry, explicit sound
design/suppression, extension-chain length, continuity-ledger delta domains,
and aspect-ratio consistency across a sequence.

Usage: validate_shotlist.py SHOTLIST.json [--json]
Exit code 0 = no errors (warnings allowed), 1 = errors found, 2 = bad input.
Standard library only.
"""
import argparse
from core.paths import is_file_stem
from core.validation import sha256_canonical, read_json, canonical_json_dumps
from pathlib import Path
from copy import deepcopy
import json
import re
import sys
from schema_check import shotlist_issues

REQUIRED_SHOT_FIELDS = [
    "shot_id", "duration_s", "space", "shot_type", "camera_move", "action",
    "screen_direction", "axis_side", "start_location", "end_location",
    "cut_reason",
]
ESTABLISHING_TYPES = {"establishing", "master", "threshold", "insert", "cutaway"}
TELEPORT_EXEMPT = ESTABLISHING_TYPES | {"tracking"}
DIRECTIONS = {"left_to_right", "right_to_left", "static"}
LEDGER_DOMAINS = {"characters", "wardrobe", "props", "scenes", "time",
                  "story", "screen_geography", "sound", "provenance"}
TAG_RE = re.compile(r"\[([a-z][a-z0-9_]*)\]|(@(?:Image|Video|Audio)\d+)")
_SHOTLIST_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "shotlist.schema.json"


def _emit_unknown_field_warnings(data: dict, warn_fn) -> None:
    """Emit non-blocking UNKNOWN_FIELD warnings for keys undefined in schemas/shotlist.schema.json (F2.7)."""
    schema = json.loads(_SHOTLIST_SCHEMA_PATH.read_text(encoding="utf-8"))
    top_props = set((schema.get("properties") or {}).keys())
    proj_props = set(((schema.get("properties") or {}).get("project") or {}).get("properties", {}).keys())
    shot_item_props = ((schema.get("properties") or {}).get("shots") or {}).get("items", {}).get("properties", {})
    shot_props = set(shot_item_props.keys())
    sound_props = set((shot_item_props.get("sound_design") or {}).get("properties", {}).keys())
    beat_props = set(((shot_item_props.get("timed_beats") or {}).get("items") or {}).get("properties", {}).keys())
    asset_props = set((((schema.get("properties") or {}).get("asset_registry") or {}).get("items") or {}).get("properties", {}).keys())

    for k in data:
        if k not in top_props:
            warn_fn("UNKNOWN_FIELD", None, f"unknown top-level field '{k}' not defined in shotlist.schema.json")
    if isinstance(data.get("project"), dict):
        for k in data["project"]:
            if k not in proj_props:
                warn_fn("UNKNOWN_FIELD", None, f"unknown project field 'project.{k}' not defined in shotlist.schema.json")
    if isinstance(data.get("asset_registry"), list):
        for idx, entry in enumerate(data["asset_registry"]):
            if isinstance(entry, dict):
                for k in entry:
                    if k not in asset_props:
                        warn_fn("UNKNOWN_FIELD", None, f"unknown asset_registry[{idx}] field '{k}' not defined in shotlist.schema.json")
    if isinstance(data.get("shots"), list):
        for shot in data["shots"]:
            if not isinstance(shot, dict):
                continue
            sid = shot.get("shot_id", "<missing>")
            for k in shot:
                if k not in shot_props:
                    warn_fn("UNKNOWN_FIELD", sid, f"unknown shot field '{k}' not defined in shotlist.schema.json")
            if isinstance(shot.get("sound_design"), dict):
                for k in shot["sound_design"]:
                    if k not in sound_props:
                        warn_fn("UNKNOWN_FIELD", sid, f"unknown sound_design field '{k}' not defined in shotlist.schema.json")
            if isinstance(shot.get("timed_beats"), list):
                for b in shot["timed_beats"]:
                    if isinstance(b, dict):
                        for k in b:
                            if k not in beat_props:
                                warn_fn("UNKNOWN_FIELD", sid, f"unknown timed_beats field '{k}' not defined in shotlist.schema.json")


def validate(data):
    errors, warnings = [], []

    def err(code, shot, msg):
        errors.append({"code": code, "shot_id": shot, "message": msg})

    def warn(code, shot, msg):
        warnings.append({"code": code, "shot_id": shot, "message": msg})

    structural = shotlist_issues(data)
    for path, kind, message in structural:
        sid = None
        if len(path) > 1 and path[0] == "shots" and isinstance(path[1], int):
            shot = data["shots"][path[1]]
            if isinstance(shot, dict):
                sid = shot.get("shot_id")
        code = "RETRY_LIMIT" if path == ("project", "max_retries_per_shot") else "BAD_STRUCTURE"
        err(code, sid, f"{'.'.join(map(str, path))}: {message}")
    if not isinstance(data, dict) or not isinstance(data.get("shots"), list):
        return errors, warnings

    _emit_unknown_field_warnings(data, warn)

    # Preserve structural failures but isolate unsafe values to their own fields.
    # Drop a malformed array element as a unit, without shifting sibling indices.
    if structural:
        data = deepcopy(data)
        for path, kind, _ in structural:
            if kind not in ("type", "enum", "pattern"):
                continue
            if path[0] == "asset_registry" and len(path) > 1:
                data["asset_registry"][path[1]] = None
            elif path[0] == "shots" and len(path) >= 3:
                shot = data["shots"][path[1]]
                field = path[2]
                if field not in ("action", "camera_move"):
                    shot.pop(field, None)
            elif len(path) == 2 and path[0] == "project":
                data["project"].pop(path[1], None)
            elif len(path) == 1:
                data.pop(path[0], None)

    project = data.get("project", {})
    main_direction = project.get("main_screen_direction", "left_to_right")
    axis_side = project.get("axis_side")
    allow_long = bool(project.get("allow_long_shots"))
    budget = project.get("budget_ceiling")
    max_retry = project.get("max_retries_per_shot", 3)
    if max_retry > 3:
        err("RETRY_LIMIT", None, f"max_retries_per_shot={max_retry} exceeds hard cap 3")

    registry_ids = [a["asset_id"] for a in data.get("asset_registry", [])
                    if isinstance(a, dict) and "asset_id" in a]
    registry = set(registry_ids)
    if len(registry_ids) != len(registry):
        err("DUPLICATE_ASSET_ID", None, "duplicate reference asset IDs")
    vendor_tags = [a["vendor_tag"] for a in data.get("asset_registry", [])
                   if isinstance(a, dict) and "asset_id" in a and "vendor_tag" in a]
    if len(vendor_tags) != len(set(vendor_tags)):
        err("DUPLICATE_VENDOR_TAG", None, "duplicate vendor tag bindings")
    require_sound = bool(project.get("require_sound_design"))
    aspect = project.get("aspect_ratio")

    seen_ids, identity_seen = set(), {}
    total_cost, total_duration = 0.0, 0.0
    prev = None

    for shot in data["shots"]:
        if not isinstance(shot, dict):
            prev = None
            continue
        sid = shot.get("shot_id", "<missing>")
        for field in REQUIRED_SHOT_FIELDS:
            if shot.get(field) is None or (isinstance(shot[field], str) and not shot[field].strip()):
                err("MISSING_FIELD", sid, f"required field '{field}' missing or empty")
        if sid in seen_ids:
            err("DUPLICATE_SHOT_ID", sid, "shot_id used more than once")
        seen_ids.add(sid)
        if isinstance(sid, str) and sid.strip() and sid != "<missing>" and not is_file_stem(sid):
            warn("BAD_SHOT_ID", sid, "cannot be rendered: shot_id becomes part of file names; "
                 "leave out / \\ : < > \" | ? *, control characters and names Windows reserves")

        dur = shot.get("duration_s")
        if isinstance(dur, (int, float)):
            total_duration += dur
            if dur < 2 or dur > 8:
                (warn if allow_long else err)(
                    "DURATION", sid, f"duration {dur}s outside 2-8s shot discipline")
        elif dur is not None:
            err("DURATION", sid, "duration_s must be a number")

        if isinstance(shot.get("action"), list) and len(shot["action"]) > 1:
            err("MULTI_ACTION", sid, "one shot, one main action; split the shot")
        if isinstance(shot.get("camera_move"), list) and len(shot["camera_move"]) > 1:
            err("MULTI_MOVE", sid, "one shot, one main camera move; split the shot")

        forbidden = set(shot.get("space_forbidden_objects", []))
        visible = set(shot.get("visible_objects", []))
        fused = sorted(forbidden & visible)
        if fused:
            err("SPACE_FUSION", sid,
                f"objects {fused} do not belong in space '{shot.get('space')}'")

        direction = shot.get("screen_direction")
        if shot.get("axis_reset"):
            axis_side = shot.get("axis_side") or axis_side
            main_direction = None if direction == "static" else direction
        elif main_direction is None and direction in DIRECTIONS and direction != "static":
            main_direction = direction
        if direction not in DIRECTIONS:
            err("BAD_DIRECTION", sid, f"screen_direction '{direction}' not in {sorted(DIRECTIONS)}")
        elif (direction != "static" and direction != main_direction
              and not shot.get("axis_reset")):
            err("DIRECTION_FLIP", sid,
                f"screen direction {direction} flips main direction {main_direction} "
                "without an axis-reset master shot")

        if axis_side and shot.get("axis_side") not in (axis_side, None) \
                and not shot.get("axis_reset"):
            err("AXIS_CROSS", sid,
                f"camera on '{shot.get('axis_side')}' side, active axis side is "
                f"'{axis_side}', no axis_reset declared")

        for char, block in (shot.get("identity_blocks") or {}).items():
            if char in identity_seen and identity_seen[char] != block:
                err("IDENTITY_DRIFT", sid,
                    f"identity block for '{char}' differs from earlier shots; "
                    "it must be verbatim in every shot")
            identity_seen.setdefault(char, block)

        dialogue = (shot.get("dialogue") or "").strip()
        if len(dialogue) > 40:
            warn("LONG_DIALOGUE", sid,
                 "dialogue over 40 characters in one shot; split or shorten")

        cost = shot.get("estimated_cost")
        if isinstance(cost, (int, float)):
            total_cost += cost
        elif budget is not None:
            err("COST_UNSPECIFIED", sid, "budgeted shot requires estimated_cost")

        # --- timed beats ---
        beats = shot.get("timed_beats")
        if beats is not None:
            if not isinstance(beats, list) or not beats:
                err("BEATS_EMPTY", sid, "timed_beats must be a non-empty list")
            else:
                cursor = 0.0
                for beat in beats:
                    start, end = beat.get("start_s"), beat.get("end_s")
                    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                        err("BEAT_RANGE", sid, "each beat needs numeric start_s/end_s")
                        continue
                    if end <= start:
                        err("BEAT_RANGE", sid, f"beat {start}-{end}s ends before it starts")
                    if start < cursor - 1e-9:
                        err("BEAT_OVERLAP", sid,
                            f"beat starting {start}s overlaps previous beat ending {cursor}s")
                    if start > cursor + 1e-9:
                        warn("BEAT_GAP", sid, f"gap {cursor}-{start}s has no beat")
                    if end - start > 10:
                        warn("BEAT_TOO_LONG", sid,
                             f"beat {start}-{end}s exceeds ~10s quality sweet spot; split it")
                    if isinstance(dur, (int, float)) and end > dur + 1e-9:
                        err("BEAT_BEYOND_SHOT", sid,
                            f"beat ends {end}s beyond shot duration {dur}s")
                    if not beat.get("action", "").strip():
                        err("BEAT_NO_ACTION", sid, "each beat needs one action")
                    cursor = max(cursor, end)

        # --- asset binding ---
        for asset_id in shot.get("asset_refs", []) or []:
            if asset_id not in registry:
                err("REF_UNBOUND", sid,
                    f"asset_ref '{asset_id}' is not in the asset registry")
        prompt = shot.get("prompt") or ""
        for match in TAG_RE.finditer(prompt):
            tag = match.group(1) or match.group(2)
            if tag not in (vendor_tags if match.group(2) else registry):
                err("REF_UNBOUND", sid,
                    f"prompt binds {match.group(0)} which is not in the asset registry")

        # --- explicit sound design / suppression ---
        sound = shot.get("sound_design")
        if require_sound and not sound:
            err("SOUND_UNSPECIFIED", sid,
                "project requires explicit sound design (or suppression) per shot")
        if sound is not None:
            speech = sound.get("speech", "").strip().lower()
            suppressed = speech in ("", "none", "no_speech", "no_audio", "silent")
            if dialogue and suppressed:
                err("SOUND_CONFLICT", sid,
                    "shot has dialogue but sound_design suppresses speech")
            if not dialogue and not suppressed:
                warn("SOUND_UNWRITTEN_DIALOGUE", sid,
                     "sound_design allows speech but no dialogue is written; "
                     "native-audio models may invent lines")

        # --- extension chain + aspect consistency ---
        chain = shot.get("extension_chain")
        if isinstance(chain, int) and chain > 3:
            warn("EXTENSION_CHAIN_LONG", sid,
                 f"extension hop {chain}: handovers dull audio and shift color; "
                 "prefer a cut or fewer/longer extensions")
        if aspect and shot.get("aspect_ratio") not in (None, aspect):
            err("ASPECT_CHANGE", sid,
                f"aspect_ratio {shot.get('aspect_ratio')} differs from project "
                f"{aspect}; mid-sequence changes force character reinterpretation")

        # --- continuity-ledger deltas ---
        for domain in (shot.get("ledger_delta") or {}):
            if domain not in LEDGER_DOMAINS:
                err("LEDGER_DOMAIN", sid,
                    f"ledger_delta domain '{domain}' not in {sorted(LEDGER_DOMAINS)}")

        if prev is not None:
            prev_exit, entry = prev.get("exit_side"), shot.get("entry_side")
            if shot.get("axis_reset"):
                prev_exit = None
            if prev_exit == "right" and entry not in (None, "left"):
                err("ENTRY_EXIT_MISMATCH", sid,
                    f"previous shot exits right, this shot enters from '{entry}'; "
                    "same-direction travel must enter from the left")
            if prev_exit == "left" and entry not in (None, "right"):
                err("ENTRY_EXIT_MISMATCH", sid,
                    f"previous shot exits left, this shot enters from '{entry}'; "
                    "same-direction travel must enter from the right")
            if shot.get("start_location") != prev.get("end_location") \
                    and shot.get("shot_type") not in TELEPORT_EXEMPT:
                err("TELEPORT", sid,
                    f"starts at '{shot.get('start_location')}' but previous shot "
                    f"ended at '{prev.get('end_location')}' with no insert/cutaway/"
                    "establishing shot to cover the move")
            if shot.get("space") != prev.get("space") \
                    and shot.get("shot_type") not in ESTABLISHING_TYPES | {"tracking"}:
                err("SPACE_CHANGE_WITHOUT_ESTABLISHING", sid,
                    f"space changes {prev.get('space')} -> {shot.get('space')} on a "
                    f"'{shot.get('shot_type')}' shot; cross spaces via threshold, "
                    "establishing, master, insert, or cutaway")
        prev = shot

    if budget is not None and total_cost > budget:
        err("BUDGET_EXCEEDED", None,
            f"estimated total cost {total_cost} exceeds budget ceiling {budget}")
    elif budget is not None and total_cost > 0.8 * budget:
        warn("BUDGET_80", None,
             f"estimated cost {total_cost} is over 80% of budget ceiling {budget}")

    target = project.get("target_duration_s")
    if target and abs(total_duration - target) > 0.25 * target:
        warn("TOTAL_DURATION", None,
             f"shots total {total_duration}s vs target {target}s (>25% off)")

    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shotlist")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    try:
        data = read_json(Path(args.shotlist))
    except (OSError, ValueError, RecursionError) as exc:
        print(f"cannot read shotlist: {exc}", file=sys.stderr)
        return 2
    errors, warnings = validate(data)
    if args.json:
        report = dict(errors=errors, warnings=warnings, shotlist_sha256=sha256_canonical(data))
        sys.stdout.buffer.write((canonical_json_dumps(report)+'\n').encode())
    else:
        for item in errors:
            print(f"ERROR [{item['code']}] {item['shot_id']}: {item['message']}")
        for item in warnings:
            print(f"WARN  [{item['code']}] {item['shot_id']}: {item['message']}")
        shots = data.get("shots") if isinstance(data, dict) else None
        print(f"{len(errors)} error(s), {len(warnings)} warning(s), "
              f"{len(shots) if isinstance(shots, list) else 0} shot(s)")
    return 1 if errors or (args.strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
