# Test Report — ONYX DiscFrame V1

## Verified pre-documentation-update baseline (2026-12-19, Asia/Taipei)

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
