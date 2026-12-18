# Tool Requirements

## Required

- An agent that can read `SKILL.md` (Agent Skills format) and follow it.
- Filesystem access for project folders and assets.
- Python 3.10+ (standard library only) for `scripts/`.

## Optional adapters (each unlocks a degradation level)

| Tool | Unlocks | Notes |
|---|---|---|
| Image generation/editing | character anchors, scene plates, first frames | reference/ingredient support preferred |
| Video generation | actual moving shots | text-to-video, image-to-video, or first/last-frame; any vendor or local model |
| Character binding | stronger identity lock | ingredients/elements/character-reference features |
| TTS | dialogue track | any language the film needs |
| Music/SFX | bed and effects | generative or library; respect licenses |
| ffmpeg + ffprobe | assembly via `scripts/assemble.py` | or any editor the agent can drive |
| Reference-asset binding (tags/ingredients/elements) | registry-driven consistency | adapter renders asset IDs into vendor syntax |
| Native-audio video model | dialogue/effects stems in-generation | sound must be written/suppressed per shot; bed still laid in post |

No specific service, account, or API key is bundled or required by this
package. Paid generation requires the user's own accounts/credits and a
confirmed budget ceiling.

## Compatibility notes

- Skill format follows the Agent Skills specification: folder name = skill
  `name` (lowercase, hyphens), YAML frontmatter with `name` and
  `description`, optional `license`/`compatibility`/`metadata`.
- Scripts are plain Python 3 standard library; tested on Python 3.12.
  `assemble.py` additionally needs ffmpeg and ffprobe on PATH for real assembly
  (`--dry-run` works without it).
- Data files are JSON (schemas in `schemas/`); prompts are plain text.
  Nothing depends on a proprietary project format.

The preview requires FFmpeg and ffprobe on PATH, with libx264, AAC,
color, drawbox, overlay and audio filters. Missing drawtext triggers
a geometric preview with UTF-8 subtitles. See tests/TEST_REPORT.md.
