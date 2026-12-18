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

See [the test report](../tests/TEST_REPORT.md) and
[compatibility](compatibility.md) for verified scope.
