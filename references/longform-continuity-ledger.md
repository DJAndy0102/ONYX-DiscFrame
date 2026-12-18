# Long-Form Continuity Ledger

Character consistency across shots is necessary but not sufficient for long
films. The ledger tracks *state* — everything that must not silently change
between shots, scenes, and generation sessions. It is the external memory
that generators do not have.

## Ledger domains

| Domain | Tracked state | Typical failure it prevents |
|---|---|---|
| Character | identity block version, age presentation, hair state (wet/dry, tied/loose), injuries/marks, expression state | face drift, hair teleporting between styles |
| Wardrobe | outfit ID per scene, layer state (coat on/off), damage/wetness, accessories, which hand holds what | costume resets, props switching hands |
| Props | owner, location, condition, count (two glasses → one), text/labels verbatim | duplicated/vanishing objects, label gibberish changes |
| Scene | furniture arrangement, door open/closed, practical lights on/off, weather outside windows, background extras density | room redecorating itself between angles |
| Time | story clock, time of day, light direction/color temperature, season | noon light in a midnight scene |
| Story | who knows what, promises made, objects planted for payoff, unresolved questions | character reacting to information not yet received |
| Screen geography | axis side, main direction, entrance sides per space | direction flips after scene changes |
| Sound | music bed identity/tempo, ambience per space, voice sample ID per character | voice/music drift across clips |
| Provenance | model+version per shot, prompt hash, asset IDs, cost, retries | unrepeatable shots, rights audit gaps |

## Operating rules

1. **One ledger per project** (`ledger.json`, schema
   `schemas/continuity-ledger.schema.json`), updated at storyboard time with
   planned state, then reconciled after QC with actual state. Planned vs
   actual divergence is a QC finding, not a silent edit.
2. **Delta per shot.** Each shot declares `ledger_delta`: fields it changes
   (e.g. `wardrobe.coat: on→off`, `props.glass_count: 2→1`). The validator
   checks deltas reference declared domains; the agent checks each delta is
   *shown or covered* (action, insert, or cutaway) — state may not change
   off-screen without a covering beat unless the story intends a time skip,
   which must be declared.
3. **Scene reset ritual.** New scene = new geography entry, re-established
   axis/direction, wardrobe/time state explicitly carried or changed. Never
   inherit screen direction across scenes by assumption.
4. **Asset registry is part of the ledger.** Character sheets, scene plates,
   prop references, and voice samples carry version numbers; regenerating an
   anchor asset bumps its version and flags every shot bound to the old
   version for re-QC.
5. **Resume = ledger + state.** After interruption, read `state.json`
   (shot versions/status) and `ledger.json` (story/world state) before
   generating anything; reuse approved assets and clips by ID, redo only
   shots whose inputs changed.
6. **Partial redo safety.** Replacing one shot requires checking its ledger
   deltas against neighbors: entry state must match the previous shot's exit
   state, exit state must feed the next shot's entry state.
