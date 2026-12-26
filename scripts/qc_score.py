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

TECH_GATES = ("PASS", "FAIL")
SEMANTIC_REVIEWS = ("SKIPPED_OFFLINE", "ADVISORY_CLEAN", "ADVISORY_FLAGGED")
ARTISTIC_EVALS = ("PENDING", "APPROVED", "REVISE")
DELIVERY_STATUSES = ("TECH_FAILED", "TECH_PASSED_PENDING_HUMAN", "ACCEPTED", "REVISE_REQUIRED")
SEMANTIC_REVIEW_POLICY = "選配離線預留位：未來視覺模型只可提出疑點，不可覆寫 tech_gate 技術結果或自動簽核藝術分數。"
BLIND_REVIEW_PROMPTS = {
    "what_character_wants": "角色想什麼？",
    "when_turning_point_occurs": "何時轉折？",
    "where_immersion_breaks": "何處出戲？",
}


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


def review_template(shotlist, reference_paths_by_shot=None, continuity_strip=None):
    """Build blank human QC review template with 3-tier gate split and blind 3 questions (F6.2 & F6.4)."""
    base = template(shotlist)
    ref_map = reference_paths_by_shot or {}
    rows = []
    for idx, item in enumerate(base["shots"], 1):
        sid = item["shot_id"]
        refs = list(ref_map.get(sid) or [])
        item["reference_paths"] = refs
        rows.append({"row": idx, "shot_id": sid, "columns": ["head", "mid", "tail"], "reference_paths": refs})
    out = {
        "delivery_status": "TECH_PASSED_PENDING_HUMAN",
        "tech_gate": "PASS",
        "semantic_review": "SKIPPED_OFFLINE",
        "semantic_review_policy": SEMANTIC_REVIEW_POLICY,
        "artistic_eval": "PENDING",
        "continuity_strip": continuity_strip,
        "continuity_strip_rows": rows,
        "blind_review_prompts": dict(BLIND_REVIEW_PROMPTS),
        "blind_review_questions": {k: "" for k in BLIND_REVIEW_PROMPTS},
        "shots": base["shots"],
    }
    return out


def _is_unfilled_pending_sheet(data):
    shots = data.get("shots") if isinstance(data, dict) else None
    if not isinstance(shots, list) or not shots:
        return False
    for shot in shots:
        if not isinstance(shot, dict):
            return False
        scores = shot.get("scores")
        reasons = shot.get("na_reasons") or {}
        if not isinstance(scores, dict):
            return False
        if any(v is not None for v in scores.values()) or bool(reasons):
            return False
    return True


def evaluate_delivery(data, shotlist=None, tech_gate=None):
    """Evaluate 3-tier QC split (tech_gate / semantic_review / artistic_eval) -> 4-state delivery_status (F6.1-F6.3).

    Strictly preserves `evaluate()` per-shot minimums and single-shot-fail-blocks-all logic.
    High aesthetic scores NEVER offset `tech_gate == 'FAIL'`.
    """
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    tg = str(tech_gate if tech_gate is not None else data.get("tech_gate", "PASS")).strip().upper()
    if tg not in TECH_GATES:
        raise ValueError(f"invalid tech_gate {tg!r}; expected one of {TECH_GATES}")
    sem = str(data.get("semantic_review") or "SKIPPED_OFFLINE").strip().upper()
    if sem not in SEMANTIC_REVIEWS:
        raise ValueError(f"invalid semantic_review {sem!r}; expected one of {SEMANTIC_REVIEWS}")

    if _is_unfilled_pending_sheet(data):
        shot_index(data)
        if shotlist is not None:
            planned = shot_index(shotlist)
            if set(shot_index(data)) != set(planned):
                raise ValueError("shot set mismatch")
        artistic_eval = "PENDING"
        results, failures = [], []
    else:
        results, failures = evaluate(data, shotlist)
        declared_art = str(data.get("artistic_eval") or "").strip().upper()
        if failures or declared_art == "REVISE":
            artistic_eval = "REVISE"
        else:
            artistic_eval = "APPROVED"

    # Hard rule (F6.2): tech_gate == FAIL is NEVER overridden by semantic_review or high artistic scores
    if tg == "FAIL":
        delivery_status = "TECH_FAILED"
    elif artistic_eval == "PENDING":
        delivery_status = "TECH_PASSED_PENDING_HUMAN"
    elif artistic_eval == "APPROVED":
        delivery_status = "ACCEPTED"
    else:
        delivery_status = "REVISE_REQUIRED"

    return {
        "delivery_status": delivery_status,
        "tech_gate": tg,
        "semantic_review": sem,
        "semantic_review_policy": SEMANTIC_REVIEW_POLICY,
        "artistic_eval": artistic_eval,
        "passed": delivery_status == "ACCEPTED",
        "shots": results,
        "failed_shots": failures,
    }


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
        tech_gate_failed = isinstance(data, dict) and str(data.get("tech_gate", "PASS")).strip().upper() == "FAIL"
        results, failures = evaluate(data, plan)
    except (OSError, ValueError) as exc:
        print(f"invalid input: {exc}", file=sys.stderr)
        return 2
    if tech_gate_failed:
        print("FAIL tech_gate=FAIL -> delivery_status=TECH_FAILED (cannot be offset by artistic scores)")
    for r in results:
        print(f"{'PASS' if r['pass'] else 'FAIL'} {r['shot_id']}: weighted_mean={r['weighted_mean']}")
        for problem in r["problems"]:
            print(f"  - {problem}")
    print(f"{len(results) - len(failures)}/{len(results)} shot(s) pass")
    return 1 if (failures or tech_gate_failed) else 0


if __name__ == "__main__":
    sys.exit(main())
