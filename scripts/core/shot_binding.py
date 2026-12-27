"""Bind the formal shotlist schema to what a render engine actually receives.

One place decides a shot's intent, its prompt text, its reference files and its
generation cap, so the planner, the orchestrator and Motion Gate cannot drift
apart. Anything a shot declares but an engine cannot take is reported, never
dropped in silence. Standard library only.
"""
import ast
import json
from pathlib import Path
import re
import shutil

from core.paths import safe_rel_path

INTENTS = ("performance", "motion", "detail", "graphic")
DETAIL_SHOT_TYPES = ("insert", "cutaway", "establishing")
HARD_GENERATION_CAP = 3

# The bundled local workflows expose one image input and use it as the first frame.
# Only these roles are first-frame stills. A character sheet or a prop photo is not:
# see references/character-consistency.md (generate the shot's first frame, then animate).
START_FRAME_ROLES = ("first_frame", "keyframe")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
TAG_RE = re.compile(r"\[([a-z][a-z0-9_]*)\]|(@(?:Image|Video|Audio)\d+)")
SILENT = ("none", "no_speech", "no_audio", "silent")


def resolve_intent(shot: dict) -> str:
    """Return the schema intent; infer it exactly once when the shot leaves it out."""
    raw = shot.get("production_intent")
    if raw is None:
        if str(shot.get("dialogue") or "").strip():
            return "performance"
        return "detail" if shot.get("shot_type") in DETAIL_SHOT_TYPES else "motion"
    if raw not in INTENTS:
        raise ValueError("INVALID_PRODUCTION_INTENT")
    return raw


def generation_cap(project: dict | None) -> int:
    """Total generations per shot, first one included, across every engine (1 to 3)."""
    raw = (project or {}).get("max_retries_per_shot")
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return HARD_GENERATION_CAP
    return min(HARD_GENERATION_CAP, 1 + raw)


# --- prompt -----------------------------------------------------------------

def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text.casefold()).strip()


def _holds(text: str, piece: str) -> bool:
    """Whole-word containment; plain containment for scripts written without spaces."""
    text, piece = _norm(text), _norm(piece)
    return piece in text if not piece.isascii() else f" {piece} " in f" {text} "


def _words(value) -> str:
    return str(value or "").replace("_", " ").strip()


def _seconds(value) -> str:
    return f"{float(value):g}"


def _beats(shot: dict) -> list[dict]:
    return [b for b in shot.get("timed_beats") or []
            if isinstance(b, dict) and all(isinstance(b.get(k), (int, float)) for k in ("start_s", "end_s"))]


def compose_prompt(shot: dict) -> tuple[str, list[str]]:
    """Return (prompt, schema fields carried by it).

    An authored `prompt` stays first and verbatim. Every structured field whose text it
    does not already hold is appended, so nothing is lost and nothing is said twice.
    """
    text = str(shot.get("prompt") or "").strip()
    carried = ["prompt"] if text else []

    def add(field: str, line: str, needle: str | None = None) -> None:
        nonlocal text
        line = line.strip()
        needle = line if needle is None else needle
        if not line or not _norm(needle):
            return
        if not _holds(text, needle):
            if text and text[-1] not in ".!?。！？":
                text += "."
            text = f"{text} {line}".strip()
        if field not in carried:
            carried.append(field)

    shot_type = _words(shot.get("shot_type"))
    if shot_type:
        add("shot_type", f"{shot_type} shot" if "shot" not in shot_type else shot_type, shot_type)
    camera = _words(shot.get("camera_move"))
    if camera:
        add("camera_move", f"Camera: {camera}", camera)
    add("camera_motion", str(shot.get("camera_motion") or ""))
    for name, block in (shot.get("identity_blocks") or {}).items():
        if str(block or "").strip():
            add("identity_blocks", f"{_words(name)}: {block}", str(block))
    action = shot.get("action")
    add("action", action if isinstance(action, str) else " ".join(map(str, action or [])))
    for beat in _beats(shot):
        beat_action = str(beat.get("action") or "").strip()
        beat_camera = _words(beat.get("camera"))
        span = f"{_seconds(beat['start_s'])}-{_seconds(beat['end_s'])}s"
        # The interval is part of the direction: the action alone in `prompt` is not enough.
        if _holds(text, f"{span} {beat_action}"):
            if "timed_beats" not in carried:
                carried.append("timed_beats")
        else:
            add("timed_beats", f"{span}: {beat_action}")
        if beat_camera and beat_camera != camera:
            add("timed_beats", f"{span} camera: {beat_camera}")
    add("space", f"Location: {_words(shot.get('space'))}" if shot.get("space") else "", _words(shot.get("space")))
    objects = [_words(o) for o in shot.get("visible_objects") or [] if _words(o)]
    missing = [o for o in objects if not _holds(text, o)]
    if objects:
        add("visible_objects", "Visible: " + ", ".join(missing or objects), ", ".join(missing or objects[:1]))
    direction = shot.get("screen_direction")
    if direction in ("left_to_right", "right_to_left"):
        add("screen_direction", f"Screen direction: {_words(direction)}", _words(direction))
    add("visual_prompt", str(shot.get("visual_prompt") or ""))
    add("lighting", str(shot.get("lighting") or ""))
    dialogue = str(shot.get("dialogue") or "").strip()
    if dialogue:
        add("dialogue", f'Spoken line: "{dialogue}"', dialogue)
    sound = shot.get("sound_design") or {}
    parts = []
    for key in ("speech", "effects", "ambience", "music"):
        value = str(sound.get(key) or "").strip()
        if key == "speech":
            if value.casefold() in SILENT:
                parts.append("no speech")
            elif value and value.casefold() != "dialogue":
                parts.append(value)
        elif value:
            parts.append(f"no {key}" if value.casefold() == "none" else value)
    fresh = [p for p in parts if not _holds(text, p)]
    if parts:
        add("sound_design", "Sound: " + ", ".join(fresh or parts), ", ".join(fresh or parts[:1]))
    if not text:
        text = f"{_words(shot.get('shot_type')) or 'medium'} cinematic shot for {shot.get('shot_id', 'shot')}"
    return text, carried


def negative_terms(shot: dict) -> str:
    """Objects that do not belong in this space go to the negative prompt, never the prompt."""
    seen = {_words(o) for o in shot.get("visible_objects") or []}
    return ", ".join(o for o in (_words(x) for x in shot.get("space_forbidden_objects") or [])
                     if o and o not in seen)


def beats_beyond(shot: dict, clip_s: float | None) -> list[dict]:
    """Timed beats the delivered clip is too short to contain."""
    if not isinstance(clip_s, (int, float)):
        return []
    return [dict(start_s=b["start_s"], end_s=b["end_s"], action=b.get("action", ""))
            for b in _beats(shot) if b["end_s"] > clip_s + 0.05]


# --- references -------------------------------------------------------------

def _registry_index(asset_registry) -> tuple[dict, dict]:
    by_id, by_tag = {}, {}
    for entry in asset_registry or []:
        if isinstance(entry, dict) and entry.get("asset_id"):
            by_id[entry["asset_id"]] = entry
            if entry.get("vendor_tag"):
                by_tag[entry["vendor_tag"]] = entry
    return by_id, by_tag


def _stage(raw: str, base_dir: Path, project_dir: Path | None, stem: str) -> Path | None:
    """Return a base_dir-relative copy of a reference file, or None. Never leaves either root."""
    try:
        inside = safe_rel_path(base_dir, raw)
        if inside.is_file():
            return inside.relative_to(Path(base_dir).resolve())
    except (ValueError, OSError):
        pass
    if project_dir is None:
        return None
    try:
        source = safe_rel_path(project_dir, raw)
        if not source.is_file():
            return None
    except (ValueError, OSError):
        return None
    rel = Path("_runtime_refs") / f"{stem}_{source.name}"
    try:
        target = safe_rel_path(base_dir, rel.as_posix())
    except ValueError:
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return rel


def resolve_references(shot: dict, asset_registry, base_dir: Path, project_dir: Path | None, stem: str) -> dict:
    """Resolve everything a shot binds into staged files plus an account of what is left over.

    start_frame: staged first-frame image or None. files: staged files by asset_id.
    unbound: declared references that have no usable file. error: code when an explicitly
    chosen first frame is missing; the caller must not render without it.
    """
    by_id, by_tag = _registry_index(asset_registry)
    out = {"start_frame": None, "start_frame_source": None, "files": {}, "roles": {},
           "unbound": [], "declared": [], "error": None}

    declared = list(shot.get("asset_refs") or [])
    for match in TAG_RE.finditer(str(shot.get("prompt") or "")):
        entry = by_id.get(match.group(1)) if match.group(1) else by_tag.get(match.group(2))
        if entry:
            declared.append(entry["asset_id"])
    declared = list(dict.fromkeys(declared))
    out["declared"] = declared

    explicit = shot.get("start_frame") or shot.get("reference_image")
    if not explicit and isinstance(shot.get("ref_files"), dict) and shot["ref_files"]:
        explicit = next(iter(shot["ref_files"].values()))
    if explicit:
        named = by_id.get(str(explicit))
        raw = str((named or {}).get("path") or explicit)
        staged = _stage(raw, base_dir, project_dir, stem)
        if staged is None:
            out["error"] = "START_FRAME_NOT_FOUND"
            return out
        out["start_frame"] = staged
        out["start_frame_source"] = str(explicit)

    for asset_id in declared:
        entry = by_id.get(asset_id)

        def leave(reason: str) -> None:
            out["unbound"].append({"asset_id": asset_id, "role": (entry or {}).get("role"), "reason": reason})

        if entry is None:
            leave("NOT_IN_REGISTRY")
        elif entry.get("status") == "superseded":
            leave("SUPERSEDED")
        elif not entry.get("path"):
            leave("NO_PATH")
        else:
            staged = _stage(str(entry["path"]), base_dir, project_dir, f"{stem}_{asset_id}")
            if staged is None:
                leave("FILE_NOT_FOUND")
                continue
            out["files"][asset_id] = staged
            out["roles"][asset_id] = entry.get("role")
            is_image = entry.get("kind", "image") == "image" and staged.suffix.lower() in IMAGE_EXTS
            if out["start_frame"] is None and is_image and entry.get("role") in START_FRAME_ROLES:
                out["start_frame"] = staged
                out["start_frame_source"] = asset_id
    return out


def reference_report(refs: dict, backend: str, image_sent: bool) -> dict:
    """Say what each declared reference did in this render."""
    sent, unbound = [], [dict(u) for u in refs["unbound"]]
    for asset_id in refs["files"]:
        role = refs["roles"].get(asset_id)
        if backend == "blender":
            sent.append({"asset_id": asset_id, "role": role, "via": "shot_context"})
        elif image_sent and asset_id == refs["start_frame_source"]:
            sent.append({"asset_id": asset_id, "role": role, "via": "start_frame"})
        elif image_sent:
            # One image input: an approved first frame is what carries sheet, wardrobe and set.
            unbound.append({"asset_id": asset_id, "role": role, "reason": "CARRIED_BY_START_FRAME_ONLY"})
        else:
            unbound.append({"asset_id": asset_id, "role": role, "reason": "ENGINE_HAS_NO_REFERENCE_INPUT"})
    if image_sent and refs["start_frame_source"] not in refs["files"]:
        sent.insert(0, {"source": refs["start_frame_source"], "via": "start_frame"})
    lost = [u for u in unbound if u["reason"] != "CARRIED_BY_START_FRAME_ONLY"]
    return {"declared": refs["declared"], "sent": sent, "unbound": unbound, "complete": not lost}


# --- shot context for script-driven engines ---------------------------------

CONTEXT_FIELDS = (
    "shot_id", "duration_s", "space", "shot_type", "camera_move", "action", "screen_direction",
    "axis_side", "entry_side", "exit_side", "start_location", "end_location", "visible_objects",
    "space_forbidden_objects", "identity_blocks", "dialogue", "timed_beats", "asset_refs",
    "sound_design", "lighting", "camera_motion", "visual_prompt",
)


def shot_context(shot: dict, intent: str, aspect: str, prompt: str, refs: dict, base_dir: Path) -> dict:
    """Everything a Blender script or an HTML composition needs to stage this very shot."""
    ctx = {k: shot[k] for k in CONTEXT_FIELDS if shot.get(k) is not None}
    ctx.update(production_intent=intent, aspect_ratio=aspect, prompt=prompt)
    root = Path(base_dir).resolve()
    ctx["reference_files"] = {k: (root / v).as_posix() for k, v in refs["files"].items()}
    if refs["start_frame"]:
        ctx["start_frame"] = (root / refs["start_frame"]).as_posix()
    return ctx


def inject_html_context(html: str, context: dict) -> str:
    """Expose the shot to a composition as window.__ONYX_SHOT__ without touching its markup."""
    context = {k: v for k, v in context.items() if k not in ("reference_files", "start_frame")}
    payload = (json.dumps(context, ensure_ascii=True)
               .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    tag = f"<script>window.__ONYX_SHOT__ = {payload};</script>"
    head = re.search(r"<head\b[^>]*>", html, re.IGNORECASE)
    if head:
        return html[: head.end()] + tag + html[head.end():]
    doctype = re.match(r"\s*<!doctype[^>]*>", html, re.IGNORECASE)
    cut = doctype.end() if doctype else 0
    return html[:cut] + tag + html[cut:]


def _program(source: bytes) -> str | None:
    """What a Python file does, without its line endings, comments, layout or docstrings."""
    try:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(getattr(node, "body", None), list):
                node.body = [s for s in node.body
                             if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        return ast.dump(tree)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def is_same_script(a: Path, b: Path) -> bool:
    """True when two Python scripts would run the same program, however each file was saved."""
    if is_same_text(a, b):
        return True
    try:
        first, second = _program(a.read_bytes()), _program(b.read_bytes())
    except OSError:
        return False
    return first is not None and first == second


def is_same_text(a: Path, b: Path) -> bool:
    """True when two templates are the same file apart from line endings."""
    try:
        return a.read_bytes().replace(b"\r", b"") == b.read_bytes().replace(b"\r", b"")
    except OSError:
        return False
