---
name: onyx-discframe
description: Direct and produce AI films from a script or idea. Use when the user asks to make a film or video, storyboard a scene, write video-generation prompts, keep a character consistent across shots, plan camera movement and scene geography, choose among video-generation models, or edit generated clips into a finished piece. Covers live-action, animation, sci-fi, fantasy, commercials, and short drama at any length. Do not use for unrelated writing, image-only requests with no film intent, or when the user only wants discussion and explicitly says not to generate.
license: MIT
compatibility: Requires a filesystem and Python 3.10+ for the bundled scripts. Supports zero-MCP local video engines (ComfyUI loopback HTTP API and Blender headless CLI) plus optional host video/image/TTS adapters; degrades cleanly to clearly labeled previews when no true motion backend exists. No specific vendor, model, or agent platform is required.
---

# ONYX DiscFrame, plugin entry

This file only leads to the real skill. The instructions live in one place, at
the root of the plugin, so that every install method runs the same skill.

1. Find the plugin root. It is three folders above this file: the folder that
   holds `SKILL.md`, `references/`, `scripts/`, `assets/` and `schemas/`.
2. Read that `SKILL.md` (from this folder, `../../../SKILL.md`) in full before
   doing anything else, and follow it. Its rules on approval, cost, rights and
   safety apply here too.
3. Resolve every relative path in it, such as `references/directing-in-chat.md`
   or `scripts/demo.py`, from the plugin root and not from this folder.
4. Write project files to the user's own project folder. A plugin update can
   replace everything inside the plugin root.

If the root `SKILL.md` is missing, stop and tell the user that the install is
incomplete. Do not work from this file alone.
