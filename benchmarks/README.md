# Six structural exercises

Run from the repository root. Supply a folder with one case_id.json per
case or one JSON object keyed by case ID. The suite fixes objective
constraints. The reference directory is public, so this is a regression
exercise. Do not interpret reference scores as measured model quality.

```sh
python scripts/run_benchmark.py --base-dir . --submissions benchmarks/v1/reference --output report.json
python scripts/run_benchmark.py --base-dir . --submissions benchmarks/v1/traps
python scripts/run_benchmark.py --self-test
```

The second command should exit 1. Missing cases receive zero. All six
have equal weight. Use the shipped suite unchanged to compare results.
All require 4–10 shots, 16–50 seconds, a cost for every shot, all four
sound fields and required cast in identity_blocks. The budget cap is 15.
BUDGET_80 also fails the suite. Match event_tags to the IDs in suite.json.
Use one tagged event per shot and ensure the specified field is nonblank
and distinct. Use only listed state changes at their declared events.

| Case | Required evidence |
|---|---|
| Dialogue | Alice and Bob at the cafe. Stay south of the axis, with entry and exit on every shot and no reset. Alice asks before Bob reveals. |
| Spaces | Hall, corridor and station. Mark each crossing as threshold or establishing. |
| Wardrobe | Bind coat and case on every shot. Show coat off → on → on in the wardrobe state. |
| Travel | Start at shop and end at boat. Connect every location and include actual displacement on tracking, insert or cutaway. |
| Causality | At the office, collect the drawer key before unlocking. Record props.key as held, then used. |
| Budget | Complete the stage performance within the stated cap and warning policy. |

The report checks declarations, state transitions and order. It cannot
establish that text or footage truly depicts an action. Both semantic
truth and artistic quality flags are always false. Self-test requires all
references to pass and all traps to fail with their expected reason.
