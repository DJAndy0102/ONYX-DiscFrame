# Runtime contracts · V1

Run entry points as scripts, including from other working directories.
The primary file selects its parent as root unless --base-dir supplies
the trusted directory. With an explicit root, all paths are relative to
it. Use stable, private local folders. Child symlinks, traversal, drive
prefixes, reserved names and control characters are rejected. Do not
allow another process to swap directory entries while a job runs.
Generation and scoring commands accept --json and print JSON by default.
Diagnostics go to stderr. Status 0 means success, 1 means a domain or
execution failure, 2 means invalid input. --strict promotes plan warnings
to failure in validation, board, preview and benchmark commands.
Use --help on each script for the full option list.

## Review

```sh
python scripts/render_board.py --base-dir . --shotlist assets/templates/shotlist.example.json --before-shotlist assets/templates/before.example.json --geography assets/templates/geography.example.json --output board.html
```

Supply --validation and --before-validation as validator JSON. Each
provided plan is rechecked locally. Mismatched SHA-256 returns
STALE_VALIDATION. A prior report without a prior plan is labeled
unverified. Hash matching establishes correspondence, not authorship.
Changes are counts by shot and issue code. Renderable plans with
domain errors produce a board with status 1. --qc-scores takes the
filled score sheet, not console output. --decisions and --qc-log are
plain text. The HTML embeds all submitted data. Review it before sharing.

## Render and publish

```sh
python scripts/animatic.py --base-dir . --shotlist assets/templates/shotlist.example.json --out-dir delivery --fps 12 --audio-mode beep
python scripts/assemble.py --manifest assets/templates/manifest.example.json --dry-run
```

Use --dry-run to probe capabilities without publishing. Preview sizes
are even, 128–1920 per dimension, at most 2,073,600 pixels, 1–30 fps,
600 seconds and 18,000 frames. Shot boundaries round cumulatively.
Each shot needs a frame. Preview levels L1_NO_DRAWTEXT and L2_ASCII_OSD
refer to text rendering only. The project workflow levels are separate.
The overlay shows shot start time, ID, framing and camera motion in ASCII.
A silent preview retains a silent AAC track. Subtitles preserve UTF-8.

For grouped delivery use --out-dir. The sole publication point is
manifest.json. Read it once, then use only the paths from that snapshot.
Each build uses a unique directory and SHA-256 digests. Failed publication
cleans the new build during normal exception handling. Abrupt process death
can leave unreferenced folders. No automatic pruning or power-loss durability
is promised. Existing versions remain valid when --overwrite switches the
manifest. For a single --output file the default publication uses hardlinks
or fails closed. Explicit replacement uses os.replace. A required or
requested adjacent SRT is written first, with rollback on ordinary MP4
commit failure. Separate paths have no group atomicity. Replacing an
existing SRT requires bundle mode. Use trusted local media and fonts.

## Scene decision card (optional)

`scripts/check_scene.py CARD.json --shotlist SHOTLIST.json` reads
`schemas/scene-decision.schema.json`. Unknown `contract_version` values are
rejected. Cards are data only: no field is opened, fetched or executed, and no
render, cache key or existing command reads them. In `edit_plan`, `in_s` and
`out_s` are seconds from the start of that shot's own clip, and `time_source`
says where the numbers come from. `planned` timing is an intention (`shotlist`
or `estimate`); `observed` timing is `measured` and must carry the SHA-256 of
the media. It is not the 2–8 s generation check, which is unchanged.
`must_events[].shot_ids` lists every shot the event needs: dropping any one of
them is an `EVENT_LOST` error, even when other listed shots stay.
A clean check means the references hold together, not that the scene works.

## Adapter boundary

Import adapters.registry from scripts. The built-in animatic adapter is
always available; optional local adapters include ComfyUI, Blender and
HyperFrames. Construct ShotRequest with a project-relative output_path.
The animatic previews timing and does not infer motion from prompt text.
Dry runs have no output path. Successful media paths are verified relative
to the root. Dictionaries and sequences are recursively frozen, then
converted to JSON-compatible data on export. No Python sandbox exists.
BudgetLedger serializes threads sharing the same ledger within one process.
Unknown estimates fail closed. Paid cloud generation adapters are not implemented; the configured ComfyUI
adapter communicates over a loopback HTTP connection.
The app does not coordinate accounts across processes.

## Film render boundary

`director.py --render DIR` checks every shot before it generates any of them.
An invalid `production_intent`, a missing start frame or `html_entry`, or a
`chain_from` that names no earlier shot ends with status 1 and no generation.
Shot-level codes in the result and in `delivery_manifest.json`:

| Code | Meaning |
|---|---|
| `INVALID_PRODUCTION_INTENT` | value outside performance, motion, detail, graphic |
| `START_FRAME_NOT_FOUND` | an authored first frame is not on disk |
| `CHAIN_SOURCE_UNAVAILABLE` | the `chain_from` shot gave no usable last frame |
| `HTML_ENTRY_NOT_FOUND` | a graphic shot's composition is missing |
| `GENERATION_CAP_REACHED` | the shot used all its generations, any engine |
| `PREVIZ_TEMPLATE_NOT_FILM` | only a bundled demo template could render it |
| `BLENDER_SCRIPT_IGNORES_SHOT` | one script gave identical pictures for different shots |

Each shot record holds `director_binding` (fields carried, references bound and
unbound), `production_intent` and `generations_used`. Blender scripts read the
shot from the JSON file named by `ONYX_SHOT_CONTEXT`; HTML compositions read
`window.__ONYX_SHOT__`.

## QC

Every applicable dimension must meet its minimum and the unrounded
weighted mean must reach 4.5. See [rubric](../references/qc-rubric.md).
The scripts rely on human or host-inspected evidence.

### Portability

The demo always uses the shipped fixtures. Its --base-dir selects an
existing writable destination. It stages private copies under --out-dir
and discards them afterwards. Child failures produce one JSON object on
stderr. The benchmark's implicit suite comes from the installation.
An explicit --suite follows the primary file rules above. With the
default suite, --base-dir controls submission and report paths.
Explicit SRT conflicts fail before encoding, including during --dry-run.

### Demo publication

demo.py publishes exactly one demo/preview/manifest.json. Each immutable
build contains board.html, animatic.mp4 and animatic.srt. The CLI returns
base-relative board, movie, subtitles and manifest. Paths in artifacts are
relative to the manifest directory. Read one snapshot. --open attempts to
open this run's board, even if another writer subsequently wins. A legacy
demo/board.html is left untouched. Use a fresh output or explicit --overwrite
when migrating and stop opening the legacy board. Old .demo-writer folders
are ignored. Never mix an old demo writer with this version in the same folder.

Writers use private directories without a global lock. First publication
uses a hard link, with one winner. With --overwrite the last successful
atomic replace wins. Windows sharing errors 5/32 allow four retries with
150 ms total scheduled backoff. A killed writer can leave orphan or staging
folders. Do not select builds by timestamp. No automatic deletion of old
versions. Stop all jobs before manual cleanup. The boundary is process death
on a stable local filesystem with atomic file operations. Neither power loss
nor concurrent hostile directory mutations are covered.

### Host-directed planning and revisions

```sh
python scripts/director.py --base-dir . --shotlist examples/aure.json --available graphics --preview delivery/aure
python scripts/director.py --shotlist project/shotlist.json --available image --available quoted-video --remaining 5 --video-seconds 8 --retake s03
python scripts/director.py --shotlist project/shotlist.json --from-edit edit.json --replace s02 shots/s02_v2.mp4 --output delivery/v2.mp4
```

Omit --preview for a read-only plan. Python probes the visible OS, CPU count,
physical memory where available and tool paths. These are hints only. At
most four logical CPUs, unknown memory or at most 8 GiB select 12 fps,
otherwise 15. No vendor API, GPU model or VRAM is inferred. Without FFmpeg
or ffprobe, --preview delivers just an HTML board. A present but broken
encoder returns an error. --preview regenerates a complete review bundle,
never production clips. Do not share output folders with other producers.

Repeat --available for host-confirmed image, graphics, local-video or
quoted-video capabilities. The first two support key art and graphic studies.
The third denotes a confirmed local motion workflow. Quoted video is only
a proposed action. Supply current per-shot estimated_cost in the same unit
as --remaining (default zero, capped by the project ceiling). Unknown quotes
block selection. Allocate quoted seconds to performances first, then motion,
details and graphics, preserving shot order in the report. --video-seconds
caps quoted footage duration, not wall time. No reservations, spending,
remote calls or automatic model downloads occur in this planner.

Repeat --retake ID to limit proposals and list adjacent shots for review.
To assemble already rendered replacements, --from-edit needs a trusted
local assembly manifest with an extra shot_ids array matching plan order:
```json
{"shot_ids":["s01","s02"],"clips":["shots/a.mp4","shots/b.mp4"],"output":"delivery/v1.mp4"}
```
The example requires a matching two-shot plan. Repeat --replace ID FILE.
Use compatible streams within 0.25 s of each planned shot. --output must be
new. Prior takes and the old edit stay intact. Returned edit includes the
new selected clips. Confirm editorial quality separately.
