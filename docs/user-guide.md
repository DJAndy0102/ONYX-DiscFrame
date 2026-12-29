# ONYX-DiscFrame user guide

This guide is for someone who has never used ONYX-DiscFrame. It covers what the
skill does, how to install it, how to make a first short film with it, and what
to do when something goes wrong. It describes version 1.0.2.

[What it does](#what-it-does) · [Before you install](#before-you-install) · [Install](#install) · [Check that it works](#check-that-it-works) · [Your first film](#your-first-film) · [Commands](#commands-you-can-run-yourself) · [Your project folder](#your-project-folder) · [Problems](#when-something-goes-wrong) · [Limits](#limits) · [Privacy, updates and help](#privacy-updates-and-help)

## What it does

DiscFrame teaches an AI coding agent, such as Claude Code or Codex, to work the
way a film director does. You describe a scene in plain words. The agent plans
the shots, checks that they fit together, writes a prompt for each one, and
joins the clips you approve.

**It does not include a video model.** The footage comes from a tool you choose.

| DiscFrame does this itself | Another tool does this |
|---|---|
| Turns an idea or a script into a shot list, with a reason for every cut | Understanding your request: the AI agent you install it in |
| Checks screen direction, shot length, continuity and missing details | Making the video clips: Google Flow, Kling, Runway, your own ComfyUI or Blender, or a camera |
| Draws a shot board and a rough timing preview | Making pictures of characters and places: an image tool |
| Joins approved clips and replaces a single shot | Decoding and encoding video: FFmpeg |

It suits you if you already use an AI agent and want planned, consistent shots
instead of one long prompt. It is not a good fit if you want an app with
buttons, or a service that turns one sentence into a finished video.

## Before you install

You need:

- **An AI agent that supports skills and can run commands.** Claude Code and
  Codex have been checked to list the skill. Other agents that read `SKILL.md`
  files should work but have not been checked. See [compatibility](compatibility.md).
- **Python 3.10 or later.** Nothing else to install from Python.
- **FFmpeg, including ffprobe**, for previews and for joining clips. Without it
  you can still plan, check and view the shot board.

The skill is free and needs no account or API key. A video service you choose may
charge you. Your AI agent has its own cost too.

Check the last two in a terminal. Each line should print a version number:

```sh
python --version
ffmpeg -version
ffprobe -version
```

If `python` is not found, try `python3` on macOS and Linux or `py` on Windows,
and use that word in every command below.

## Install

Choose **one** method. The folder must be named exactly `onyx-discframe`.

### Option 1: download the release

1. Download [onyx-discframe-v1.0.2.zip](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/download/v1.0.2/onyx-discframe-v1.0.2.zip) and extract it.
2. Move the whole `onyx-discframe` folder into your agent's skills folder:

| Agent | Where the folder goes |
|---|---|
| Claude Code | `~/.claude/skills/onyx-discframe/` |
| Codex | `~/.agents/skills/onyx-discframe/` |

`~` is your home folder. `SKILL.md` must sit directly inside `onyx-discframe`,
not one folder deeper.

### Option 2: use git

For Claude Code:

```sh
git clone https://github.com/DJAndy0102/ONYX-DiscFrame.git ~/.claude/skills/onyx-discframe
```

For Codex, use `~/.agents/skills/onyx-discframe` as the last part. Codex can also
[install it as a plugin](compatibility.md#install-as-a-codex-plugin). Do not
combine the plugin with a copied folder, or Codex lists the skill twice.

### Then start a new session

Open a new session in your agent and ask, "Which skills do you have?" Look for
`onyx-discframe`. If you installed with git or as a plugin, Codex shows it as
`onyx-discframe:onyx-discframe`.

## Check that it works

Go to the skill folder and run the demo. It works offline and took about three
seconds on our test computer.

```sh
cd ~/.claude/skills/onyx-discframe
python scripts/demo.py
```

The command prints one line of data. Two parts matter: `board` is a page to open
in your browser, and `movie` is an MP4 file. Both are inside `demo/preview/`.
Add `--open` to open the board straight away. To run the demo a second time, add
`--overwrite`.

**The demo video is not a film.** It is 55 seconds of simple shapes and beeps
that show the order and length of nine shots. The board is the part to look at:

![Shot board with a camera diagram, the reason for the cut, the length of each shot and tabs for prompts, checks and continuity](../assets/plugin/director-board.png)

Press ← and → to move through the shots. Each one shows where the camera
stands, which way the subject moves, and why the film cuts there. **Prompt**
holds the text for a video tool.

## Your first film

Work from a folder of your own, **outside** the skill folder, because an update
can replace the skill folder. Then talk to your agent. You do not need to write
any files by hand.

**1. Describe a short scene.** Three or four shots are enough for a first try.
Say who is in it, where it happens, how it should end, how long it is and what
shape the picture is.

> Use onyx-discframe. Plan a 12-second scene in three shots, 16:9. A woman stops
> at a closed door, is afraid to knock, and the door opens from the other side.
> Show me the shot board before we generate anything. I will make the clips
> myself in Google Flow.

Say how you will make the clips, as in the last sentence. Otherwise the agent
looks for a video tool on your computer and tells you if none is ready.

**2. Read the plan and change it.** This is the cheapest moment to change your
mind. Ask for changes the way you would ask a person: "Hold longer on her hand"
or "Shot 3 should be closer."

**3. Ask for the prompts.**

> Write the video prompts for these shots and keep the woman consistent.

You should get one block of text per shot, with its length and picture shape. To
keep a character looking the same, make one reference picture first and use it
for every shot. This helps, but no current video model guarantees it.

**4. Make the clips.** Paste each prompt into your video tool. Save the results
in the project's `shots` folder with clear names, such as `s01_v1.mp4` and
`s02_v1.mp4`.

**5. Ask for a review, then the edit.**

> Review my clips against the shot list and tell me what to fix first. Then join
> the approved ones.

An agent that cannot open video may only be able to look at still frames. Watch
the clips yourself, with sound, before you approve them.

**6. Fix one shot without starting over.**

> Replace shot 2 with s02_v2.mp4 and keep everything else.

The new film is saved as a separate file. The old one stays.

### When the agent should stop and ask you

The skill tells the agent to ask before it:

- spends money or credits
- publishes anything
- changes the story in a way that changes the ending
- uses a real person's face or voice, or has any other rights question
- sets up a missing video tool or downloads a large model
- decides how closely to follow a real place, period or product

These are instructions to the agent, not a lock. Keep your agent's own permission
prompts switched on.

## Commands you can run yourself

Your agent normally runs these for you. They are here for checking its work, or
for working without it. Run them from the folder that contains your project. The
examples use Claude Code's folder and a project called `my-film`.

**Start a project**

```sh
python ~/.claude/skills/onyx-discframe/scripts/init_project.py --name my-film --target-duration 12
```

It creates the folder and an empty shot list. If the project already exists, it
reports where you stopped and overwrites nothing.

**Check the shot list**

```sh
python ~/.claude/skills/onyx-discframe/scripts/validate_shotlist.py my-film/shotlist.json
```

A good plan ends with `0 error(s), 0 warning(s)` and the number of shots. A
problem names the shot, for example
`ERROR [DURATION] s03: duration 14s outside 2-8s shot discipline`. A new project
has no shots yet, so it reports an error until your agent fills the list in.

**Make the board and the timing preview**

```sh
python ~/.claude/skills/onyx-discframe/scripts/render_board.py --base-dir my-film --shotlist shotlist.json --output board.html
python ~/.claude/skills/onyx-discframe/scripts/animatic.py --base-dir my-film --shotlist shotlist.json --out-dir preview --fps 12 --audio-mode beep
```

**Join your clips.** Save this as `my-film/edit.json`. Paths start from the
folder that holds this file, so keep it at the top of the project.

```json
{
  "shot_ids": ["s01", "s02", "s03"],
  "clips": ["shots/s01_v1.mp4", "shots/s02_v1.mp4", "shots/s03_v1.mp4"],
  "output": "delivery/film_v1.mp4"
}
```

```sh
python ~/.claude/skills/onyx-discframe/scripts/assemble.py --manifest my-film/edit.json --dry-run
python ~/.claude/skills/onyx-discframe/scripts/assemble.py --manifest my-film/edit.json
```

The first command only lists what will be joined. The second writes the film.

**Replace one shot**

```sh
python ~/.claude/skills/onyx-discframe/scripts/director.py --base-dir my-film --shotlist shotlist.json --from-edit edit.json --replace s02 shots/s02_v2.mp4 --output delivery/film_v2.mp4
```

Each clip must be within 0.25 seconds of the length in the shot list.

Every script explains its options with `--help`. For music, voice tracks, scene
decision cards and local rendering, see the [command reference](contracts.md).

## Your project folder

| File or folder | What it holds |
|---|---|
| `shotlist.json` | The plan: every shot, its length, camera, action and reason for the cut |
| `shots/` | Your video clips |
| `characters/`, `scenes/`, `assets/` | Reference pictures |
| `audio/` | Music, voice and effects |
| `edit/`, `delivery/` | Working files for the edit, and finished films |
| `DECISIONS.md`, `QC_LOG.md` | Choices the agent made, and faults found in clips |
| `state.json` | Where you stopped, so that a later session can continue |
| `project.json`, `ledger.json`, `asset-registry.json` | Settings, continuity and the list of reference files |

To continue another day, open your agent in the same place and say, "Continue
my-film from where we stopped."

## When something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| The skill is not in your agent's list | The folder is in the wrong place, has another name or is nested twice | Check that `SKILL.md` is directly inside a folder named `onyx-discframe`, then start a new session. GitHub's **Download ZIP** button names the folder `ONYX-DiscFrame-main`, so rename it |
| The skill is listed twice in Codex | You installed both the plugin and a copied folder | Remove one of them |
| `FFMPEG_MISSING` or `ffmpeg and ffprobe required` | FFmpeg is not installed, or the terminal cannot find it | Install FFmpeg, open a new terminal and run `ffmpeg -version` |
| `OUTPUT_EXISTS` or `output exists` | An earlier result is protected | Choose a new file name, or add `--overwrite` |
| `BLOCKED_NO_VIDEO_BACKEND` | No local video tool was found | This does not stop you. Make the clips in another tool and bring them back, or ask the agent what a local setup needs |
| `Ready for Film : NO` from `doctor.py` | The same: it only looks at tools on your computer | Planning, previews and joining clips still work |
| `incompatible video/audio streams; use --reencode to normalize` | The clips differ in size, frame rate or sound | Add `--reencode` to the `assemble.py` command |
| `Duration mismatch for s02` | The new clip is longer or shorter than planned | Trim the clip, or ask the agent to change the planned length |
| `assembly failed:` followed by a file path | That clip is missing | Check the file name and that the path starts from the folder holding `edit.json` |

## Limits

- **Tests do not judge the art.** The checks can find a missing detail or a
  reversed direction. They cannot tell you that a scene is moving or well acted.
  Artistic quality has not been independently evaluated.
- **You approve every shot.** The motion check rejects motionless clips. Watch
  each shot yourself before you approve it.
- **Generation is limited.** When DiscFrame drives a local video tool, it makes
  at most three attempts per shot.
- **Local rendering is for advanced users.** Real Blender and HyperFrames
  rendering for 1.0.2 was tested on Linux only. Making a film through ComfyUI has
  not yet been accepted on a real machine.
- **No automatic editing.** It joins whole clips in order. It does not trim them
  or overlap sound across a cut, so do that in a video editor.

See [known limitations](../README.md#known-limitations) and the
[test report](../tests/TEST_REPORT.md) for details.

## Privacy, updates and help

**Privacy.** The project has no server and collects nothing. Your AI agent and any
video service you use receive what you send them, under their own policies. Read
the [privacy page](../PRIVACY.md). Get permission before you use a real person's
face or voice.

**Updates.** The skill does not update itself. If you installed with git, run
`git pull` inside the skill folder. If you used the ZIP, move any files of your
own out of the folder and replace the whole folder with the
[latest release](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/latest).

**Uninstall.** Delete the `onyx-discframe` folder from your skills folder.
Projects kept elsewhere are not affected.

**Help.** Ask a question or report a bug in
[GitHub Issues](https://github.com/DJAndy0102/ONYX-DiscFrame/issues). Issues are
public, so leave out private material. For a security problem, follow the
[security policy](../SECURITY.md) instead.

The commands in this guide were run on Linux with Python 3.13 and FFmpeg 6.1,
using short test clips instead of generated footage. The project's automated
tests also run on Windows and macOS.
