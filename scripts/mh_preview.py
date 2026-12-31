"""Draw moving-head looks, or a whole design, as a video: beams over a plain roofline, seen from the street.

    python scripts/mh_preview.py OUT.mp4                         # every look in the library, with its name and rating
    python scripts/mh_preview.py OUT.mp4 --looks "wave,scissors"
    python scripts/mh_preview.py OUT.mp4 --spec scripts/mh_specs/X.py [--audio SONG.mp3] [--from 1:02 --to 1:30]

A sketch for choosing moves, made without xLights: the real beams depend on haze, the heads' motors and the house.
--spec needs xLights running with the song open, and uses the snapshot from the last `mh_choreo.py inspect`.
"""
import argparse
import math
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mh_choreo as M  # noqa: E402
import mh_looks as L  # noqa: E402

W, H, FPS, BEAT = 960, 540, 20, 500
FOCAL, CAM_Z, CAM_Y, HORIZON = 620, 30.0, 1.7, 470  # a viewer 30 m from the house
HEAD_Y, SPREAD, LENGTH = 6.5, 14.0, 17.0             # metres: roof height, first to last head, beam length


def font(size):
    for f in ("/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


BIG, SMALL = font(30), font(19)


def project(x, y, z):
    k = FOCAL / (CAM_Z - z)
    return W / 2 + x * k, HORIZON - (y - CAM_Y) * k, k


def level(c, h, t):
    """Brightness 0..1 of head h at t (the newest dimmer effect wins; dimmers kept from the sequence count as full)."""
    for a, b, s, e, heads in reversed(c.new_dim):
        if h in heads and a <= t < b:
            return (s + (e - s) * (t - a) / (b - a)) / 100
    return 1.0 if any(a <= t < b for a, b, _ in c.existing_dim[h]) else 0.0


def frame(c, trs, t, title, sub):
    light = Image.new("L", (W, H))
    for h in c.ALL:
        v = level(c, h, t)
        if v <= 0.02:
            continue
        pan, tilt = (math.radians(x) for x in M.pose_at(trs[h], t))
        d = (math.sin(tilt) * math.sin(pan), math.cos(tilt), math.sin(tilt) * math.cos(pan))
        x0 = (h / max(1, c.N - 1) - 0.5) * SPREAD
        layer = Image.new("L", (W, H))
        dr = ImageDraw.Draw(layer)
        steps = 24
        pts = [project(x0 + d[0] * LENGTH * i / steps, HEAD_Y + d[1] * LENGTH * i / steps, d[2] * LENGTH * i / steps)
               for i in range(steps + 1)]
        for i in reversed(range(steps)):
            (xa, ya, ka), (xb, yb, kb) = pts[i], pts[i + 1]
            n = math.hypot(xb - xa, yb - ya) or 1
            ux, uy = -(yb - ya) / n, (xb - xa) / n
            ra, rb = (0.10 + 0.022 * i) * ka, (0.10 + 0.022 * (i + 1)) * kb
            dr.polygon([(xa + ux * ra, ya + uy * ra), (xb + ux * rb, yb + uy * rb), (xb - ux * rb, yb - uy * rb),
                        (xa - ux * ra, ya - uy * ra)], fill=int(190 * v * (1 - i / steps) ** 0.8))
        x, y, _ = pts[0]
        dr.ellipse((x - 6, y - 6, x + 6, y + 6), fill=int(255 * v))
        light = ImageChops.add(light, layer)
    light = light.filter(ImageFilter.GaussianBlur(1.6))
    im = Image.new("RGB", (W, H), (8, 10, 20))
    dr = ImageDraw.Draw(im)
    x0, y0, _ = project(-SPREAD / 2 - 2, HEAD_Y - 0.3, 0)
    x1, y1, _ = project(SPREAD / 2 + 2, 0, 0)
    dr.rectangle((x0, y0, x1, y1), fill=(24, 28, 42))
    dr.rectangle((0, y1, W, H), fill=(14, 18, 16))
    im = ImageChops.add(im, Image.merge("RGB", (light, light, light)))
    dr = ImageDraw.Draw(im)
    dr.text((24, 16), title, font=BIG, fill=(255, 255, 255))
    dr.text((24, 54), sub, font=SMALL, fill=(170, 180, 200))
    return im


def sketch(name, rig):
    """The look on its own at 120 BPM, with a short pause around it: (choreo, tracks, end ms)."""
    end = 60_000
    beats = [(t, t + BEAT, str(i % 4 + 1)) for i, t in enumerate(range(0, end, BEAT))]
    c = M.Choreo(M.RIGS[rig], {"seq": "/x/preview.xsq", "end": end, "frame": 25, "effects": [],
                               "tracks": {"Beats": {"lyrics": False, "layers": [beats]}}})
    e, _ = c.look(name, 1000)
    return c, M.tracks(c), e + 700


def frames(args):
    if args.spec:
        rig = M.RIGS[args.rig]
        c, _, _ = M.compile_spec(args.spec, M.get_snapshot(argparse.Namespace(cached=True, xsq=None), rig), args.rig)
        trs, a, b = M.tracks(c), L.parse_time(args.start), L.parse_time(args.to) if args.to else c.end
        for i in range((b - a) * FPS // 1000):
            t = a + i * 1000 // FPS
            now = [n for x, y, n in sorted(c.tags) if x <= t < y]
            yield frame(c, trs, t, " + ".join(dict.fromkeys(now)), L.mmss(t))
        return
    lib = L.load()
    names = [L.match(n.strip()) for n in args.looks.split(",")] if args.looks else list(L.LOOKS)
    for k, n in enumerate(names):
        c, trs, end = sketch(n, args.rig)
        for i in range(end * FPS // 1000):
            yield frame(c, trs, i * 1000 // FPS, f"{k + 1}. {n}", f"{L.LOOKS[n][2]}  ({L.rating(lib, n)})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--looks", help="comma-separated names (default: all)")
    ap.add_argument("--spec")
    ap.add_argument("--audio", help="the song, for --spec")
    ap.add_argument("--from", dest="start", default="0", metavar="M:SS")
    ap.add_argument("--to", metavar="M:SS")
    ap.add_argument("--rig", default="2026-4head", choices=sorted(M.RIGS))
    args = ap.parse_args()
    sound = ["-ss", str(L.parse_time(args.start) / 1000), "-i", args.audio, "-shortest"] if args.spec and args.audio else []
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", *sound, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                           "-movflags", "+faststart", str(args.out)], stdin=subprocess.PIPE)
    n = 0
    for im in frames(args):
        ff.stdin.write(im.tobytes())
        n += 1
    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg failed")
    print(f"{args.out}: {n / FPS:.0f} s")


if __name__ == "__main__":
    main()
