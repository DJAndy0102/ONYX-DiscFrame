# Test Report — ONYX DiscFrame V1

## V1.0.2 (2026-12-27)

The platform results and scan logs belong to the exact commit that is reviewed
and tagged. Read them from the [`offline-checks`](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/workflows/ci.yml)
and [`hol-plugin-scanner`](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/workflows/hol-plugin-scanner.yml)
runs of that commit. The results below are for the commits named in them.

| Check | Commit | Result |
|---|---|---|
| 13 platform jobs, 224 tests each | `0d50635` | [13 of 13 passed](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/runs/52067547960) |
| HOL scanner 3.63.0, folder `onyx-discframe` | `0d50635` | [100 of 100, no findings](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/runs/52067548062) |
| HOL scanner 3.63.0, folder `contributed` | `0d50635` | 94 of 100, one medium finding: folder name and skill name differ |
| 13 platform jobs, 251 tests each | `01b57ab` | [13 of 13 passed](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/runs/52103817115) |
| HOL scanner 3.63.0, both folder names | `01b57ab` | [100 and 94 of 100](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/runs/52103817089), same single finding |
| Gate test: one action moved back to a tag | temporary commit | [90 of 100, refused as intended](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/runs/52067690191) |

The test that speaks real dialogue with an installed system voice ran and passed
on the Windows and macOS jobs. Linux jobs have no system voice and skip it.

**Skipped tests.** `test_executable` checks a Unix file permission, so every
Windows run skips it. `test_symlink` needs the right to create symbolic links. A
normal Windows account without Developer Mode lacks it and skips the test. The
hosted Windows machines have it and run the test.

**Real Blender and HyperFrames, on Linux.** Run on `6e152bb` with Blender 4.0.2
and HyperFrames 0.10.78 from npm, without a GPU.

| Check | Result |
|---|---|
| Blender adapter: five prompts with Chinese, spaces, symbols or a leading dash | 5 of 5 rendered, text received unchanged |
| Production of four `graphic` shots, no Blender on the machine. IDs with Chinese, emoji, symbols, a space at the end, a period at the end | film delivered, all four drawn by HyperFrames |
| The same four shots plus one Blender shot | film delivered |
| HyperFrames adapter with a page not named `index.html`, and with the bundled page | rendered |
| HyperFrames adapter with CLI versions 0.4.18 and 0.8.189 | rendered |

At `ff3c152` the same four `graphic` shots all failed, as in V1.0.1. The page
used here is a small test card. It proves the route works, not that a picture is
good.

**Directing comparison.** This is the builder's own evaluation, not an
independent one. Three prompts from `tests/evals/evals.json`, three runs
each, V1.0.1 against the candidate at `31654b4`. A run passes when every
expectation is met.

| Prompt | V1.0.1 | Candidate |
|---|---|---|
| 1. Scene to shots, with a reason for every cut | 0 of 3 | 3 of 3 |
| 2. A scene that feels slow | 3 of 3 | 3 of 3 |
| 3. Prompt for a limited video tool | 3 of 3 | 3 of 3 |
| Total | 6 of 9 | 9 of 9 |

Read these numbers with care:

- One agent product was used, in fresh sessions. A second vendor's agent was not run.
- The builder wrote the prompts and graded the answers, knowing which version made them.
- V1.0.1 failed prompt 1 on one expectation only: naming a chosen and a rejected
  montage method. That is what the candidate adds. V1.0.1 already gave every cut
  its own reason and handled prompts 2 and 3.
- In prompt 1 the candidate names the methods in the decision card, not in its
  reply. Graded on the reply alone, it also fails that expectation, and both
  versions score 6 of 9.
- All nine candidate cards chose narrative. Five more scenes were run once each on
  the candidate, outside the gate. It chose parallel, cross-cut, contrast and
  rhythmic where those were intended. For the scene written for metaphor it chose
  contrast and gave a reason. Metaphor has not been seen as a chosen method.
- All 14 cards pass `check_scene.py`, also after it became stricter about must-keep
  events. It checks structure only.
- `SKILL.md` and the prompt notes changed after `31654b4`. The comparison was not
  run again.

**Not verified.** No film was generated or watched for this comparison, so
artistic quality is unproven. Real Blender and HyperFrames were not run on
Windows or macOS for this version. The scanner's optional Cisco deep skill scan did not run because
it is not installed. The real-machine limits listed under V1.0.1 still apply.

## V1.0.1 (2026-12-26)

Run on one Windows 11 machine. The cross-platform results are in the
[`offline-checks` runs](https://github.com/DJAndy0102/ONYX-DiscFrame/actions/workflows/ci.yml)
of the commit tagged `v1.0.1`.

| Check | Result |
|---|---|
| Unit and integration tests, UTF-8, Blender not on `PATH` (as in CI) | 217 run, 0 failed, 2 skipped |
| Same tests, cp950 console, Blender on `PATH` | 217 run, 2 not passed, 2 skipped |
| Benchmark self-test | 6/6 traps caught |
| Motion gate calibration | 7/7 as expected |

The skips are the POSIX file mode test and the symlink test, which this Windows
account cannot run. The two tests that do not pass on a cp950 machine with
Blender are in `test_orchestrator_and_content_gate`.
`test_director_render_end_to_end_and_oom_retry` reads UTF-8 output with the
console code page. `test_conservative_no_auto_start_comfyui_by_default` expects
a machine without Blender. Both are assumptions of the tests.

**Rendered for real.** Blender 5.3 with EEVEE and FFmpeg made a 14.5 second,
four-shot film at 1920x1080 and 24 fps through `director.py --render`. It decodes
without errors (348 frames), and every shot is `PASS_REAL_MOTION`. A person watched
the film and accepted it. An unchanged rerun reused all four shots with no
generation. The delivered bundle passes `motion_gate.py --mode film` in place and
after a move to another folder.

**Checked with real Blender runs.** Resume after a rejected shot (F1), last frame,
subtitle timing and a Windows TTS track (F3), refusal of static, pan/zoom and
static-plus-noise fakes made from a real frame (F4), stopping on a Blender crash
and on a frozen picture (F5), and the technical and human review states (F6).

**Not verified on a real machine.**

- ComfyUI film rendering. With Wan 2.2 5B on a 16 GB AMD Radeon RX 9060 XT,
  sampling finished but VAE decoding did not end within the test limits, so no MP4
  was made. The cause is not known. LTX was not run.
- Model matching (F2), removal of native audio (F3), and the memory step-down, seed
  retry and ComfyUI error handling (F5). These have simulated tests only.
- A long shot that freezes near its end (F4) was checked with a synthetic clip only.

The motion gate does not detect objects that pass through each other. The first
version of one shot had this fault and passed the gate; it was found by looking at
the frames.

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
