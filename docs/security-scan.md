# Security Scan and Release Package Checks

`.github/workflows/hol-plugin-scanner.yml` scans every pull request and every
push to `main`. It is separate from the 13 business jobs in `ci.yml`. Both must
pass. A cancelled, skipped or unfinished job is not a pass.

## The two scan jobs

| Job | Folder | Role |
|---|---|---|
| `scan` | `onyx-discframe`, the documented install folder | Gate: score 95 or more, nothing at high severity or above |
| `catalog-view` | `contributed`, as public catalogs clone it | Record only |

The Agent Skills format asks for the folder and the skill name to match. A
catalog that clones into another folder name therefore reports a lower score
for the same files. Keep both results and say which one you are quoting.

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
