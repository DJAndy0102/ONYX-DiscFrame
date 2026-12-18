# Resume, Asset Reuse, Per-Shot Versioning

## Project state

`init_project.py` creates `state.json` (stage index, per-shot status/version/
attempts/cost/selected take, spent total). Update it after every stage and
every shot attempt. On restart, re-run init (it reports instead of
overwriting), read state, and continue from the first incomplete stage/shot.
Never regenerate approved shots to "start clean" without user instruction.

## Per-shot versions

Clips live as `shots/<shot_id>_v<n>.<ext>`; the selected take is recorded in
state, not implied by filename order. Partial redo = new version of that shot
only, re-QC, re-assemble. Neighbouring shots are untouched unless continuity
(entry/exit, eyeline, bed) breaks, in which case flag exactly those.

## Asset reuse

Character reference sets, scene plates, floor plans, identity blocks, and
sound beds are project assets (`characters/`, `scenes/`, `audio/`). A sequel
or new scene reuses them verbatim; changing wardrobe/hairstyle creates a new
character version with its own anchor, recorded in the continuity ledger.

## Interruption safety

Generation calls are the expensive, failure-prone part: record intent
(shot, attempt, parameters) before calling, result after. If interrupted
mid-call, on resume treat that attempt as spent/unknown-cost and check
whether a clip file appeared before retrying — never double-spend blindly.


V1 stage list now includes continuity_provenance (9), deliver (10),
matching the workflow. Old state files are not rewritten automatically;
interpret legacy stage="deliver", stage_index=9 by stage name and reconcile
continuity/provenance before moving to the new deliver index.

In V1, a missing or inconsistent stage/index returns CLI status 2.
Reconcile the saved state before resuming. Initialization and valid resume
create missing assets/, ledger.json and asset-registry.json while retaining
existing records. Copy the registry's assets array into the shotlist's
asset_registry field when preparing the plan.
