# Prompt templates

Use five elements in each text-to-video shot. Name the framing and one
camera move, bind the subject, describe the visible space and lighting,
time the main action, then specify sound and style. Copy a recurring
character's identity block verbatim. Keep forbidden objects in the shot
record for QC. In the prompt, define the frame by its visible landmarks.

## Worked sequence

All nine prompts in `assets/templates/shotlist.example.json` use the same
9:16 restaurant sequence. The elevator hall ends at the marble wall and
doors. The dining room first appears in full in the fourth shot. The sixth
shot binds the table prop alone. The cut from the seventh to the eighth
shot advances from pulling the chair out to sitting at the window.

## Timed beats and binding

Write adjacent intervals in seconds through the end of the shot. Each
beat describes a visible change within the same action. For example,
a four-second insert can read as follows.

> Close insert, slow push ending on the wick. An empty table set for two
> [prop_candle_table] glows against city lights. 0–1s: The flame tilts
> toward the empty chair. 1–4s: The flame steadies and its reflection
> sharpens in the glass. Sound: No speech. Room tone and solo piano.
> Photorealistic cinematic light, one continuous take.

Bind each asset on first mention. Use lowercase registry IDs in brackets.
For a vendor-specific prompt, set an explicit `vendor_tag` such as
`@Image1` on the corresponding registry entry. Tags are unique per plan.
The validator checks bindings. Vendor conversion is the adapter's job.

## Image-to-video and keyframes

When the reference already fixes appearance, describe motion. For example,
“Push in to the carpet seam. Lead nods to the host, then crosses toward
screen-right as the camera settles.” With first and last frames supplied,
describe the transition between them, including pace and gaze.

## Pasting by hand into another tool

Give one block per shot, ready to paste, in shot order. Beside it, not in it,
list the shot ID, length, aspect ratio, the images to attach, and what this
tool cannot do (`post` or `cannot`, see `narrative-montage.md` section 4).
Resolve bracketed asset IDs first: a web tool does not know
`[prop_candle_table]`, so write the description or the tool's own tag. Ask for
the clips back named by shot ID.

## Dialogue and sound

Name the speaker, give the line once, and keep the face readable. Write the
line the way the target tool takes speech. Quotes are the usual form and the
shotlist keeps the exact words either way. Some tools draw quoted words as
captions. If that happens, or the tool's own guide advises against quotes,
write who says what without them, for example: Lin says softly: They know.
Then ask for no on-screen text. Add subtitles in the edit.
Shot eight binds the voice sample at the line. Specify speech, effects,
ambience and music separately. Explicit sound suppression such as “No
speech” is appropriate. Keep visual exclusion lists out of the prompt.
