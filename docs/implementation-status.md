# Implementation status

The standard-library Python core provides shot/continuity validation,
documented QC, offline HTML review, geometric animatics, benchmark cases,
budget planning, manifest publication and local FFmpeg assembly/audio mixing.

The always-available offline adapter is `animatic`. The registry also
exposes optional `comfyui`, `blender`, and `hyperframes` adapters.
`probe_env.py` and `doctor.py` inspect local prerequisites; `director.py
--render` orchestrates configured local engines and checks generated clips
for pixel motion before film delivery. HyperFrames is intended for graphics,
not a substitute for required actor or scene motion. Separately supplied clips
can be assembled and replaced. Local ComfyUI communication is limited to
loopback; the package does not implement paid cloud generation APIs.

The host interprets briefs, supplies or authorizes assets/tools, and reviews
performance, continuity and aesthetics. Geometric previews indicate blocking;
they cannot establish real world geometry, optics, identity or physical
continuity. Pixel-motion checks are not automated artistic judgment, and no
photorealistic character library or neural model weights are bundled. Actual
GPU rendering and external integrations depend on installed engines, assets,
drivers and project-level acceptance. The AURE animation is a separate Canvas
example.

## Film rendering behaviour

- Every authored directing field (shot type, camera move and angle, lens,
  lighting, action, timed beats, identity block, axis and screen direction)
  reaches the neural engine's prompt; an authored `prompt` is sent verbatim
  first. Each shot's record lists what was carried and what was not.
- A `start_frame`, `reference_image`, or a registry asset with the role
  `first_frame` or `keyframe` is uploaded as the first frame. Files that are
  named but missing stop the run before anything is generated.
- `production_intent` accepts `performance`, `motion`, `detail`, `graphic` and
  is checked by one shared resolver. An unknown value is an error.
- Generations are counted per shot across all engines: at most three, or
  `1 + max_retries_per_shot` when that is lower.
- The bundled Blender and HyperFrames templates are previz only.
- The low-motion exemption needs `production_intent: "detail"` written in the
  plan plus a reason, and the 70% real-motion rule still applies.

## Known limits

- The scene decision card is a record. Rendering, assembly and the motion gate
  do not read it. Its edit points must be carried out in an editor.
- HyperFrames `graphic` shots do not render with the published CLI: it takes a
  project folder, and the adapter gives it a file. Render the graphic with
  HyperFrames yourself and add the clip.
- ComfyUI film rendering has not passed a real-machine acceptance. The Blender
  route has.
- The motion gate does not detect objects that pass through each other. Look at
  the frames before accepting a film.
- Character sheets, face and wardrobe references cannot be sent as such: the
  bundled Wan and LTX workflows accept one first frame and nothing else. They
  are reported as unbound in `binding_notice`, not silently dropped. Real
  identity binding needs a workflow with a reference input.
- Timed beats reach a neural model as text. The model may not follow them.
- `budget_planner` can split a long shot, but `--render` does not call it. An
  authored `prompt` that describes the whole shot is copied to every part.
- A custom Blender script is trusted to use the shot data. The run only detects
  scripts that produce identical pictures for different shots.
- The bundled Blender demo is recognised by its program. A copy that is only
  resaved, commented or reformatted is still previz. A copy whose code or values
  were changed counts as a custom script, and the checks above apply to it.

See [the test report](../tests/TEST_REPORT.md) and
[compatibility](compatibility.md) for verified scope.
