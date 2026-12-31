"""Christmas Wrapping (2026 4-head rig): full choreography, upbeat.

Song map (section starts found from the mp3; ~117 BPM, phrases are 8 beats, about 4.2 s):
  0-44         instrumental intro        -> ripple drop, gather and burst, low sweep, chase + slams, chase + hits
  44-68.6      verse 1                   -> a drop or low swipe per phrase, answered by a fixture group; dark between
  68.6-77.2    pre-chorus build          -> left and right take turns, then twice as fast
  77.2-104.4   horn break 1 (the peak)   -> gather, open, slams, traded hits, leaning fan, chase, blackout, bursts
  104.4-116.7  hook x3                   -> two blooms that sweep through themselves, then gather and burst
  116.7-150.1  verse 2 + pre-chorus      -> copy of verse 1 + pre-chorus
  150.1-157.9  horn break 2              -> gather, slams, ripple
  157.9-191.2  verse 3 + pre-chorus      -> copy of verse 1 + pre-chorus
  191.2-198.4  horn break 3              -> all heads whip low side to side, traded hits, one dark beat
  198.4-end    final hook x4             -> gather and open, relay, slams, traded hits at double speed, full-on rise
"""

SEQUENCE = "Christmas Wrapping"
SECTIONS = [(0, "intro"), (44000, "verse 1"), (68600, "pre-chorus 1"), (77200, "horn break 1", "peak"),
            (104400, "hook", "peak"), (116700, "verse 2"), (141200, "pre-chorus 2"), (150100, "horn break 2", "peak"),
            (157900, "verse 3"), (182400, "pre-chorus 3"), (191200, "horn break 3", "peak"), (198400, "final hook", "peak")]


def build(c):
    V, X, FAN, UP, PAR = c.V, c.X, c.FAN, c.UP, c.PAR
    ALL = c.ALL
    move, dim, snap, nb, bt = c.move, c.dim, c.snap, c.nb, c.bt
    swipe = "parallel sweep"

    # ---- intro
    t = snap(4600)                                                  # beams fall outward one after another
    end = c.ripple(t, [UP(), FAN(50, 70)], beats=3, delay=1)
    c.tag("ripple drop", t, end)
    dim(t, nb(t, 4))
    dim(nb(t, 4), end, 100, 0)
    t = snap(13100)                                                 # beams gather on the street, then burst wide
    end = c.sweep(t, [V(55, 25), c.MEET(72), FAN(60, 70)], beats=3)
    dim(t, end, 100, 0)
    c.tag("gather and burst", t, end)
    t = snap(17400)                                                 # one low sweep across the street and back
    end = c.sweep(t, [PAR(-60, 68), PAR(60, 68), PAR(-60, 68)], beats=4, asym=swipe)
    c.pulse(t, end, low=35)
    c.tag("low whip", t, end)
    t = c.chase(27300, (0, 1, 2, 3) * 2, FAN(50, 72))               # chase, then slams
    end, _ = c.slam(t, FAN(50, 72), FAN(25, 10), FAN(50, 72), 4)
    c.tag("chase", nb(t, -4), t)
    c.tag("tilt slams", t, end)
    c.pulse(t, end, low=30)
    t = c.chase(35700, (3, 2, 1, 0) * 2, FAN(50, 65))
    c.hits(nb(t, 1), [X(50, 65), V(55, 70)])
    c.tag("chase", nb(t, -4), t)
    c.tag("still hits", nb(t, 1), nb(t, 5))
    c.trade(nb(44000, -5), [V(30, 55), V(30, 55), V(60, 70), V(60, 70)])
    c.tag("traded hits", nb(44000, -5), nb(44000, -1))

    # ---- verse 1 + pre-chorus (copied to verses 2 and 3)
    v0 = snap(44000)

    def drop(t, P0, P1, answer, pairs=None):                        # beams drop to the street; one pair, then the other
        move(ALL, t, nb(t, 2), P0, P1, settle=0)
        dim(t, nb(t, 2), 100, 0)
        c.tag("drop to the street", t, nb(t, 2))
        c.tag("left/right answer" if pairs == (c.LEFT, c.RIGHT) else "traded hits", nb(t, 4), nb(t, 6))
        c.trade(nb(t, 4), [answer, answer], pairs=pairs)

    def swish(t, side):                                             # low swipe one way, answered back the other way
        for k, a in ((0, -60 * side), (4, 60 * side)):
            q = nb(t, k)
            move(ALL, q, nb(q, 3), PAR(a, 66), PAR(-a, 66), asym=swipe, settle=0)
            dim(q, nb(q, 3), 100, 10)
            c.tag("low whip", q, nb(q, 3))

    p = c.grid(v0, 5, beats=8)
    drop(p[0], V(15, 12), V(50, 72), X(45, 60))
    swish(p[1], 1)
    drop(p[2], X(15, 12), X(50, 72), V(55, 65), (c.LEFT, c.RIGHT))
    e, _ = c.relay(p[3], PAR(-50, 68), PAR(50, 68), n=3, beats=2, groups=(c.ODD, c.EVEN))  # odds go, evens follow
    c.tag("left/right relay", p[3], e)
    c.pulse(p[3], e, low=30)
    drop(p[4], FAN(15, 12), FAN(60, 72), X(45, 60), (c.ODD, c.EVEN))
    swish(p[5], 1)
    w = snap(68600)                                                 # pre-chorus: left and right take turns, then double
    e, _ = c.relay(w, V(55, 25), V(25, 72), n=4, beats=2)
    e, _ = c.relay(e, V(55, 25), V(25, 72), n=8, beats=1)
    c.pulse(w, e, low=30)
    c.tag("left/right relay", w, e)
    verse_end = e

    # ---- horn break 1: the peak
    b = e
    t = c.sweep(b, [V(55, 25), c.MEET(72)])                         # gather, then open wide over the street
    t = c.sweep(t, [c.MEET(72), FAN(65, 68), V(45, 73)])
    c.tag("gather and burst", b, t)
    t, P = c.slam(t, V(45, 73), V(20, 10), V(45, 73), 6)            # slams, one per beat
    c.tag("tilt slams", nb(t, -6), t)
    c.pulse(b, t, low=20)
    t = c.trade(t, [V(45, 73), V(20, 60), X(60, 60), V(45, 73)])
    t = c.trade(t, [V(45, 73), V(45, 73), V(60, 65), V(60, 65)], pairs=(c.LEFT, c.RIGHT))
    c.tag("traded hits", nb(t, -8), nb(t, -4))
    c.tag("left/right answer", nb(t, -4), t)
    r = nb(t, 1)                                                    # a leaning fan whips low across and back
    end = c.sweep(r, [c.LEAN(-50, 20, 68), c.LEAN(50, -20, 68), c.LEAN(-50, 20, 68)], beats=4, asym=swipe)
    c.pulse(r, end, low=40)
    c.tag("leaning whip", r, end)
    t = c.chase(nb(end, 1), (0, 1, 2, 3, 3, 2, 1, 0) * 2, FAN(60, 68))
    c.trade(t, [FAN(60, 68), FAN(60, 68), X(60, 60), X(40, 70)])
    c.tag("chase", nb(t, -8), t)
    c.tag("traded hits", t, nb(t, 4))
    for k, P1 in enumerate((FAN(60, 72), X(50, 70), FAN(60, 72), X(60, 72))):  # blackout, then a burst per horn stab
        q = nb(99600, 2 * k)
        move(ALL, q, bt(q, 1.25), FAN(10, 10) if k % 2 == 0 else X(10, 10), P1, settle=0)
        dim(q, bt(q, 1.25), 100, 20)
        c.tag("blackout bursts", q, bt(q, 1.25))

    # ---- hook x3
    def bloom(t, P0, P1):                                           # burst open, then every beam through the middle
        t = snap(t)
        c.sweep(t, [P0, P1], beats=3)
        e1 = c.sweep(nb(t, 3), [P1, c.MIRROR(P1)], beats=4)
        c.pulse(t, e1, low=30)
        c.tag("drop to the street", t, nb(t, 3))
        c.tag("fan through itself", nb(t, 3), e1)

    bloom(104400, UP(), FAN(60, 70))
    bloom(108500, UP(), X(60, 70))
    t = snap(112600)                                                # gather and burst
    c.pulse(t, c.sweep(t, [V(55, 20), c.MEET(72), FAN(65, 68)], beats=3), low=40)
    c.tag("gather and burst", t, nb(t, 6))

    # ---- verses 2 and 3: same choreography (beat-relative copy)
    c.repeat(v0, verse_end, 116700)
    c.repeat(v0, verse_end, 157900)

    # ---- horn break 2
    b = snap(150100)
    t = c.sweep(b, [V(55, 25), c.MEET(72), V(45, 73)])
    c.tag("gather and burst", b, t)
    t, _ = c.slam(t, V(45, 73), V(20, 10), V(45, 73), 4)
    end = c.ripple(t, [V(45, 73), V(60, 20)], beats=2, delay=1, order=(0, 3, 1, 2))
    c.pulse(b, end, low=20)
    c.tag("tilt slams", nb(b, 4), nb(b, 8))
    c.tag("ripple drop", nb(b, 8), end)

    # ---- horn break 3: whips low side to side, traded hits, one dark beat
    t = snap(191200)
    e = c.sweep(t, [PAR(-60, 68), PAR(60, 68)] * 2 + [PAR(-60, 68)], beats=2, asym=swipe)
    c.pulse(t, e, low=20)
    c.trade(nb(e, 1), [V(60, 68), V(20, 55), X(60, 65)])
    c.tag("low whip", t, e)
    c.tag("traded hits", nb(e, 1), nb(e, 4))

    # ---- final hook x4
    h = snap(198400)
    t = c.sweep(h, [FAN(65, 68), c.MEET(72), FAN(65, 68), c.MEET(72)], beats=2)
    t, P = c.relay(t, c.MEET(72), V(60, 62), n=8, beats=1)          # left and right throw their beams wide in turn
    c.tag("gather and burst", h, nb(h, 6))
    c.tag("left/right relay", nb(h, 6), t)
    t = c.sweep(t, [P, X(45, 73)], beats=2)
    c.tag("sweep across", nb(t, -2), t)
    t, P = c.slam(t, X(45, 73), X(20, 10), X(45, 73), 4)
    c.pulse(h, t, low=15)
    c.trade(t, [P] * 7, step=0.5)
    c.tag("tilt slams", nb(t, -4), t)
    c.tag("traded hits", t, nb(t, 4))
    e0 = nb(t, 4)
    e1 = c.end - 200
    move(ALL, e0, e1, P, UP())
    dim(e0, e1)
    c.tag("full-on rise", e0, e1)
