---
name: video-to-moving-heads
description: Reproduce the moving head (MH) beams of a fixed-camera light show video (YouTube URL or file) as an xLights .xsq on this show's MH1-MH4 models. Use when asked to analyze a show video's moving heads, convert beams to a sequence, match head pans/tilts to a source video, or "try another video".
---

# Video -> Moving Head sequence

## This show's setup (read first)

This skill was pulled from derwin12/xlights-mcp-server, which was written against the author's own
6/8-head rig (`MH-1..MH-8`, hyphenated) at `F:\ShowFolderAI`. This show is different:

- **4 moving heads**, named `MH1`, `MH2`, `MH3`, `MH4` (no hyphen) — not MH-1..MH-8.
- **Model group**: `Group - MH ALL` — not "Moving Heads Group". Pass `--group "Group - MH ALL"`.
- **Show folder**: a dedicated test/calibration show, separate from the main CHRISTMAS show:
  `C:\Users\agfaz\Dropbox\xLights\2026\MH Preview`. This is now the `--show` default in the scripts below, so
  you can usually omit that flag. Registered with the MCP server as show `mh_preview`
  (`switch_show("mh_preview")` to make it active; `switch_show("christmas")` to go back to the real show).
  It also has helper models `MH Color/Dimmer/Focus/Pan/Shutter/Tilt` (Single Line) alongside MH1-4 — leave
  those alone unless asked.
- **`--models MH1,MH2,MH3,MH4`**: always pass this explicitly to `video_beams_to_xsq.py` for a 4-beam video.
  The script's no-flag fallback now assumes this exact 4-head rig too, but passing it explicitly is safer.
- **Pipeline code lives in a separate repo**: `C:\Users\agfaz\derwin12-xlights-mcp-server`, with its own venv
  at `C:\Users\agfaz\derwin12-xlights-mcp-server\.venv`. This project (MH Builder) is where the skill is
  discovered, but the scripts must be invoked from that repo's venv. Always run them as:
  ```
  "C:\Users\agfaz\derwin12-xlights-mcp-server\.venv\Scripts\python.exe" "C:\Users\agfaz\derwin12-xlights-mcp-server\scripts\SCRIPT.py" ...
  ```
  (full paths work regardless of the shell's current directory). All example commands below show just
  `python scripts/SCRIPT.py ...` the way the original author wrote them — substitute the full paths above.
- **The MCP server exposing `render_clip` / `xlights_status` / `add_effect_live` is registered as `xlights`**
  in Claude Code, pointed at that same derwin12 repo. If those tools aren't available, the user needs to
  restart Claude Code (registration changes only take effect in a new session).
- **No "MH Preview" layout/preview exists yet.** You (the user) must create one in the xLights GUI: a preview
  group framed tightly on the 4 heads, named exactly `MH Preview`, and select it in the House Preview pane
  before any `render_clip` call — nothing in this pipeline can create or select it for you.
- **`mh_frame_check.py`'s pixel calibration is unmeasured for this rig.** `LENS_X4` starts as `None` in that
  script. Run `python scripts/mh_frame_check.py write --heads 4`, render it with `render_clip` (0-6000 ms,
  1920x1058), then `python scripts/mh_frame_check.py check VIDEO.mp4 --heads 4` once — it will print the lens
  x positions to hardcode into `LENS_X4` in that script. Do this before trusting any frame-matching comparison.
- **xLights must be running with xFade automation enabled** (`xlights_status` reachable) for `render_clip`
  and the other live tools to work at all.
- Everything below this point (pan modes, shimmer handling, the math, per-rig notes for Pixel Pro / EasyxLights
  videos) is the original author's reference material for *their* rigs and videos. Keep it for technique —
  the concepts (orient mode, yoke reading, shimmer detection) transfer — but re-derive any pixel coordinates,
  since those are specific to a camera angle and rig this show doesn't have.

Pipeline (all in `scripts/`, in the derwin12 repo above):

```
fetch_video.py  ->  video_beam_analysis.py  ->  video_head_facing.py  ->  video_beams_to_xsq.py  ->  render + compare
 (video, mp3)       (beams.json: lean/colour    (facing.json: lens        (.xsq on MH1-MH4 and the  (render_clip, then
                     /intensity per head/frame)   visibility per head)      moving-head group)        look at head bodies)
```

Keep source videos and analysis JSON in `test_videos/` (git-ignored; `MANIFEST.txt` lists the flags that worked per video).
Finished sequences go in `C:\Users\agfaz\Dropbox\xLights\2026\MH Preview` while developing/calibrating; once a
sequence is approved, move or regenerate it against the real CHRISTMAS show folder to actually use in the show.
Superseded versions get moved to `archive_beam_work\`, never deleted.

## Prerequisites
- xLights running with xFade automation: `xlights_status` must say reachable (`render_clip` needs it).
- `ffmpeg` on PATH (already installed). For YouTube: `yt-dlp` and Node.js on PATH (both already installed in
  the derwin12 venv / system). Without them a download starts and then 403s partway; `fetch_video.py` already
  enables Node.
- The show layout needs `MH1..MH4` (DmxMovingHeadAdv, confirmed present) and `Group - MH ALL` (confirmed
  present), plus a layout group **"MH Preview"** framed on the head row (not yet created — see above).
  `render_clip` exports the **House Preview pane**: the *selected preview* in that pane sets the camera and
  framing, and the pane's pixel size sets the output size unless you pass `width`/`height` (xLights then renders
  that size regardless of the window). Always render with `width=1920, height=1058`. The user must have
  **"MH Preview" selected** in the House Preview pane; that cannot be set from the API (no automation command
  selects a preview or resizes the pane, and window enumeration is blocked).
  **Always verify the framing before comparing**: `python scripts/mh_frame_check.py write --heads 4`, render
  `MH Frame Calibration` (0-6000 ms, width 1920, height 1058), then
  `python scripts/mh_frame_check.py check VIDEO --heads 4`. It must print OK. "WRONG FRAME SIZE" = no
  width/height was passed and the pane is not maximised; a lens-position MISMATCH means the wrong preview is
  selected (the frame then shows the whole house layout instead of the head row).
  Beam length scales with model size (`DmxBeamLength` x scale).

## Steps
1. **Get the video**: `python scripts/fetch_video.py URL --audio` (cached in `~/.cache/xlights-mcp/videos`), then copy the mp4/mp3
   into `test_videos/` with a descriptive name and add a MANIFEST entry. Only download videos the user may use.
2. **Find the heads** (1280x720 coordinates). This show has no measured rig coordinates yet — find a frame where
   beams are vertical, measure the beam x positions (even spacing), and use those, not eyeballed head positions
   (hand estimates were off by 3-6 px and dropped beams in the author's testing). This show has exactly 4 heads,
   so all 4 map to MH1-MH4, left to right.
3. **Window test** a 10-20 s stretch with `--overlay` and look at it before the full run:
   `python scripts/video_beam_analysis.py VIDEO out.json --heads "..." --background --max-angle 85 --min-score 8 --cover-level 5 --base-slack 9 --base-cover 0 --start S --duration D --overlay ov.mp4`
   Flags: `--background` for a lit sky; `--max-angle` for near-horizontal beams; `--base-cover 0` when beams fade in away from the
   lens and heads are well spaced (keep the default 0.75 and `--base-slack 7` in tight layouts).
   Then run it for the full video (about 10 min per 4 minutes of video; run in the background and use Monitor).
4. **Facing pass** (heads with a visible lens colour): `python scripts/video_head_facing.py VIDEO facing.json`.
5. **Choose the pan mode**. A beam's lean cannot reveal the pan (many pan/tilt pairs lean the same), and the sources never hold a fixed
   pan. If the heads have a visible lens like the author's Pixel Pro rig, use `--pan-mode orient --facing facing.json`. The facing pass
   measures two cues per head and frame: the **lens** share (visible = toward the camera) and the **yoke spread** (mean |dx| of the dark
   body pixels: wide = arms either side = pan ~0/180, narrow = the arch = pan ~90). Look at the yoke, not just the beam: this is how heads
   are posed. `--hidden edge|away` is only the legacy fallback for a facing file without yoke data (re-run `video_head_facing.py` instead).
   - The yoke constants (YOKE_ARCH/ARMS, rows, columns) are measured on the author's Pixel Pro head mesh at 1280x720 — this show's heads
     will likely need their own, measured the same way before trusting `orient` mode.
   - Other rigs/head meshes, or silhouette heads with no lens or yoke to read: skip the facing pass and use `--pan-mode lean` (or `fixed`).
   - `steer` is the cruder version of orient (tilt ~45, pan steers). Fans are tilt fans at pan 90, so steer/orient skip them.
6. **Build**: `python scripts/video_beams_to_xsq.py beams.json "Name vN" --models MH1,MH2,MH3,MH4 --group "Group - MH ALL" --audio ABSOLUTE_PATH.mp3 --pan-mode orient --facing facing.json [--hidden away]`.
   `--audio` is written as an absolute existing path (a missing media file makes xLights wait on a prompt and `render_clip` hangs).
   Use a **new sequence name for every revision**: xLights renders a same-named sequence from its stale open copy.
7. **Render**: `render_clip` with the full range and an `output_path` in the scratchpad.
8. **Verify** (do all of these, then show the user a side-by-side and open it):
   - Head bodies at several timestamps: crop the source heads and the replica heads (crop coordinates depend on this show's
     "MH Preview" framing, once set up — see `mh_frame_check.py`) and stack them.
     Check lens visible / arch / housing-with-arms and the tilt direction. Pick moments with different facing states (see `facing.json`).
   - Flicker: count dark effects <= 200 ms in the .xsq (should be near 0), and compare beam turn-offs per head in the beams JSON
     (gaps <= 0.2 s bridged) with those in the sequence. A short dark gap in a steady beam is a detector dropout, never real, unless the
     source shimmers (1-frame alternating strobe is kept as a dense dimmer curve).
   - Pan jumps > 120 deg between consecutive effects should happen almost only while a head is dark.
   - Media exists and the sequence type is Media.
9. **Iterate on the user's timestamps.** Typical feedback is "at 1:27 the pans look off": compare that moment's head bodies and the
   effect list for that head (parse the .xsq EffectDB: effect settings contain `&comma;`, and a regex stopping at `;` truncates the dimmer).
10. **Wrap up**: save the finals, archive the rest, update `MANIFEST.txt` (and the project memory), commit scripts (not videos).

## How orient mode works (so you can debug it)
With r = lens fraction / 0.115 (share of the beam toward the camera), the yoke |cos pan| c, and the measured lean L, a candidate pan p fixes
the tilt (`tan t = tan L / sin p`) and predicts the toward-camera share `bc = sin t cos p`. `viterbi_pose` picks, per run of lit frames, the pan
path whose bc best matches r and whose |cos p| best matches c, over pans -175..175 (a head turning from facing the camera through sideways to
facing away keeps rotating, 85 -> 135; a -90..90 range could only flip pan/tilt in ~125 ms).
Costs: `PAN_LAMBDA` per 90 deg of pan change; `PAN_JUMP` for > 45 deg in one video frame; `PAN_START_BACK` for a run starting beyond +-90.
(p, t) and (p +- 180, -t) show the same lean and lens share, so without those two a short beam dropout starts a piece of a path on the
mirror pose at random. A **group pull** (`GROUP_WEIGHT`, `--no-group` to disable) nudges each head's pan toward the median
pan of its *peers*, the other heads whose lean, lens and yoke currently read alike (never the all-head median: the halves of a symmetric fan
differ). Dark gaps park the head like the source, then move to the next beam's pose for the last 1.5 s. A dark lens facing the camera is the same
gray as a head's back, so colour cannot separate them; the yoke can.

## Shimmer and strobe
Sources sometimes flicker beams: 1-frame alternation and longer patterns (e.g. 3 frames on, 3 off, neighbouring heads in opposite phase).
A repeating short gap (>= 2 other gaps within 0.6 s, each <= 0.3 s) keeps the beam as one run with
zero intensity in the dark frames, and a dense dimmer curve (up to 400 points, sampled on the effect's own frame grid) reproduces it.
Lone gaps up to 0.2 s are detector dropouts and are bridged. Check shimmer by comparing each head's per-frame on/off pattern with the
source's (should match 100%). Layering an On effect with Shimmer over the MH effect was tried by the original author and does not work on
these models: it writes every channel, so Brightness kills the beam and Min/Max swing the pan/tilt.

## Traps seen so far (from the original author's notes — verify these still apply to this show's rig)
- Dropping short path segments left holes that the dark gap-fill turned into flicker; the converter now merges them.
- Preview `SlewLimit` is a speed cap on how the head is *drawn* (deg/s per motor; not the DMX values), found in each head's
  `PanMotor`/`TiltMotor` properties in the layout. If fast renders lag behind the source, check this isn't capping the draw speed.
  xLights' `setModelProperty` automation call only worked for one model at a time in the author's testing (others silently unchanged),
  so layout edits were made in the file with xLights closed, after a backup, and verified by diff.
- Replica beams start at the lens, which shifts as heads tilt, so measuring replica angles by casting rays from fixed head positions is
  unreliable in dense fans; judge by eye (head bodies and beams).
- **Sharing / importing**: every effect must carry the complete xLights Moving Head key set (`mh_effect_settings`: the layer blend
  `T_CHOICE_LayerMethod`, `T_SLIDER_EffectLayerMix`, `T_CHECKBOX_LayerMorph`, the shutter/pattern keys and the per-head slots). Generated
  files that leave keys out can need a manual click per effect when re-imported after xLights re-saves them. Never drop keys from
  `mh_effect_settings` to "match what xLights saves".
- `git status` in the derwin12 repo may show unrelated files (other scripts, notes): stage only what this task touched.

## Reference: other rig types the original author documented (not this show's rig)
The derwin12 repo's original SKILL.md has detailed notes for two specific rigs the author owns — a 6-head "Pixel Pro Displays" roofline
rig and an 8-head "EasyxLights PRO Display" silhouette rig, including per-video calibration numbers (`el_pipeline.py`, `vendor_dmx_decode.py`,
specific pixel coordinates and colour wheel slots for their layouts). None of those numbers apply to this show's 4-head rig. If useful as
technique reference, read `C:\Users\agfaz\derwin12-xlights-mcp-server\.claude\skills\video-to-moving-heads\SKILL.md` (the original, untouched)
for that material rather than duplicating it here.
