"""
"Stop on your verse": a 1080 x 1920 reel of 11.5 seconds (Ric, 2026-12-23: the old one,
45 verses flickering in a paper card over flowers, went nowhere). Verses spin past over a
slow moving scene with a wheel's tick, slow down, and land on one that stays. Whoever holds
the screen stops on their own; whoever does not still gets a verse. Only the words change,
always in hard cuts, so any frame somebody stops on is one whole, clean BSB verse.

    render(out_mp4, verses, scene_path)     # verses: [(text, ref)]; the last one is the landing
    cover(out_jpg, scene_path)
"""

import os
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import common as c

FPS = 30
LAND = 7.5                    # the wheel stops here, on a downbeat of the theme
SECONDS = 11.5
RATE = 7                      # verses a second while it spins
SLOWING = (.62, .46, .35, .27, .22, .18, .16)      # the last gaps, landing first
LAND_MAX = 95                 # characters: a verse read in the four seconds it stays
AUDIO = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "studio", "audio")
SR = 48000


def ffmpeg_bin():
    exe = None if os.environ.get("CHASTEN_FFMPEG") == "imageio" else shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
    except ImportError:
        import sys
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "imageio-ffmpeg"])
        import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def changes():
    """The second each verse appears, on whole frames. The last is the landing."""
    t, at = LAND, [LAND]
    for g in SLOWING:
        t -= g
        at.append(t)
    while t > 0:
        t -= 1 / RATE
        at.append(max(t, 0.0))
    return sorted({round(x * FPS) / FPS for x in at})


def spinning():
    """How many verses pass before the one it lands on."""
    return len(changes()) - 1


def _wrap(d, text, f, width):
    """Even lines: the narrowest measure that needs no more lines than the widest does."""
    def lines_at(w):
        out, cur = [], ""
        for word in text.split():
            if d.textlength((cur + " " + word).strip(), font=f) > w and cur:
                out.append(cur)
                cur = word
            else:
                cur = (cur + " " + word).strip()
        return out + [cur]
    best = lines_at(width)
    for w in range(int(width), int(width * 0.45), -12):
        got = lines_at(w)
        if len(got) > len(best) or max(d.textlength(x, font=f) for x in got) > width:
            break
        best = got
    return best


def _glow(layer, blur, gain, dark):
    """The words over a soft dark halo of themselves, so they read on any scene."""
    a = layer.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(lambda q: int(min(255, q * gain) * dark))
    under = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    under.putalpha(a)
    under.alpha_composite(layer)
    return under


def verse_layer(text, ref):
    im = Image.new("RGBA", (c.RW, c.RH), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for size in range(92, 45, -2):
        f = c.font("serif-b", size)
        lines = _wrap(d, text, f, 890)
        if len(lines) * size * 1.26 < 720 and max(d.textlength(x, font=f) for x in lines) <= 890:
            break
    else:
        raise SystemExit(f"{ref} does not fit the reel")
    tall = len(lines) * size * 1.26
    y = 930 - tall / 2
    for i, line in enumerate(lines):
        d.text((c.RW / 2, y + i * size * 1.26), line, font=f, fill=(255, 251, 242, 255), anchor="ma")
    d.text((c.RW / 2, y + tall + 34), ref, font=c.font("sans-b", 44), fill=(244, 196, 104, 255), anchor="ma")
    return _glow(im, 22, 1.5, 0.7)


def _head(lines):
    im = Image.new("RGBA", (c.RW, c.RH), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, line in enumerate(lines):
        d.text((c.RW / 2, 318 + i * 78), line, font=c.font("sans-b", 62), fill=(255, 255, 255, 255), anchor="ma")
    return _glow(im, 18, 1.6, 0.7)


def _faded(im, a):
    if a >= 1:
        return im
    x = im.copy()
    x.putalpha(im.getchannel("A").point(lambda q: int(q * max(0.0, a))))
    return x


def _veil():
    ys = np.linspace(0, 1, c.RH)
    return (0.24 + 0.30 * np.clip(1 - np.abs(ys - 0.485) / 0.42, 0, 1) ** 0.6)[:, None, None]


def _scene(path, n):
    """n frames of the scene, darkened for the words."""
    p = subprocess.Popen([ffmpeg_bin(), "-v", "error", "-nostdin", "-i", path, "-vf", f"fps={FPS},scale={c.RW}:{c.RH}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-frames:v", str(n), "-"], stdout=subprocess.PIPE)
    size, last, short = c.RW * c.RH * 3, None, 0
    for _ in range(n):
        b = p.stdout.read(size)
        if len(b) == size:
            last = np.frombuffer(b, np.uint8).reshape(c.RH, c.RW, 3)
        else:
            short += 1
            if last is None or short > 6:
                p.kill()
                raise SystemExit(f"{path} is too short for the reel")
        yield last
    p.stdout.close()
    p.wait()


def render(out_mp4, verses, scene_path):
    at = changes()
    if len(verses) != len(at):
        raise SystemExit(f"the reel needs {len(at)} verses, not {len(verses)}")
    layers = [verse_layer(t, r) for t, r in verses]
    hook, keep = _head(["Hold the screen", "to stop on a verse"]), _head(["Or keep this one"])
    wm = c.wordmark("white", 250, 1.0)
    veil, n = _veil(), round(SECONDS * FPS)
    os.makedirs(os.path.dirname(os.path.abspath(out_mp4)), exist_ok=True)
    silent = out_mp4 + ".video.mp4"
    enc = subprocess.Popen([ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{c.RW}x{c.RH}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium",
                            "-crf", "19", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
                            "-color_trc", "bt709", silent], stdin=subprocess.PIPE)
    k = 0
    for i, frame in enumerate(_scene(scene_path, n)):
        t = i / FPS
        while k + 1 < len(at) and at[k + 1] <= t + 1e-6:
            k += 1
        lift = min(1.0, max(0.0, (t - LAND) / 0.5))
        arr = frame.astype(np.float32) * (1 - veil) * (1 + 0.12 * lift)
        im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
        im.alpha_composite(layers[k])
        if t < LAND:
            im.alpha_composite(_faded(hook, (LAND - t) / 0.25))
        elif t >= LAND + 0.35:
            a = (t - LAND - 0.35) / 0.4
            im.alpha_composite(_faded(keep, a))
            im.alpha_composite(_faded(wm, a), ((c.RW - wm.width) // 2, 1430))
        enc.stdin.write(im.convert("RGB").tobytes())
    enc.stdin.close()
    if enc.wait() != 0:
        raise SystemExit("ffmpeg failed while encoding the reel")
    add_sound(silent, out_mp4, at)
    os.remove(silent)
    return out_mp4


# ------------------------------------------------------------------ sound
def _read(name):
    raw = subprocess.run([ffmpeg_bin(), "-v", "error", "-nostdin", "-i", os.path.join(AUDIO, name), "-ac", "2",
                          "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def _crisp(name):
    """One short tick, from its attack on."""
    x = _read(name)
    a = np.abs(x).max(1)
    s = max(0, int(np.argmax(a > a.max() * 0.2)) - 60)
    x = x[s:s + int(0.16 * SR)]
    return x * np.linspace(1, 0, len(x))[:, None] / a.max()


def add_sound(silent, out_mp4, at):
    """The theme dips as the wheel slows so the ticks are heard, then comes back on the
    landing with a chime. A tick for every verse. Evened out to -14 LUFS."""
    mix = np.zeros((int(SECONDS * SR) + 1, 2), np.float32)

    def add(x, t, gain):
        s = int(t * SR)
        n = min(len(x), len(mix) - s)
        mix[s:s + n] += x[:n] * gain

    m = _read("spin-theme.mp3")
    when = np.arange(len(m)) / SR
    env = np.interp(when, [0, LAND - 2.6, LAND - 1.2, LAND - 0.05, LAND + 0.05, 99], [1, 1, 0.42, 0.30, 1, 1])
    add(m * env[:, None].astype(np.float32), 0, 0.55)
    tick, flick = _crisp("spin-tick.mp3"), _crisp("spin-flick.mp3")
    for t in at[:-1]:
        slow = max(0.0, min(1.0, (t - (LAND - 2.4)) / 2.2))
        add(tick, t, 0.30 + 0.45 * slow)
        add(flick, t, 0.10 + 0.18 * slow)
    chime = _read("spin-land.mp3")
    add(chime / np.abs(chime).max(), LAND, 0.42)
    n = int(0.7 * SR)
    mix[-n:] *= np.linspace(1, 0, n)[:, None] ** 1.5
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-i", silent, "-map", "1:v", "-map", "0:a", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR),
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-use_editlist", "0", "-movflags", "+faststart",
                    "-shortest", out_mp4], input=mix.astype(np.float32).tobytes(), check=True)
    return out_mp4


def cover(out_jpg, scene_path):
    """The reel's cover for the grid: the scene, and the name of the game."""
    *_, frame = _scene(scene_path, FPS * 5)
    arr = frame.astype(np.float32) * (1 - _veil())
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    text = Image.new("RGBA", (c.RW, c.RH), (0, 0, 0, 0))
    d = ImageDraw.Draw(text)
    for i, line in enumerate(("Stop on", "your verse")):
        d.text((c.RW / 2, 770 + i * 158), line, font=c.font("serif-b", 138), fill=(255, 251, 242, 255), anchor="ma")
    d.text((c.RW / 2, 1130), "hold the screen to try", font=c.font("sans-b", 48), fill=(244, 196, 104, 255), anchor="ma")
    im.alpha_composite(_glow(text, 26, 1.5, 0.75))
    return c.save(im, out_jpg)
