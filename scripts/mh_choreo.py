"""Moving-head choreography: compile a per-song spec into gap-free group Moving Head effects.

Claude writes a short spec per song (scripts/mh_specs/<song>.py, function build(c)) with the move
vocabulary below; this tool turns it into effects on the rig's MH group, plus dimmer On effects and one
shutter On, checks them, and sends them live to xLights as one undo step. The user saves.

    python scripts/mh_choreo.py inspect [--rig 2026-4head]          # snapshot + song map (bars, phrases, dimmer)
    python scripts/mh_choreo.py build  scripts/mh_specs/SONG.py     # compile + checks -> plan JSON
    python scripts/mh_choreo.py apply  scripts/mh_specs/SONG.py     # build, then edit session -> editEffects
    python scripts/mh_choreo.py apply  scripts/mh_specs/SONG.py --only "chorus 1"   # just that section (or 60.5-74.2)
    python scripts/mh_choreo.py verify scripts/mh_specs/SONG.py     # render, read head DMX at every effect edge
    python scripts/mh_choreo.py undo                                # undo this tool's last edit step(s)

How a spec turns into effects (see .claude/skills/mh-choreography/SKILL.md for the design rules):
- c.move(heads, a, b, P0, P1) records lit keyframes per head: a linear move from pose P0 at a to P1 at b.
- Between lit moves a head repositions while dark, arriving c.lead ms before its next move.
- Effects are cut at the union of every head's keyframe times, so each effect is one linear Ramp or a hold for every
  head and each effect starts exactly where the previous one ended. The effects cover 0..end with no gap (a gap sends
  the heads home), and nothing is shorter than one frame.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from glob import escape as glob_escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mh_looks  # noqa: E402

URL = "http://127.0.0.1:49913/xlDoAutomation"
CACHE = Path.home() / ".cache" / "xlights-mcp" / "mh_choreo"
WHITE = {"C_BUTTON_Palette1": "#FFFFFF", "C_CHECKBOX_Palette1": "1"}

# Rig profiles. Heads are listed left to right as seen from the street; negative pan = left.
RIGS = {
    "2026-4head": {
        "group": "GRP - ALL MOVING HEADS",
        "heads": ["MH1", "MH2", "MH3", "MH4"],
        "dimmer": "MH Dimmer",                       # model-level On = all heads
        "dimmer_strand": "MH Dimmer/Strand 1",       # strand-level effects also light all heads
        "dimmer_node": "MH Dimmer/Strand 1/Node {n}",  # one head
        "shutter": "MH Shutter",
        "helper_rows": ["MH Pan", "MH Tilt", "MH Color"],  # DMX effects here override group effects
        "pan_nodes": (9, 10),   # getModelPixels indexes (0-based) of pan coarse/fine on each head
        "tilt_nodes": (11, 12),
        "pan_range": 540.0,
        "tilt_limits": (-1.0, 90.0),
    },
}


# ----------------------------------------------------------------------------- automation
def cmd(d: dict, timeout: float = 900) -> dict:
    req = urllib.request.Request(URL, data=json.dumps(d).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            out = json.loads(body)
        except ValueError:
            out = {"msg": body[:400]}
        out.setdefault("worked", False)
        out["http"] = e.code
        return out


def song_name(snap: dict) -> str:
    """The sequence's name; a sequence that was never saved only has its show folder, so use its audio file."""
    p = Path(snap["seq"])
    return p.stem if p.suffix.lower() == ".xsq" or not snap.get("media") else Path(snap["media"]).stem


def _seq_key(path: str) -> str:
    return Path(path).stem + "-" + hashlib.sha1(path.encode()).hexdigest()[:8]


def edit(d: dict, seq_path: str) -> dict:
    """A command inside the edit session; asks for a new session once if the cached one has ended."""
    r = cmd(dict(d, session=session(seq_path)))
    if not r.get("worked", True) and "session" in str(r.get("msg", "")).lower():
        (CACHE / "session.json").unlink(missing_ok=True)
        r = cmd(dict(d, session=session(seq_path)))
    return r


def session(seq_path: str) -> str:
    """An approved edit session for the open sequence (asks the user in xLights the first time)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / "session.json"
    if f.exists():
        s = json.loads(f.read_text())
        if s.get("seq") == seq_path:
            return s["session"]
    r = cmd({"cmd": "requestEditSession", "client": "Claude MH choreography"})
    req = r.get("request") or r.get("id")
    if not req:
        sys.exit(f"requestEditSession failed: {r}")
    print("Approve the edit session in xLights ...", flush=True)
    for _ in range(300):
        g = cmd({"cmd": "getEditSession", "request": req})
        if g.get("status") == "approved" and g.get("session"):
            f.write_text(json.dumps({"seq": seq_path, "session": g["session"]}))
            return g["session"]
        if g.get("status") in ("denied", "rejected", "expired"):
            sys.exit(f"edit session {g.get('status')}")
        time.sleep(1)
    sys.exit("edit session not approved within 5 minutes")


# ----------------------------------------------------------------------------- snapshot of the open sequence
def load_snapshot(rig: dict) -> dict:
    o = cmd({"cmd": "getOpenSequence"})
    if not o.get("fullseq"):
        sys.exit("No sequence open in xLights.")
    tracks = {}
    for t in cmd({"cmd": "getTimingTracks"}).get("tracks", []):
        m = cmd({"cmd": "getTimingMarks", "track": t["name"]})
        tracks[t["name"]] = {"lyrics": t.get("lyrics", False),
                             "layers": [[(x["start"], x["end"], x.get("label", "")) for x in lay]
                                        for lay in m.get("layers", [])]}
    rows = [rig["group"], rig["dimmer"], rig["shutter"], *rig["helper_rows"]]
    effs = cmd({"cmd": "findEffects", "rows": rows, "limit": 20000, "includeSubRows": True,
                "includeNodes": True}).get("effects", [])
    for e in effs:  # settings too, so that effects changed by hand can be told from this tool's
        g = cmd({"cmd": "getEffect", "uid": e["uid"]}).get("effect") or {}
        if g.get("settings") is None:  # without them a hand edit would go unnoticed
            sys.exit(f"Could not read the settings of the effect at {e['start']} on {e['row']}.")
        e["settings"], e["off"] = g["settings"], g.get("renderDisabled", False)
    snap = {"seq": o["fullseq"], "end": o["len"], "frame": o.get("framems", 25), "media": o.get("media"),
            "tracks": tracks, "group": rig["group"],
            "effects": [{k: e[k] for k in ("row", "name", "start", "end", "uid", "layer", "settings", "off")} for e in effs]}
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / f"{_seq_key(o['fullseq'])}.snapshot.json").write_text(json.dumps(snap))
    return snap


def snapshot_from_xsq(path: str, rig: dict) -> dict:
    """The same snapshot from a saved .xsq (offline planning; the live sequence may have unsaved changes)."""
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    end = int(round(float(root.findtext("head/sequenceDuration") or 0) * 1000))
    frame = int(root.findtext("head/sequenceTiming", "25 ms").split()[0])
    tracks, effs = {}, []
    rows = {rig["group"], rig["dimmer"], rig["shutter"], *rig["helper_rows"]}
    disp = {e.get("name"): e for e in root.find("DisplayElements")} if root.find("DisplayElements") is not None else {}
    for el in root.find("ElementEffects"):
        name = el.get("name")
        if el.get("type") == "timing":
            layers = [[(int(x.get("startTime")), int(x.get("endTime")), x.get("label") or "") for x in lay]
                      for lay in el.findall("EffectLayer")]
            # a lyric track has phrase/word/phoneme layers
            tracks[name] = {"lyrics": len(layers) >= 3, "layers": layers}
            continue
        if name not in rows:
            continue

        def add(row, parent):
            for li, lay in enumerate(parent.findall("EffectLayer")):
                for x in lay.findall("Effect"):
                    effs.append({"row": row, "name": x.get("name"), "start": int(x.get("startTime")),
                                 "end": int(x.get("endTime")), "uid": "", "layer": li})
        add(name, el)
        for st in el.findall("Strand"):
            sname = f"{name}/Strand {int(st.get('index', 0)) + 1}"
            for x in st.findall("Effect"):
                effs.append({"row": sname, "name": x.get("name"), "start": int(x.get("startTime")),
                             "end": int(x.get("endTime")), "uid": "", "layer": 0})
            add(sname, st)
            for nd in st.findall("Node"):
                nname = f"{sname}/Node {int(nd.get('index', 0)) + 1}"
                for x in nd.findall("Effect"):
                    effs.append({"row": nname, "name": x.get("name"), "start": int(x.get("startTime")),
                                 "end": int(x.get("endTime")), "uid": "", "layer": 0})
    _ = disp
    return {"seq": str(Path(path)), "end": end, "frame": frame, "media": root.findtext("head/mediaFile"),
            "tracks": tracks, "group": rig["group"], "effects": effs}


# ----------------------------------------------------------------------------- what this tool applied before
def _key(e) -> tuple:
    return e["row"], e["start"], e["end"]


def _norm(kv: dict) -> dict:
    """Settings as xLights reports them: it leaves zero parameters out of a value curve."""
    return {k: re.sub(r"P\d=-?0\.00\|", "", str(v)) for k, v in (kv or {}).items()}


def is_link(e) -> bool:
    return (e.get("settings") or {}).get("E_CHECKBOX_MHLinkToNext") == "1"


def same(live: dict, rec: dict) -> bool:
    """Is a live effect still what this tool applied? xLights itself moves a linked effect's pose, so that is ignored."""
    if "settings" not in live:  # snapshot from a file: timing only
        return True
    if live.get("off") or live["name"] != rec["name"]:
        return False
    return (is_link(live) and is_link(rec)) or _norm(live["settings"]) == _norm(rec["settings"])


def find_record(snap: dict) -> dict:
    """The apply record that best matches the open sequence: {"effects": [...], "kept": [keys]}, or {} if none does.
    Matching by content, not by file name, keeps working after a rename, a save as a new version, an undo, or closing
    without saving."""
    live = {_key(e): e for e in snap["effects"]}
    best = (0.5, "", {})
    for f in (CACHE / "records").glob("*.json"):
        r = json.loads(f.read_text())
        hit = [e for e in r["effects"] if _key(e) in live]
        score = (len(hit) + sum(same(live[_key(e)], e) for e in hit)) / (2 * len(r["effects"]) or 1)
        best = max(best, (score, r["time"], r), key=lambda x: x[:2])
    return best[2]


def save_record(snap: dict, effects: list, kept: list, spec: str):
    d = CACHE / "records"
    d.mkdir(parents=True, exist_ok=True)
    now = time.time()
    keep = ("row", "start", "end", "name", "settings")
    (d / f"{_seq_key(snap['seq'])}.{now:.0f}.json").write_text(json.dumps(
        {"seq": snap["seq"], "time": f"{now:.0f}", "spec": spec, "kept": [list(k) for k in kept],
         "effects": [{k: e[k] for k in keep} for e in effects]}))
    for old in sorted(d.glob(f"{glob_escape(_seq_key(snap['seq']))}.*.json"))[:-20]:
        old.unlink()


def owned(snap: dict) -> set:
    """(row, start, end) of the dimmer effects this tool added (replaced on the next apply)."""
    return {_key(e) for e in find_record(snap).get("effects", []) if e["row"] != snap.get("group")}


def hand_edits(snap: dict, rig: dict, rec: dict) -> list:
    """(start, end, row, what) of every head/dimmer effect that differs from what this tool applied."""
    mine = {_key(e): e for e in rec.get("effects", [])}
    kept = {tuple(k) for k in rec.get("kept", [])}
    out, seen = [], set()
    for e in snap["effects"]:
        k = _key(e)
        seen.add(k)
        if e["row"] != rig["group"] and (not e["row"].startswith(rig["dimmer"]) or not rec):
            continue
        if k in mine:
            if not same(e, mine[k]):
                out.append((e["start"], e["end"], e["row"], "switched off" if e.get("off") else "changed"))
        elif k not in kept:
            out.append((e["start"], e["end"], e["row"], "added or moved"))
    out += [(e["start"], e["end"], e["row"], "deleted or moved") for k, e in mine.items() if k not in seen]
    return sorted(out)


# ----------------------------------------------------------------------------- choreography model
Pose = tuple  # one (pan, tilt) or None per head


@dataclass
class Choreo:
    rig: dict
    data: dict  # snapshot of the open sequence (load_snapshot)
    lead: int = 400               # dark repositioning arrives this long before the next lit move
    settle: int = 400             # lit moves longer than settle+300 ms arrive this early and hold
    max_lit_speed: float = 180.0  # motor deg/s warning threshold while lit
    max_dark_speed: float = 320.0  # motor deg/s warning threshold for repositioning in the dark
    merge_tol: float = 4.0        # deg a merged value curve may stray from the design while a head is lit
    merge_max: int = 10_000       # longest merged effect, ms (a phrase or two); 0 = one effect per keyframe
    merged: list = field(default_factory=list)
    beats_track: str = "Beats"
    sections: list = field(default_factory=list)  # (start, end, name, is a peak), from the spec's SECTIONS
    kf: dict = field(default_factory=dict)
    moves: dict = field(default_factory=dict)
    new_dim: list = field(default_factory=list)
    asym: list = field(default_factory=list)
    log: list = field(default_factory=list)  # (head, a, b, P0, P1) as given to move(), for repeat()
    notes: list = field(default_factory=list)
    tags: list = field(default_factory=list)  # (start, end, look name)
    grouped: list = field(default_factory=list)  # (start, end) of looks played on some heads only
    spec: str = ""  # file name of the song's spec
    smooth: list = field(default_factory=list)  # (start, end, a (pan, tilt) curve pair per head, heads), from curves()
    focus: tuple = ()  # the heads look(heads=...) is playing on; empty = all

    def __post_init__(self):
        n = len(self.rig["heads"])
        self.N = n
        self.ALL = tuple(range(n))
        self.LEFT, self.RIGHT = tuple(range(n // 2)), tuple(range(n - n // 2, n))
        self.OUT = (0, n - 1)
        self.INN = tuple(range(1, n - 1)) or self.ALL  # two heads have no center
        self.ENDS, self.CENTERS = self.OUT, self.INN
        self.ODD, self.EVEN = tuple(range(0, n, 2)), tuple(range(1, n, 2))  # H1,H3.. / H2,H4..
        self.kf = {h: [] for h in self.ALL}
        self.log = []
        self.moves = {h: [] for h in self.ALL}
        self.end = self.data["end"]
        self.frame = self.data["frame"]
        tr = self.data["tracks"].get(self.beats_track)
        if not tr:
            raise SystemExit(f"No '{self.beats_track}' timing track; set c.beats_track or add one.")
        self.beat_marks = [(s, lab) for s, _, lab in tr["layers"][0]]
        self.beats = [s for s, _ in self.beat_marks]
        own = owned(self.data)
        self.existing_dim = {h: [] for h in self.ALL}  # (start, end, row) lit intervals kept from the sequence
        r = self.rig
        for e in self.data["effects"]:
            if (e["row"], e["start"], e["end"]) in own:
                continue
            if e["row"] in (r["dimmer"], r["dimmer_strand"]):
                for h in self.ALL:
                    self.existing_dim[h].append((e["start"], e["end"], e["row"]))
            else:
                for h in self.ALL:
                    if e["row"] == r["dimmer_node"].format(n=h + 1):
                        self.existing_dim[h].append((e["start"], e["end"], e["row"]))
        for h in self.ALL:
            self.existing_dim[h].sort()

    # ---- time helpers (ms)
    def snap(self, t: float) -> int:
        """Nearest beat."""
        i = bisect.bisect_left(self.beats, t)
        c = [self.beats[j] for j in (i - 1, i) if 0 <= j < len(self.beats)]
        return min(c, key=lambda b: abs(b - t))

    def nb(self, t: float, n: int) -> int:
        """n beats after the beat nearest t (n may be negative)."""
        i = self.beats.index(self.snap(t))
        return self.beats[max(0, min(i + n, len(self.beats) - 1))]

    def grid(self, t0: float, steps: int, beats: int = 4) -> list[int]:
        """[t0, t0+beats, ...] on the Beats marks: steps+1 times."""
        a = self.snap(t0)
        return [a] + [self.nb(a, beats * k) for k in range(1, steps + 1)]

    def downbeat(self, t: float) -> int:
        """The bar start (Beats label '1') at or before the beat nearest t."""
        i = self.beats.index(self.snap(t))
        while i > 0 and self.beat_marks[i][1] != "1":
            i -= 1
        return self.beats[i]

    # ---- poses (pan, tilt) per head, left to right
    def PAR(self, p, t):
        """All heads parallel."""
        return tuple((p, t) for _ in self.ALL)

    def UP(self):
        return self.PAR(0, 0)

    def V(self, a, t):
        """Left half pans left (-a), right half right (+a): an open V."""
        return tuple(((-a if h < self.N / 2 else a) if h != (self.N - 1) / 2 else 0, t) for h in self.ALL)

    def X(self, a, t):
        """Crossed: left half pans right, right half left (beams cross over the middle)."""
        return tuple((-p, ti) for p, ti in self.V(a, t))

    def FAN(self, a, t):
        """Even spread from -a (H1) to +a (last head)."""
        return tuple((-a + 2 * a * h / (self.N - 1), t) for h in self.ALL)

    def WAVE(self, a, t_odd, t_even):
        """Fan at spread a with odd heads (H1, H3..) at t_odd and even heads at t_even."""
        return tuple((p, t_odd if h % 2 == 0 else t_even) for h, (p, _) in enumerate(self.FAN(a, 0)))

    def MIRROR(self, pose):
        """Swap left/right (pan negated)."""
        return tuple(None if x is None else (-x[0], x[1]) for x in pose)

    def only(self, heads, pose):
        """Keep the given heads of a pose, None for the rest."""
        return tuple(pose[h] if h in heads else None for h in self.ALL)

    def mix(self, a_heads, pose_a, pose_b):
        return tuple(pose_a[h] if h in a_heads else pose_b[h] for h in self.ALL)

    # ---- choreography
    def move(self, heads, a, b, P0, P1=None, asym=None, settle=None):
        """Lit move for `heads` from pose P0 at a to P1 at b (P1 None = hold P0). Linear; a move longer than
        settle+300 ms arrives `settle` ms early and holds. asym="why" silences the mirror warning (chases, waves).
        settle overrides the spec's SETTLE for this move (0 = travel all the way, for sweeps that chain)."""
        settle = self.settle if settle is None else settle
        P1 = P0 if P1 is None else P1
        a, b = self._f(a), self._f(b)
        assert b > a, ("move must have positive length", a, b)
        if asym:
            self.asym.append((a, b, asym))
        for h in heads:
            if self.focus and h not in self.focus:
                continue
            if P0[h] is None or P1[h] is None:
                raise ValueError(f"pose has no value for head {h + 1} at {a}")
            k0, k1 = (a, *map(float, P0[h])), (b, *map(float, P1[h]))
            if settle and b - a > settle + 300 and k0[1:] != k1[1:]:
                k1 = (self._f(b - settle), *k1[1:])
                self.kf[h] += [k0, k1, k1, (b, *k1[1:])]
            else:
                self.kf[h] += [k0, k1]
            self.moves[h].append((a, b))
            self.log.append((h, a, b, tuple(P0[h]), tuple(P1[h]), settle))

    def chain(self, heads, times, poses, asym=None, settle=None):
        """Moves through poses[0] -> poses[1] -> ... at times[0], times[1], ...; len(times) == len(poses)."""
        assert len(times) == len(poses), "chain needs one pose per time"
        for k in range(len(times) - 1):
            self.move(heads, times[k], times[k + 1], poses[k], poses[k + 1], asym=asym, settle=settle)

    # ---- named looks (scripts/mh_looks.py)
    def look(self, name, t, P=None, heads=None, **kw):
        """Play a look from the library at the beat nearest t. Returns (end time, pose it ends on).
        heads: only these heads (c.LEFT, c.RIGHT, c.ODD, c.EVEN, c.ENDS, c.CENTERS, or any tuple); the others stay dark
        or play another look at the same time."""
        name = mh_looks.match(name)
        t = self.snap(t)
        self.focus = tuple(heads or ())
        try:
            e, pose = mh_looks.LOOKS[name][0](self, t, P, **kw)
        finally:
            self.focus = ()
        if heads and set(heads) != set(self.ALL):
            self.grouped.append((t, e))
        if heads and {self.N - 1 - h for h in heads} != set(heads):  # one side, odds, evens: not meant to mirror
            self.symmetric_ok(t, e, "some heads only")
        self.tags.append((t, e, name))
        return e, pose

    def tag(self, name, a, b):
        """Name the look that hand-written moves in a..b make, so it can be rated and counted."""
        self.tags.append((self._f(a), self._f(b), mh_looks.match(name)))

    # ---- energetic moves (docs/mh-style-guide.md)
    def bt(self, t, n):
        """n beats after the beat nearest t; n may be fractional."""
        i = math.floor(n)
        a = self.nb(t, i)
        return a if n == i else self._f(a + (self.nb(a, 1) - a) * (n - i))

    def sweep(self, t0, poses, beats=2, heads=None, asym=None):
        """Continuous travel through poses, `beats` each, no holds. Returns the end time."""
        t = [self.bt(t0, k * beats) for k in range(len(poses))]
        self.chain(self.ALL if heads is None else heads, t, poses, asym=asym, settle=0)
        return t[-1]

    def curves(self, t0, beats, pairs, asym="curves"):
        """A move given as value curves: one (pan, tilt) pair per head, each a (kind, params) curve; see curve().
        xLights gets those very curves, in one effect. Returns (end time, end pose). Light it with pulse or dim."""
        import numpy as np
        a = self.snap(t0)
        e = self._f(self.nb(a, beats))
        n = 24 * max(1, round((e - a) / 1750))
        t = [self._f(a + (e - a) * k / n) for k in range(n + 1)]
        u = np.array([(x - a) / (e - a) for x in t])
        v = [[curve(*q, u) for q in pair] for pair in pairs]
        poses = [tuple((float(p[k]), float(ti[k])) for p, ti in v) for k in range(n + 1)]
        self.chain(self.ALL, t, poses, asym=asym, settle=0)
        self.smooth.append((a, e, tuple(pairs), self.focus or self.ALL))
        return e, poses[-1]

    def slam(self, t0, start, high, low, n, beats=1):
        """Tilt slams: from pose `start` to high, low, high ... n moves of `beats` each. Returns (end time, end pose)."""
        poses = [start] + [high if k % 2 == 0 else low for k in range(n)]
        return self.sweep(t0, poses, beats), poses[-1]

    def ripple(self, t0, poses, beats=3, delay=0.5, order=None):
        """The same travel head after head, each `delay` beats behind the last; heads wait and finish still.
        Returns the last head's end time."""
        order = self.ALL if order is None else tuple(order)
        end = self.bt(t0, (len(order) - 1) * delay + (len(poses) - 1) * beats)
        for k, h in enumerate(order):
            t = [self.bt(t0, k * delay + j * beats) for j in range(len(poses))]
            if t[0] > self._f(t0):
                self.move((h,), t0, t[0], poses[0], asym="ripple")
            self.chain((h,), t, poses, asym="ripple", settle=0)
            if end > t[-1]:
                self.move((h,), t[-1], end, poses[-1], asym="ripple")
        return end

    def LEAN(self, p, a, t):
        """An even fan (-a..a) turned to pan p. Sweeping LEAN(-50, 20, t) to LEAN(50, -20, t) whips like a ripple
        but is one effect (Pan and PanOffset curves)."""
        return tuple((x + p, y) for x, y in self.FAN(a, t))

    def MEET(self, t):
        """Every beam straight ahead, on one line of the street."""
        return self.PAR(0, t)

    def relay(self, t0, P, Q, n=4, beats=1, groups=None):
        """Two fixture groups take turns: one travels P -> Q while the other holds still, then the other follows; the
        next two turns bring them back. groups default (c.LEFT, c.RIGHT). Returns (end time, end pose)."""
        groups = groups or (self.LEFT, self.RIGHT)
        poses = [P]
        for k in range(n):
            poses.append(self.mix(groups[k % 2], Q if k // 2 % 2 == 0 else P, poses[-1]))
        return self.sweep(t0, poses, beats, asym="groups take turns"), poses[-1]

    def pulse(self, a, b, beats=1, top=100, low=40, heads=None):
        """Dimmer pulsing on the beat from a to b: On fades top -> low every `beats`."""
        t, b = self.snap(a), self._f(b)
        while t < b:
            n = min(self.bt(t, beats), b)
            if n <= t:
                break
            self.dim(t, n, top, low, heads)
            t = n

    def hits(self, t0, poses, beats=2, lit=0.6):
        """Still snap hits: hold each pose for `lit` of its span with a stab 100 -> 0, swap while dark."""
        t = self.snap(t0)
        for P in poses:
            n = self.nb(t, beats)
            on = self._f(t + (n - t) * lit)
            self.move(self.ALL, t, on, P)
            self.dim(t, on, 100, 0)
            t = n
        return t

    def trade(self, t0, poses, step=1.0, lit=0.85, pairs=None):
        """Outer pair, inner pair, outer ... one hit per `step` beats; the resting pair moves in the dark.
        pairs=(c.LEFT, c.RIGHT) or (c.ODD, c.EVEN) trades between those instead."""
        A, B = pairs or (self.OUT, self.INN)
        for k, P in enumerate(poses):
            a, b = self.bt(t0, k * step), self.bt(t0, (k + 1) * step)
            hs = A if k % 2 == 0 else B
            on = self._f(a + (b - a) * lit)
            self.move(hs, a, on, P, asym="trade" if pairs else None)
            self.dim(a, on, 100, 0, heads=hs)
        return self.bt(t0, len(poses) * step)

    def chase(self, t0, order, P, step=0.5):
        """One head per `step` beats along a still pose."""
        for k, h in enumerate(order):
            a, b = self.bt(t0, k * step), self.bt(t0, (k + 1) * step)
            self.move((h,), a, b, P, asym="chase")
            self.dim(a, b, 100, 0, heads=(h,))
        return self.bt(t0, len(order) * step)

    def dim(self, a, b, s=100, e=100, heads=None):
        """Light heads (default all) from a to b with an On effect fading s -> e."""
        heads = tuple(h for h in (self.ALL if heads is None else heads) if not self.focus or h in self.focus)
        if not heads:
            return
        a, b = self._f(a), self._f(b)
        for h in heads:
            for x, y, row in self.existing_dim[h]:
                if a < y and b > x:
                    raise ValueError(f"dim {a}-{b} on head {h + 1} overlaps existing {row} {x}-{y}")
            for d in self.new_dim:
                if h in d[4] and a < d[1] and b > d[0]:
                    raise ValueError(f"dim {a}-{b} on head {h + 1} overlaps new dim {d[:2]}")
        self.new_dim.append((a, b, s, e, heads))

    def lit_from_sequence(self, heads=None):
        """Existing dimmer intervals for one head (default head 1): to choreograph moves on existing flashes."""
        return [(x, y) for x, y, _ in self.existing_dim[0 if heads is None else heads]]

    def repeat(self, src_a, src_b, dst_a, heads=None):
        """Copy the moves and new dimmer effects in [src_a, src_b) to start at dst_a (snapped to the beat grid)."""
        heads = self.ALL if heads is None else heads
        ia = self.beats.index(self.snap(src_a))
        ib = self.beats.index(self.snap(dst_a))

        def shift(t):  # beat-relative shift so tempo drift is followed
            j = bisect.bisect_right(self.beats, t) - 1
            off = t - self.beats[j]
            k = min(len(self.beats) - 1, j - ia + ib)
            return self.beats[k] + off

        for h, t0, t1, P0, P1, settle in list(self.log):
            if h in heads and src_a <= t0 < src_b:
                asym = next((w for x, y, w in self.asym if x <= t0 and t1 <= y), None)
                self.move((h,), shift(t0), shift(t1), self._pose1(h, *P0), self._pose1(h, *P1), asym=asym,
                          settle=settle)
        for a, b, s, e, hs in list(self.new_dim):
            if src_a <= a < src_b:
                self.dim(shift(a), shift(b), s, e, hs)
        if set(heads) == set(self.ALL):
            self.smooth += [(shift(a), shift(b), p, hs) for a, b, p, hs in list(self.smooth) if src_a <= a and b <= src_b]
        self.grouped += [(shift(a), shift(b)) for a, b in list(self.grouped) if src_a <= a < src_b]
        self.tags += [(shift(a), shift(b), n) for a, b, n in list(self.tags) if src_a <= a < src_b]

    def symmetric_ok(self, a, b, why=""):
        """Silence the mirror-symmetry warning for [a, b) (e.g. a left-to-right chase)."""
        self.asym.append((self._f(a), self._f(b), why))

    def note(self, text):
        self.notes.append(text)

    def _pose1(self, h, p, t):
        return tuple((p, t) if k == h else None for k in self.ALL)

    def _f(self, t):
        return int(round(t / self.frame) * self.frame)

    # ---- lit intervals
    def lit_ivs(self, h):
        iv = [(x, y) for x, y, _ in self.existing_dim[h]]
        iv += [(d[0], d[1]) for d in self.new_dim if h in d[4]]
        return sorted(iv)

    def lit(self, h, a, b):
        """Lit for at least a frame of [a, b) (or all of a shorter span): ignores frame-rounding slivers."""
        need = min(self.frame, b - a)
        return any(min(y, b) - max(x, a) >= need for x, y in self.lit_ivs(h))


# ----------------------------------------------------------------------------- compiler
def tracks(c: Choreo) -> dict:
    """Per-head keyframe tracks with dark repositioning; raises on overlapping lit moves."""
    out = {}
    for h in c.ALL:
        mv = sorted(c.moves[h])
        for (a0, b0), (a1, b1) in zip(mv, mv[1:]):
            if a1 < b0:
                raise ValueError(f"head {h + 1}: moves overlap {a0}-{b0} and {a1}-{b1}")
        pairs = sorted(zip(c.kf[h][0::2], c.kf[h][1::2]))
        tr: list = []
        for (t0, p0, a0), (t1, p1, a1) in pairs:
            if tr:
                tp, pp, ap = tr[-1]
                if t0 == tp and (pp, ap) != (p0, a0):
                    raise ValueError(f"head {h + 1}: a move ends at {t0} in {pp, ap} and the next starts there in "
                                     f"{p0, a0}; start from the end pose or leave a dark gap")
                elif t0 > tp and (pp, ap) != (p0, a0):
                    # dark gap: hold, then reposition, arriving c.lead before the next move
                    if t0 - tp > c.lead + 300:
                        tr.append((c._f(t0 - c.lead), p0, a0))
                    tr.append((t0, p0, a0))
                elif t0 > tp:
                    tr.append((t0, p0, a0))
            else:
                tr.append((t0, p0, a0))
            tr.append((t1, p1, a1))
        if not tr:
            tr = [(0, 0.0, 0.0)]
        if tr[0][0] > 0:
            tr.insert(0, (0, tr[0][1], tr[0][2]))
        if tr[-1][0] < c.end:
            tr.append((c.end, tr[-1][1], tr[-1][2]))
        out[h] = tr
    return out


def pose_at(tr, t):
    ts = [x[0] for x in tr]
    i = bisect.bisect_right(ts, t) - 1
    if i >= len(tr) - 1:
        return tr[-1][1:]
    (t0, p0, a0), (t1, p1, a1) = tr[i], tr[i + 1]
    f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
    return (p0 + (p1 - p0) * f, a0 + (a1 - a0) * f)


def effects(c: Choreo, trs: dict) -> list:
    """(start, end, start poses, end poses) covering 0..end with no gaps; no effect shorter than a frame."""
    cuts = sorted({c._f(t) for h in c.ALL for t, _, _ in trs[h]} | {0, c.end})
    cuts = [t for t in cuts if 0 <= t <= c.end]
    if cuts[-1] != c.end:
        cuts.append(c.end)
    keep = [0]
    for t in cuts[1:]:
        if t - keep[-1] >= c.frame:
            keep.append(t)
    if len(keep) == 1:
        keep.append(c.end)
    keep[0], keep[-1] = 0, c.end
    eps = 0.001
    return [(a, b, [pose_at(trs[h], a) for h in c.ALL], [pose_at(trs[h], b - eps) for h in c.ALL])
            for a, b in zip(keep, keep[1:])]


LINK_DIMMER = "Dimmer: 0.0,0.0,1.0,0.0"  # what Link forces: off for the whole effect


# ---- merging: the fewest effects that still reproduce the design, with xLights' own value curves
def curve(kind, prm, u):
    """Value of an xLights value curve at u (array 0..1); see ValueCurve::RenderType."""
    import numpy as np
    if kind == "Flat":
        return np.full(len(u), prm[0])
    if kind == "Ramp":
        return prm[0] + (prm[1] - prm[0]) * u
    if kind == "Ramp Up/Down":
        return np.interp(u, [0, .5, 1], prm)
    if kind == "Sine":  # centre, size, cycles, phase in % of a cycle
        return prm[0] + prm[1] * np.sin(2 * np.pi * (u * prm[2] + prm[3] / 100))
    if kind == "Decaying Sine":  # the same, dying out
        return prm[0] + prm[1] * np.exp(-.2 * np.pi * u * prm[2]) * np.cos(2 * np.pi * (u * prm[2] + prm[3] / 100))
    n = int(prm[2])  # Saw Tooth: P1 -> P2 -> P1, n times
    return prm[0] + (prm[1] - prm[0]) * (1 - np.abs(2 * ((u * n) % 1) - 1))


def _fit_sine(y, mask, ok):
    """The sine that follows y best where mask is set, tried at every quarter cycle up to 4, or None."""
    import numpy as np
    on = np.flatnonzero(mask)
    if len(y) < 8 or len(on) < 3:
        return None
    for q in range(1, 17):
        w = 2 * np.pi * q / 4 / (len(y) - 1) * on
        (mid, sn, cs), _, rank, _ = np.linalg.lstsq(np.stack([np.ones(len(on)), np.sin(w), np.cos(w)], 1), y[on], rcond=None)
        size = math.hypot(sn, cs)
        if rank < 3 or size > 90 or abs(mid) > 90:
            continue
        prm = (float(mid), size, q / 4, math.atan2(cs, sn) / (2 * math.pi) * 100 % 100)
        if ok("Sine", prm):
            return "Sine", prm
    return None


def _fit(y, y_end, mask, tol, turns, smooth=False):
    """Simplest curve through both end values that stays within tol (plus one frame of travel) where mask is set, or None."""
    import numpy as np
    n = len(y)
    u = np.linspace(0, 1, n) if n > 1 else np.zeros(1)
    if mask.any() and np.ptp(y[mask]) <= 0.1:  # still while lit; where it goes in the dark doesn't matter
        return "Flat", (float(y[mask][0]),)
    y0 = float(y[0])
    # beats are not perfectly even: allow the curve to run one frame early or late on top of tol
    d = np.abs(np.diff(y, prepend=y[0], append=y[-1]))
    slack = tol + 1.2 * np.maximum(d[:-1], d[1:])

    def turn(i):  # the turning value: a turn can fall a frame beside the even split
        w = y[max(0, i - 2):i + 3]
        return float(w[np.argmax(np.abs(w - y0))])
    ok = lambda k, prm: not mask.any() or bool((np.abs(curve(k, prm, u) - y) <= slack)[mask].all())
    if abs(y_end - y0) <= 0.05:
        if ok("Flat", (y0,)):
            return "Flat", (y0,)
    elif ok("Ramp", (y0, y_end)):
        return "Ramp", (y0, y_end)
    sine = _fit_sine(y, mask, ok) if smooth else None
    if sine:
        return sine
    for mid in (float(y[n // 2]), turn(n // 2)):
        prm = (y0, mid, y_end)
        if ok("Ramp Up/Down", prm):
            return "Ramp Up/Down", prm
    if abs(y_end - y0) <= 1.5:
        for k in range(2, turns // 2 + 2):
            prm = (y0, turn(round(n / (2 * k))), k)
            if ok("Saw Tooth", prm):
                return "Saw Tooth", prm
    return None


def _shared(curves, y):
    """The one curve that heads with these curves follow together (their mean), if it really follows y, else None."""
    import numpy as np
    if len({k for k, _ in curves}) != 1:
        return None
    kind, prm = curves[0][0], tuple(float(x) for x in np.mean([p for _, p in curves], 0))
    d = np.abs(np.diff(y, prepend=y[0], append=y[-1]))
    near = np.abs(curve(kind, prm, np.linspace(0, 1, len(y))) - y) <= 0.5 + 1.2 * np.maximum(d[:-1], d[1:])
    return (kind, prm) if near.all() else None


def merge(c: Choreo, trs: dict, effs: list) -> list:
    """Effects as (start, end, fit). fit = ("fan", pan, tilt, offset) for all heads, or ("sets", [(pan, tilt), ...])
    per head, each a (kind, params) curve, or ("link", [(pan, tilt), ...]): xLights' "Link end position to next Moving
    Head effect", which parks the heads dark at the next effect's start pose; only where every head is dark. Lit frames, and the lead before them, stay within c.merge_tol degrees."""
    import numpy as np
    F = c.frame
    n = -(-c.end // F)
    t = np.minimum(np.arange(n) * F, c.end - 0.001)
    P = np.array([[[v for v in pose_at(trs[h], x)] for x in t] for h in c.ALL])  # head, frame, (pan, tilt)
    M = np.zeros((c.N, n), bool)
    for h in c.ALL:
        ivs = sorted(c.lit_ivs(h))
        for x, y in ivs:
            M[h, max(0, x // F):-(-y // F)] = True
        for g0, g1 in zip([0] + [y for _, y in ivs], [x for x, _ in ivs]):
            if g1 - g0 < F or any(a <= g0 and g1 <= b for a, b in c.moves[h]):
                continue  # a dark moment inside a planned move
            P[h, -(-g0 // F):g1 // F] = P[h, g1 // F]  # dark: go straight to the next pose, as Link does
            M[h, max(-(-g0 // F), (g1 - c.lead) // F):g1 // F] = True
    dark = all_dark(c) if c.merge_max else []
    # a move given as curves needs no cuts inside, unless other heads do something else meanwhile
    whole = [(x, y) for x, y, _, hs in c.smooth
             if not any(a < y and b > x for h in c.ALL if h not in hs for a, b in c.moves[h])]
    cuts = sorted({t for t in {a for a, *_ in effs} | {effs[-1][1]} if not any(x < t < y for x, y in whole)}
                  | {t for iv in dark for t in iv})
    link_from = {}  # cut index -> first cut index of the all-dark stretch it lies in or ends
    for x, y in dark:
        i0 = cuts.index(x)
        for j in range(i0 + 1, cuts.index(y) + 1):
            link_from[j] = i0
    # a dark stretch where any head changes pose is always a linked effect of its own
    moving = [(cuts.index(x), cuts.index(y)) for x, y in dark if y < c.end and any(
        abs(u - v) > 1 for h in c.ALL for u, v in zip(pose_at(trs[h], x - 0.001), pose_at(trs[h], y)))]
    lit_t = np.flatnonzero(M.any(0)) * F
    ends = [[pose_at(trs[h], b - 0.001) if M[h, max(0, -(-b // F) - 1)] and c.lit(h, b - F, b)
             else tuple(P[h, max(0, -(-b // F) - 1)]) for h in c.ALL] for b in cuts]
    slot = np.arange(c.N) - (c.N - 1) / 2

    def fit(i, j):
        a, b = cuts[i], cuts[j]
        fa, fb = a // F, max(a // F + 1, -(-b // F))
        Y, m, E = P[:, fa:fb], M[:, fa:fb], np.array(ends[j])
        tol, turns = c.merge_tol, j - i
        smooth = any(x < b and y > a for x, y, *_ in c.smooth)
        given = next((v for v in c.smooth if v[:2] == (a, b)), None)
        sets = []
        for h in c.ALL:
            if given and h in given[3]:
                sets.append(tuple(given[2][h]))
                continue
            if not m[h].any():  # dark throughout: wait at the next lit pose
                k = fa + int(np.argmax(M[h, fa:])) if M[h, fa:].any() else fa
                sets.append(tuple(("Flat", (float(P[h, k, q]),)) for q in (0, 1)))
                continue
            q = [_fit(Y[h, :, k], float(E[h, k]), m[h], tol, turns, smooth) for k in (0, 1)]
            if None in q:
                sets = None
                break
            sets.append(tuple(q))
        if sets and all(x == sets[0] for x in sets):
            return ("sets", sets)
        # an even fan: one setting with a PanOffset (curve), easy to edit by hand
        base, off = Y[:, :, 0].mean(0), slot @ Y[:, :, 0] / (slot @ slot)
        any_ = m.any(0)
        if (np.abs(base + slot[:, None] * off - Y[:, :, 0]).max(0)[any_] < 0.5).all() and \
                (np.abs(Y[:, :, 1] - Y[0, :, 1]).max(0)[any_] < 0.5).all() and \
                np.ptp(E[:, 1]) < 0.5 and np.ptp(E[:, 0] - slot * (slot @ E[:, 0] / (slot @ slot))) < 0.5:
            own = given and len(given[3]) == c.N  # keep the curves the move was designed with
            q = (own and _shared([p for p, _ in given[2]], base) or _fit(base, float(E[:, 0].mean()), any_, tol, turns, smooth),
                 own and _shared([t for _, t in given[2]], Y[0, :, 1]) or _fit(Y[0, :, 1], float(E[0, 1]), any_, tol, turns, smooth),
                 _fit(off, float(slot @ E[:, 0] / (slot @ slot)), any_, tol / slot[-1], turns, smooth))
            if None not in q:
                return ("fan", *q)
        return ("sets", sets) if sets else None

    best = [(0.0, None, None)] + [None] * (len(cuts) - 1)
    for j in range(1, len(cuts)):
        if j in link_from and cuts[j] < c.end:
            i = link_from[j]
            pose = [tuple(map(float, P[h, cuts[j] // F])) for h in c.ALL]
            best[j] = (best[i][0] + 0.9, i, ("link", pose))
        for i in range(j - 1, -1, -1):
            if any(i < y and j > x for x, y in moving):
                if any(x <= i and j <= y for x, y in moving):
                    continue
                break
            if best[i] is None:
                continue
            if j - i > 1:
                lit = lit_t[np.searchsorted(lit_t, cuts[i]):np.searchsorted(lit_t, cuts[j])]
                if not c.merge_max or (len(lit) and lit[-1] - lit[0] > c.merge_max):
                    break
            f = fit(i, j)
            if f is None:
                if j - i > 1:
                    continue
                f = ("sets", [(("Ramp", (P[h, cuts[i] // F, 0], ends[j][h][0])), ("Ramp", (P[h, cuts[i] // F, 1], ends[j][h][1])))
                              for h in c.ALL])
            cost = best[i][0] + 1 + 0.02 * (len({str(x) for x in f[1]}) if f[0] == "sets" else 1)
            if best[j] is None or cost < best[j][0]:
                best[j] = (cost, i, f)
    out, j = [], len(cuts) - 1
    while j:
        _, i, f = best[j]
        out.append((cuts[i], cuts[j], f))
        j = i
    return out[::-1]


def all_dark(c: Choreo) -> list:
    """Stretches of 250 ms or more, on frame edges, in which no head is lit."""
    out, end = [], 0
    for x, y in sorted(iv for h in c.ALL for iv in c.lit_ivs(h)) + [(c.end, c.end)]:
        a, b = -(-end // c.frame) * c.frame, (x // c.frame * c.frame if x < c.end else c.end)
        if b - a >= 250:
            out.append((a, b))
        end = max(end, y)
    return out


def _tok(name, fit):
    kind, prm = fit
    if kind == "Flat" or (kind == "Ramp" and abs(prm[1] - prm[0]) <= 0.05):
        return f"{name}: {prm[0] + 0.0:.1f}"
    if kind == "Saw Tooth":
        v = [prm[0] * 10, prm[1] * 10, prm[2]]
    elif kind == "Sine":  # xLights: phase %, size, cycles, centre
        v = [prm[3], 20 * prm[1] - 1800, prm[2] * 10, 5 * prm[0]]
    elif kind == "Decaying Sine":
        v = [prm[3], prm[1] / 1.8, prm[2] * 10, 50 + prm[0] / 7.2]
    else:
        v = [x * 10 for x in prm]
    return (f"{name} VC: Active=TRUE|Id=ID_VALUECURVE_MH{name}|Type={kind}|Min=-1800.00|Max=1800.00|"
            + "".join(f"P{i + 1}={x:.2f}|" for i, x in enumerate(v)) + "RV=TRUE|")


def fitted_pose(c: Choreo, e, h, t):
    """Pose the merged effect gives head h at time t."""
    import numpy as np
    a, b, f = e
    u = np.array([min(1.0, (t - a) // c.frame / max(1, -(-(b - a) // c.frame) - 1))])
    if f[0] == "link":
        return f[1][h]
    if f[0] == "fan":
        pan, tilt, off = (float(curve(*x, u)[0]) for x in f[1:])
        return pan + (h - (c.N - 1) / 2) * off, tilt
    return tuple(float(curve(*x, u)[0]) for x in f[1][h])


def mh_settings(c: Choreo, e) -> dict:
    _, _, f = e
    flat0 = ("Flat", (0.0,))
    link = f[0] == "link"
    if link:
        f = ("sets", [(("Flat", (p,)), ("Flat", (t,))) for p, t in f[1]])
    per = [(*f[1:],)] * c.N if f[0] == "fan" else [(*x, flat0) for x in f[1]]
    kv = {"B_CHOICE_BufferStyle": "Per Model Default", "E_SLIDER_MHCycles": "10", "E_SLIDER_MHGroupings": "1",
          "E_CHECKBOX_AUTO_SHUTTER": "0",
          "E_SLIDER_MHPan": str(round(per[0][0][1][0] * 10)), "E_SLIDER_MHTilt": str(round(per[0][1][1][0] * 10)),
          "E_SLIDER_MHPanOffset": str(round(per[0][2][1][0] * 10)), "E_SLIDER_MHTiltOffset": "0"}
    toks = [";".join([_tok("Pan", q[0]), _tok("Tilt", q[1]), _tok("PanOffset", q[2])]) for q in per]
    for h in c.ALL:
        heads = [k + 1 for k in c.ALL if toks[k] == toks[h]]
        kv[f"E_TEXTCTRL_MH{h + 1}_Settings"] = ";".join(
            [toks[h], "TiltOffset: 0.0", "Groupings: 1.0", "Cycles: 1.0", "Heads: " + ",".join(map(str, heads))])
    if link:  # the same text xLights writes (MovingHeadPanel::ApplyLinkedHeadPosition)
        kv["E_CHECKBOX_MHLinkToNext"] = "1"
        kv["E_SLIDER_MHPanOffset"] = "0"
        for h, (pan, tilt) in enumerate(q[:2] for q in per):
            kv[f"E_TEXTCTRL_MH{h + 1}_Settings"] = ";".join(
                ["Groupings: 1.0", "Cycles: 1.0", "Heads: " + ",".join(str(k + 1) for k in c.ALL),
                 _tok("Pan", pan), _tok("Tilt", tilt), LINK_DIMMER])
        return kv
    for t in kv["E_TEXTCTRL_MH1_Settings"].split(";"):
        if " VC: " in t:
            nm, vc = t.split(" VC: ")
            kv[f"E_VALUECURVE_MH{nm}"] = vc
    return kv


def merge_pulses(c: Choreo) -> list:
    """new_dim with back-to-back equal pulses joined: (start, end, s, e, heads, cycles). Beats are not perfectly
    even, so a pulse may sit up to two frames off its mark."""
    out: list = []
    for a, b, s, e, hs in sorted(c.new_dim, key=lambda d: (d[4], d[0])):
        if out and c.merge_max:
            x, y, s0, e0, h0, k = out[-1]
            q = (b - x) / (k + 1)
            if (y, s0, e0, h0) == (a, s, e, hs) and s != e and all(
                    abs(x + i * q - m) <= 2 * c.frame for i, m in enumerate(marks)):
                out[-1] = (x, b, s, e, hs, k + 1)
                marks.append(b)
                continue
        out.append((a, b, s, e, hs, 1))
        marks = [a, b]
    return sorted(out)


def plan_ops(c: Choreo, effs: list) -> dict:
    r = c.rig
    mh = [{"op": "add", "row": r["group"], "layer": 0, "name": "Moving Head", "start": a, "end": b,
           "settings": mh_settings(c, (a, b, f)), "palette": WHITE} for a, b, f in effs]
    dims = []
    for a, b, s, e, hs, k in merge_pulses(c):
        rows = [r["dimmer"]] if set(hs) == set(c.ALL) else [r["dimmer_node"].format(n=h + 1) for h in hs]
        for row in rows:
            dims.append({"op": "add", "row": row, "layer": 0, "name": "On", "start": a, "end": b,
                         "settings": {"E_TEXTCTRL_Eff_On_Start": str(int(s)), "E_TEXTCTRL_Eff_On_End": str(int(e)),
                                      **({"E_TEXTCTRL_On_Cycles": str(k)} if k > 1 else {})},
                         "palette": WHITE})
    own = owned(c.data)
    shutter_kept = [e for e in c.data["effects"] if e["row"] == r["shutter"] and (e["row"], e["start"], e["end"]) not in own]
    if not shutter_kept:
        dims.append({"op": "add", "row": r["shutter"], "layer": 0, "name": "On", "start": 0, "end": c.end,
                     "settings": {"E_TEXTCTRL_Eff_On_Start": "100", "E_TEXTCTRL_Eff_On_End": "100"},
                     "palette": WHITE})
    return {"mh": mh, "dim": dims}


# ----------------------------------------------------------------------------- one section at a time
def start_pose(kv: dict, n: int):
    """(pan, tilt) per head at the start of a Moving Head effect's settings, or None if it can't be read."""
    out = []
    for h in range(n):
        tok = dict(re.findall(r"(?:^|;)([A-Za-z]+(?: VC)?): ([^;]*)", kv.get(f"E_TEXTCTRL_MH{h + 1}_Settings", "")))
        heads = [int(x) - 1 for x in tok.get("Heads", "").split(",") if x.strip().isdigit()]
        if h not in heads or float(tok.get("Groupings", 1)) != 1 or float(tok.get("TiltOffset", 0)) or "TiltOffset VC" in tok:
            return None
        v = {}
        for name in ("Pan", "Tilt", "PanOffset"):
            vc = tok.get(name + " VC")
            if vc is None:
                v[name] = float(tok.get(name, 0))
            elif re.search(r"Type=(Flat|Ramp|Ramp Up/Down|Saw Tooth)\|", vc):
                m = re.search(r"\|P1=(-?[\d.]+)", vc)
                v[name] = float(m[1]) / 10 if m else 0.0
            elif re.search(r"Type=(Decaying )?Sine\|", vc):
                p = {k: float(x) for k, x in re.findall(r"\|P([1-4])=(-?[\d.]+)", vc)}
                turn = 2 * math.pi * p.get("1", 0) / 100
                v[name] = (7.2 * (p.get("4", 0) - 50) + 1.8 * p.get("2", 0) * math.cos(turn) if "Type=Decaying" in vc
                           else p.get("4", 0) / 5 + (p.get("2", 0) + 1800) / 20 * math.sin(turn))
            else:
                return None
        out.append((v["Pan"] + (heads.index(h) - (len(heads) - 1) / 2) * v["PanOffset"], v["Tilt"]))
    return out


def section_ops(c: Choreo, ops: dict, a: int, b: int) -> tuple:
    """The part of the plan for a..b as (start, end, live effects to delete, effects to add), widened to seams where
    the old and new effects fit together: the effect outside is the same in the plan, or every head is dark there."""
    r = c.rig
    own = owned(c.data)
    lmh = sorted((e for e in c.data["effects"] if e["row"] == r["group"]), key=lambda e: e["start"])
    ldim = [e for e in c.data["effects"] if _key(e) in own]
    pmh, pdim = ops["mh"], [o for o in ops["dim"] if o["row"] != r["shutter"]]
    kept = [(x, y) for h in c.ALL for x, y, _ in c.existing_dim[h]]
    lit = [(e["start"], e["end"]) for e in ldim + pdim] + kept
    ls, le = {e["start"]: e for e in lmh}, {e["end"]: e for e in lmh}
    ps, pe = {e["start"]: e for e in pmh}, {e["end"]: e for e in pmh}
    end = pmh[-1]["end"]
    if not lmh or lmh[0]["start"] != 0 or lmh[-1]["end"] != end or any(
            x["end"] != y["start"] for x, y in zip(lmh, lmh[1:])):
        sys.exit("The head effects in xLights have gaps, so a single section can't be fitted in. Apply the whole song.")

    def equal(x, y):
        return x and y and _key(x) == _key(y) and _norm(x["settings"]) == _norm(y["settings"]) and not x.get("off")

    def dark(x, y):
        return not any(p < y and q > x for p, q in lit)

    def cuts_a_flash(t):
        return any(e["start"] < t < e["end"] for e in ldim + pdim)

    def ok_start(t):
        return t == 0 or (not cuts_a_flash(t) and (equal(le[t], pe[t]) or (
            not is_link(le[t]) and dark(t - c.frame, t + c.lead))))

    def ok_end(t):
        return t == end or (not cuts_a_flash(t) and (equal(ls[t], ps[t]) or (
            start_pose(ls[t]["settings"], c.N) is not None if is_link(pe[t]) else dark(t - c.lead, t + c.frame))))

    A = max(t for t in {0} | (le.keys() & pe.keys()) if t <= a and ok_start(t))
    B = min(t for t in {end} | (ls.keys() & ps.keys()) if t >= b and ok_end(t))
    add = [o for o in pmh + pdim if A <= o["start"] < B]
    last = pe[B]
    if B != end and is_link(last) and not equal(ls[B], ps[B]):  # park at the pose the untouched next effect starts from
        kv = dict(last["settings"])
        for h, (pan, tilt) in enumerate(start_pose(ls[B]["settings"], c.N)):
            kv[f"E_TEXTCTRL_MH{h + 1}_Settings"] = ";".join(
                ["Groupings: 1.0", "Cycles: 1.0", "Heads: " + ",".join(str(k + 1) for k in c.ALL),
                 _tok("Pan", ("Flat", (pan,))), _tok("Tilt", ("Flat", (tilt,))), LINK_DIMMER])
            if h == 0:
                kv["E_SLIDER_MHPan"], kv["E_SLIDER_MHTilt"] = str(round(pan * 10)), str(round(tilt * 10))
        add[add.index(last)] = dict(last, settings=kv)
    return A, B, [e for e in lmh + ldim if A <= e["start"] < B], add


def pick_ranges(c: Choreo, only: list) -> list:
    """--only values as (start, end, name): "60.5-74.2" in seconds, or the start of section names ("chorus" = all)."""
    out = []
    for v in only:
        m = re.fullmatch(r"\s*([\d.]+)\s*-\s*([\d.]+)\s*", v)
        if m:
            a, b = (round(float(x) * 1000) for x in m.groups())
            if not a < min(b, c.end):
                sys.exit(f"--only {v}: the end must be after the start, inside the song")
            out.append((a, min(b, c.end), v.strip()))
            continue
        hit = [x for x in c.sections if x[2].lower() == v.lower()] or [
            x for x in c.sections if x[2].lower().startswith(v.lower())]
        if not hit:
            sys.exit(f"--only {v}: no such section. Sections: {', '.join(x[2] for x in c.sections) or 'none in the spec'}")
        out += [x[:3] for x in hit]
    return sorted(set(out))


# ----------------------------------------------------------------------------- checks
MAX_EFFECTS = 165    # head effects in a full choreography
BUSY_PER_MIN = 60    # head effects a minute in one section
MAX_TOGETHER = 65   # % of the lit time with all heads playing the same look
MAX_WORN = 3         # looks that were also in each of the last three songs
MAX_HOLE = 2000      # ms with every head dark inside a peak section
# From docs/mh-style-guide.md; below this an upbeat song looks tame.
ENERGY_FLOORS = [("beam_speed", 45, "median beam speed while moving (deg/s)"),
                 ("moves_per_min", 14, "moves per head per minute"),
                 ("low_share", 30, "share of lit time leaning 60 deg or more (%)")]


def energy(c: Choreo, trs: dict, dt: int = 50) -> dict:
    """What the audience sees: the beam's own angle and speed (a pan hardly moves a beam that points straight up)."""
    def vec(p):
        a, t = math.radians(p[0]), math.radians(p[1])
        return (math.sin(t) * math.sin(a), math.cos(t), math.sin(t) * math.cos(a))
    lean, segs = [], []
    for h in c.ALL:
        lit = [False] * (c.end // dt + 2)
        for x, y in c.lit_ivs(h):
            for i in range(max(0, -(-x // dt)), min(len(lit), -(-y // dt))):
                lit[i] = True
        prev, arc, n = None, 0.0, 0
        for i, on in enumerate(lit):
            v = vec(pose_at(trs[h], i * dt)) if on else None
            w = 0.0
            if v:
                lean.append(math.degrees(math.acos(max(-1, min(1, v[1])))))
                if prev:
                    w = math.degrees(math.acos(max(-1, min(1, sum(p * q for p, q in zip(v, prev))))))
            if w > 0.2:
                arc, n = arc + w, n + 1
            elif n:
                if arc > 8:
                    segs.append(arc / (n * dt / 1000))
                arc, n = 0.0, 0
            prev = v
    segs.sort()
    tot = max(1, len(lean))
    return {"beam_speed": round(segs[len(segs) // 2]) if segs else 0,
            "beam_speed_p90": round(segs[int(len(segs) * 0.9)]) if segs else 0,
            "moves_per_min": round(len(segs) / c.N / (c.end / 60000), 1),
            "high_share": round(100 * sum(x < 30 for x in lean) / tot),
            "low_share": round(100 * sum(x >= 60 for x in lean) / tot)}


def check(c: Choreo, trs: dict, effs: list, ops: dict) -> dict:
    errors, warns = [], []
    r = c.rig
    # 1. helper rows with DMX effects override group effects
    helper = [e for e in c.data["effects"] if any(e["row"] == x or e["row"].startswith(x + "/") for x in r["helper_rows"])]
    if helper:
        errors.append(f"{len(helper)} effects on {', '.join(r['helper_rows'])} rows override the group: "
                      "remove or disable them first (ask the user)")
    # 2. coverage: 0..end, contiguous, >= one frame
    if effs[0][0] != 0 or effs[-1][1] != c.end:
        errors.append(f"effects cover {effs[0][0]}..{effs[-1][1]}, not 0..{c.end}")
    for (a, b, *_), (x, y, *_) in zip(effs, effs[1:]):
        if b != x:
            errors.append(f"gap or overlap between effects at {b} / {x}")
    short = [(a, b) for a, b, *_ in effs if b - a < c.frame]
    if short:
        errors.append(f"{len(short)} effects shorter than one frame, first {short[0]}")
    # 3. tilt limits, lit jumps across effect edges, lit speed
    lo, hi = r["tilt_limits"]
    speeds = []
    for a, b, S0, S1 in effs:
        dur = (b - a) / 1000
        for h in c.ALL:
            for p, t in (S0[h], S1[h]):
                if not lo <= t <= hi:
                    errors.append(f"head {h + 1} tilt {t:.1f} outside {lo}..{hi} at {a}")
            d = max(abs(S1[h][0] - S0[h][0]), abs(S1[h][1] - S0[h][1]))
            if d > 0.05:
                speeds.append((d / dur, a, h, c.lit(h, a, b), round(dur, 2), round(d)))
    for (a, b, S0, S1), (x, y, T0, T1) in zip(effs, effs[1:]):
        for h in c.ALL:
            if c.lit(h, b - c.frame, b + c.frame) and max(abs(S1[h][0] - T0[h][0]), abs(S1[h][1] - T0[h][1])) > 1:
                errors.append(f"lit jump head {h + 1} at {b}: {S1[h]} -> {T0[h]}")
    links = [e for e in c.merged if e[2][0] == "link"]
    speeds = [s for s in speeds if s[3] or not any(a <= s[1] < b for a, b, _ in links)]
    for k, (a, b, f) in enumerate(c.merged):  # a linked effect gives the heads its whole length to travel
        if f[0] == "link" and k:
            for h in c.ALL:
                p0, p1 = fitted_pose(c, c.merged[k - 1], h, a - c.frame), f[1][h]
                d = max(abs(p1[0] - p0[0]), abs(p1[1] - p0[1]))
                speeds.append((d / ((b - a) / 1000), a, h, False, (b - a) / 1000, round(d)))
    lit_sp = sorted([s for s in speeds if s[3]], reverse=True)
    dark = sorted((s for s in speeds if not s[3] and s[0] > c.max_dark_speed), reverse=True)
    if dark:
        warns.append(f"{len(dark)} dark repositions over {c.max_dark_speed:.0f} deg/s, fastest head {dark[0][2] + 1} at "
                     f"{dark[0][1]}: {dark[0][0]:.0f} deg/s; the real head may still be moving when it lights")
    for s in lit_sp:
        if s[0] > c.max_lit_speed:
            warns.append(f"fast lit move head {s[2] + 1} at {s[1]}: {s[0]:.0f} deg/s ({s[5]} deg in {s[4]} s)")
    # 4. lit while moving without a planned move (dark repositioning that the dimmer shows)
    for h in c.ALL:
        mv = c.moves[h]
        for a, b, S0, S1 in effs:
            if max(abs(S1[h][0] - S0[h][0]), abs(S1[h][1] - S0[h][1])) > 0.5 and c.lit(h, a, b):
                if not any(x <= a and b <= y for x, y in mv):
                    warns.append(f"head {h + 1} moves while lit outside a planned move at {a}-{b}")
    # 5. lit with no planned move or hold at all (heads lit wherever the last reposition left them)
    for h in c.ALL:
        for x, y in c.lit_ivs(h):
            if not any(a < y and b > x for a, b in c.moves[h]):
                warns.append(f"head {h + 1} lit {x}-{y} with no move/hold planned")
    # 6. mirror symmetry while lit
    for a, b, S0, S1 in effs:
        if any(x <= a and b <= y for x, y, _ in c.asym):
            continue
        for h in range(c.N // 2):
            m = c.N - 1 - h
            if not (c.lit(h, a, b) or c.lit(m, a, b)):
                continue
            for P in (S0, S1):
                if abs(P[h][0] + P[m][0]) > 1 or abs(P[h][1] - P[m][1]) > 1:
                    warns.append(f"not mirrored H{h + 1}/H{m + 1} at {a}-{b}: {P[h]} vs {P[m]}")
                    break
            else:
                continue
            break
    # 7. settings rules
    allowed = {r["group"], r["dimmer"], r["shutter"]} | {r["dimmer_node"].format(n=h + 1) for h in c.ALL}
    for op in ops["mh"] + ops["dim"]:
        if op["row"] not in allowed:
            errors.append(f"refusing to write row {op['row']}")
    for op in ops["mh"]:
        s = op["settings"]
        if s.get("B_CHOICE_BufferStyle") != "Per Model Default" or s.get("E_CHECKBOX_AUTO_SHUTTER") != "0":
            errors.append(f"bad render style / auto shutter at {op['start']}")
        linked = s.get("E_CHECKBOX_MHLinkToNext") == "1"
        if linked and any(c.lit(h, op["start"], op["end"]) for h in c.ALL):
            errors.append(f"linked effect at {op['start']} would switch off a lit head")
        for k, v in s.items():
            if linked:
                v = v.replace(LINK_DIMMER, "")
            if k.endswith("_Settings") and any(w in v for w in ("Wheel", "Color", "Dimmer", "Shutter")):
                errors.append(f"colour/dimmer token in {k} at {op['start']}")
    # stats
    lit_union = sorted(iv for h in c.ALL for iv in c.lit_ivs(h))
    tot, cur = 0, None
    for x, y in lit_union:
        if cur and x <= cur[1]:
            cur = (cur[0], max(cur[1], y))
        else:
            if cur:
                tot += cur[1] - cur[0]
            cur = (x, y)
    if cur:
        tot += cur[1] - cur[0]
    en = energy(c, trs)
    n_lit = [sum(c.lit(h, t, t + c.frame) for h in c.ALL) for t in range(0, c.end - c.frame, 4 * c.frame)]
    split = [any(a <= t < b for a, b in c.grouped) for t in range(0, c.end - c.frame, 4 * c.frame)]
    together = round(100 * sum(n == c.N and not g for n, g in zip(n_lit, split)) / (sum(n > 0 for n in n_lit) or 1))
    if together > MAX_TOGETHER and tot > 0.25 * c.end:
        warns.append(f"all together: all heads play the same look {together}% of the lit time; give some looks to left, right, odds, "
                     f"evens, ends or centers (aim for under {MAX_TOGETHER}%)")
    for key, floor, what in ENERGY_FLOORS:
        if en[key] < floor and tot > 0.25 * c.end:  # pops-only designs are meant to be sparse
            warns.append(f"tame: {what} is {en[key]}, the style guide wants at least {floor}")
    if en["high_share"] > 18 and tot > 0.25 * c.end:
        warns.append(f"too high: {en['high_share']}% of lit time is within 30 deg of straight up (style guide: under 18%)")
    # 8. effect count and dark holes, by section
    if len(ops["mh"]) > MAX_EFFECTS:
        warns.append(f"busy: {len(ops['mh'])} head effects, the standard is under {MAX_EFFECTS}; simplify the busiest sections")
    table = []
    for a, b, name, peak in c.sections:
        n = sum(a <= o["start"] < b for o in ops["mh"])
        per_min = round(n / ((b - a) / 60000))
        busy = n >= 8 and per_min > BUSY_PER_MIN
        holes = [(max(x, a), min(y, b)) for x, y in all_dark(c) if min(y, b) - max(x, a) > MAX_HOLE and y < c.end]
        table.append((a, name, n, sum(a <= o["start"] < b for o in ops["dim"]), per_min, busy, peak, holes))
        if busy:
            warns.append(f"busy: {name} uses {n} head effects ({per_min} a minute, aim for under {BUSY_PER_MIN})")
        if peak:
            warns += [f"dark hole in a peak: {name}, {x / 1000:.1f}-{y / 1000:.1f} s" for x, y in holes]
    # 9. looks: never the ones the user ruled out, every lit moment has a name, not the same show as another song
    if c.tags:
        lib, song = mh_looks.load(), song_name(c.data)
        for n in sorted({n for *_, n in c.tags if mh_looks.rating(lib, n) == "never"}):
            errors.append(f"look '{n}' is rated never: {', '.join(mh_looks.used(c.tags)[n])}")
        bare = sorted({(a, b) for h in c.ALL for a, b in c.moves[h] if not any(x < b and y > a for x, y, _ in c.tags)})
        if bare:
            warns.append(f"{len(bare)} lit moves have no look name, first at {mh_looks.mmss(bare[0][0])}")
        worn, rested = mh_looks.worn(lib, song, c.tags, c.spec)
        if len(worn) > MAX_WORN:
            warns.append(f"worn: {len(worn)} looks were also in each of the last three songs ({', '.join(worn)}); swap some "
                         f"for rested ones: {', '.join(rested) or 'none left, add a new look'}")
        if tot <= 0.25 * c.end:  # accent pops: each one its own look
            twice = [n for n, at in mh_looks.used(c.tags).items() if len(at) > 1]
            if twice:
                warns.append(f"same pop twice: {', '.join(twice)}; give every pop its own look")
        for other, both in mh_looks.compare(lib, song, c.tags, c.spec):
            warns.append(f"same looks as {other}: {len(both)} of {len({n for *_, n in c.tags})} ({', '.join(both)})")
    lit_moves = [s[0] for s in speeds if s[3]]
    lit_moves.sort()
    stats = {"effects": len(ops["mh"]), "linked": len(links), "dimmer_ops": len(ops["dim"]),
             "lit_share": round(100 * tot / c.end, 1),
             "median_lit_speed": round(lit_moves[len(lit_moves) // 2], 1) if lit_moves else 0,
             "energy": en, "all_heads_share": together,
             "fastest_lit": [(round(s[0]), s[1], s[2] + 1) for s in lit_sp[:5]]}
    return {"errors": errors, "warnings": warns, "stats": stats, "sections": table,
            "looks": mh_looks.used(c.tags)}


# ----------------------------------------------------------------------------- commands
def load_spec(path: str):
    spec = importlib.util.spec_from_file_location(Path(path).stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def compile_spec(spec_path: str, snap: dict, rig_name: str) -> tuple:
    mod = load_spec(spec_path)
    rig = RIGS[getattr(mod, "RIG", rig_name)]
    c = Choreo(rig, snap, spec=Path(spec_path).name)
    for k in ("lead", "settle", "max_lit_speed", "max_dark_speed", "merge_tol", "merge_max", "beats_track"):
        if hasattr(mod, k.upper()):
            setattr(c, k, getattr(mod, k.upper()))
    if c.beats_track != "Beats":
        c.__post_init__()
    want = getattr(mod, "SEQUENCE", None)
    if want and want not in song_name(snap):
        sys.exit(f"spec is for '{want}' but '{song_name(snap)}' is open")
    marks = [(t, name, bool(peak)) for t, name, *peak in getattr(mod, "SECTIONS", [])]
    c.sections = [(t, u, n, p) for (t, n, p), (u, *_) in zip(marks, marks[1:] + [(c.end,)])]
    mod.build(c)
    trs = tracks(c)
    effs = effects(c, trs)
    c.merged = merge(c, trs, effs)
    ops = plan_ops(c, c.merged)
    rep = check(c, trs, effs, ops)
    for o in ops["mh"] + ops["dim"]:  # xLights stores the end of the song on a whole frame
        if o["end"] == c.end:
            o["end"] = -(-c.end // c.frame) * c.frame
    return c, ops, rep


def fmt_t(c, t):
    """Time as seconds and bar.beat (Beats labels 1-4 when present, else every 4 beats is a bar)."""
    i = bisect.bisect_right(c.beats, t + 30) - 1
    if i < 0:
        return f"{t / 1000:7.2f}s bar   -  "
    labelled = sum(lab in ("1", "2", "3", "4") for _, lab in c.beat_marks) > len(c.beat_marks) * 0.9
    if labelled:
        bar, beat = sum(1 for _, lab in c.beat_marks[: i + 1] if lab == "1"), c.beat_marks[i][1]
    else:
        bar, beat = i // 4 + 1, str(i % 4 + 1)
    return f"{t / 1000:7.2f}s bar {bar:3d}.{beat}"


def do_inspect(args):
    rig = RIGS[args.rig]
    snap = snapshot_from_xsq(args.xsq, rig) if args.xsq else load_snapshot(rig)
    c = Choreo(rig, snap)
    print(f"{song_name(snap)}: {snap['end'] / 1000:.1f}s, {len(c.beats)} beats, frame {snap['frame']} ms")
    gaps = [b - a for a, b in zip(c.beats, c.beats[1:])]
    if gaps:
        gaps.sort()
        print(f"beat median {gaps[len(gaps) // 2]} ms (~{60000 / gaps[len(gaps) // 2]:.0f} BPM)")
    from collections import Counter
    rows = Counter(e["row"] for e in snap["effects"])
    print("effects on MH rows:", dict(rows) or "none")
    helper = sum(n for r, n in rows.items() if any(r == x or r.startswith(x + "/") for x in rig["helper_rows"]))
    if helper:
        print(f"!! {helper} effects on {rig['helper_rows']}: DMX there overrides group effects. Ask the user.")
    own = owned(snap)
    if own:
        print(f"{len(own)} dimmer effects from this tool's last apply will be replaced")
    edits = hand_edits(snap, rig, find_record(snap))
    if edits:
        print(f"!! {len(edits)} head/dimmer effects not as this tool applied them; apply won't replace them without asking:")
        show_edits(edits)
    print("\nTiming tracks:", ", ".join(f"{n} ({'lyrics' if t['lyrics'] else 'marks'} {[len(x) for x in t['layers']]})"
                                        for n, t in snap["tracks"].items()))
    for name in ("Structure", "Song Parts", "Sections"):
        if name in snap["tracks"]:
            print(f"\n{name}:")
            for s, e, lab in snap["tracks"][name]["layers"][0]:
                print(f"  {fmt_t(c, s)}  {(e - s) / 1000:6.1f}s  {lab}")
    if args.xsq:
        print("\n(offline: read from the saved file)")
        return
    lyr = args.lyrics or next((n for n, t in snap["tracks"].items() if t["lyrics"]), None)
    if lyr:
        print(f"\nPhrases ({lyr}, first words only):")
        for s, e, lab in snap["tracks"][lyr]["layers"][0]:
            print(f"  {fmt_t(c, s)}  {(e - s) / 1000:5.1f}s  {' '.join(lab.split()[:3])}")
    print("\nExisting dimmer (kept; moves may ride on these):")
    for h in c.ALL:
        ivs = c.existing_dim[h]
        print(f"  H{h + 1}: {len(ivs)} intervals" + (f", first {[(x, y) for x, y, _ in ivs[:4]]}" if ivs else ""))
    print(f"\nsnapshot cached for build: {CACHE}")


def get_snapshot(args, rig):
    if getattr(args, "xsq", None):
        return snapshot_from_xsq(args.xsq, rig)
    if getattr(args, "cached", False):
        o = cmd({"cmd": "getOpenSequence"})
        p = CACHE / f"{_seq_key(o['fullseq'])}.snapshot.json"
        return json.loads(p.read_text())
    return load_snapshot(rig)


def report(rep):
    for e in rep["errors"]:
        print("ERROR", e)
    w = rep["warnings"]
    for x in w[:40]:
        print("warn ", x)
    if len(w) > 40:
        print(f"warn  ... {len(w) - 40} more")
    if rep.get("sections"):
        print(f"\n{'section':<28}{'from':>7}{'heads':>7}{'dimmer':>8}{'/min':>6}  dark over 2 s")
        for a, name, n, d, pm, busy, peak, holes in rep["sections"]:
            print(f"{name + (' *' if peak else ''):<28}{a / 1000:7.1f}{n:7d}{d:8d}{pm:6d}  "
                  + ", ".join(f"{x / 1000:.1f}-{y / 1000:.1f}" for x, y in holes) + ("  BUSY" if busy else ""))
        print("(* = peak)")
    if rep.get("looks"):
        print("looks:", "; ".join(f"{n} {' '.join(t)}" for n, t in rep["looks"].items()))
    print("stats", json.dumps(rep["stats"]))


def do_build(args):
    rig = RIGS[args.rig]
    snap = get_snapshot(args, rig)
    c, ops, rep = compile_spec(args.spec, snap, args.rig)
    report(rep)
    out = CACHE / f"{_seq_key(snap['seq'])}.plan.json"
    out.write_text(json.dumps({"ops": ops, "report": rep, "spec": args.spec}))
    print("plan", out)
    return snap, c, ops, rep


def show_edits(edits, limit=15):
    for x, y, row, what in edits[:limit]:
        print(f"   {x / 1000:7.2f}-{y / 1000:.2f} s  {row}: {what}")
    if len(edits) > limit:
        print(f"   ... {len(edits) - limit} more")


def do_apply(args):
    rig = RIGS[args.rig]
    snap = load_snapshot(rig)
    rec = find_record(snap)
    edits = hand_edits(snap, rig, rec)
    if args.replace_edits:  # flashes added by hand since the last apply go too; ones that were there before it stay
        kept = {tuple(k) for k in rec.get("kept", [])}
        mine = {_key(e) for e in rec.get("effects", [])}
        drop = {(row, x, y) for x, y, row, what in edits if row != rig["group"] and what == "added or moved"} - kept - mine
    else:
        drop = set()
    old_uids = {_key(e): e["uid"] for e in snap["effects"]}
    snap["effects"] = [e for e in snap["effects"] if _key(e) not in drop]
    try:
        c, ops, rep = compile_spec(args.spec, snap, args.rig)
    except ValueError as e:
        if edits:
            print("Changed by hand since the last apply:")
            show_edits(edits)
        sys.exit(f"Not applied: {e}")
    report(rep)
    if rep["errors"] and not args.force:
        sys.exit("Not applied: fix the errors above.")
    r = c.rig
    own = owned(snap)
    everything = [e for e in snap["effects"] if e["row"] == r["group"] or _key(e) in own]
    if args.only:
        parts = []
        for a, b, name in pick_ranges(c, args.only):
            A, B, dels, add = section_ops(c, ops, a, b)
            print(f"{name}: replacing {A / 1000:.2f}-{B / 1000:.2f} s")
            if parts and A < parts[-1][1]:  # widened into the previous one: take both as one stretch
                A0 = parts.pop()[0]
                A, B, dels, add = section_ops(c, ops, A0, max(b, B))
            parts.append((A, B, dels, add))
    else:
        add = ops["mh"] + ops["dim"]
        parts = [(0, c.end + c.frame, everything, add)]
    hit = [x for x in edits if any(x[0] < B and x[1] > A for A, B, *_ in parts)]
    if hit and not args.replace_edits:
        print("\nThese would be lost; " + ("they were changed by hand since the last apply:" if rec else
                                           "this tool did not make them:"))
        show_edits(hit)
        sys.exit("Not applied. Ask the user; use --only for other sections, or --replace-edits once they agree.")
    dels = [e for p in parts for e in p[2]]
    add = [o for p in parts for o in p[3]]
    gone = [u for k, u in old_uids.items() if k in drop and any(A <= k[1] < B for A, B, *_ in parts)]
    allops = [{"op": "delete", "uid": u} for u in [e["uid"] for e in dels] + gone] + add
    if args.dry_run:
        print(f"dry run: would delete {len(dels) + len(gone)} and add {len(add)} effects; nothing changed")
        return
    label = args.label or f"MH choreography: {Path(args.spec).stem}" + (f" ({', '.join(args.only)})" if args.only else "")
    res = edit({"cmd": "editEffects", "label": label, "atomic": True, "onOverlap": "error", "ops": allops},
               snap["seq"])
    print("deleted", len(dels) + len(gone), "added", len(add), "->", res.get("worked"), res.get("msg", ""))
    if not res.get("worked"):
        sys.exit(json.dumps(res)[:800])
    # record what is this tool's now: the new effects, and the old ones outside the replaced stretches
    stay = [e for e in rec.get("effects", []) if not any(A <= e["start"] < B for A, B, *_ in parts)]
    new = [o for o in add if o["row"] != r["shutter"]]
    kept = [_key(e) for e in snap["effects"] if e["row"].startswith(r["dimmer"]) and _key(e) not in own]
    save_record(snap, stay + new, kept, str(args.spec))
    if args.only:
        rest = {_key(o): o for o in stay}
        todo = [n for a, b, n, _ in c.sections if any(
            a <= o["start"] < b and (_key(o) not in rest or not same(rest[_key(o)], o))
            for o in ops["mh"] + ops["dim"] if o["row"] != r["shutter"] and not any(A <= o["start"] < B for A, B, *_ in parts))]
        if todo:
            print("The design also differs here, not updated:", ", ".join(todo))
    if c.tags and not args.only:
        mh_looks.record(song_name(snap), c.spec, c.tags)
    print("Applied as one undo step. The user saves in xLights.")


def do_looks(args):
    if not args.at:
        print(mh_looks.table())
        return
    if not args.spec:
        sys.exit("--at needs the spec too: looks SPEC --at 3:17")
    c, *_ = compile_spec(args.spec, get_snapshot(args, RIGS[args.rig]), args.rig)
    for v in args.at:
        t = mh_looks.parse_time(v)
        near = sorted(c.tags, key=lambda x: (max(x[0] - t, t - x[1], 0), x[0]))[:2]
        print(f"{v}:", "; ".join(f"{n} ({mh_looks.mmss(a)}-{mh_looks.mmss(b)})" for a, b, n in near) or "no named looks")


def do_rate(args):
    print("rated", mh_looks.rate(args.look, args.rating, args.song, args.at, args.note), "->", args.rating)


def do_verify(args):
    """Render, then read every head's pan/tilt DMX at each effect's first and last frame.
    Catches gaps (heads drop to DMX 0 / go home) and jumps where the pose should be continuous."""
    rig = RIGS[args.rig]
    snap = get_snapshot(args, rig)
    c, ops, rep = compile_spec(args.spec, snap, args.rig)
    print("render:", edit({"cmd": "renderAll"}, snap["seq"]).get("worked"))
    pc, pf = rig["pan_nodes"]
    tc, tf = rig["tilt_nodes"]
    bad, n = [], 0
    cache = {}

    def dmx(h, t):
        if (h, t) not in cache:
            q = cmd({"cmd": "getModelPixels", "model": rig["heads"][h], "time": t}).get("pixels") or []
            v = lambda i: int(q[i][1:3], 16) if i < len(q) else -1
            cache[(h, t)] = (v(pc) * 256 + v(pf), v(tc) * 256 + v(tf))
        return cache[(h, t)]

    where = [x[:2] for x in pick_ranges(c, args.only)] if args.only else [(0, c.end)]
    ops["mh"] = [o for o in ops["mh"] if any(a <= o["start"] < b for a, b in where)]
    steps = ops["mh"][:: max(1, len(ops["mh"]) // args.max_edges)] if args.max_edges else ops["mh"]
    for op in steps:
        for t in (op["start"], max(op["start"], op["end"] - c.frame)):
            for h in c.ALL:
                p, ti = dmx(h, t)
                n += 1
                if p == 0 and ti == 0:
                    bad.append((t, h + 1, "DMX 0 (gap / home)"))
    # continuity: last frame of effect k vs first frame of k+1 (pan coarse+fine within ~2 deg)
    tol = 2.0 / rig["pan_range"] * 65535
    for a, b in zip(steps, steps[1:]):
        if a["end"] != b["start"]:
            continue
        for h in c.ALL:
            p0, _ = dmx(h, a["end"] - c.frame)
            p1, _ = dmx(h, b["start"])
            if abs(p1 - p0) > tol * 3 and c.lit(h, a["end"] - c.frame, a["end"]) and c.lit(
                    h, b["start"], b["start"] + c.frame):  # lit on both sides of the edge
                bad.append((b["start"], h + 1, f"pan jump {p0}->{p1}"))
    # the rendered pose follows the design between the edges too (tilt DMX is fitted to degrees)
    trs, lit = tracks(c), []
    for t in range(0, c.end - c.frame, max(c.frame, c.frame * round(c.end / c.frame / 1500))):
        if not any(a <= t < b for a, b in where):
            continue
        for h in c.ALL:
            if c.lit(h, t, t + c.frame):
                lit.append((t, h, *dmx(h, t), *pose_at(trs[h], t)))
    if lit:
        mx, my = sum(x[5] for x in lit) / len(lit), sum(x[3] for x in lit) / len(lit)
        k = sum((x[5] - mx) * (x[3] - my) for x in lit) / (sum((x[5] - mx) ** 2 for x in lit) or 1)
        for t, h, p, ti, pan, tilt in lit:
            dp = abs((p - 32768) / 65535 * rig["pan_range"] - pan)
            dt = abs((ti - my) / k + mx - tilt) if k else 0
            if max(dp, dt) > c.merge_tol + 4:
                bad.append((t, h + 1, f"off the design by pan {dp:.0f} / tilt {dt:.0f} deg"))
        n += len(lit)
    print(f"checked {n} head samples at {len(steps)} effects:", "OK" if not bad else f"{len(bad)} problems")
    for x in bad[:30]:
        print("  ", x)


def do_undo(args):
    o = cmd({"cmd": "getOpenSequence"})
    print(edit({"cmd": "undoAgentSteps", **({"count": args.count} if args.count else {})}, o["fullseq"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rig", default="2026-4head", choices=sorted(RIGS))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inspect")
    p.add_argument("--lyrics", help="lyric timing track to list phrases from (default: first lyric track)")
    p.add_argument("--xsq", help="read a saved .xsq instead of the sequence open in xLights")
    p.set_defaults(fn=do_inspect)
    for name, fn in (("build", do_build), ("apply", do_apply), ("verify", do_verify)):
        p = sub.add_parser(name)
        p.add_argument("spec")
        if name != "apply":
            p.add_argument("--cached", action="store_true", help="use the snapshot from the last inspect")
        if name == "build":
            p.add_argument("--xsq", help="plan against a saved .xsq (offline; apply always reads xLights)")
        if name == "apply":
            p.add_argument("--force", action="store_true", help="apply despite errors")
            p.add_argument("--label")
            p.add_argument("--replace-edits", action="store_true",
                           help="also replace effects the user changed by hand (only when they agreed)")
            p.add_argument("--dry-run", action="store_true", help="say what would change, change nothing")
        if name in ("apply", "verify"):
            p.add_argument("--only", action="append", metavar="SECTION",
                           help='just this section: a name from the spec\'s SECTIONS ("chorus" = every chorus) or 60.5-74.2')
        if name == "verify":
            p.add_argument("--max-edges", type=int, default=0, help="sample only about this many effects")
        p.set_defaults(fn=fn)
    p = sub.add_parser("looks", help="the library of looks, or the look at a moment of a song")
    p.add_argument("spec", nargs="?")
    p.add_argument("--at", action="append", metavar="M:SS")
    p.set_defaults(fn=do_looks, cached=True)
    p = sub.add_parser("rate", help="record what the user thinks of a look")
    p.add_argument("look")
    p.add_argument("rating", choices=mh_looks.RATINGS)
    p.add_argument("--song", default="")
    p.add_argument("--at", default="")
    p.add_argument("--note", default="")
    p.set_defaults(fn=do_rate)
    p = sub.add_parser("undo")
    p.add_argument("--count", type=int)
    p.set_defaults(fn=do_undo)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
