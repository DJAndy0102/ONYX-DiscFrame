# Script-to-Blender 3D Scene Guide (`M2_3D_RENDER`, Zero-Cost Local Pipeline)

Use this guide when driving **Blender** (`blender -b --factory-startup --python-exit-code 1 -P <script.py>`) to turn an ONYX `geography.json` + `shotlist.json` into real 3D cinema without paid APIs or multi-GB neural weights.

**Core principle**: Leverage Blender's built-in `bpy` API, EEVEE Next / Cycles renderers, and free local assets—do **not** build a monolithic custom engine. Write clean, shot-scoped `bpy` scripts grounded in the project's `geography.json`.

---

## 1. Translating `geography.json` + `shotlist.json` into a 3D Scene

Map existing ONYX planning files directly to Blender primitives and transforms:

1. **Spaces & Set Geometry (`geography.json`)**:
   - Create one Blender Collection per space (`bpy.data.collections.new(space_id)`).
   - Build architectural massing (floor plane, walls, doorways, street blocks, rain-wet asphalt with low `Roughness` = `0.12–0.22`) matching the floor-plan coordinates to help maintain spatial continuity across cuts; verify final framing.
   - Respect `forbidden_objects` (never place objects from Space B inside Space A's camera frustum).
2. **Lighting & Mood (`lighting` / `atmosphere`)**:
   - Use physical light types (`AREA` for soft key/rim, `SPOT` for streetlamps/practicals, `SUN` for daylight).
   - For rainy/night atmosphere, add subtle world volume scatter (`ShaderNodeVolumeScatter`, density `0.005–0.015`) or emissive neon signage meshes.
3. **Camera, Lens & 180-Degree Axis (`shotlist.json`)**:
   - Place the camera strictly on the allowed half-plane of the 180-degree axis defined in `geography.json`.
   - Set focal length (`cam.data.lens = 35` / `50` / `85`) and enable Depth of Field (`cam.data.dof.use_dof = True`, `aperture_fstop = 2.8`).
   - Animate real camera moves (`location` + `Track To` constraint on a moving target empty) using `keyframe_insert(data_path="location", frame=...)` with Bezier easing.
4. **Subject Motion & Free Local Assets (`assets.json`)**:
   - **Zero-asset procedural fallback**: Build an articulated multi-part subject (torso/head/limbs or vehicle/prop) with keyframed walk cycle, bobbing, and turning so the shot has genuine non-rigid 3D motion.
   - **Free external assets (recommended for hero films)**: Import user-provided free `.glb`/`.fbx` models or Mixamo free animations via `bpy.ops.import_scene.gltf(filepath=...)` or `bpy.ops.import_scene.fbx(filepath=...)`.

---

## 2. Choosing EEVEE Next vs Cycles GPU (Hardware-Adaptive)

| Machine Profile | Recommended Engine | Notes |
| :--- | :--- | :--- |
| **CPU-only laptop / fast iteration** | `BLENDER_EEVEE_NEXT` (or `BLENDER_EEVEE` on Blender 3.x/4.1) | Seconds per shot; great reflections, shadows, and bloom/glare. |
| **AMD RX 9060 XT 16GB (Windows/Linux)** | `BLENDER_EEVEE_NEXT` (fast) or `CYCLES` with `HIP` | Enable HIP device via `prefs.compute_device_type = 'HIP'`, `scene.cycles.device = 'GPU'`, `use_denoising = True`, `samples = 32–64`. |
| **NVIDIA RTX 3070 8GB+** | `BLENDER_EEVEE_NEXT` (fast) or `CYCLES` with `OPTIX`/`CUDA` | Enable `OPTIX` + denoising, `samples = 32–64`. |

---

## 3. Headless CLI Invocation & Motion Gate Compliance

Use the bundled reusable example `assets/workflows/blender_shot_template.py` directly or adapt it per scene:

```bash
# Run via ONYX BlenderAdapter (records provenance & enforces safe paths)
python scripts/adapters/blender_adapter.py \
  --base-dir . \
  --script assets/workflows/blender_shot_template.py \
  --shot-id s01 \
  --prompt "Rainy Taipei alley, neon reflections, slow dolly tracking shot" \
  --duration 4.0 \
  --aspect 16:9 \
  --output clips/s01.mp4
```

You can also pass `--shotlist plan.json --geography geography.json` directly when invoking `blender_shot_template.py` via `blender -b --factory-startup --python-exit-code 1 -P ... -- --shotlist ...`.

### Reading the shot plan (required for film)

`director.py --render DIR --blender-script scene.py` runs the script once per
shot. Before each run it writes the shot next to the output file and sets
`ONYX_SHOT_CONTEXT` to that JSON path:

```python
import json, os
shot = json.load(open(os.environ["ONYX_SHOT_CONTEXT"], encoding="utf-8"))
lens, move, beats = shot.get("shot_type"), shot.get("camera_move"), shot.get("timed_beats", [])
```

- `reference_files` maps each registered asset to an absolute path.
- The bundled template maps shot type, camera move, screen direction and time of
  day onto grey-box geometry. It does not know the story, so it is **previz
  only**: `--render` never delivers it as film (`PREVIZ_TEMPLATE_NOT_FILM`).
- A script that ignores the context and renders the same pictures for different
  shots stops the delivery (`BLENDER_SCRIPT_IGNORES_SHOT`).

**Quality & Anti-Slideshow Rule**:
- Every Blender shot must render genuine 3D camera parallax and/or animated subject/environment motion—never render a flat textured card with a 2D zoom.
- Every rendered MP4 is verified by `scripts/core/motion_gate.py --mode film` before assembly.

---

## 4. Minimal Free Provisioning (If Blender Is Missing)

Ask the user before installing:
- **Windows**: `winget install BlenderFoundation.Blender` (~350 MB, GPL; rendered films belong 100% to the creator)
- **macOS**: `brew install --cask blender`
- **Linux**: `sudo apt-get install -y blender` (or official tarball from blender.org)

## Character Asset & Crash-Safe Resume Rules

- **Never use primitive cylinders or spheres to impersonate human actors.** Pass a legally licensed rigged `.glb` or `.fbx` asset via `--asset-glb` / `--asset-fbx` to `assets/workflows/blender_shot_template.py`. Without an external asset, the template renders an architectural/prop previz only.
- For long or heavy GPU renders, pass `--png-sequence` so Blender renders resumable PNG frames (`use_overwrite = False`) that can be assembled into MP4 with FFmpeg without losing progress on crash.
