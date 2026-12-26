# Test Report — ONYX DiscFrame V1

## V1.0.0 source corrections (2026-12-26)

GitHub Actions `offline-checks` on the correction branch, commit
[`f302de3`](https://github.com/DJAndy0102/ONYX-DiscFrame/commit/f302de3):
**13/13 jobs succeeded** in
[run 51909466261](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/runs/51909466261).
Each job discovered 187 tests: the original 145, one audio test that discovery
had always skipped, and 41 new ones.

| Environment | Python | Jobs passed | Unit/integration results per job |
|---|---|---:|---|
| Ubuntu | 3.10, 3.11, 3.12, 3.13 | 4/4 | 187 passed, 0 failed |
| macOS | 3.10, 3.11, 3.12, 3.13 | 4/4 | 187 passed, 0 failed |
| Windows | 3.10, 3.11, 3.12, 3.13 | 4/4 | 186 passed, 1 expected skip, 0 failed |
| Debian 12 | system Python | 1/1 | 187 passed, 0 failed |

Every job also passed the benchmark self-test (six of six traps caught) and
the offline demo.

**Windows race, found and fixed.** The Windows / Python 3.13 job of
[run 51906106812](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/runs/51906106812)
failed one of the original tests, `test_publication.Publication.test_six_first`:
one of six simultaneous first writers got `PATH_ESCAPE` instead of
`OUTPUT_EXISTS`. A losing writer removes its own empty folder. If another writer
resolves that folder at the same moment, Windows returns the extended `\\?\`
spelling, or the NTFS deletion area `$Extend\$Deleted`. `safe_rel_path`, called
from `scripts/demo.py`, then took an inside folder for an outside one. The code
was the same in the `v1.0.0` tag.

The test was repeated on Windows runners, three processes at a time, in
[run 51908467983](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/runs/51908467983):

| Python | Code | Runs of `test_six_first` | Runs with a false `PATH_ESCAPE` |
|---|---|---:|---:|
| 3.13.17 | before (`ef83ce7`) | 3,942 | 50 |
| 3.13.17 | fixed | 3,749 | 0 |
| 3.10.11 | before (`ef83ce7`) | 3,700 | 64 |
| 3.10.11 | fixed | 3,639 | 0 |

The fixed code had no failure of any other kind in these runs: each time one
writer won and five got `OUTPUT_EXISTS`. The containment check is unchanged.
Paths that really leave the base folder are still refused, also in their
extended spellings.

**Simulated.** `tests/test_v1_core_defects.py` uses stand-in engines: a local
HTTP server that answers like ComfyUI, and scripts that answer like the
Blender and HyperFrames command lines. It proves what is sent, counted, refused
and recorded. It is not a rendering acceptance.

**Rendered for real, on a CPU only.** The `--render` pipeline ran two shots
through the official `bpy` 5.3.1 module on Linux, with Cycles at 320x180 and 2
samples. A modified copy of the bundled scene that reads each shot was
delivered. A copy that ignores the shot data was refused. This shows the Blender
path works. It says nothing about speed or picture quality.

**Not verified.** GPU rendering, ComfyUI with real Wan or LTX weights, how well
a model follows the prompt, first frame or beats, the Blender desktop build,
EEVEE, and the real HyperFrames CLI.

## Verified release baseline (2026-12-19, Asia/Taipei)

This is the evidence for the `v1.0.0` tag and its release files.

GitHub Actions `offline-checks`: **13/13 jobs succeeded** on the release
candidate before the documentation-only update. The unit-test command
discovered 145 tests for each job.

| Environment | Python | Jobs passed | Unit/integration results per job |
|---|---|---:|---|
| Ubuntu | 3.10, 3.11, 3.12, 3.13 | 4/4 | 145 passed, 0 failed |
| macOS | 3.10, 3.11, 3.12, 3.13 | 4/4 | 145 passed, 0 failed |
| Windows | 3.10, 3.11, 3.12, 3.13 | 4/4 | 144 passed, 1 expected skip, 0 failed |
| Debian 12 | system Python | 1/1 | 145 passed, 0 failed |

The Windows skip is the POSIX executable-mode test (`test_executable`).
All jobs passed the deterministic benchmark self-test and offline demo;
Linux matrix jobs also passed desktop/mobile Chromium checks. Debian
ran the benchmark from a separate working directory.

## Reproduce

```sh
python -m unittest discover -s tests -v
python scripts/run_benchmark.py --self-test
python scripts/demo.py
```

The offline core requires Python 3.10+ (standard library) and FFmpeg/ffprobe
for media operations. CI verifies the offline engineering path; mock and
structural tests do not establish production GPU/model compatibility or
film-level visual quality. Real local engine rendering, third-party tools,
asset licensing and artistic delivery require separate acceptance. Check
the current commit's Actions status after subsequent changes.
