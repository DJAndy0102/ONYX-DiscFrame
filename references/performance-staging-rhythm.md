# Performance, Staging, and Narrative Rhythm

Directing depth beyond camera mechanics. AI generators render *described*
behavior; vague emotion words ("sad", "elegant") produce stock gestures.
Direct performance as observable action.

## Performance direction

- **Playable actions, not emotions.** Replace "she is nervous" with the
  behavior: "she turns the ring on her finger twice, glances at the door,
  then forces her hands still on the table." One playable action per beat.
- **Objective + obstacle.** Each character in a shot wants something concrete
  (reach the table unseen, get an answer, leave before being noticed) and
  something resists it. State both in the shot notes; the prompt carries the
  visible behavior.
- **Gaze targets.** Eyes tell geography: name what the character looks at
  (door = entrance side, window, the other character's hands). Gaze direction
  must respect the axis; a waiting character looks toward the established
  entrance, not at camera, unless breaking the fourth wall is the point.
- **Stillness is an action.** Held stillness after movement reads as decision
  or dread; schedule it as its own beat instead of letting the model fidget.
- **Hands and props.** Give hands a job (hold, set down, smooth fabric) or
  keep them out of frame; idle hands are the top artifact source. Prop
  handling is one action: pick up *or* put down per beat, not both.
- **Dialogue delivery.** One short line per shot; write the breath before it
  ("small inhale, then: '…'") and what the face does after. Reaction shots
  carry more emotion than speaking shots — budget for listeners.
- **Expression continuity.** Expression state is a ledger field (see
  `longform-continuity-ledger.md`); a character cannot jump from tears to
  bright smile across a cut without a beat that earns it.

## Staging (mise-en-scène)

- **Depth layers.** Foreground (soft, partial), subject plane, background
  with readable landmarks. Foreground occlusion during tracking proves
  distance; empty flat backgrounds read as generated.
- **Blocking before camera.** Decide who stands/sits where, who moves, who
  stays, and the power geometry (higher/lower, nearer/farther, facing/turned
  away) before choosing the shot. Camera serves blocking, not vice versa.
- **Entrances and exits are geography.** Every entrance comes from an
  established door side; every exit goes somewhere the floor plan allows.
- **Group scenes.** Anchor one pair in sharp focus, let others be depth and
  ambience; asking a model for five distinct acting faces in one shot
  multiplies drift. Split coverage: master for geography, singles for faces.
- **Negative space and composition.** Leave look-room in the direction of
  gaze/travel; place the subject on thirds unless symmetry is the statement;
  headroom shrinks as emotional pressure rises. Vertical formats: stack
  layers (foreground bottom, subject center, landmark top) instead of
  cropping a horizontal composition.
- **Light as staging.** Practical sources in frame (candles, windows, signs)
  motivate the lighting design and give the model anchors; a character
  crossing from shadow into practical light is a beat, not an accident.

## Narrative rhythm and editing tempo

- **Shot-length curve.** Establish long, accelerate through action, hold on
  reaction/decision, release wide. Uniform shot lengths read as a slideshow;
  plan durations as a curve in the shotlist, not a constant.
- **Information order.** Show the destination before the arrival (insert of
  the empty chair), the cause before the effect, the listener during the
  line that matters. Withholding is also a choice: delay the establishing
  shot only when disorientation is intended and brief.
- **Beat economy.** Every shot must change something: place, knowledge,
  emotion, or power. If a shot changes nothing, cut it or merge it.
- **Sound leads picture.** J-cuts (next scene's sound early) pull the viewer
  across space changes; L-cuts let a line's emotion bleed over the reaction.
  Silence before a line is a rhythm tool; constant music flattens all beats.
- **Endings.** Last shot returns to geography (wide) or to a face (close) —
  decide which the story earned; hold 0.5–1 s longer than feels necessary,
  let the bed resolve, then cut to black. Do not end on a generated
  transition artifact.
- **Length discipline.** 6 s loop: one beat, seamless return. 15–30 s: one
  space change maximum, one line. 60–90 s: three-act miniature. Multi-scene:
  scene = geography reset + ledger update; never carry screen direction
  assumptions across scenes without re-establishing.
