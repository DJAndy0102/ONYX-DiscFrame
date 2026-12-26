"""Reusable script-driven Blender headless shot template (M2_3D_RENDER).

Invoked by `scripts/adapters/blender_adapter.py` or directly via:
  blender -b --factory-startup --python-exit-code 1 -P blender_shot_template.py -- \
    --output shot.mp4 --duration 4.0 --aspect 16:9 --prompt "Rainy alley tracking shot" \
    [--shotlist plan.json --geography geography.json --shot-id s01] \
    [--asset-glb hero.glb | --asset-fbx hero.fbx] [--png-sequence]

Design rules:
- Drives Blender's built-in `bpy` API from ONYX JSON specs (EEVEE Next / Cycles GPU).
- NEVER builds primitive cylinder+sphere stand-ins to impersonate human actors.
  For human characters, supply a legally licensed rigged `.glb` or `.fbx` via `--asset-glb`
  or `--asset-fbx`. Without an external asset, this template renders an architectural/prop
  camera-and-lighting previz with an animated vehicle/beacon prop along the screen axis.
- Reads the formal shot from the JSON file named by ONYX_SHOT_CONTEXT (written by the adapter) or from
  `--shotlist`: shot_type sets the lens, camera_move the camera path, screen_direction the travel.
- Still a previz: the set and the prop are generic, so the orchestrator never delivers this file's
  output as a finished film. Pass your own scene with `--blender-script` for that.
- Supports `--png-sequence` with `use_overwrite = False` for crash-safe frame-by-frame resume.
"""
import argparse
import json
import math
import os
from pathlib import Path
import sys

import bpy


ASPECT_RES = {
    "16:9": (1280, 720),
    "9:16": (720, 1280),
    "1:1": (768, 768),
    "2.39:1": (1280, 536),
}


LENS_MM = {
    "extremewide": 18.0, "wide": 24.0, "establishing": 24.0, "master": 24.0, "full": 28.0,
    "mediumwide": 32.0, "medium": 40.0, "overtheshoulder": 50.0, "mediumcloseup": 65.0,
    "closeup": 85.0, "insert": 85.0, "extremecloseup": 100.0,
}
PROMPT_FIELDS = ("action", "space", "lighting", "camera_motion", "visual_prompt")


def parse_args():
    argv = sys.argv
    extra = argv[argv.index("--") + 1 :] if "--" in argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--duration", type=float, default=4.0)
    p.add_argument("--aspect", default="16:9")
    p.add_argument("--prompt", default="")
    p.add_argument("--shotlist", default=None)
    p.add_argument("--geography", default=None)
    p.add_argument("--shot-id", default="s01")
    p.add_argument("--engine", default="AUTO", choices=("AUTO", "EEVEE", "CYCLES"))
    p.add_argument("--asset-glb", default=None, help="Optional rigged/mesh .glb/.gltf hero asset to import.")
    p.add_argument("--asset-fbx", default=None, help="Optional rigged/mesh .fbx hero asset to import.")
    p.add_argument("--png-sequence", action="store_true", help="Render crash-safe resumable PNG frame sequence.")
    return p.parse_args(extra)


def _load_shot(args) -> dict:
    """Return the formal shot record, or an empty dict when the script runs on its own."""
    context = os.environ.get("ONYX_SHOT_CONTEXT")
    if context and Path(context).is_file():
        return json.loads(Path(context).read_text(encoding="utf-8"))
    if args.shotlist and Path(args.shotlist).is_file():
        plan = json.loads(Path(args.shotlist).read_text(encoding="utf-8"))
        return next((s for s in plan.get("shots", []) if s.get("shot_id") == args.shot_id), {})
    return {}


def _load_shot_context(args) -> dict:
    shot = _load_shot(args)
    text = " ".join([str(shot.get(k) or "").replace("_", " ") for k in PROMPT_FIELDS] + [args.prompt])
    return {
        "prompt": text.strip(),
        "is_night": any(k in text.lower() for k in ("night", "rain", "neon", "雨", "夜")),
        "lens_mm": LENS_MM.get(str(shot.get("shot_type") or "").lower().replace("_", ""), 35.0),
        "travel": -1.0 if shot.get("screen_direction") == "right_to_left" else 1.0,
        "camera_path": _camera_path(str(shot.get("camera_move") or shot.get("camera_motion") or "")),
    }


def _camera_path(move: str) -> tuple[tuple, tuple]:
    """Start and end camera positions, always on the y < 0 side of the axis."""
    move = move.lower().replace("_", " ").replace("-", " ")
    if any(k in move for k in ("locked", "static", "fixed")):
        return (0.0, -7.5, 2.0), (0.0, -7.5, 2.0)
    if any(k in move for k in ("push in", "dolly in", "zoom in")):
        return (0.0, -9.5, 2.2), (0.0, -5.0, 1.8)
    if any(k in move for k in ("pull out", "pull back", "dolly out", "zoom out")):
        return (0.0, -5.0, 1.8), (0.0, -9.5, 2.2)
    if "left" in move:
        return (3.6, -5.0, 1.9), (-4.8, -6.2, 2.1)
    return (-4.8, -6.2, 2.1), (3.6, -5.0, 1.9)


def _pick_render_engine(scene, requested: str) -> None:
    if requested == "CYCLES":
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 32
        scene.cycles.use_denoising = True
        return
    for engine_name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = engine_name
            return
        except TypeError:
            continue
    scene.render.engine = "CYCLES"


def _make_material(name: str, color: tuple, roughness: float = 0.5, emission: tuple | None = None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = roughness
        if emission and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emission
            bsdf.inputs["Emission Strength"].default_value = 4.0
    return mat


def _import_hero_asset(glb_path: str | None, fbx_path: str | None):
    """Import an external .glb/.gltf or .fbx asset and parent top-level objects to a root Empty."""
    before = set(bpy.data.objects)
    if glb_path and Path(glb_path).is_file():
        bpy.ops.import_scene.gltf(filepath=str(Path(glb_path).resolve()))
    elif fbx_path and Path(fbx_path).is_file():
        bpy.ops.import_scene.fbx(filepath=str(Path(fbx_path).resolve()))
    else:
        return None
    added = [obj for obj in bpy.data.objects if obj not in before]
    if not added:
        return None
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(-4.0, 0.0, 0.0))
    root = bpy.context.active_object
    root.name = "ONYXHeroRoot"
    for obj in added:
        if obj.parent is None:
            obj.parent = root
    return root


def _build_previz_vehicle_prop():
    """Zero-asset architectural/prop subject (never impersonates a human actor)."""
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(-4.0, 0.0, 0.45))
    root = bpy.context.active_object
    root.name = "ONYXPropRoot"

    chassis_mat = _make_material("PropChassis", (0.14, 0.16, 0.2, 1.0), roughness=0.28)
    headlight_mat = _make_material("Headlight", (1.0, 0.92, 0.72, 1.0), roughness=0.1, emission=(1.0, 0.92, 0.72, 1.0))
    taillight_mat = _make_material("Taillight", (0.95, 0.12, 0.1, 1.0), roughness=0.15, emission=(0.95, 0.12, 0.1, 1.0))

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    body = bpy.context.active_object
    body.scale = (1.6, 0.75, 0.45)
    body.parent = root
    body.data.materials.append(chassis_mat)

    bpy.ops.mesh.primitive_cube_add(size=0.25, location=(1.62, 0.0, 0.05))
    lamp_f = bpy.context.active_object
    lamp_f.scale = (0.12, 2.2, 0.45)
    lamp_f.parent = root
    lamp_f.data.materials.append(headlight_mat)

    bpy.ops.mesh.primitive_cube_add(size=0.25, location=(-1.62, 0.0, 0.05))
    lamp_r = bpy.context.active_object
    lamp_r.scale = (0.12, 2.2, 0.45)
    lamp_r.parent = root
    lamp_r.data.materials.append(taillight_mat)
    return root


def main():
    args = parse_args()
    ctx = _load_shot_context(args)
    bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    fps = 24
    total_frames = max(24, int(round(args.duration * fps)))
    w, h = ASPECT_RES.get(args.aspect, (1280, 720))
    out_path = Path(args.output).resolve()

    _pick_render_engine(scene, args.engine)
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = total_frames

    if args.png_sequence:
        frames_dir = out_path.parent / f"{out_path.stem}_frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        scene.render.image_settings.file_format = "PNG"
        scene.render.use_overwrite = False
        scene.render.use_placeholder = True
        scene.render.filepath = str(frames_dir / "frame_")
    else:
        if hasattr(scene.render.image_settings, "media_type"):
            scene.render.image_settings.media_type = "VIDEO"  # Blender 5 offers FFMPEG only for video output.
        scene.render.image_settings.file_format = "FFMPEG"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
        scene.render.filepath = str(out_path)

    # World mood
    world = bpy.data.worlds.new("ONYXWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.015, 0.02, 0.04, 1.0) if ctx["is_night"] else (0.18, 0.24, 0.34, 1.0)
        bg.inputs["Strength"].default_value = 0.8

    # Set geometry: wet street / floor + flanking architectural blocks
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0))
    ground = bpy.context.active_object
    ground.data.materials.append(_make_material("WetAsphalt", (0.05, 0.055, 0.065, 1.0), roughness=0.18))

    wall_mat = _make_material("BuildingMat", (0.12, 0.13, 0.16, 1.0), roughness=0.65)
    neon_mat = _make_material("NeonAccent", (0.1, 0.7, 1.0, 1.0), roughness=0.2, emission=(0.15, 0.75, 1.0, 1.0))
    for i, x in enumerate((-6.0, -2.0, 2.0, 6.0)):
        bpy.ops.mesh.primitive_cube_add(size=2.6, location=(x, 4.5, 2.5 + (i % 2) * 1.1))
        bldg = bpy.context.active_object
        bldg.scale = (0.85, 0.8, 2.0 + (i % 2) * 0.5)
        bldg.data.materials.append(wall_mat)
        if ctx["is_night"]:
            bpy.ops.mesh.primitive_cube_add(size=0.4, location=(x, 3.1, 2.2))
            sign = bpy.context.active_object
            sign.scale = (1.6, 0.15, 0.5)
            sign.data.materials.append(neon_mat)

    # Subject: imported rigged/mesh asset if supplied, else non-human vehicle/beacon prop previz
    subject = _import_hero_asset(args.asset_glb, args.asset_fbx) or _build_previz_vehicle_prop()
    base_z = subject.location.z
    for f in range(1, total_frames + 1, 6):
        t = (f - 1) / max(1, total_frames - 1)
        subject.location = (ctx["travel"] * (-4.0 + 8.0 * t), 0.2 * math.sin(t * math.pi * 2.0), base_z)
        heading = 0.0 if ctx["travel"] > 0 else math.pi
        subject.rotation_euler = (0.0, 0.0, heading + 0.08 * math.sin(t * math.pi * 2.0))
        subject.keyframe_insert(data_path="location", frame=f)
        subject.keyframe_insert(data_path="rotation_euler", frame=f)

    # 3-point + practical lighting
    bpy.ops.object.light_add(type="AREA", location=(-3.0, -5.0, 5.5))
    key = bpy.context.active_object
    key.data.energy = 600 if ctx["is_night"] else 1200
    key.data.size = 3.0
    key.data.color = (0.85, 0.92, 1.0) if ctx["is_night"] else (1.0, 0.96, 0.9)

    bpy.ops.object.light_add(type="SPOT", location=(3.5, 2.5, 5.0))
    rim = bpy.context.active_object
    rim.data.energy = 900
    rim.data.color = (1.0, 0.55, 0.3)

    # Camera aims at the subject (respects 180-degree half-plane y < 0)
    cam_start, cam_end = ctx["camera_path"]
    bpy.ops.object.camera_add(location=cam_start)
    cam = bpy.context.active_object
    cam.data.lens = ctx["lens_mm"]
    cam.data.dof.use_dof = True
    cam.data.dof.focus_object = subject
    cam.data.dof.aperture_fstop = 2.8
    track = cam.constraints.new(type="TRACK_TO")
    track.target = subject
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.camera = cam

    cam.location = cam_start
    cam.keyframe_insert(data_path="location", frame=1)
    cam.location = cam_end
    cam.keyframe_insert(data_path="location", frame=total_frames)

    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
