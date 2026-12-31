---
name: mh-choreography
description: Design moving-head (MH) effects for a song in an open xLights sequence, choreographed to its sections, phrases and beats, with no show video to copy - group Moving Head effects on the rig's MH group (linear ramps/holds, dark repositioning, mirrored pairs), dimmer On effects and one shutter On, sent live as one undo step. Use when asked to create, design, choreograph or redo moving-head effects for a song, or to "do the heads" on a mapped sequence. Also use when asked to add or change a moving-head look. Not for copying a show video (video-to-moving-heads).
---

# Moving-head choreography

Tool: `scripts/mh_choreo.py`. A song is a spec in `scripts/mh_specs/<song>.py` with `build(c)`, written by Claude.
**Example:** `mh_specs/christmas_wrapping.py`. **Style:** `docs/mh-style-guide.md` (what makes heads look good, and the limits).
**Adding a look, a rig or a check:** [CONTRIBUTING.md](CONTRIBUTING.md) in this folder.

```
python scripts/mh_choreo.py inspect                       # song map: beats/BPM, sections, phrases (bar.beat), MH rows, dimmer
python scripts/mh_choreo.py build  scripts/mh_specs/X.py --cached   # compile + checks, no xLights changes
python scripts/mh_choreo.py apply  scripts/mh_specs/X.py            # build again from live state, then one undo step in xLights
python scripts/mh_choreo.py apply  scripts/mh_specs/X.py --only "chorus 1"   # one section (also "chorus" = all, or 60.5-74.2)
python scripts/mh_choreo.py verify scripts/mh_specs/X.py            # render, read head DMX at every effect edge
python scripts/mh_preview.py OUT.mp4 --looks "wave,scissors"        # sketch looks as beams, no xLights needed
python scripts/mh_preview.py OUT.mp4 --spec scripts/mh_specs/X.py --audio SONG.mp3 --from 1:02 --to 1:30   # sketch a design
python scripts/mh_choreo.py undo                                    # undo this tool's last step
```
Needs Python 3.12 or newer with `numpy` and `pillow` (`pip install numpy pillow`), and `ffmpeg` for previews. xLights must be running with the sequence open. The first apply asks the
user to approve an edit session in xLights. **The user saves; never save for them.**

## Steps
1. **Inspect.** If inspect prints `!!` effects on MH Pan / MH Tilt / MH Color, stop: DMX effects on those node rows
   overrides every group effect. Ask the user whether to remove or disable them. `apply` refuses while they exist.
2. **Ask the user how lit the heads should be for this song** (they decide per song): accent pops only (4–6 hits,
   dark otherwise), or full choreography. For pops, give every pop its own look; `build` flags one used twice.
3. **Map the song.** Name the sections from the Structure track if there is one, otherwise from the lyric phrases
   (with the xLights MCP server, `get_song_structure` on the mp3 can help). Find the repeats (chorus 1 = chorus 2), the peaks, and any existing dimmer
   flashes, which inspect lists per head and which stay. Don't quote lyric lines to the user; hook words and times only.
4. **Write the spec** (see Vocabulary). Plan in bars: each section gets one idea, and repeated sections reuse it
   through `c.repeat`.
5. **Build** and fix every ERROR. Read the warnings, and leave one only when you mean it (a chase or a wave, marked
   with `asym=`).
6. **Show a sketch** when the design has something new: send a short `mh_preview.py` clip with the song before applying.
7. **Apply, then verify.** Tell the user what changed and where (times plus a sentence per section), then let them
   watch it in xLights. For a change to one part, edit the spec and apply with `--only`, so the rest of the song stays
   untouched; the output lists other sections where the design now differs. `--dry-run` says what would change.

## The library of looks (`scripts/mh_looks.py`)
Build a song from named looks first; write moves by hand only for something new.
- `e, P = c.look("gather and burst", t)` plays a look with its own lighting and returns its end time and end pose. Pass the
  pose on (`c.look("tilt slams", e, P)`) and no dark move is needed between them. Hand-written moves get a name with
  `c.tag("still hits", a, b)`, so every lit moment can be rated.
- `mh_choreo.py looks` lists them with the user's ratings and the songs that use each. `looks SPEC --at 3:17` says which look
  is at a moment. When the user likes or dislikes a moment, look it up and record it:
  `rate "tilt slams" love --song "..." --at 3:17 --note "their words"` (love, ok, never, unrated). If two looks are close to
  that time, ask which. Never guess a rating.
- Favour loved looks, but not everywhere: `build` refuses looks rated never and warns when a song shares over 60% of its
  looks with another. Add a new look for each song where it helps, then ask what the user thinks of it.
- **A different set each song.** `build` prints `worn` when over three looks were also in each of the last three songs, and
  lists rested ones to swap in. Swap them unless the user asked for that look.
- **Tie some looks to the lyric.** `c.look("word hits", t, times=[...])` lights one beam per sung word or number (weekdays, a
  count) and all of them on the last; take the times from the lyric track.
- To let the user rate looks without a song, send a `mh_preview.py` video and record their words with `rate`.

## Hand edits
The tool records what it applied and compares it, settings included, with the open sequence. If the user changed, moved,
added or deleted head or flash effects in the stretch about to be replaced, `apply` lists them and stops. Show the user the
list and ask; use `--replace-edits` only after a yes. The record is found by content, so renaming, undoing or closing
without saving is fine. Dimmer effects that were there before the tool are always kept.

## Hard rules
- Effects only on the MH group (Per Model Default render style, `E_CHECKBOX_AUTO_SHUTTER 0`, no Wheel/Color/
  Dimmer/Shutter tokens in the slot settings, except the dimmer 0 that Link writes on a linked effect), the MH Dimmer model or its node rows, and MH Shutter. Never Pan Fine /
  Tilt Fine or the EFL Radio Tune To model. The tool refuses any other row.
- No gaps between group effects: in a gap the heads drop to DMX 0 and swing home. The compiler covers 0..end, and
  verify checks the rendered DMX.
- Layout slew speed is preview-only, so don't warn about it. Brightness comes from the dimmer model. Beams are white.

## Few effects, not many: the standard for moving heads
Hundreds of small effects are hard to edit by hand; a few that each do more look cleaner. Do this in the first draft,
without being asked.
The compiler now merges what the spec describes, so write the choreography in beats and let it choose:
- **Curves**: Ramp, Ramp Up/Down, Saw Tooth or Sine on Pan, Tilt and PanOffset, within `MERGE_TOL` (4°) plus one frame while lit.
  An even fan becomes one setting with a PanOffset curve. Equal back-to-back pulses become one On effect with Cycles.
- **Link** (the panel's Link tab, `E_CHECKBOX_MHLinkToNext`): every stretch where all heads are dark and must move is one
  linked effect, parked at the next effect's start pose. xLights re-syncs it when it is selected, so it follows an edit
  to the next effect. It forces the dimmer to 0, so it is never used while any head is lit.
- **To stay cheap**: even beats, moves that end where the next begins, no short holds after a move (make the move
  longer), staying on the pose where a move landed for the hits and slams that follow (this took one song from 174 to 108), `c.LEAN` sweeps instead of long ripples (a ripple costs an effect per head start).
- Expect about 90-165 effects for a full choreography, up to a third of them links. Over that, simplify before applying. `MERGE_MAX = 0` turns merging off.

## Designing (see `docs/mh-style-guide.md`)
- **On the beat.** Moves start and end on beats or section starts (`c.grid`, `c.nb`), following tempo changes.
- **No jumps while lit.** A move starts where the last one ended, or after a dark moment. The compiler raises an error.
- **Aim low.** Pan 0 / tilt 0 = straight up; positive tilt leans toward the street (75 ≈ the audience); the tool keeps
  tilt between 0 and 90. End moves and hits at 60–72. Use tilts under 30 only as a wind-up or for the last rise.
- **Fast, then still.** 2–4 beats a move, 1 beat at peaks, `settle=0` for moves that chain. Follow a fast stretch with a
  dark beat and a still hit. A first draft at 99°/s everywhere had no contrast; about 70 was right.
- **Save the heads for the big parts.** In a loud song, leave intros, verses and bridges mostly dark with an accent or two, start a
  build with one pair and add heads. About half the song lit was right; 75% was too much.
- **Mix tilt into the pan.** Heads that stay at one tilt and only pan look flat. The side-to-side looks take `lift=` (degrees
  the beams rise on the way; default 0, 35 to 45 is a good start): `c.look("scissors", t, lift=40)`.
- **Round paths.** Circles, chasing circles, figure eights and rainbow arcs are each one effect with Sine curves. For something
  new, `c.look("own move", t, pan="wave", tilt="settle", pan_size=40, delay=1)` mixes a shape for pan (still, wave, zigzag,
  settle, one way) with one for tilt; `mh_looks.py` lists the options.
- **Rhythm.** When heads are still, let the dimmer hit the beats; when they travel, pulse it or leave it on.
- **Vary which heads play**, not all of them for every effect. Any look takes
  `heads=`: `c.LEFT`, `c.RIGHT`, `c.ODD`, `c.EVEN`, `c.ENDS`, `c.CENTERS`, or a tuple; the rest stay dark or play another
  look at the same time (ends slam while the centers flash). Let groups answer each other in verses and keep all heads for
  the big moments. `build` warns when all heads play the same look over 65% of the lit time.
- **Balanced.** Keep the two halves mirrored unless a sweep, relay or chase means otherwise (`asym=`).
- **Reuse and grow.** Copy a returning section with `c.repeat`; save something new for the last one.
- **Name the sections**: `SECTIONS = [(start_ms, "chorus 1", "peak"), ...]` in the spec. `build` then prints effects per
  section, warns `busy` (over 60 head effects a minute, or 165 in all) and flags over 2 s of dark inside a peak.
- `build` prints `energy` and warns `tame` / `too high`. For a calm song those warnings can stand.

## Vocabulary (`c` in `build(c)`; times in ms, heads 0-based left to right)
- Time: `c.snap(t)` (nearest beat), `c.nb(t, n)` (n beats on), `c.grid(t, steps, beats=4)` (steps+1 times),
  `c.downbeat(t)`, `c.beats`, `c.end`.
- Heads: `c.ALL`, `c.LEFT`, `c.RIGHT`, `c.OUT` (H1+H4), `c.INN`, `c.ODD` (H1,H3), `c.EVEN`.
- Poses (one (pan, tilt) per head): `c.UP()`, `c.PAR(p, t)`, `c.V(a, t)` (open V), `c.X(a, t)` (crossed),
  `c.FAN(a, t)` (even spread -a..a), `c.WAVE(a, t_odd, t_even)`, `c.MIRROR(pose)`, `c.only(heads, pose)`, and
  `c.mix(heads, pose_a, pose_b)`. A literal tuple with `None` works for heads a move doesn't touch.
- `c.move(heads, a, b, P0, P1=None, asym=None)`: a lit linear move (P1 None means hold). A move longer than
  `SETTLE + 300` ms arrives `SETTLE` (400) ms early and holds. Set `SETTLE = 0` in a
  spec for full-length ramps.
- `c.curves(t, beats, pairs)`: one (pan, tilt) curve pair per head, sent to xLights as those very curves in one effect.
- `c.chain(heads, times, poses)`, `c.dim(a, b, s=100, e=100, heads=None)` (all heads → MH Dimmer, a subset → node
  rows; overlapping an existing dimmer effect is an error), `c.repeat(src_a, src_b, dst_a)` (moves and new dims,
  beat-relative), `c.lit_from_sequence(head)`, `c.symmetric_ok(a, b, why)`.
- Energetic moves (each returns its end time): `c.sweep(t, poses, beats=2)` (nonstop travel), `c.slam(t, start, high,
  low, n)` (also returns the last pose), `c.ripple(t, poses, beats=3, delay=0.5, order=None)`, `c.trade(t, poses,
  step=1)` (outer/inner pairs alternate), `c.chase(t, order, pose, step=0.5)`, `c.hits(t, poses, beats=2)`, and
  `c.relay(t, P, Q, n, beats, groups=(c.LEFT, c.RIGHT))` (returns the last pose too), plus poses `c.MEET(t)` (all beams
  straight ahead) and `c.LEAN(p, a, t)` (a fan turned to one side). `relay`, `sweep`, `slam` and `ripple` need a dimmer: `c.pulse(a, b, low=40)` or
  `c.dim`; the others light themselves. `c.bt(t, n)` is `nb` with fractions of a beat.
- Spec constants: `SEQUENCE` (substring of the open sequence name: a guard), `RIG`, `LEAD`, `SETTLE`,
  `MAX_LIT_SPEED`, `MAX_DARK_SPEED`, `MERGE_TOL`, `MERGE_MAX`, `BEATS_TRACK`.

## Rigs
`RIGS` in mh_choreo.py. `2026-4head` (the default) is a 4-head roofline layout: `GRP - ALL MOVING HEADS`, MH1–MH4,
`MH Dimmer` (+ `/Strand 1/Node n`), `MH Shutter`, with MH Pan/Tilt/Color as helper rows. Another rig
needs its own entry with the same keys (see CONTRIBUTING.md). Poses scale to any head count.
