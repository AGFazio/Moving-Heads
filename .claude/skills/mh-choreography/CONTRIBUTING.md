# Adding to the moving-head skill

You can ask Claude ("add a look where the beams cross twice, then burst") or write it by hand. Neither needs xLights or real
heads until the last step.

## Add a look
A look is one function in `scripts/mh_looks.py`. Nothing else needs changing: the list, the preview, the ratings and the
tests find it by its name.

```python
@look("double cross", "medium", "beams cross over the middle twice, then hold wide")
def double_cross(c, t, P=None, n=2, beats=2, low=40):
    A, B = P or c.V(50, 68), c.X(50, 40)
    e = c.sweep(t, [A, B] * n + [A], beats)   # travel from pose to pose, `beats` each
    c.pulse(t, e, low=low)                    # a look lights itself
    return e, A                               # when it ends, and the pose it ends on
```

- The name says what people see. The energy is `big`, `medium` or `calm`. The description is one plain sentence.
- `P` is the pose to start or land on, so looks can be chained. Give every option a default.
- Work in beats (`c.bt`, `c.nb`), never in ms, and build poses from `c.FAN`, `c.V`, `c.PAR` and the like, so the look fits any
  number of heads. The Vocabulary section of [SKILL.md](SKILL.md) lists them all.
- Pan 0 / tilt 0 is straight up; positive tilt leans toward the street. Keep tilt between 0 and 78.
- If the two halves are not mirrored on purpose, say why with `asym="..."`.
- For a round or curved path use `c.curves` (see `circles`): one effect instead of many.
- Keep lit moves under 180 degrees a second.

Watch it, then test it:

```
python scripts/mh_preview.py look.mp4 --looks "double cross"
python -m pytest tests/test_mh_choreo.py
```

The tests play every look on 2, 4 and 8 heads and on part of the heads, and fail on jumps while lit, overlaps, or a tilt out
of range. The preview needs `ffmpeg` and Pillow; the tests need `pytest`, `numpy` and Pillow.

## Add a rig
Copy the entry in `RIGS` in `scripts/mh_choreo.py`: the group, the heads from left to right as seen from the street, the
dimmer model with one node per head, and the shutter. Set `RIG = "name"` in a song's spec to use it.

## Add a check
`check()` in `scripts/mh_choreo.py` returns errors (never sent to xLights) and warnings (the designer decides). Add a test
that triggers the new one.

## In a pull request
- Say what the look does, attach a short preview clip, and say whether you have seen it in xLights or on real heads.
- Contribute only moves you designed yourself or have the right to share, not ones copied out of someone's sequence.
- Leave out personal files. Ratings, song history and your own designs belong in `scripts/mh_specs/local/`, which git ignores.
