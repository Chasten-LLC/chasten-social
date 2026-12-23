#!/usr/bin/env python3
"""
The 7 AM Instagram post.

A video Ric approved for a date (approved/<date>.json, see `approve`) always goes first.
Without one, the weekday decides:

  Mon  rest    Nothing (was reveal: a candid photo, mosaic to sharp, the verse inside it)
  Tue  rest    Nothing (was follow: a question, four answers, a line from each to its verse)
  Wed  rest    Nothing (was zoom: "You're THIS close to..." and a verse between the fingertips)
  Thu  reel    Stop on your verse: 44 verses spin past, slow down and land on one that stays
  Fri  rest    Nothing (was flip: a sunrise flipbook that ends on a morning verse)
  Sat  reel    Stop on your verse again, with another scene, order and landing
  Sun  rest    Nothing (was dove: a video carousel through a blessing, one verse per slide)

Ric stopped the five carousels on 2026-12-23. Their formats and pools stay, so --format
still builds one, but no weekday plans them.

Every verse comes from the pools in studio/morning, which tools/check_morning.py
proves word for word against the app's BSB before they are committed. Nothing
here edits Scripture; it only sets it in type.

    python3 tools/morning.py approve W --date D --video URL --cover URL --file PATH --title T
                                       --caption-file PATH --refs "John 1:14" --approved-on D
    python3 tools/morning.py status  W --date D
    python3 tools/morning.py plan    W --date D [--format reveal|follow|zoom|reel|flip|dove]
    python3 tools/morning.py draw    W [--env-file PATH] [--redraw]   # Monday only: the photo
    python3 tools/morning.py render  W [--text-at X]          # Monday may move the verse band
    python3 tools/morning.py frames  W                        # stills to read back, W/work/check
    python3 tools/morning.py caption-check W
    python3 tools/morning.py media   W --date D               # public URLs, in slide order
    python3 tools/morning.py package W --date D --status posted|failed [--permalink U]
                                       [--media-id I] [--note T]

State lives in studio/state/morning-pointer.json and only advances in `package`,
so a re-run on the same day plans the same post.
"""

import base64
import datetime as dt
import glob
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request


def _ensure(modules):
    """The cloud sandbox ships without these, and its bare pip can serve another Python."""
    missing = []
    for mod, pkg in modules:
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet"] + missing)


_ensure([("PIL", "pillow"), ("numpy", "numpy")])

from PIL import Image  # noqa: E402

import verses  # noqa: E402  the record of what has been posted, for fresh Scripture

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from formats import common as c  # noqa: E402

POOLS = os.path.join(ROOT, "studio", "morning")
STATE = os.path.join(ROOT, "studio", "state", "morning-pointer.json")
SCENES = os.path.join(ROOT, "studio", "spin")        # the reel's moving scenes, 9:16
RAW = "https://raw.githubusercontent.com/Chasten-LLC/chasten-social/main/morning/{date}/{file}"
# Nothing is made in the cloud any more (Ric, 2026-12-23: stop "posting its stuff"; posts are made
# with him in chat and queued with `approve`). `plan --format reel` still builds a verse reel here.
WEEK = ["rest"] * 7     # Monday first
NAMES = {"reveal": "Swipe to reveal", "follow": "Follow the line", "zoom": "Swipe to zoom in",
         "reel": "Stop on your verse", "flip": "Hold the dots: sunrise", "dove": "The traveling dove"}
MODEL = os.environ.get("MORNING_MODEL", "gemini-3-pro-image")
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
PRICE = 0.134       # dollars per 2K drawing (ai.google.dev pricing, 2026-09)
REEL_VERSES = 45
LAND_MAX = 95       # characters: a verse the reel can land on, read in four seconds


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def load(path, default=None):
    if not os.path.exists(path) and default is not None:
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def pool(name):
    return load(os.path.join(POOLS, name))


def state():
    return load(STATE, {"lastPostId": None, "count": 0, "used": {}, "bg": [], "cast": 0})


def reel_verses(verses_, day, led):
    """A reel's verses: those left out of recent reels first, so back-to-back reels
    share as few as the pool allows; ties fall by the date."""
    rng = random.Random(dt.date.fromisoformat(day).toordinal())
    # A verse already held for today (the word reel's) goes last, so it is not flashed beside it.
    order = sorted(verses_, key=lambda v: (led.rest([v["ref"]], day) == 0, -led.reel_rest([v["ref"]], day), rng.random()))
    return order[:REEL_VERSES]


def reel_landing(verses_, chosen, day, led):
    """The verse the reel lands on: each short one in the pool takes its turn, two reels a
    week, stepping past one the word reel holds today. It ends the list; the rest spin."""
    short = [v for v in verses_ if len(v["text"]) <= LAND_MAX]
    date = dt.date.fromisoformat(day)
    turn = date.toordinal() // 7 * 2 + (date.weekday() >= 5)
    order = [short[(turn * 7 + k) % len(short)] for k in range(len(short))]
    land = next((v for v in order if led.rest([v["ref"]], day) != 0), order[0])
    rest = [v for v in chosen if v["ref"] != land["ref"]][:REEL_VERSES - 1]
    return rest + [land]


# ---------------------------------------------------------------- approved
def approved(day):
    """The video Ric approved for this date, or None. Only a clear yes from him makes one."""
    rec = load(os.path.join(ROOT, "approved", f"{day}.json"), {})
    return rec if rec and rec.get("approved") is True and rec.get("date") == day else None


def fingerprint(url):
    """(HTTP status, bytes, sha256) of a public file, read the way Instagram will fetch it."""
    h, n = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(url, timeout=120) as r:
            for block in iter(lambda: r.read(1 << 20), b""):
                h.update(block)
                n += len(block)
            return r.status, n, h.hexdigest()
    except urllib.error.HTTPError as e:
        return e.code, 0, ""


def approve(work):
    """Queue one finished video for one date. The file on this Mac is fingerprinted, so the
    cloud can only ever post the exact video Ric watched."""
    day, path = arg("--date"), arg("--file")
    dt.date.fromisoformat(day)
    raw = open(path, "rb").read()
    caption = open(arg("--caption-file"), encoding="utf-8").read().strip()
    refs = [r.strip() for r in arg("--refs", "").split(";") if r.strip()]
    rec = {"date": day, "approved": True, "approvedOn": arg("--approved-on"), "title": arg("--title"),
           "video_url": arg("--video"), "cover_url": arg("--cover"), "bytes": len(raw),
           "sha256": hashlib.sha256(raw).hexdigest(), "refs": refs, "caption": caption}
    missing = [k for k, v in rec.items() if not v]
    if arg("--bg"):         # a verse reel: its background rests before it comes back
        rec["background"] = arg("--bg")
    if missing or "\u2014" in caption:
        raise SystemExit("not queued: " + (", ".join(missing) + " missing" if missing else "an em dash in the caption"))
    dump(os.path.join(ROOT, "approved", f"{day}.json"), rec)
    print(f"queued {day}: {rec['title']}")


# ------------------------------------------------------------------ status
def status(work):
    """Only a post that went out counts: a failed run leaves a record too, and a rerun
    must build the day's post again (2026-10-11: the failed dove would have stopped one)."""
    day = arg("--date")
    rec = load(os.path.join(ROOT, "morning", day, "post.json"), {})
    if rec.get("status") == "posted":
        print("posted: today's 7 AM post already exists")
    elif approved(day):
        print(f"approved: post the video Ric approved for today, {approved(day)['title']}")
    elif WEEK[dt.date.fromisoformat(day).weekday()] == "rest":
        print("rest: no 7 AM post today; stop here, post and commit nothing")
    else:
        print("fresh: plan and build today's post" + (" (an earlier run failed; build it again)" if rec else ""))


# -------------------------------------------------------------------- plan
def plan(work):
    day = arg("--date")
    date = dt.date.fromisoformat(day)
    video = None if arg("--format") else approved(day)
    if video:
        with open(os.path.join(work, "work", "caption.txt"), "w", encoding="utf-8") as f:
            f.write(video["caption"] + "\n")
        dump(os.path.join(work, "work", "plan.json"), {
            "date": day, "format": "video", "name": "Approved video", "title": video["title"], "refs": video["refs"],
            "bytes": video["bytes"], "sha256": video["sha256"],
            "items": [{"kind": "reel", "file": video["video_url"], "cover": video["cover_url"]}]})
        print(f"{day}: approved video, {video['title']}\nnext: python3 tools/morning.py media W --date {day}")
        return
    fmt = arg("--format") or WEEK[date.weekday()]
    if fmt == "rest":
        raise SystemExit("rest: no 7 AM post on this weekday")
    p = choose(fmt, day, state(), verses.from_repo())
    dump(os.path.join(work, "work", "plan.json"), p)
    print(f"{day}: {NAMES[fmt]} ({fmt})")
    if fmt == "reveal":
        print(f"moment: {p['pick']} ({p['moment']['layout']}), {p['people']} people; verse {p['moment']['ref']}")
        print("next: python3 tools/morning.py draw W")
    elif fmt == "reel":
        print(f"background {p['background']}, {len(p['verses'])} verses, landing on {p['verses'][-1]['ref']}")
    else:
        print("verses: " + ", ".join(p["refs"]))


def choose(fmt, day, st, led):
    """The day's post for one format. Each pool gives the entry whose verses have rested
    longest across both daily posts (tools/verses.py); Monday's approved photos keep
    their dates."""
    date = dt.date.fromisoformat(day)
    if fmt == "rest":       # a quiet morning uses no verse; the 11 AM planners look ahead through here
        return {"date": day, "format": fmt, "name": "Rest day", "refs": []}
    p = {"date": day, "format": fmt, "name": NAMES[fmt]}
    if fmt == "reveal":
        data = pool("monday.json")
        staged = [x for x in data["moments"]
                  if os.path.exists(os.path.join(POOLS, "staged", f"{day}-{x['id']}.jpg"))]
        m = staged[0] if staged else verses.freshest(data["moments"], lambda x: [x["ref"]], day, led)[0]
        pick, reset = m["id"], False
        cast = data["cast"]
        k = st.get("cast", 0)
        people = [cast[(k + i) % len(cast)] for i in range(m["people"])]
        if len(people) == 1:
            who = f"The young woman is {people[0]}."
        else:
            who = "The friends: " + ", ".join(people[:-1]) + f" and {people[-1]}."
        # mood first: the photo must feel like the verse (Ric, 2026-10-13)
        prompt = (f"{data['style']}\n\n{m['scene']}\n\nMood: {m['mood']}. Every face, gesture and the light carry "
                  f"this mood; nothing jokey or slapstick unless the mood says lighthearted.\n\nCast: {who}")
        p.update({"pick": pick, "reset": reset, "moment": m, "prompt": prompt, "people": len(people),
                  "refs": [m["ref"]], "title": m["text"]})
    elif fmt == "follow":
        data = pool("tuesday.json")
        s = verses.freshest(data["sets"], lambda x: [a["ref"] for a in x["answers"]], day, led)[0]
        pick, reset = s["id"], False
        p.update({"pick": pick, "reset": reset, "set": s, "refs": [a["ref"] for a in s["answers"]],
                  "title": " ".join(s["title"]), "seed": date.toordinal()})
    elif fmt == "zoom":
        data = pool("wednesday.json")
        e = verses.freshest(data["entries"], lambda x: [x["ref"]], day, led)[0]
        pick, reset = e["ref"], False
        p.update({"pick": pick, "reset": reset, "entry": e, "hook": data["hook"], "refs": [e["ref"]],
                  "title": "You're THIS close to " + e["lead"].strip(".").strip()})
    elif fmt == "flip":
        data = pool("friday.json")
        e = verses.freshest(data["entries"], lambda x: [x["ref"]], day, led)[0]
        pick, reset = e["ref"], False
        p.update({"pick": pick, "reset": reset, "entry": e, "heading": data["title"], "refs": [e["ref"]],
                  "title": "Sunrise, " + e["ref"]})
    elif fmt == "dove":
        data = pool("sunday.json")
        b = verses.freshest(data["blessings"], lambda x: [x["ref"]], day, led)[0]
        pick, reset = b["ref"], False
        p.update({"pick": pick, "reset": reset, "blessing": b, "cta": data["cta"], "refs": [b["ref"]],
                  "title": "A blessing, " + b["ref"]})
    elif fmt == "reel":
        chosen = reel_verses(pool("reel.json")["verses"], day, led)
        random.Random(date.toordinal()).shuffle(chosen)
        chosen = reel_landing(pool("reel.json")["verses"], chosen, day, led)
        scenes = sorted(f[:-4] for f in os.listdir(SCENES) if f.endswith(".mp4"))
        queued = [r.get("background") for r in map(load, sorted(glob.glob(os.path.join(ROOT, "approved", "*.json"))))]
        recent = [x for x in st.get("bg", []) + queued if x in scenes][-(len(scenes) - 1):]
        fresh = [x for x in scenes if x not in recent] or scenes
        bg = fresh[date.toordinal() % len(fresh)]
        p.update({"verses": chosen, "background": bg, "music": "spin-theme", "refs": [v["ref"] for v in chosen],
                  "title": f"{len(chosen)} verses"})
    else:
        raise SystemExit(f"unknown format {fmt}")
    return p


# -------------------------------------------------------------------- draw
def api_key():
    key = os.environ.get("GEMINI_API_KEY")
    env_file = arg("--env-file")
    if not key and env_file and os.path.exists(env_file):
        for line in open(env_file):
            if line.startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    return key  # None in the cloud: the environment adds the header itself


def draw(work):
    p = load(os.path.join(work, "work", "plan.json"))
    if p["format"] != "reveal":
        print("nothing to draw: only Monday's post has a photo drawn")
        return
    m = p["moment"]
    staged = os.path.join(POOLS, "staged", f"{p['date']}-{p['pick']}.jpg")
    if os.path.exists(staged) and "--redraw" not in sys.argv:
        # a photo Ric approved in advance for this date and moment: use it, draw nothing
        Image.open(staged).convert("RGB").save(os.path.join(work, "work", "photo.png"))
        p["staged"] = True
        dump(os.path.join(work, "work", "plan.json"), p)
        print(f"staged: using the approved photo {os.path.relpath(staged, ROOT)}; nothing drawn")
        return
    body = {"contents": [{"parts": [{"text": p["prompt"]}]}],
            "generationConfig": {"responseModalities": ["IMAGE"],
                                 "imageConfig": {"aspectRatio": m["aspect"], "imageSize": "2K"}}}
    headers = {"content-type": "application/json"}
    key = api_key()
    if key:
        headers["x-goog-api-key"] = key
    last = None
    for attempt in range(3):
        req = urllib.request.Request(API.format(model=MODEL), data=json.dumps(body).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                d = json.load(r)
            parts = d.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            images = [x["inlineData"] for x in parts if "inlineData" in x and not x.get("thought")]
            if not images:
                last = f"no image ({d.get('candidates', [{}])[0].get('finishReason')})"
                continue
            raw = os.path.join(work, "work", "photo-raw.bin")
            with open(raw, "wb") as f:
                f.write(base64.b64decode(images[-1]["data"]))
            import world_run  # the 11 AM tool's border trim: the model sometimes draws a print border
            im = world_run.trim_border(Image.open(raw).convert("RGB"))
            im.save(os.path.join(work, "work", "photo.png"))
            p["drawings"] = p.get("drawings", 0) + 1
            dump(os.path.join(work, "work", "plan.json"), p)
            print(f"drawn: {os.path.join(work, 'work', 'photo.png')} ({im.width}x{im.height}); drawings so far {p['drawings']}")
            return
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read()[:300].decode('utf-8', 'replace')}"
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:  # network hiccup: try again
            last = repr(e)
        time.sleep(6 * (attempt + 1))
    raise SystemExit(f"FAILED to draw: {last}")


# ------------------------------------------------------------------ render
def render(work):
    p = load(os.path.join(work, "work", "plan.json"))
    out = os.path.join(work, "out", "media")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    fmt = p["format"]
    items = []
    if fmt == "reveal":
        from formats import reveal
        m = p["moment"]
        photo = os.path.join(work, "work", "photo.png")
        if not os.path.exists(photo):
            raise SystemExit("no photo yet: run draw first")
        text_at = float(arg("--text-at", m.get("text_at", 0.46)))
        reveal.render(out, m["text"], m["ref"], photo, layout=m["layout"], text_at=text_at, col=m.get("col", 0.42))
        p["textAt"] = text_at
        items = [{"kind": "image", "file": f"{k}.jpg"} for k in range(1, 9)]
    elif fmt == "follow":
        from formats import follow_line
        s = p["set"]
        answers = [{"label": a["label"], "icon": a["icon"], "color": c.HUES[a["color"]]} for a in s["answers"]]
        verses = {a["label"]: {"text": a["text"], "ref": a["ref"], "for": a["for"]} for a in s["answers"]}
        paths = follow_line.render(out, answers, verses, seed=p["seed"], title=tuple(s["title"]))
        items = [{"kind": "image", "file": os.path.basename(x)} for x in paths]
    elif fmt == "zoom":
        from formats import zoom
        e = p["entry"]
        paths = zoom.render(out, e["text"], e["ref"], lead=e["lead"], hook=tuple(p["hook"]))
        items = [{"kind": "image", "file": os.path.basename(x)} for x in paths]
    elif fmt == "flip":
        from formats import flipbook
        e = p["entry"]
        paths = flipbook.render_sunrise(out, e["text"], e["ref"], title=p["heading"])
        items = [{"kind": "image", "file": os.path.basename(x)} for x in paths]
    elif fmt == "dove":
        _ensure([("imageio_ffmpeg", "imageio-ffmpeg")]) if not shutil.which("ffmpeg") else None
        from formats import dove_sound, traveling
        b = p["blessing"]
        paths = traveling.render_blessing(out, b["hook"], b["slides"], b["ref"], p["cta"])
        # harp music and wingbeats that follow the dove (Ric, 2026-10-11: the dove needs its sound)
        rows = traveling.timeline(traveling.blessing_points(b["slides"]), len(paths))
        dove_sound.add(out, rows, os.path.join(work, "work", "sound"))
        items = [{"kind": "video", "file": os.path.basename(x)} for x in paths]
    elif fmt == "reel":
        _ensure([("imageio_ffmpeg", "imageio-ffmpeg")]) if not shutil.which("ffmpeg") else None
        from formats import reel
        scene = os.path.join(SCENES, f"{p['background']}.mp4")
        reel.render(os.path.join(out, "reel.mp4"), [(v["text"], v["ref"]) for v in p["verses"]], scene)
        reel.cover(os.path.join(out, "cover.jpg"), scene)
        items = [{"kind": "reel", "file": "reel.mp4", "cover": "cover.jpg"}]
    p["items"] = items
    dump(os.path.join(work, "work", "plan.json"), p)
    total = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out))
    print(f"rendered {len(items)} item(s) for {NAMES[fmt]} in {out} ({total / 1e6:.1f} MB)")
    for it in items:
        print(" ", it["kind"], it["file"])


# ------------------------------------------------------------------ frames
def _ffmpeg():
    from formats.reel import ffmpeg_bin
    return ffmpeg_bin()


def _grab(video, seconds, out_jpg):
    subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-ss", f"{seconds:.2f}", "-i", video,
                    "-frames:v", "1", "-q:v", "3", out_jpg], check=True)


def _duration(video):
    r = subprocess.run([_ffmpeg(), "-i", video], capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "Duration:" in line:
            h, mi, se = line.split("Duration:")[1].split(",")[0].strip().split(":")
            return int(h) * 3600 + int(mi) * 60 + float(se)
    return 0.0


def frames(work):
    """The stills Claude reads back in the routine: few, chosen to show every word that will post."""
    p = load(os.path.join(work, "work", "plan.json"))
    media = os.path.join(work, "out", "media")
    check = os.path.join(work, "work", "check")
    shutil.rmtree(check, ignore_errors=True)
    os.makedirs(check)
    fmt, picks = p["format"], []
    if fmt == "reveal":
        picks = ["1.jpg", "8.jpg"]
    elif fmt == "follow":
        picks = ["1.jpg", "4.jpg", "5.jpg", "6.jpg", "7.jpg", "8.jpg"]
    elif fmt == "zoom":
        picks = ["1.jpg", "5.jpg"]
    elif fmt == "flip":
        picks = ["1.jpg", "10.jpg"]
    for f in picks:
        shutil.copy(os.path.join(media, f), os.path.join(check, f))
    if fmt == "reel":
        reel_mp4 = os.path.join(media, "reel.mp4")
        for k, t in enumerate((0.4, 3.6, 9.5), 1):
            _grab(reel_mp4, t, os.path.join(check, f"reel-{k}.jpg"))
        shutil.copy(os.path.join(media, "cover.jpg"), os.path.join(check, "cover.jpg"))
    if fmt == "dove":
        vids = sorted((f for f in os.listdir(media) if f.endswith(".mp4")), key=lambda f: int(f.split(".")[0]))
        for f in vids:
            d = _duration(os.path.join(media, f))
            when = d - 0.05 if f == vids[-1] else d * 0.5
            _grab(os.path.join(media, f), when, os.path.join(check, f.replace(".mp4", "-frame.jpg")))
    names = sorted(os.listdir(check))
    print(f"{len(names)} stills to read in {check}:")
    for n in names:
        print(" ", os.path.join(check, n))


# ------------------------------------------------------------ caption-check
def caption_check(work):
    p = load(os.path.join(work, "work", "plan.json"))
    path = os.path.join(work, "work", "caption.txt")
    if not os.path.exists(path):
        raise SystemExit(f"write {path} first")
    t = open(path, encoding="utf-8").read().strip()
    lines = t.splitlines()
    problems = []
    if len(lines[0]) >= 110:
        problems.append(f"line 1 is {len(lines[0])} characters; keep it under 110")
    if len(t) > 1200:
        problems.append(f"caption is {len(t)} characters; keep it under 1,200")
    if "—" in t:
        problems.append("an em dash; use a comma, a colon or a full stop")
    if "!" in t:
        problems.append("an exclamation mark; Chasten's voice is warm and calm")
    tags = lines[-1].split()
    if not tags or not all(x.startswith("#") for x in tags) or not 3 <= len(tags) <= 5:
        problems.append("the last line must be three to five hashtags and nothing else")
    elif any(x != x.lower() for x in tags):
        problems.append("hashtags must be lowercase")
    if "\U0001F56F️ Chasten is a free Bible app. chasten.ai" not in t:
        problems.append("missing the sign-off line")
    if p.get("format") != "reel":
        for r in p["refs"]:
            if r not in t:
                problems.append(f"missing the reference {r}")
    else:
        if "BSB" not in t:
            problems.append("say the verses are from the BSB")
    for x in problems:
        print("PROBLEM:", x)
    print("caption ok" if not problems else f"{len(problems)} problem(s)")
    sys.exit(1 if problems else 0)


# ------------------------------------------------------------------- media
def media(work):
    p = load(os.path.join(work, "work", "plan.json"))
    day = arg("--date") or p["date"]
    if p["format"] == "video":
        it = p["items"][0]
        code, size, sha = fingerprint(it["file"])
        if (code, size, sha) != (200, p["bytes"], p["sha256"]):
            raise SystemExit(f"NOT READY: the public video is not the one Ric approved (HTTP {code}, {size} bytes)")
        if fingerprint(it["cover"])[0] != 200:
            raise SystemExit("NOT READY: the cover is not public")
        print(json.dumps({"type": "reel", "items": [{"kind": "reel", "url": it["file"], "cover": it["cover"]}]}, indent=1))
        return
    out = {"type": "reel" if p["format"] == "reel" else ("video-carousel" if p["format"] == "dove" else "carousel"),
           "items": []}
    for it in p["items"]:
        entry = {"kind": it["kind"], "url": RAW.format(date=day, file=it["file"])}
        if it.get("cover"):
            entry["cover"] = RAW.format(date=day, file=it["cover"])
        out["items"].append(entry)
    print(json.dumps(out, indent=1))


# ----------------------------------------------------------------- package
def package(work):
    p = load(os.path.join(work, "work", "plan.json"))
    day = arg("--date") or p["date"]
    status_ = arg("--status", "failed")
    caption_path = os.path.join(work, "work", "caption.txt")
    caption = open(caption_path, encoding="utf-8").read().strip() if os.path.exists(caption_path) else ""
    post = {"date": day, "format": p["format"], "name": p["name"], "title": p.get("title", ""), "status": status_,
            "permalink": arg("--permalink"), "mediaId": arg("--media-id"), "note": arg("--note", ""),
            "refs": p["refs"] if p["format"] != "reel" else [], "verseCount": len(p["refs"]),
            "reelRefs": p["refs"] if p["format"] == "reel" else [],
            "items": [it["file"] for it in p.get("items", [])], "caption": caption}
    if p["format"] == "reveal":
        post.update({"moment": p["pick"], "drawn": p.get("drawings", 0), "cost": round(PRICE * p.get("drawings", 0), 2)})
    if p["format"] == "reel":
        post.update({"background": p["background"], "music": p["music"]})
    st = state()
    if status_ == "posted":
        st["lastPostId"] = day
        st["count"] = st.get("count", 0) + 1
    used = st.setdefault("used", {})
    if p.get("pick") is not None:
        key = p["format"]
        if p.get("reset"):
            used[key] = []
        used[key] = (used.get(key, []) + [p["pick"]])[-40:]  # a log only: tools/verses.py decides
    if p["format"] == "reel":
        st.setdefault("bg", []).append(p["background"])
        st["bg"] = st["bg"][-40:]
    if p["format"] == "reveal":
        st["cast"] = st.get("cast", 0) + p["people"]
    dump(os.path.join(work, "out", "post.json"), post)
    dump(os.path.join(work, "out", "morning-pointer.json"), st)
    print(f"packaged {day}: {status_}, {p['name']}, {len(post['items'])} item(s)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    cmd, work = sys.argv[1], sys.argv[2]
    os.makedirs(os.path.join(work, "work"), exist_ok=True)
    {"approve": approve, "status": status, "plan": plan, "draw": draw, "render": render, "frames": frames,
     "caption-check": caption_check, "media": media, "package": package}[cmd](work)
