# Security Scan and Release Package Checks

`.github/workflows/hol-plugin-scanner.yml` scans every pull request and every
push to `main`. It is separate from the 13 business jobs in `ci.yml`. Both must
pass. A cancelled, skipped or unfinished job is not a pass.

## The three scan jobs

| Job | What it scans | Role |
|---|---|---|
| `scan` | The repository as a plugin, in the `onyx-discframe` folder | Gate: score 95 or more, nothing at high severity or above |
| `skill-view` | The same files without the plugin manifest, as people install the skill | Gate: same limits |
| `catalog-view` | The repository as a plugin, in a folder with another name, as public catalogs clone it | Record only |

`skill-view` exists because `.codex-plugin/plugin.json` changes what the scanner
looks at. With a manifest, the detailed skill checks cover the folder that the
manifest names, and that folder holds only a short entry that sends the agent to
the root `SKILL.md`. The scanner still reads the root `SKILL.md` for risky
instructions, but the name, folder and front matter checks no longer apply to
it. A plugin score alone is therefore not a full review of this skill. Keep all
three results and say which one you are quoting.

If the gate fails, find the cause first. Do not lower the threshold, hide a
finding or change a file only for points.

## Three different records

| Record | Counts only when | Does not prove |
|---|---|---|
| Scan passed | The `scan` job succeeded for this commit | That HOL received anything |
| Reported to HOL | The log says `HOL CI report: sent` and names updated listings | That a public page changed |
| Public score updated | The HOL page shows this commit and a new date | The score under the correct folder name |

Reporting to HOL is off. It needs an extra identity permission
(`id-token: write`) and the maintainer's decision. Tests fail if someone
switches on reporting, online probing, submission or uploads.

## Updating the pinned versions

Dependabot opens the pull request; a person reviews it. Compare the SHA with
the tag in the action's own repository, read what changed, and check that both
workflows pass. A new version that asks for more permissions needs approval
first.

## Checking a release package

1. Build it with the install folder inside:
   `git archive --format=zip --prefix=onyx-discframe/ -o onyx-discframe.zip COMMIT`
2. Publish the SHA-256 of the file.
3. Download the published file again. On Windows and on Linux, extract it,
   confirm that `onyx-discframe/SKILL.md` exists, and run
   `python -m unittest discover -s tests` inside the folder.

GitHub's automatic "Source code" archives use another folder name. Rename the
folder to `onyx-discframe` after extracting one.
