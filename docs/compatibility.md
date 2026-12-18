# Platform Compatibility

**CI-tested** means the offline automated suite completed successfully in
the listed environment. **Expected** means format-compatible, not verified
in that host. **Unverified** means separate acceptance is still required.

| Platform / tool | Status | Notes |
|---|---|---|
| Generic Agent Skills loaders (`~/.agents/skills/`) | expected | frontmatter and folder layout follow the format |
| Claude Code (`~/.claude/skills/`) | expected | confirm host setup and permissions |
| Other SKILL.md agents (Codex/Gemini/etc.) | expected | keep the folder structure so references resolve |
| Ubuntu, Python 3.10–3.13 | CI-tested | unit/integration suite, benchmark, demo, Chromium desktop/mobile checks |
| Windows, Python 3.10–3.13 | CI-tested | unit/integration suite, benchmark and demo; POSIX executable-bit test skipped by design |
| macOS, Python 3.10–3.13 | CI-tested | unit/integration suite, benchmark and demo |
| Debian 12, system Python | CI-tested | suite, demo and benchmark from a separate working directory |
| Actual local GPU / model / driver combinations | unverified per configuration | run `scripts/doctor.py` and perform a representative real render |
| Host and cloud generation tools | unverified per integration | check access, asset rights, costs and reference support |

The animatic adapter creates local timing previews. Optional local adapters
invoke ComfyUI, Blender or HyperFrames when configured. Offline CI does not
prove real GPU rendering, production footage quality, or compatibility with
every agent platform. See [test evidence](../tests/TEST_REPORT.md).
