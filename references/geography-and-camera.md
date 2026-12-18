# Scene Geography and Camera

AI video models have no scene memory: every clip rebuilds the room. Spatial
logic therefore lives in external state — floor plan, axis, per-shot start/end
positions, reference plates — never in adjectives.

## Floor plan first

For each scene write: zones (separate spaces), boundaries, doors/entrances,
furniture and landmarks per zone, forbidden objects per zone, the subject's
path, the main axis (usually the path or the eyeline between two people), and
the camera's allowed half-plane. ASCII is fine:

```
[elevator_hall] -corridor- [entrance/host] - [dining_room: tables + aisle] - [window_table]
windows on north wall; camera always south of the west→east axis; subject L→R
```

Adjacent spaces share no furniture. If a dining table can appear in the
elevator hall, the plan is wrong.

## Establishing, master, threshold

- **Establishing shot**: where are we. Every new space gets one before close-ups.
- **Master shot**: the whole action and spatial relations in one frame; locks
  geography and the axis that later coverage inherits.
- **Threshold shot**: the doorway/entrance beat that legally moves the subject
  from space A to space B. Crossing spaces without it reads as teleportation.
- **Insert**: object/destination detail inside the same scene (empty chair,
  candlelit table, heel close-up). **Cutaway**: leave the main action for
  supporting information, then return. Both can cover omitted travel.

## 180-degree rule and screen direction

Draw the axis; keep every camera on one side. Subject exits right → enters
left next shot, still travelling the same screen direction. Eyelines must
point at where the other person/object actually is on the plan. Crossing the
line flips left/right geography; only do it with a master shot or a visible
camera move across the line, and record `axis_reset: true` in the shotlist.
Only entry into the reset shot is exempt. Its declared exit still governs the next shot.

## Shot sizes

Extreme wide (geography) → wide/master → medium-wide → medium → medium
close-up → close-up → extreme close-up (emotion/detail). Cut in on action or
emotion; cut out to re-establish after any confusing move. Vertical 9:16:
keep faces and key action in the center column, leave headroom, keep
subtitles out of the bottom UI zone.

## Camera moves (one per shot, with motive)

| Move | Motive | Notes |
|---|---|---|
| Locked-off | geography, stillness, anticipation | default for masters/inserts |
| Push-in | emotional approach, threshold, dialogue | stop at the beat, don't drift |
| Pull-out | reveal context, closing | end on a composed wide |
| Lateral tracking | prove distance, cross a space | foreground occlusion = depth |
| Follow (behind/side) | journey, pursuit | keep subject size stable |
| Pan/tilt | connect two points, reveal | start/end frames both composed |
| Arc ≤20° | arrival, seating, reveal profile | never cross the axis |
| Handheld | urgency, realism | only when genre calls for it; keep amplitude low |

Forbidden without explicit reason: spins, floating drift, moves through
walls/tables/people, speed ramps mid-action, reframing that changes which
side of the axis the camera is on.
