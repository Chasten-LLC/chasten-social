#!/usr/bin/env python3
"""
Footage may come back, a little (Ric, 2026-12-23: the same manger shot had turned up in
almost every video; b-roll and some scenes can be recycled, "just limit it"; a scene as
prominent as baby Jesus in the manger gets noticed). studio/footage.json remembers every AI
clip, the videos it went into and what it shows. A video claims its clips before it is
built, and the claim is refused if

  - b-roll comes back before 5 other videos have gone by, or for a fourth video;
  - more than a quarter of a video's clips have been seen before;
  - a standout scene comes back: its clip never does, and a new take of the same scene
    waits for 20 other videos. Mark one with "!": Baby_x.mp4=!manger.

    python3 tools/footage.py claim <video> <clip>=<scene> [<clip>=!<scene> ...] [--dry]
    python3 tools/footage.py list

A clip is known by Google Flow's id in its file name. Claiming a video again replaces its
earlier claim. The 7 AM verse reel needs no claim: tools/morning.py shows every background in
studio/spin once before any comes back.
"""

import json
import os
import re
import sys

LEDGER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "studio", "footage.json")
BROLL_GAP = 5
BROLL_USES = 3
SEEN_SHARE = 0.25
STANDOUT_GAP = 20


def load():
    if not os.path.exists(LEDGER):
        return {"videos": []}
    with open(LEDGER, encoding="utf-8") as f:
        return json.load(f)


def clip_id(name):
    """Flow's id for a clip, so a renamed or resized copy is still the same clip."""
    base = os.path.splitext(os.path.basename(name))[0]
    m = re.search(r"_([0-9a-f]{8})(?:_\d+p)?$", base)
    return m.group(1) if m else base.lower()


def problems(book, video, clips):
    """Every reason this video may not use these clips. clips: [(file name, scene)]."""
    others = [v for v in book["videos"] if v["video"] != video]
    used, shown = {}, {}      # clip -> the videos it was in; standout scene -> the last video to show it
    for i, v in enumerate(others):
        for c in v["clips"]:
            used.setdefault(clip_id(c["clip"]), []).append(i)
            if c["scene"].startswith("!"):
                shown[c["scene"]] = i
    out, seen = [], set()
    for name, scene in clips:
        key, was = clip_id(name), used.get(clip_id(name), [])
        if was:
            seen.add(key)
        if scene.startswith("!"):
            if was:
                out.append(f"{name} is a standout scene and was already in {others[was[-1]]['video']}")
            elif scene in shown and len(others) - 1 - shown[scene] < STANDOUT_GAP:
                out.append(f"{name}: {scene[1:]} was just seen in {others[shown[scene]]['video']}")
        elif len(was) >= BROLL_USES:
            out.append(f"{name} has been in {len(was)} videos already")
        elif was and len(others) - 1 - was[-1] < BROLL_GAP:
            out.append(f"{name} was just seen in {others[was[-1]]['video']}")
    if len(seen) > SEEN_SHARE * len({clip_id(n) for n, _ in clips}):
        out.append(f"{len(seen)} of its clips have been seen before; a quarter is the most")
    return out


def claim(video, clips, dry=False):
    book = load()
    bad = problems(book, video, clips)
    if bad:
        raise SystemExit("footage refused:\n  " + "\n  ".join(bad))
    if not dry:
        book["videos"] = [v for v in book["videos"] if v["video"] != video]
        book["videos"].append({"video": video, "clips": [{"clip": n, "scene": s} for n, s in clips]})
        with open(LEDGER, "w", encoding="utf-8") as f:
            json.dump(book, f, ensure_ascii=False, indent=1)
            f.write("\n")
    print(f"footage: {len(clips)} clips for {video}, within the limits")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--dry"]
    if args[:1] == ["list"]:
        for v in load()["videos"]:
            print(f"{v['video']}: " + ", ".join(sorted({c['scene'] for c in v['clips']})))
    elif args[:1] == ["claim"] and len(args) > 2 and all("=" in a for a in args[2:]):
        claim(args[1], [tuple(a.split("=", 1)) for a in args[2:]], "--dry" in sys.argv)
    else:
        raise SystemExit(__doc__)
