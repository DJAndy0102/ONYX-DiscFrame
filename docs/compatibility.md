# Platform Compatibility

**CI-tested** means the offline automated suite completed successfully in
the listed environment. **Install checked** means the skill was installed that
way and the host listed it; no film was produced in the check. **Expected** means format-compatible, not verified
in that host. **Unverified** means separate acceptance is still required.

| Platform / tool | Status | Notes |
|---|---|---|
| Codex, skill folder (`~/.agents/skills/onyx-discframe/`) | install checked | Codex CLI 0.180.0 on Linux lists one skill, shown as `onyx-discframe:onyx-discframe` |
| Codex, plugin | install checked | Codex CLI 0.180.0 on Linux; see [Install as a Codex plugin](#install-as-a-codex-plugin) |
| Claude Code (`~/.claude/skills/onyx-discframe/`) | install checked | Claude Code 2.1.358 on Linux lists `onyx-discframe`; confirm host setup and permissions |
| Generic Agent Skills loaders (`~/.agents/skills/`) | expected | frontmatter and folder layout follow the format |
| Other SKILL.md agents (Gemini, etc.) | expected | keep the folder structure so references resolve |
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

## Install as a Codex plugin

This is an alternative to copying the folder into `~/.agents/skills/`. Use one
of the two, not both, or Codex lists the skill twice.

```sh
codex plugin marketplace add DJAndy0102/ONYX-DiscFrame
codex plugin add onyx-discframe@onyx-discframe
```

Codex copies the whole repository, so the scripts and references are included.
Keep your film projects outside the plugin folder.
