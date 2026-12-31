"""The library of moving-head looks: named, reusable moments, with the user's rating and the songs that use each one.

    e, P = c.look("gather and burst", t)          # in a spec: plays the look at t, returns (end time, pose it ends on)
    e, P = c.look("tilt slams", e, P, n=4)        # chain looks by passing the pose on: no dark move needed between them

Every look lights itself. Ratings and song history are personal, so they stay out of git, in
scripts/mh_specs/local/mh-looks.json; see `mh_choreo.py looks` and `rate`.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

FILE = Path(__file__).resolve().parent / "mh_specs" / "local" / "mh-looks.json"
RATINGS = ("love", "ok", "never", "unrated")
LOOKS: dict = {}  # name -> (function, energy, what it looks like)


def look(name, energy, what):
    def add(fn):
        LOOKS[name] = (fn, energy, what)
        return fn
    return add


def _up(P, tilt=20):
    """The wind-up for a slam: the same shape, half as wide and near the top."""
    return tuple((p / 2, tilt) for p, _ in P)


def _raise(P, by):
    """The same shape, `by` degrees higher."""
    return tuple((p, max(0, t - by)) for p, t in P)


def _over(A, B, lift, under=()):
    """Halfway from A to B, `lift` degrees higher; the heads in `under` dip instead, so the others pass over them."""
    return tuple(((p + q) / 2, min(78, (t + u) / 2 + 8) if h in under else max(0, (t + u) / 2 - lift))
                 for h, ((p, t), (q, u)) in enumerate(zip(A, B)))


def _swing(c, t, A, B, n, beats, low, why=None, lift=0, under=()):
    """A to B and back, n moves. lift mixes tilt into the move: the beams rise on the way and come down on the beat. A
    one-beat move has no time for that, so there every second pose is higher."""
    if lift and beats < 2:
        B, lift = _raise(B, lift), 0
    poses = [A if k % 2 == 0 else B for k in range(n + 1)]
    if lift:
        mid = _over(A, B, lift, under)
        poses = [A] + [q for P in poses[1:] for q in (mid, P)]
    e = c.sweep(t, poses, beats / 2 if lift else beats, asym=why)
    c.pulse(t, e, low=low)
    return e, poses[-1]


# ---- big
@look("gather and burst", "big", "beams meet at one spot on the street, then burst wide")
def gather(c, t, P=None, start=None, beats=2, low=40):
    P = P or c.FAN(60, 68)
    e = c.sweep(t, [start or c.V(50, 25), c.MEET(72), P], beats)
    c.pulse(t, e, low=low)
    return e, P


@look("tilt slams", "big", "all beams flick up and slam back down on the beat")
def slams(c, t, P=None, n=4, beats=1, low=30):
    P = P or c.V(50, 70)
    e = c.sweep(t, [P if k % 2 == 0 else _up(P) for k in range(n + 1)], beats, asym="slams keep their shape")
    c.pulse(t, e, low=low)
    return e, P if n % 2 == 0 else _up(P)


@look("blackout bursts", "big", "dark, then a burst from the top to the street on each hit")
def bursts(c, t, P=None, n=4, beats=2):
    t = c.snap(t)
    for k in range(n):
        q, L = c.nb(t, k * beats), P or (c.FAN(60, 72) if k % 2 == 0 else c.X(50, 70))
        c.move(c.ALL, q, c.bt(q, 1.25), tuple((p / 5, 10) for p, _ in L), L, settle=0, asym="burst")
        c.dim(q, c.bt(q, 1.25), 100, 20)
    return c.nb(t, n * beats), L


@look("left/right relay", "big", "left beams move while the right hold, then the right answer")
def relay(c, t, P=None, Q=None, n=4, beats=2, groups=None, low=40):
    e, last = c.relay(t, P or c.FAN(60, 68), Q or c.FAN(25, 30), n, beats, groups)
    c.pulse(t, e, low=low)
    return e, last


@look("fan through itself", "big", "a wide fan crosses through itself to the other side, like searchlights")
def fan_through(c, t, P=None, n=2, beats=4, low=40, lift=0):
    P = P or c.FAN(60, 68)
    return _swing(c, t, P, c.MIRROR(P), n, beats, low, "fan through itself", lift)


@look("full-on rise", "big", "every beam on full, climbing from the street to straight up")
def full_rise(c, t, P=None, beats=8):
    e = c.nb(t, beats)
    c.move(c.ALL, t, e, P or c.V(50, 70), c.UP())
    c.dim(t, e)
    return e, c.UP()


@look("straight-up beams", "big", "a still wall of beams pointing straight up")
def pillars(c, t, P=None, beats=8, end=60):
    e = c.nb(t, beats)
    c.move(c.ALL, t, e, c.UP())
    c.dim(t, e, 100, end)
    return e, c.UP()


@look("closing tent", "big", "a wide V folds in until the beams cross like a tent, then holds and fades")
def tent(c, t, P=None, start=None, beats=6, fold=3):
    P, start = P or c.X(50, 45), start or c.V(60, 68)
    a, e = c.nb(t, fold), c.nb(t, beats)
    c.chain(c.ALL, [t, a, e], [start, P, P], settle=0)
    c.dim(t, a)
    c.dim(a, e, 100, 10)
    return e, P


# ---- medium
@look("drop to the street", "medium", "beams fall from straight up to low over the street")
def drop(c, t, P=None, beats=3, end=30):
    P = P or c.V(55, 68)
    e = c.sweep(t, [c.UP(), P], beats, asym="drop")
    c.dim(t, e, 100, end)
    return e, P


@look("sweep across", "medium", "all beams cross to the other side in one low move")
def across(c, t, P=None, beats=3, end=40, lift=0):
    P = P or c.V(55, 68)
    M = c.MIRROR(P)
    e = c.sweep(t, [P, _over(P, M, lift), M] if lift else [P, M], beats / 2 if lift else beats, asym="sweep across")
    c.dim(t, e, 100, end)
    return e, M


@look("low whip", "medium", "all beams together whip low from side to side")
def whip(c, t, P=None, n=2, beats=3, low=35, lift=0):
    return fan_through(c, t, P or c.PAR(-60, 68), n, beats, low, lift)


@look("leaning whip", "medium", "a fan turned to one side whips low across the street and back")
def lean_whip(c, t, P=None, n=2, beats=4, low=40, lift=0):
    return _swing(c, t, P or c.LEAN(-50, 20, 68), c.LEAN(50, -20, 68), n, beats, low, "leaning whip", lift)


@look("the twist", "medium", "end beams lean one way while the center beams lean the other, then they swap, like dancing hips")
def twist(c, t, P=None, n=4, beats=2, side=45, tilt=66, low=40, lift=0, over=None):
    over = over or c.ENDS  # these beams pass over the others when there is a lift
    A = P or c.mix(over, c.PAR(-side, tilt), c.PAR(side, tilt))
    return _swing(c, t, A, c.MIRROR(A), n, beats, low, "the twist", lift, [h for h in c.ALL if h not in over])


@look("fan snaps", "medium", "the fan snaps narrow and wide again")
def snaps(c, t, P=None, Q=None, n=4, beats=1.5, low=30, lift=0):
    return _swing(c, t, P or c.FAN(60, 68), _raise(Q or c.FAN(20, 60), lift), n, beats, low)


@look("ripple drop", "medium", "beams fall outward one after another")
def ripple(c, t, P=None, beats=3, delay=1):
    P = P or c.FAN(50, 70)
    e = c.ripple(t, [c.UP(), P], beats=beats, delay=delay)
    c.dim(t, e, 100, 20)
    return e, P


@look("chase", "medium", "one beam at a time runs along a still fan")
def chase(c, t, P=None, order=None, times=2, step=0.5):
    P = P or c.FAN(50, 70)
    return c.chase(t, tuple(order or c.ALL) * times, P, step), P


@look("still hits", "medium", "beams hold still low and flash on the beat")
def still(c, t, P=None, n=2, beats=2):
    P, e = P or c.V(50, 68), c.nb(t, n * beats)
    c.move(c.ALL, t, e, P, asym="still")
    c.pulse(t, e, beats=beats, low=0)
    return e, P


@look("traded hits", "medium", "outer and inner beams take turns flashing")
def traded(c, t, P=None, n=4, step=1.0, pairs=None, lift=0):
    P = P or c.V(50, 68)
    if lift:  # the answer comes from higher up
        P = c.mix((pairs or (c.ENDS, c.CENTERS))[1], _raise(P, lift), P)
    return c.trade(t, [P] * n, step, pairs=pairs), P


@look("left/right answer", "medium", "left flashes, right answers")
def answer(c, t, P=None, n=2, step=1.0, pairs=None, lift=0):
    return traded(c, t, P, n, step, pairs or (c.LEFT, c.RIGHT), lift)


@look("stack up", "medium", "beams switch on one at a time until all are lit, building anticipation")
def stack(c, t, P=None, step=1.0, hold=1, order=None):
    P, order = P or c.FAN(50, 66), order or c.ALL
    e = c.bt(t, step * (len(order) - 1) + hold)
    c.move(c.ALL, t, e, P)
    for k, h in enumerate(order):
        c.dim(c.bt(t, k * step), e, heads=(h,))
    return e, P


@look("scissors", "medium", "odd and even beams lean opposite ways and swap sides, like scissors")
def scissors(c, t, P=None, n=4, beats=2, side=50, tilt=66, low=40, lift=0):
    return twist(c, t, P, n, beats, side, tilt, low, lift, over=c.ODD)


def _rings(c):
    """Mirrored pairs, center pair first (a middle head is a ring of its own)."""
    return [tuple(sorted({h, c.N - 1 - h})) for h in reversed(range((c.N + 1) // 2))]


@look("open out", "medium", "pairs light from the center outward, each swinging out to the side and staying lit")
def open_out(c, t, P=None, start=None, step=2, hold=2, close=False, lift=0):
    P, start = P or c.FAN(60, 66), _raise(start or c.MEET(66), lift)
    rings = _rings(c)[::-1] if close else _rings(c)
    e = c.bt(t, step * len(rings) + hold)
    for k, ring in enumerate(rings):
        a = c.bt(t, k * step)
        b = c.bt(a, step)
        c.move(ring, a, b, start, P, settle=0)
        c.move(ring, b, e, P)
        c.dim(a, e, heads=ring)
    return e, P


@look("close in", "medium", "pairs light from the ends inward, each swinging to the center and staying lit")
def close_in(c, t, P=None, start=None, step=2, hold=2, lift=0):
    return open_out(c, t, P or c.MEET(66), start or c.FAN(60, 66), step, hold, close=True, lift=lift)


@look("wave", "medium", "beams flash one after another down the line, each swinging low to the side")
def wave(c, t, P=None, start=None, step=1, beats=2, left=False):
    P, start = P or c.PAR(-55 if left else 55, 68), start or c.PAR(0, 40)
    for k, h in enumerate(c.ALL[::-1] if left else c.ALL):
        a, b = c.bt(t, k * step), c.bt(t, k * step + beats)
        c.move((h,), a, b, start, P, asym="wave", settle=0)
        c.dim(a, b, 100, 0, heads=(h,))
    return c.bt(t, (c.N - 1) * step + beats), P


def _roll(c, t, cycle, n, step, left, dim_low, why):
    """Every head runs through the four poses of `cycle` (one per `step` beats), each a pose behind its neighbour."""
    poses = [tuple(cycle((k - (c.N - 1 - h if left else h)) % 4, h) for h in c.ALL) for k in range(4 * n + 1)]
    e = c.sweep(t, poses, step, asym=why)
    c.pulse(t, e, beats=2 * step, low=dim_low)
    return e, poses[-1]


@look("tilt wave", "medium", "all beams stay lit and rise and fall one after another, a wave rolling down the line")
def tilt_wave(c, t, P=None, n=2, step=1, spread=40, high=28, low=72, left=False, dim_low=60):
    fan, tilts = c.FAN(spread, 0), (low, (low + high) / 2, high, (low + high) / 2)
    return _roll(c, t, lambda k, h: (fan[h][0], tilts[k]), n, step, left, dim_low, "tilt wave")


@look("rolling wave", "medium", "all beams circle one behind the other, side to side and up and down, like rolling surf")
def rolling_wave(c, t, P=None, n=2, step=1, side=45, high=30, low=72, left=False, dim_low=60):
    ring = ((0, low), (side, (low + high) / 2), (0, high), (-side, (low + high) / 2))
    return _roll(c, t, lambda k, h: ring[k], n, step, left, dim_low, "rolling wave")


@look("crashing wave", "big", "beams roll up over the top and crash down low on the other side, one after another")
def crashing_wave(c, t, P=None, n=2, step=1, side=60, high=12, low=74, left=False, dim_low=50):
    ring = ((-side, low), (0, high), (side, low), (0, high))
    return _roll(c, t, lambda k, h: ring[k], n, step, left, dim_low, "crashing wave")


def _there_and_back(c, t, at, takes, n, beats, left, why):
    """A wave goes down the line in `beats` and returns in `beats`, n times. at(x, h) is head h's pose when the wave has
    gone x heads past the point where that head starts to move; it turns `takes` steps after the last head starts."""
    order = [h for h in (c.ALL[::-1] if left else c.ALL) if not c.focus or h in c.focus]
    place = {h: k for k, h in enumerate(order)}
    far = len(order) - 1 + takes
    walk = [0] + [x for _ in range(n) for x in (*range(1, far + 1), *range(far - 1, -1, -1))]
    poses = [tuple(at(x - place[h] if h in place else 0, h) for h in c.ALL) for x in walk]
    e = c.sweep(t, poses, beats / far, asym=why)
    c.dim(t, e)
    return e, poses[-1]


@look("stadium wave", "medium", "each beam starts to rise before the last one is up; the wave goes down the line and back")
def stadium(c, t, P=None, n=1, beats=4, high=4, left=False):
    P = P or c.V(75, 74)
    return _there_and_back(c, t, lambda x, h: (P[h][0], P[h][1] + (high - P[h][1]) * max(0, 1 - abs(x - 2) / 2)),
                           2, n, beats, left, "stadium wave")


@look("rise and return", "medium", "beams rise one after another and stay up, then sit back down in the opposite order")
def rise_return(c, t, P=None, n=1, beats=4, high=4, left=False):
    P = P or c.V(75, 74)
    return _there_and_back(c, t, lambda x, h: (P[h][0], P[h][1] + (high - P[h][1]) * min(1, max(0, x / 2))),
                           2, n, beats, left, "rise and return")


@look("stadium sweep", "medium", "a stadium wave with pan: each beam rises, swings over and lands on the other side, then back")
def stadium_sweep(c, t, P=None, n=1, beats=4, side=70, high=15, low=74, left=False):
    side = -side if left else side

    def at(x, h):
        x = min(4, max(0, x)) / 2 - 1  # -1 resting on one side, 0 at the top, 1 landed on the other
        return side * x, high + (low - high) * abs(x)
    return _there_and_back(c, t, at, 4, n, beats, left, "stadium sweep")


@look("word hits", "medium", "one beam for each sung word or number, then all of them on the last one")
def words(c, t, P=None, times=None, hold=2):
    """times: when each word is sung, in ms (from the lyric track); default one a beat."""
    P = P or c.FAN(55, 66)
    times = [c._f(x) for x in times or [c.nb(t, k) for k in range(c.N + 1)]]
    e = c.bt(times[-1], hold)
    c.move(c.ALL, times[0], e, P, asym="word hits")
    heads = [h for h in c.ALL if not c.focus or h in c.focus]
    for k, (a, b) in enumerate(zip(times, times[1:])):
        c.dim(a, min(b, c.bt(a, 2)), 100, 20, heads=(heads[k % len(heads)],))
    c.dim(times[-1], e, 100, 0)
    return e, P


@look("climbing fan", "big", "the fan crosses from side to side while it climbs from the street into the sky")
def climbing_fan(c, t, P=None, n=4, beats=2, side=45, low=45):
    poses = [P or c.FAN(side, 72)] + [c.FAN(-side if k % 2 else side, 72 - 54 * k / n) for k in range(1, n + 1)]
    e = c.sweep(t, poses, beats, asym="climbing fan")
    c.pulse(t, e, low=low)
    return e, poses[-1]


@look("rising pairs", "medium", "pair after pair, from the ends inward, swings from low and wide to high and narrow, fading")
def rising_pairs(c, t, P=None, start=None, step=2):
    P, start = P or c.V(10, 12), start or c.V(50, 70)
    rings = [r for r in (tuple(h for h in ring if not c.focus or h in c.focus) for ring in _rings(c)[::-1]) if r]
    for k, ring in enumerate(rings):
        a, b = c.bt(t, k * step), c.bt(t, (k + 1) * step)
        c.move(ring, a, b, start, P, settle=0)
        c.dim(a, b, 100, 10, heads=ring)
    return c.bt(t, len(rings) * step), P


@look("crown", "medium", "the end beams rise while the center beams drop, then they trade")
def crown(c, t, P=None, n=4, beats=2, low=40):
    high, down = c.FAN(50, 20), c.FAN(50, 72)
    return _swing(c, t, P or c.mix(c.ENDS, high, down), c.mix(c.ENDS, down, high), n, beats, low)


# ---- round paths, sent as xLights' own Sine curves: one effect for the whole move. The low point comes on the beat.
def _side(c, h):
    """-1 for the left half, 1 for the right half and for a middle head."""
    return -1 if h < (c.N - 1) / 2 else 1


def _wave(mid, size, turns, phase):
    """A Sine curve; phase in % of a turn. A negative size starts the other way."""
    return "Sine", (mid, abs(size), turns, (phase + (50 if size < 0 else 0)) % 100)


def _round(c, t, path, n, beats, low):
    e, P = c.curves(t, n * beats, [path(h) for h in c.ALL])
    c.pulse(t, e, beats=2, low=low)
    return e, P


@look("circles", "big", "every beam draws circles, the left half one way and the right half the other")
def circles(c, t, P=None, n=2, beats=4, low=55):
    fan = c.FAN(25, 0)
    return _round(c, t, lambda h: (_wave(fan[h][0], 30 * _side(c, h), n, 0), _wave(46, 24, n, 25)), n, beats, low)


@look("chasing circles", "medium", "every beam draws a circle, each one a step behind its neighbour")
def chasing_circles(c, t, P=None, n=2, beats=4, low=55):
    return _round(c, t, lambda h: (_wave(0, 30, n, -100 * h / c.N), _wave(46, 24, n, 25 - 100 * h / c.N)), n, beats, low)


@look("figure eights", "big", "every beam draws a figure 8 lying on its side, crossing in the middle")
def figure_eights(c, t, P=None, n=2, beats=4, low=55):
    fan = c.FAN(15, 0)
    return _round(c, t, lambda h: (_wave(fan[h][0], 38 * _side(c, h), n, 12.5), _wave(50, 20, 2 * n, 25)), n, beats, low)


@look("rainbow arcs", "medium", "beams swing in high arcs from side to side, the two halves crossing overhead")
def rainbow_arcs(c, t, P=None, n=2, beats=4, low=55):
    return _round(c, t, lambda h: (_wave(0, 42 * _side(c, h), n, 25), _wave(48, 20, 2 * n, 25)), n, beats, low)


SHAPES = ("still", "wave", "zigzag", "settle", "one way")


@look("own move", "big", "your own mix of a pan curve and a tilt curve")
def own_move(c, t, P=None, n=2, beats=4, pan="wave", tilt="wave", pan_size=35, tilt_size=22, pan_times=1, tilt_times=1,
             start=0, delay=0, spread=20, height=48, mirror=True, low=55):
    """n turns of `beats` each. pan and tilt take a shape from SHAPES (settle = swings that die out), a size in degrees
    around the fan of width `spread` and the tilt `height`, and turns per turn of the move (pan_times, tilt_times).
    start and delay (per head) are in eighths of a turn. mirror: the two halves pan opposite ways."""
    if pan not in SHAPES or tilt not in SHAPES:
        raise ValueError(f"own move shapes are {', '.join(SHAPES)}")
    tilt_size, fan = max(0, min(tilt_size, height - 4, 78 - height)), c.FAN(spread, 0)

    def make(shape, mid, size, times, phase):
        turns, phase = n * times, phase % 100
        if shape == "still" or not size:
            return "Flat", (mid,)
        if shape == "one way":
            return "Ramp", (mid + size, mid - size)
        if shape == "zigzag" and turns == int(turns):
            return "Saw Tooth", (mid + size, mid - size, int(turns))
        if shape == "zigzag":  # a Saw Tooth only makes whole turns
            return _wave(mid, size, turns, 25)
        if shape == "settle":
            return "Decaying Sine", (mid, abs(size), turns, (phase + (50 if size < 0 else 0)) % 100)
        return _wave(mid, size, turns, phase)

    def path(h):
        late = -h * delay * 12.5
        return (make(pan, fan[h][0], pan_size * (_side(c, h) if mirror else 1), pan_times, late * pan_times),
                make(tilt, height, tilt_size, tilt_times, (25 if tilt == "wave" else 0) + start * 12.5 + late * tilt_times))
    return _round(c, t, path, n, beats, low)


# ---- calm
@look("bell swing", "calm", "all beams swing together from side to side like a bell, lowest in the middle")
def bell(c, t, P=None, n=2, beats=4, side=45, high=45, low=70, dim_low=40):
    A = P or c.PAR(-side, high)
    B, mid = c.MIRROR(A), c.PAR(0, low)
    poses = [A]
    for k in range(n):
        poses += [mid, B if k % 2 == 0 else A]
    e = c.sweep(t, poses, beats / 2, asym="bell swing")
    c.pulse(t, e, beats=beats, low=dim_low)
    return e, poses[-1]


@look("gentle bloom", "calm", "beams open slowly from straight up, fading")
def bloom(c, t, P=None, beats=8, end=30):
    P, e = P or c.V(30, 40), c.nb(t, beats)
    c.move(c.ALL, t, e, c.UP(), P)
    c.dim(t, e, 100, end)
    return e, P


@look("slow rise", "calm", "one slow climb from the street to straight up, growing brighter, like a sunrise")
def rise(c, t, P=None, beats=16):
    e = c.nb(t, beats)
    c.move(c.ALL, t, e, P or c.FAN(30, 75), c.UP())
    c.dim(t, e, 20, 100)
    return e, c.UP()


@look("swell", "calm", "beams open slowly while they brighten, leading into something big")
def swell(c, t, P=None, start=None, beats=8, lift=0):
    P, e = P or c.V(60, 60), c.nb(t, beats)
    c.move(c.ALL, t, e, _raise(start or c.V(30, 60), lift), P)
    c.dim(t, e, 20, 100)
    return e, P


# ---- ratings and song history
def load() -> dict:
    d = json.loads(FILE.read_text()) if FILE.exists() else {}
    return {"ratings": d.get("ratings", {}), "songs": d.get("songs", {})}


def save(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d, indent=1, sort_keys=True, ensure_ascii=False) + "\n")


def rating(d: dict, name: str) -> str:
    return d["ratings"].get(name, {}).get("rating", "unrated")


def mmss(ms: float) -> str:
    return f"{int(ms // 60000)}:{int(ms // 1000 % 60):02d}"


def parse_time(v: str) -> int:
    """"3:17" or seconds, in ms."""
    m, _, s = v.rpartition(":")
    return round((int(m or 0) * 60 + float(s)) * 1000)


def match(name: str) -> str:
    hit = [n for n in LOOKS if n == name.lower()] or [n for n in LOOKS if name.lower() in n]
    if len(hit) != 1:
        raise SystemExit(f"'{name}' fits {'more than one look: ' + ', '.join(hit) if hit else 'no look: ' + ', '.join(LOOKS)}")
    return hit[0]


def rate(name: str, value: str, song: str = "", at: str = "", note: str = ""):
    d, name = load(), match(name)
    r = d["ratings"].setdefault(name, {"notes": []})
    r["rating"] = value
    r["notes"].append({k: v for k, v in (("date", time.strftime("%Y-%m-%d")), ("rating", value), ("song", song),
                                         ("at", at), ("note", note)) if v})
    save(d)
    return name


def used(tags: list) -> dict:
    """{look: [start "m:ss", ...]} from a design's (start, end, name) tags."""
    out: dict = {}
    for a, _, n in sorted(tags):
        out.setdefault(n, []).append(mmss(a))
    return out


def others(d: dict, song: str, spec: str = "") -> dict:
    """The other songs, newest first. The same spec under an older sequence name is still this song."""
    rest = [(s, v) for s, v in d["songs"].items() if s != song and not (spec and v.get("spec") == spec)]
    return dict(sorted(rest, key=lambda x: x[1].get("date", ""), reverse=True))


def record(song: str, spec: str, tags: list):
    """Remember the looks a song uses, replacing what the same spec left under an older sequence name."""
    d = load()
    d["songs"] = others(d, song, spec)
    d["songs"][song] = {"date": time.strftime("%Y-%m-%d %H:%M"), "spec": spec, "looks": used(tags)}
    save(d)


def worn(d: dict, song: str, tags: list, spec: str = "", last: int = 3) -> tuple:
    """(this design's looks that were in every one of the last songs, looks none of them used)."""
    recent = [set(v["looks"]) for v in list(others(d, song, spec).values())[:last]]
    if len(recent) < last:
        return [], []
    mine = {n for *_, n in tags}
    rested = [n for n in LOOKS if n not in mine.union(*recent) and rating(d, n) != "never"]
    return sorted(mine.intersection(*recent)), rested


def compare(d: dict, song: str, tags: list, spec: str = "") -> list:
    """(other song, looks in common) for songs that share most of this design's looks."""
    mine = {n for *_, n in tags}
    out = [(s, sorted(mine & set(v["looks"]))) for s, v in others(d, song, spec).items()]
    return [(s, both) for s, both in out if len(mine) >= 4 and len(both) > 0.6 * len(mine)]


def table() -> str:
    d, out = load(), []
    for energy in ("big", "medium", "calm"):
        out.append(energy.upper())
        for n, (_, e, what) in LOOKS.items():
            if e == energy:
                songs = [s for s, v in d["songs"].items() if n in v["looks"]]
                out.append(f"  {n:<20}{rating(d, n):<9}{what}" + (f"  [{'; '.join(songs)}]" if songs else ""))
    return "\n".join(out)
