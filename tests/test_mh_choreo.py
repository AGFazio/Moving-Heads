"""mh_choreo compiler: gap-free group effects, continuity, overlap and jump guards."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import mh_choreo as M  # noqa: E402

M.CACHE = Path("/nonexistent/mh_choreo_tests")  # no apply records from this machine
BEAT = 500
END = 60_013  # not frame-aligned on purpose


def snap(effects=()):
    beats = [(t, t + BEAT, str(i % 4 + 1)) for i, t in enumerate(range(0, END - BEAT, BEAT))]
    return {"seq": "/x/Test.xsq", "end": END, "frame": 25, "effects": list(effects),
            "tracks": {"Beats": {"lyrics": False, "layers": [beats]}}}


def compile_(build, effects=()):
    c = M.Choreo(M.RIGS["2026-4head"], snap(effects))
    build(c)
    trs = M.tracks(c)
    effs = M.effects(c, trs)
    c.merged = M.merge(c, trs, effs)
    ops = M.plan_ops(c, c.merged)
    return c, effs, ops, M.check(c, trs, effs, ops)


def chorus(c):
    t = c.grid(4000, 4)
    c.chain(c.ALL, t, [c.V(45, 45), c.X(45, 45), c.V(45, 45), c.UP(), c.FAN(60, 60)])
    c.dim(t[0], t[-1])
    c.move(c.ALL, 20_000, 20_030, c.UP(), c.FAN(45, 30))  # rounds to a single 25 ms frame
    c.dim(20_000, 20_025)


def test_gap_free_and_continuous():
    c, effs, ops, rep = compile_(chorus)
    assert not rep["errors"], rep["errors"]
    assert effs[0][0] == 0 and effs[-1][1] == END
    for (a, b, *_), (x, *_r) in zip(effs, effs[1:]):
        assert b == x
    assert all(b - a >= 25 for a, b, *_ in effs[:-1])
    # every pose continuous across effect edges
    for (_, _, _, S1), (_, _, T0, _) in zip(effs, effs[1:]):
        for h in range(4):
            assert abs(S1[h][0] - T0[h][0]) < 1 and abs(S1[h][1] - T0[h][1]) < 1


def test_settings_rules_and_shutter():
    c, effs, ops, rep = compile_(chorus)
    s = ops["mh"][3]["settings"]
    assert s["B_CHOICE_BufferStyle"] == "Per Model Default" and s["E_CHECKBOX_AUTO_SHUTTER"] == "0"
    assert all("Wheel" not in v and "Dimmer" not in v for o in ops["mh"] for k, v in o["settings"].items()
               if k.endswith("_Settings") and o["settings"].get("E_CHECKBOX_MHLinkToNext") != "1")
    assert any(o["row"] == "MH Shutter" and o["start"] == 0 and o["end"] == END for o in ops["dim"])
    assert {o["row"] for o in ops["mh"]} == {"GRP - ALL MOVING HEADS"}


def test_existing_shutter_kept():
    eff = {"row": "MH Shutter", "name": "On", "start": 0, "end": END, "uid": "1", "layer": 0}
    _, _, ops, _ = compile_(chorus, [eff])
    assert not any(o["row"] == "MH Shutter" for o in ops["dim"])


def test_dark_reposition_arrives_early():
    def b(c):
        c.move(c.ALL, 2000, 3000, c.UP(), c.UP())
        c.move(c.ALL, 10_000, 12_000, c.V(45, 45), c.X(45, 45))
    c, effs, ops, rep = compile_(b)
    trs = M.tracks(c)
    assert M.pose_at(trs[0], 10_000 - c.lead) == (-45.0, 45.0)
    assert M.pose_at(trs[0], 5000) != (-45.0, 45.0)  # still travelling while dark


def test_lit_jump_is_an_error():
    def b(c):
        c.move(c.ALL, 2000, 3000, c.UP(), c.V(30, 30))
        c.move(c.ALL, 3000, 4000, c.X(45, 45), c.X(45, 45))
    with pytest.raises(ValueError, match="next starts there"):
        compile_(b)


def test_dim_overlap_with_existing_is_an_error():
    eff = {"row": "MH Dimmer/Strand 1/Node 2", "name": "On", "start": 5000, "end": 6000, "uid": "1", "layer": 0}
    with pytest.raises(ValueError, match="overlaps existing"):
        compile_(lambda c: c.dim(5500, 7000), [eff])


def test_helper_row_effects_block():
    eff = {"row": "MH Pan/Strand 1/Node 1", "name": "DMX", "start": 0, "end": 1000, "uid": "1", "layer": 0}
    _, _, _, rep = compile_(chorus, [eff])
    assert any("override the group" in e for e in rep["errors"])


def test_repeat_copies_on_beats():
    def b(c):
        t = c.grid(4000, 2)
        c.chain(c.ALL, t, [c.V(45, 45), c.X(45, 45), c.V(45, 45)])
        c.dim(t[0], t[-1])
        c.repeat(4000, t[-1], 30_000)
    c, effs, ops, rep = compile_(b)
    assert not rep["errors"], rep["errors"]
    assert sorted(d[:2] for d in c.new_dim) == [(4000, 8000), (30_000, 34_000)]
    trs = M.tracks(c)
    assert M.pose_at(trs[0], 30_000) == M.pose_at(trs[0], 4000)


def test_mirror_warning_and_asym():
    def b(c, asym=None):
        c.move(c.ALL, 2000, 4000, c.WAVE(40, 30, 70), c.WAVE(40, 70, 30), asym=asym)
        c.dim(2000, 4000)
    assert any("not mirrored" in w for w in compile_(b)[3]["warnings"])
    assert not any("not mirrored" in w for w in compile_(lambda c: b(c, "wave"))[3]["warnings"])


def test_energetic_moves_are_clean():
    def build(c):
        t = c.ripple(4000, [c.UP(), c.FAN(60, 70)], beats=2, delay=1)  # waiting and finished heads hold still
        c.dim(4000, t)
        t2 = c.sweep(t + 2 * BEAT, [c.V(60, 20), c.MEET(70), c.X(60, 20)], beats=2)
        c.pulse(t + 2 * BEAT, t2, low=30)
        t3, P = c.slam(t2 + 2 * BEAT, c.V(45, 70), c.V(20, 10), c.V(45, 70), 4)
        c.pulse(t2 + 2 * BEAT, t3)
        t4 = c.trade(t3 + 2 * BEAT, [P] * 4, step=0.5)
        c.hits(c.chase(t4 + 2 * BEAT, (0, 1, 2, 3), P) + 2 * BEAT, [P, c.X(45, 60)])
    c, effs, ops, rep = compile_(build)
    assert not rep["errors"], rep["errors"]
    assert not [w for w in rep["warnings"] if "no move/hold" in w or "outside a planned" in w], rep["warnings"]


def test_settle_zero_travels_all_the_way_and_repeat_keeps_it():
    def build(c):
        c.sweep(4000, [c.V(45, 20), c.V(45, 70)], beats=4)
        c.dim(4000, 6000)
        c.repeat(4000, 6000, 20_000)
    c, *_ = compile_(build)
    trs = M.tracks(c)
    for t in (5800, 21_800):
        assert 64 < M.pose_at(trs[0], t)[1] < 69


def test_tame_and_high_designs_are_flagged():
    def build(c):
        c.chain(c.ALL, c.grid(4000, 10, beats=8), [c.V(20, 5 + 10 * (k % 2)) for k in range(11)])
        c.dim(4000, 44_000)
    rep = compile_(build)[3]
    assert any(w.startswith("tame") for w in rep["warnings"]) and any(w.startswith("too high") for w in rep["warnings"])


def test_curves_merge_moves_and_match_the_design():
    def build(c):
        t = c.sweep(4000, [c.V(60, 20), c.MEET(70), c.X(60, 20)], beats=3)   # Ramp + Ramp Up/Down
        c.pulse(4000, t)
        c.sweep(20_000, [c.V(45, 10), c.V(45, 70)] * 4 + [c.V(45, 10)], beats=1)          # Saw Tooth
        c.pulse(20_000, 24_000)
        c.sweep(30_000, [c.UP(), c.FAN(60, 70)], beats=4)                                # even fan: PanOffset
        c.dim(30_000, 32_000)
    c, effs, ops, rep = compile_(build)
    assert not rep["errors"]
    by = {o["start"]: o["settings"]["E_TEXTCTRL_MH1_Settings"] for o in ops["mh"]}
    assert "Type=Ramp|" in by[4000] and "Type=Ramp Up/Down|" in by[4000]
    assert "Type=Saw Tooth" in by[20_000] and "P3=4.00" in by[20_000]
    assert "PanOffset VC" in by[30_000] and by[30_000].endswith("Heads: 1,2,3,4")
    assert ops["mh"][0]["start"] == 0 and ops["mh"][-1]["end"] == END
    assert all(x["end"] == y["start"] for x, y in zip(ops["mh"], ops["mh"][1:]))
    trs = M.tracks(c)
    for e in c.merged:
        for t in range(e[0], e[1] - 25, 25):
            for h in c.ALL:
                if c.lit(h, t, t + 25):
                    got, want = M.fitted_pose(c, e, h, t), M.pose_at(trs[h], t)
                    assert max(abs(got[0] - want[0]), abs(got[1] - want[1])) < c.merge_tol + 2.5
    pulses = [o for o in ops["dim"] if o["settings"].get("E_TEXTCTRL_On_Cycles") == "8"]
    assert any(o["start"] == 20_000 and o["end"] == 24_000 for o in pulses)


def test_links_park_dark_heads_at_the_next_pose():
    def build(c):
        c.hits(4000, [c.V(45, 60), c.X(60, 65), c.FAN(60, 70)], beats=4)
    c, effs, ops, rep = compile_(build)
    assert not rep["errors"]
    links = [(x, y) for x, y in zip(ops["mh"], ops["mh"][1:]) if x["settings"].get("E_CHECKBOX_MHLinkToNext") == "1"]
    assert len(links) == 3 and len(ops["mh"]) == 6  # link + hit, three times; the last hit holds to the end
    for x, y in links:
        assert not any(c.lit(h, x["start"], x["end"]) for h in c.ALL)
        assert M.LINK_DIMMER in x["settings"]["E_TEXTCTRL_MH1_Settings"]
        nxt = next(e for e in c.merged if e[0] == y["start"])
        want = M.fitted_pose(c, nxt, 0, y["start"])
        assert f"Pan: {want[0] + 0.0:.1f};Tilt: {want[1] + 0.0:.1f}" in x["settings"]["E_TEXTCTRL_MH1_Settings"]


def test_fixture_groups():
    def build(c):
        t, _ = c.relay(4000, c.PAR(-45, 20), c.PAR(-45, 70), n=4, groups=(c.ODD, c.EVEN))
        c.dim(4000, t)
        c.trade(20_000, [c.V(45, 70)] * 4, pairs=(c.LEFT, c.RIGHT))
    c, effs, ops, rep = compile_(build)
    assert not rep["errors"]
    s = next(o["settings"] for o in ops["mh"] if o["start"] == 4000)
    assert s["E_TEXTCTRL_MH1_Settings"].endswith("Heads: 1,3") and s["E_TEXTCTRL_MH2_Settings"].endswith("Heads: 2,4")
    # left/right hits on one pose need a single still effect; the dimmer does the trading
    assert len([o for o in ops["mh"] if 20_000 <= o["start"] < 22_000]) == 1


def test_lean_sweep_is_one_effect():
    def build(c):
        t = c.sweep(4000, [c.LEAN(-50, 20, 68), c.LEAN(50, -20, 68), c.LEAN(-50, 20, 68)], beats=4, asym="sweep")
        c.dim(4000, t)
    c, effs, ops, rep = compile_(build)
    e = [e for e in c.merged if 4000 <= e[0] < 8000]
    assert len(e) == 1 and e[0][2][0] == "fan" and e[0][2][1][0] == e[0][2][3][0] == "Ramp Up/Down"


# ---- applying to a sequence: one section at a time, hand edits, renames (a stand-in for xLights holds the effects)
SPEC = """
SECTIONS = [(0, "verse"), (16000, "chorus 1", "peak"), (32000, "bridge"), (44000, "chorus 2", "peak")]

def build(c):
    for t, tilt in ((4000, 60), (16000, {ch}), (32000, {br}), (44000, {ch2})):
        c.sweep(t, [c.UP(), c.V(50, tilt)], beats=4)
        c.sweep(c.nb(t, 4), [c.V(50, tilt), c.V(20, tilt)], beats=4)
        c.dim(t, c.nb(t, 8), 100, 20)
        c.move(c.ALL, c.nb(t, 14), c.nb(t, 16), c.X(40, tilt))
        c.dim(c.nb(t, 14), c.nb(t, 16), 100, 0)
"""


class FakeXLights:
    def __init__(self, tmp_path, monkeypatch):
        self.seq, self.effects, self.n, self.history = "/x/Song.xsq", [], 0, []
        self.spec = tmp_path / "song.py"
        monkeypatch.setattr(M, "CACHE", tmp_path / "cache")
        monkeypatch.setattr(M, "load_snapshot", self.snapshot)
        monkeypatch.setattr(M, "edit", self.edit)
        clock = iter(range(1000, 9000))
        monkeypatch.setattr(M.time, "time", lambda: next(clock))

    def snapshot(self, rig):
        return dict(snap([dict(e) for e in self.effects]), seq=self.seq, group=rig["group"])

    def edit(self, d, seq):
        self.history.append([dict(e) for e in self.effects])
        gone = {o["uid"] for o in d["ops"] if o["op"] == "delete"}
        assert gone <= {e["uid"] for e in self.effects}
        self.effects = [e for e in self.effects if e["uid"] not in gone]
        for o in d["ops"]:
            if o["op"] == "add":
                assert not any(e["row"] == o["row"] and e["start"] < o["end"] and e["end"] > o["start"] for e in self.effects)
                self.n += 1
                self.effects.append({**{k: o[k] for k in ("row", "name", "start", "end", "layer")},
                                     "settings": M._norm(o["settings"]), "uid": str(self.n), "off": False})
        return {"worked": True}

    def apply(self, *args, ch=60, br=60, ch2=60):
        self.spec.write_text(SPEC.format(ch=ch, br=br, ch2=ch2))
        M.main(["apply", str(self.spec), *args])
        mh = self.heads()
        assert mh[0]["start"] == 0 and mh[-1]["end"] == 60_025
        assert all(a["end"] == b["start"] for a, b in zip(mh, mh[1:]))  # never a gap: the heads would go home

    def heads(self):
        return sorted((e for e in self.effects if e["row"].startswith("GRP")), key=lambda e: e["start"])

    def state(self):
        return sorted((M._key(e), sorted(e["settings"].items())) for e in self.effects)

    def at(self, t):
        return next(e for e in self.heads() if e["start"] <= t < e["end"])


@pytest.fixture
def xl(tmp_path, monkeypatch):
    return FakeXLights(tmp_path, monkeypatch)


def test_only_one_section_changes(xl, capsys):
    xl.apply()
    before = {M._key(e): e["uid"] for e in xl.effects}
    xl.apply("--only", "chorus 1", ch=70)
    after = {M._key(e): e["uid"] for e in xl.effects}
    assert all(after[k] == u for k, u in before.items() if k[2] <= 12_000 or k[1] >= 32_000)  # not even re-created
    one = xl.state()
    xl.apply(ch=70)  # the whole song gives the same result, so the section fits its neighbours
    assert xl.state() == one


def test_other_differences_are_reported_not_applied(xl, capsys):
    xl.apply()
    xl.apply("--only", "chorus 1", ch=70, ch2=66)
    assert "not updated: chorus 2" in capsys.readouterr().out
    xl.apply("--only", "chorus", ch=70, ch2=66)
    part = xl.state()
    xl.apply(ch=70, ch2=66)
    assert xl.state() == part


def test_hand_edits_are_never_replaced_unasked(xl, capsys):
    xl.apply()
    e = xl.at(33_000)
    e["settings"]["E_TEXTCTRL_MH1_Settings"] = e["settings"]["E_TEXTCTRL_MH1_Settings"].replace("Pan", "Pan", 1) + ";Extra: 1"
    mine = dict(e)
    with pytest.raises(SystemExit):
        xl.apply(ch=70)
    assert "changed" in capsys.readouterr().out and not xl.history[1:]
    with pytest.raises(SystemExit):
        xl.apply("--only", "bridge", br=70)
    xl.apply("--only", "chorus 1", ch=70)  # another section is fine, and the edit is still there and still known
    assert mine in xl.effects
    with pytest.raises(SystemExit):
        xl.apply(ch=70)
    xl.apply("--replace-edits", ch=70)
    assert mine not in xl.effects


def test_dark_move_before_a_hand_edited_section_ends_on_its_pose(xl):
    xl.apply()
    e = xl.at(32_000)
    for h in range(1, 5):  # the user starts the bridge from another pose
        e["settings"][f"E_TEXTCTRL_MH{h}_Settings"] = ("Pan: 30.0;Tilt: 40.0;PanOffset: 0.0;TiltOffset: 0.0;"
                                                      "Groupings: 1.0;Cycles: 1.0;Heads: 1,2,3,4")
    xl.apply("--only", "chorus 1", ch=70)
    link = next(x for x in xl.heads() if x["end"] == 32_000)
    assert M.is_link(link) and M.start_pose(link["settings"], 4) == [(30, 40)] * 4


def test_flashes_added_or_deleted_by_hand(xl, capsys):
    old = {"row": "MH Dimmer", "name": "On", "start": 58_000, "end": 58_500, "layer": 0, "settings": {}, "uid": "a", "off": False}
    xl.effects.append(dict(old))  # there before this tool: kept, and never called an edit
    xl.apply()
    xl.apply(ch=70)
    new = dict(old, start=26_000, end=26_500, uid="b")
    xl.effects.append(new)
    with pytest.raises(SystemExit):
        xl.apply(ch=65)
    assert "added or moved" in capsys.readouterr().out
    xl.apply("--replace-edits", ch=65)
    assert new not in xl.effects and old in xl.effects


def test_record_survives_rename_and_undo(xl):
    xl.apply()
    xl.apply(ch=70)
    xl.seq = "/x/Renamed (2026).xsq"
    xl.apply(ch=65)
    xl.effects = xl.history[-1]  # undone in xLights, or closed without saving
    xl.apply(ch=62)
    assert len({M._key(e) for e in xl.effects}) == len(xl.effects)


def test_heads_made_by_someone_else_need_a_yes(xl, capsys):
    xl.effects.append({"row": "GRP - ALL MOVING HEADS", "name": "Moving Head", "start": 0, "end": 5000, "layer": 0,
                       "settings": {}, "uid": "a", "off": False})
    with pytest.raises(SystemExit):
        xl.apply()
    assert "did not make them" in capsys.readouterr().out
    xl.apply("--replace-edits")


def test_dry_run_and_bad_section_change_nothing(xl):
    xl.apply()
    was = xl.state()
    xl.apply("--dry-run", ch=70)
    for bad in ("nope", "20-10"):
        with pytest.raises(SystemExit):
            xl.apply("--only", bad, ch=70)
    assert xl.state() == was


def test_section_checks():
    def build(c):
        c.sweep(4000, [c.UP(), c.V(50, 60)], beats=4)
        c.dim(4000, 6000)
        c.sweep(12_000, [c.UP(), c.V(50, 60)], beats=4)
        c.dim(12_000, 14_000)
        c.sections = [(0, 20_000, "peak", True)]
    *_, rep = compile_(build)
    assert any("dark hole in a peak" in w for w in rep["warnings"])
    assert rep["sections"][0][-1] == [(0, 4000), (6000, 12_000)]  # dark to the end of the song is no hole


# ---- the library of looks
@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(M.mh_looks, "FILE", tmp_path / "looks.json")
    return M.mh_looks


@pytest.mark.parametrize("name", list(M.mh_looks.LOOKS))
def test_every_look_stands_on_its_own(lib, name):
    seen = {}

    def build(c):
        seen["e"], seen["P"] = c.look(name, 8000)
        c.look(name, seen["e"] + 4000)
    c, effs, ops, rep = compile_(build)
    assert not rep["errors"], rep["errors"]
    assert not [w for w in rep["warnings"] if "fast lit" in w or "no move" in w or "outside a planned" in w or "mirrored" in w]
    assert seen["e"] > 8000 and len(seen["P"]) == 4 and len(rep["looks"][name]) == 2
    assert all(c.lit_ivs(h) for h in c.ALL)  # every head takes part


def test_looks_chain_without_a_dark_move(lib):
    def build(c):
        e, P = c.look("gather and burst", 4000)
        e, P = c.look("tilt slams", e, P)
        e, P = c.look("sweep across", e, P)
        c.look("still hits", e, P)
    c, effs, ops, rep = compile_(build)
    assert not rep["errors"], rep["errors"]
    assert sum(M.is_link(o) for o in ops["mh"]) == 1  # only the way to the first look


def test_ratings_and_history(lib):
    assert lib.rate("SLAMS", "love", "Song A", "0:29") == "tilt slams"
    lib.rate("chase", "never", note="too busy")
    d = lib.load()
    assert lib.rating(d, "tilt slams") == "love" and d["ratings"]["tilt slams"]["notes"][0]["at"] == "0:29"
    with pytest.raises(SystemExit):
        lib.match("still or nothing")
    *_, rep = compile_(lambda c: c.look("chase", 8000))
    assert any("rated never" in e for e in rep["errors"])
    names = ["tilt slams", "still hits", "low whip", "sweep across", "slow rise"]
    d["songs"]["Song A"] = {"looks": {n: ["0:01"] for n in names[:4]}}
    assert lib.compare(d, "Song B", [(0, 1, n) for n in names])[0][0] == "Song A"
    assert not lib.compare(d, "Song A", [(0, 1, n) for n in names])
    assert lib.parse_time("3:17") == lib.parse_time("197") == 197_000


def test_repeat_copies_look_names(lib):
    def build(c):
        c.look("still hits", 4000)
        c.repeat(4000, 8000, 20_000)
    *_, rep = compile_(build)
    assert rep["looks"] == {"still hits": ["0:04", "0:20"]}


def test_applying_a_song_records_its_looks(xl, lib):
    xl.spec.write_text("def build(c):\n    c.look('still hits', 4000)\n")
    M.main(["apply", str(xl.spec)])
    assert lib.load()["songs"]["Song"]["looks"] == {"still hits": ["0:04"]}


@pytest.mark.parametrize("name", list(M.mh_looks.LOOKS))
@pytest.mark.parametrize("group", ["LEFT", "EVEN", "ENDS", "CENTERS"])
def test_a_look_can_use_only_some_heads(lib, name, group):
    def build(c):
        c.look(name, 8000, heads=getattr(c, group))
    c, effs, ops, rep = compile_(build)
    assert not rep["errors"], rep["errors"]
    assert not [w for w in rep["warnings"] if "mirrored" in w or "no move" in w or "outside a planned" in w]
    lit = {h for h in c.ALL if c.lit_ivs(h)}
    assert lit and lit <= set(getattr(c, group))
    assert not c.focus


def test_two_looks_at_once_on_different_heads(lib):
    def build(c):
        e, P = c.look("gather and burst", 4000)
        c.look("tilt slams", e, P, heads=c.ENDS)
        c.look("still hits", e, P, heads=c.CENTERS)
        c.sections = []
    c, effs, ops, rep = compile_(build)
    assert not rep["errors"] and rep["stats"]["all_heads_share"] == 50  # the burst; slams over hits are split
    with pytest.raises(ValueError):
        compile_(lambda c: (c.look("tilt slams", 4000, heads=c.ENDS), c.look("still hits", 4000, heads=c.LEFT)))


def test_worn_looks_are_flagged_and_rested_ones_offered(lib):
    worn = ["tilt slams", "still hits", "low whip", "sweep across"]
    d = lib.load()
    d["songs"] = {f"Song {k}": {"date": f"2026-12-0{k}", "looks": {n: ["0:01"] for n in worn}} for k in (1, 2, 3)}
    lib.save(d)
    lib.rate("closing tent", "never")

    def build(c):
        for k, n in enumerate(worn):
            c.look(n, 4000 + 10_000 * k)
    *_, rep = compile_(build)
    w = next(w for w in rep["warnings"] if w.startswith("worn: 4"))
    assert "scissors" in w and "closing tent" not in w
    *_, rep = compile_(lambda c: [c.look(n, 4000 + 10_000 * k) for k, n in enumerate(worn[:3] + ["scissors"])])
    assert not any(w.startswith("worn") for w in rep["warnings"])


def test_a_renamed_sequence_is_still_the_same_song(lib):
    tags = [(0, 1, n) for n in ("tilt slams", "still hits", "low whip", "sweep across")]
    lib.record("Untitled", "x.py", tags)
    assert lib.compare(lib.load(), "Song", tags) and not lib.compare(lib.load(), "Song", tags, "x.py")
    lib.record("Song", "x.py", tags)
    assert list(lib.load()["songs"]) == ["Song"]


def test_the_same_pop_twice_is_flagged(lib):
    *_, rep = compile_(lambda c: (c.look("still hits", 4000), c.look("still hits", 30_000)))
    assert any(w.startswith("same pop twice: still hits") for w in rep["warnings"])


def test_word_hits_follow_the_words(lib):
    times = [8100, 9300, 10_150, 11_400, 12_600, 13_000]
    c, _, _, rep = compile_(lambda c: c.look("word hits", 8000, times=times))
    assert not rep["errors"], rep["errors"]
    assert [d[0] for d in c.new_dim] == times
    assert [d[4] for d in c.new_dim] == [(0,), (1,), (2,), (3,), (0,), (0, 1, 2, 3)]


@pytest.mark.parametrize("name", list(M.mh_looks.LOOKS))
@pytest.mark.parametrize("heads", [2, 8])
def test_looks_fit_other_rigs(lib, name, heads, monkeypatch):
    rig = {**M.RIGS["2026-4head"], "heads": [f"MH{k}" for k in range(1, heads + 1)]}
    monkeypatch.setitem(M.RIGS, "2026-4head", rig)
    c, _, _, rep = compile_(lambda c: c.look(name, 8000))
    assert not rep["errors"], rep["errors"]
    assert all(c.lit_ivs(h) for h in c.ALL)


def read_curve(text, u):
    """A value curve's value in degrees, worked out from its text by the formulas xLights uses."""
    import math
    kind = text.split("Type=")[1].split("|")[0]
    p1, p2, p3, p4 = (float(dict(x.split("=") for x in text.split("|") if "=" in x).get(f"P{k}", 0)) for k in range(1, 5))
    if kind == "Ramp":
        return (p1 + (p2 - p1) * u) / 10
    if kind == "Saw Tooth":
        return (p1 + (p2 - p1) * (1 - abs(2 * (u * p3 % 1) - 1))) / 10
    x, mid = 2 * math.pi * p3 / 10 * u, 50
    if kind == "Sine":
        y = ((p4 + 1800) / 36 - mid) / 50 + math.sin(x + p1 * 2 * math.pi / 100) * (p2 + 1800) / 36 / 200 + .5
    else:
        assert kind == "Decaying Sine"
        y = .5 + (p4 - mid) / 50 + math.exp(-.1 * x) * math.cos(x + p1 * 2 * math.pi / 100) * p2 / 200
    return (y * 3600 - 1800) / 10


def test_a_designed_zigzag_stays_a_zigzag(lib):
    for opts in ({"pan": "still", "tilt": "zigzag"}, {"pan": "zigzag", "tilt": "still", "mirror": False}):
        _, _, ops, _ = compile_(lambda c: c.look("own move", 8000, **opts))
        text = ops["mh"][1]["settings"]["E_TEXTCTRL_MH1_Settings"]
        assert "Type=Saw Tooth" in text and "Sine" not in text


ROUND = [("circles", {}), ("chasing circles", {}), ("figure eights", {}), ("rainbow arcs", {})] + [
    ("own move", {"pan": p, "tilt": t, "delay": 1}) for p in M.mh_looks.SHAPES for t in M.mh_looks.SHAPES]


@pytest.mark.parametrize("name,opts", ROUND)
def test_round_moves_are_one_effect_that_draws_the_path(lib, name, opts):
    c, _, ops, rep = compile_(lambda c: c.look(name, 8000, **opts))
    assert not rep["errors"], rep["errors"]
    (a, b, _), = c.tags
    (op,), trs = [o for o in ops["mh"] if o["start"] < b and o["end"] > a], M.tracks(c)
    assert op["start"] <= a and op["end"] >= b  # a still or one-way move may take in the dark beside it
    a, b = op["start"], op["end"]
    for h in c.ALL:
        tok = dict(x.split(": ") for x in op["settings"][f"E_TEXTCTRL_MH{h + 1}_Settings"].split(";"))
        heads = [int(x) - 1 for x in tok["Heads"].split(",")]
        slot = heads.index(h) - (len(heads) - 1) / 2
        for k in range(1, 40):
            t = a + (b - a) * k / 40
            if not c.lit(h, t - 25, t + 25):
                continue
            v = {x: float(tok[x]) if x in tok else read_curve(tok[x + " VC"], k / 40) for x in ("Pan", "Tilt", "PanOffset")}
            want = M.pose_at(trs[h], t)
            assert abs(v["Pan"] + slot * v["PanOffset"] - want[0]) < 4.5 and abs(v["Tilt"] - want[1]) < 4.5, (h, k)
    assert all(abs(x - y) < 1 for p, q in zip(M.start_pose(op["settings"], c.N), [M.pose_at(trs[h], a) for h in c.ALL])
               for x, y in zip(p, q)) or not c.lit(0, a, a + 25)


def test_a_repeated_round_move_is_still_one_effect(lib):
    def build(c):
        e, _ = c.look("circles", 8000)
        c.repeat(8000, e, 30_000)
    _, _, ops, rep = compile_(build)
    assert not rep["errors"], rep["errors"]
    assert sum("Type=Sine" in o["settings"]["E_TEXTCTRL_MH1_Settings"] for o in ops["mh"]) == 2


@pytest.mark.parametrize("name", ["fan through itself", "sweep across", "low whip", "leaning whip", "the twist", "scissors",
                                  "fan snaps", "traded hits", "left/right answer", "open out", "close in", "swell"])
def test_lift_raises_the_beams(lib, name):
    def highest(**kw):
        c, _, _, rep = compile_(lambda c: c.look(name, 8000, **kw))
        assert not rep["errors"], rep["errors"]
        return min(t for h in c.ALL for _, _, t in c.kf[h])
    assert highest(lift=40) < highest() - 20


def test_an_unsaved_sequence_is_named_after_its_song():
    assert M.song_name({"seq": "/show/CHRISTMAS", "media": "/m/Some Song.mp3"}) == "Some Song"
    assert M.song_name({"seq": "/show/A Song v2.xsq", "media": "/m/Some Song.mp3"}) == "A Song v2"
