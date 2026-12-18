#!/usr/bin/env python3
"""Score inspected shots, not pixels/audio. Missing evidence fails closed.
CLI: qc_score.py INPUT [--template | --shotlist PLAN]. Exit 0 pass, 1 fail, 2 malformed.
Use --shotlist for final delivery to verify the exact shot set and N/A context.
"""
import argparse
import json
import sys

DIMENSIONS = {
    "space_fusion_free": (3, 5), "identity_consistency": (3, 4),
    "axis_direction": (2, 5), "background_consistency": (1, 3),
    "temporal_flicker_free": (1, 3), "motion_smoothness": (1, 3),
    "prompt_adherence": (2, 4), "aesthetic_quality": (1, 3),
    "dialogue_verbatim": (2, 5), "audio_sync": (1, 4),
}
HARD_FAIL = {"space_fusion_free", "axis_direction", "dialogue_verbatim"}
PASS_WEIGHTED = 4.5
NA_CONTEXT = {"dialogue_verbatim": "has_dialogue", "audio_sync": "has_audio"}


def text_ok(value):
    return isinstance(value, str) and bool(value.strip())


def valid_number(value):
    return type(value) in (int, float) and 0 <= value <= 5


def shot_index(data):
    if not isinstance(data, dict) or not isinstance(data.get("shots"), list) or not data["shots"]:
        raise ValueError("expected a non-empty shots list")
    index = {}
    for shot in data["shots"]:
        if not isinstance(shot, dict) or not text_ok(shot.get("shot_id")):
            raise ValueError("each shot requires a non-empty shot_id")
        if shot["shot_id"] in index:
            raise ValueError(f"duplicate shot_id: {shot['shot_id']}")
        index[shot["shot_id"]] = shot
    return index


def context_for(shot):
    dialogue = text_ok(shot.get("dialogue"))
    sound = shot.get("sound_design")
    # Missing sound plan is unknown, not silent. Explicit four-way suppression only.
    tracks = ("speech", "effects", "ambience", "music")
    values = [sound.get(k) for k in tracks] if isinstance(sound, dict) else []
    labels = [v.strip().lower() for v in values if text_ok(v)]
    suppressed = {"none", "no_speech", "no_audio", "silent"}
    silent = len(labels) == len(tracks) and all(v in suppressed for v in labels)
    explicit_audio = any(v not in suppressed for v in labels)
    if silent and dialogue:
        raise ValueError("dialogue conflicts with explicitly silent plan")
    return {"has_dialogue": dialogue, "has_audio": True if dialogue or explicit_audio else
            (False if silent else None)}


def template(shotlist):
    return {"shots": [{"shot_id": sid, "scores": {d: None for d in DIMENSIONS},
                       "context": context_for(s), "na_reasons": {}}
                      for sid, s in shot_index(shotlist).items()]}


def evaluate(data, shotlist=None):
    index = shot_index(data)
    planned = shot_index(shotlist) if shotlist is not None else None
    if planned is not None and set(index) != set(planned):
        raise ValueError(f"shot set mismatch: missing={sorted(set(planned)-set(index))}, extra={sorted(set(index)-set(planned))}")
    results, failures = [], []
    for sid, shot in index.items():
        scores = shot.get("scores")
        context, reasons = shot.get("context", {}), shot.get("na_reasons", {})
        if not all(isinstance(x, dict) for x in (scores, context, reasons)):
            raise ValueError(f"{sid}: scores/context/na_reasons must be objects")
        problems, weighted, weight_sum = [], 0.0, 0
        if set(scores) - set(DIMENSIONS):
            problems.append("unknown score dimensions")
        if set(reasons) - set(NA_CONTEXT):
            problems.append("N/A is allowed only for dialogue_verbatim and audio_sync")
        for k in NA_CONTEXT.values():
            if k in context and context[k] is not None and type(context[k]) is not bool:
                problems.append(f"{k}: must be boolean or null")
        if context.get("has_dialogue") is True and context.get("has_audio") is False:
            problems.append("dialogue requires audio")
        expected = context_for(planned[sid]) if planned is not None else {}
        if planned is not None:
            for k, v in expected.items():
                if v is not None and k in context and context[k] is not v:
                    problems.append(f"{k}: contradicts shotlist")
        for dim, (weight, minimum) in DIMENSIONS.items():
            if dim not in scores:
                problems.append(f"{dim}: missing required score")
                continue
            value = scores[dim]
            if value is None:
                key = NA_CONTEXT.get(dim)
                if not key or context.get(key) is not False or not text_ok(reasons.get(dim)):
                    problems.append(f"{dim}: null requires permitted N/A, explicit false context and reason")
                if planned is not None and key and expected[key] is not False:
                    problems.append(f"{dim}: shotlist does not establish N/A")
                continue
            key = NA_CONTEXT.get(dim)
            if key and (expected.get(key) is False or context.get(key) is False):
                problems.append(f"{dim}: inapplicable, requires N/A with reason")
                continue
            if dim in reasons:
                problems.append(f"{dim}: N/A reason conflicts with numeric score")
            if not valid_number(value):
                problems.append(f"{dim}: invalid score {value!r}; expected finite 0–5 number")
                continue
            weighted += weight * value
            weight_sum += weight
            if value < minimum:
                tag = "HARD FAIL" if dim in HARD_FAIL else "below minimum"
                problems.append(f"{dim}: {value} < {minimum} ({tag})")
        mean = weighted / weight_sum if weight_sum else None
        if mean is None or mean < PASS_WEIGHTED:
            problems.append(f"weighted mean {mean} below {PASS_WEIGHTED} or absent")
        passed = not problems
        results.append({"shot_id": sid, "weighted_mean": None if mean is None else round(mean, 2),
                        "pass": passed, "problems": problems})
        if not passed:
            failures.append(sid)
    return results, failures


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--template", action="store_true")
    group.add_argument("--shotlist", help="require exact planned shots and verify N/A context")
    args = parser.parse_args(argv)
    try:
        with open(args.input, encoding="utf-8") as fh:
            data = json.load(fh)
        if args.template:
            print(json.dumps(template(data), ensure_ascii=False, indent=2))
            return 0
        plan = None
        if args.shotlist:
            with open(args.shotlist, encoding="utf-8") as fh:
                plan = json.load(fh)
        results, failures = evaluate(data, plan)
    except (OSError, ValueError) as exc:
        print(f"invalid input: {exc}", file=sys.stderr)
        return 2
    for r in results:
        print(f"{'PASS' if r['pass'] else 'FAIL'} {r['shot_id']}: weighted_mean={r['weighted_mean']}")
        for problem in r["problems"]:
            print(f"  - {problem}")
    print(f"{len(results) - len(failures)}/{len(results)} shot(s) pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
