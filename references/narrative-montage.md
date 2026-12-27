# Narrative Rhythm and Montage Decisions

Read at stage 3, before writing or splitting shots, and again at stage 8
before cutting. This file owns why a cut exists and how a scene moves.
Acting beats live in `performance-rhythm-directing.md`; sound layers and
assembly live in `editing-and-sound.md`.

Output: one scene decision card per scene, checked with
`python scripts/check_scene.py CARD.json --shotlist SHOTLIST.json`.
Start from `examples/rainy_last_bus.scene.json`. The card never replaces
the shotlist and never changes a render. Films without cards still work.

## 1. Read the scene before splitting it

Read the whole script once, then answer for each scene:

1. What should the viewer feel at the end that they did not feel at the start?
2. Who knows what? Compare the viewer with each character. Viewer ahead gives
   dread; viewer level gives surprise; viewer behind gives curiosity.
3. Which events must survive any recut? Give each an `event_id`. In
   `shot_ids`, list only the shots it cannot do without. Dropping any one of
   them is an error.
4. In what order is information released, and what is withheld, until when?
   Show the destination before the arrival and the cause before the effect,
   unless withholding it is the point; then keep the confusion short.
5. Where does pressure build, pause, turn and release? Name only the phases
   this scene has. A quiet scene may have no reversal.

If an answer is not in the script, record a default as an assumption. Ask only
when it changes the ending.

## 2. Choose montage by intent

Pick one leading method per scene. Record one rejected method and why.

| Method | Use when | Do not use when | Material it needs | Main risk |
|---|---|---|---|---|
| narrative | Cause and order carry the meaning | Nothing changes from shot to shot | Complete action, clear geography | Correct but flat |
| parallel | Two lines share a theme and need not meet | The viewer will expect them to meet | Both lines, distinct place and light | Reads as a broken promise |
| cross_cut | Two lines happen at once and will collide | Only one line has a deadline | Shared clock, sound or prop; a meeting shot | Time does not add up |
| contrast | Placing two images together makes the judgement | The dialogue already says it | A matched pair in size, pose or place | Preaching |
| rhythmic | Tempo itself is the feeling | The viewer must read a face or a clue | More short usable moments than needed | Speed hides the story |
| metaphor | An image can carry what no one can say | The object has not been planted earlier | A planted object and its return | Symbol stops the story |

Shortening shots is not automatically faster. Pace comes from how often the
viewer learns something. Three quick shots with no news feel slow; one held
face that is about to break does not.

## 3. Decide every shot in four lines

- **New information**: what the viewer knows now and did not before.
- **Feeling**: what shifts, and from what to what.
- **Stimulus → reaction → action**: who receives it, how it shows, what follows.
- **Cut on**: the visible or audible moment that ends the shot, and why not
  one second earlier or later.

Write what is specific to this shot. If the line would fit any film, it is
not a decision yet.

**Cut** when the information has landed, when a look needs its object, or when
the reaction matters more than the speaker. **Hold** when the viewer is still
working something out, when a character is deciding, or when silence is the
answer. A reaction usually needs the thought before it, so leave room at the
head as well as the tail.

**Action cuts**: cut while the movement is under way if both shots contain
the same movement. If the second shot cannot reproduce it, finish the
gesture or cover with an insert.

**Silence**: keep room tone, drop music. Say what the viewer listens for.

**Delete test**: remove the shot in your head. Same information and feeling:
drop it. Only information lost: merge it. Feeling or a must-keep event lost:
keep it. Before dropping a shot that a must-keep event lists, move its fact
to another shot and update the event.

## 4. Turn the decision into tool instructions

Decide first, then translate. For each requirement mark how the chosen tool
can carry it: `native` (a control exists), `prompt` (ask and check), `post`
(do it in the edit), or `cannot` (redesign the shot). Check current tool
capability; never assume. Report every `post` and `cannot` with the prompt.
See the loss table in `tool-adapters.md`.

Prompts carry what is seen and heard. Knowledge gaps, withheld facts and
reasons stay on the card: generators tend to draw them.

## 5. Review the cut

`review.status` starts at `NEEDS_REVIEW`. Set `PASS` only after someone
watched and listened to the assembled scene, and give timecodes as evidence.
If you cannot see or hear the media, leave it. A passing motion gate, test
suite or checker is not artistic approval.

Watch once without stopping, then answer:

- Can a new viewer retell what happened, and who knew what?
- Is every must-keep event on screen or audible? Give the timecode.
- Where did attention drop? Name the shot, then run the delete test.
- Does the turn land on a face, an object or a sound, as planned?
- Is any pause empty rather than waiting?

Fix in this order: reorder, trim, change sound, then ask for a reshoot.
