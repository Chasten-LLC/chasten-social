# chasten-social

Everything the daily Chasten Instagram post needs, and the public home of the
cards it publishes.

A Claude Code cloud routine fires daily at 12:00 UTC (7:00am America/Chicago
during daylight saving), builds that weekday's interactive post (see "The 7 AM
post" below), commits it here under morning/<date>, and publishes it to Instagram
from its public GitHub URLs. A second routine posts at 11 AM. Both run in
Anthropic's cloud, so they do not need any particular machine awake.

Until 2026-10-08 the 7 AM post was a carousel of verse cards over photos
(tools/ig_run.py, posts/<date>, docs/routine-prompt-2026-09.md); that system is
kept for its history but no routine runs it.

## Why everything lives in git

This repo is the single source of truth on purpose. The system used to keep its
code, fonts, photos and rotation state in an Artifact database, but every read
that wrote a file to disk raised a permission prompt, and those grants do not
persist between runs. An unattended 7am run cannot answer a prompt, so it would
stall. Keeping it all in git means the routine reads files it already has and
touches no permissioned API. Zero prompts.

## Layout

```
studio/config/settings.json      caption rules, hashtags, audio map, email rules
studio/state/pointer.json        rotation state, the only file the run mutates
studio/verses/sets.json          the verse sets, in rotation order
studio/library/backgrounds.json  the photos in rotation: ink, scrim, dim, credit
studio/library/backgrounds-retired.json  the earlier pool, kept to restore
studio/bg/<id>.jpg               background photos, cut to 1080x1350
tools/ig_run.py                  orchestration: bootstrap, plan, render, preview, package
tools/chasten_cards.py           the renderer
tools/add_backgrounds.py         cuts new photos for Instagram and adds them
tools/assets/fonts/*.ttf         Literata and Inter
tools/assets/img/*.png           wordmarks
posts/<YYYY-MM-DD>/1.jpg 2.jpg ...    the published cards, one per slide
posts/<YYYY-MM-DD>/post.json           what was posted, with caption and permalink
docs/routine-prompt.md           the prompt the routine runs
```

Public URL pattern:

```
https://raw.githubusercontent.com/Chasten-LLC/chasten-social/main/posts/<YYYY-MM-DD>/1.jpg
```

## Backgrounds

Since 2026-09-29 the photos in rotation are the app's Verse of the Day photos,
so the feed looks like the app. To add more, put the originals in a folder and
run:

```bash
python3 tools/add_backgrounds.py ~/Downloads/chasten-florals
```

It cuts each photo to 1080x1350 around its subject (a `FOCUS_X` override fixes
the rare wrong pick), chooses light or dark ink from how bright the verse area
is, and gives busy or patchy photos an extra `dim` veil so the verse always
reads. Photos already in the pool are skipped. The earlier pool is listed in
`studio/library/backgrounds-retired.json`; its photos are still in `studio/bg`.

## Verse sets

Every set carries at least three verses, so every carousel has three verse
cards and the follow card. Story sets (kind `narrative`) keep their key verse
first and add the verses that finish the moment; the reel builder reads only
the first `verseCount` of them, so a story's reel is unchanged.

## Running it by hand

```bash
W=$PWD/.igrun
rm -rf "$W"; mkdir -p "$W/db" "$W/work"
cp -r studio/config studio/state studio/verses studio/library "$W/db/"
python3 tools/ig_run.py bootstrap "$W"
CHASTEN_DATE=$(date +%F) python3 tools/ig_run.py plan "$W"
python3 tools/ig_run.py render "$W"
python3 tools/ig_run.py preview "$W"
```

Needs Pillow. `render` reads backgrounds from `studio/bg` via `CHASTEN_REPO`,
defaulting to the parent of the work directory.

## The routine

Managed at https://claude.ai/code/routines

Cron is UTC and does not follow daylight saving, so `0 12 * * *` is 7:00am
Central only during daylight time. It needs to move to `0 13 * * *` when Central
returns to standard time on 2026-11-01.

## The week (Ric, 2026-12-23)

| When | Post |
|---|---|
| 7 AM, any day | The video Ric approved for that date, when there is one |
| 11 AM, any day | The carousel Ric approved for that date (`world/<date>/staged.json`), when there is one |
| Everything else | Rest |

**Approved videos.** Finished videos are made on the Mac and pushed to the `reel-media` branch.
Once Ric says yes to a video and its day, `python3 tools/morning.py approve W --date D ...` writes
`approved/<date>.json` with the caption, the public URLs and the file's fingerprint. That morning
the 7 AM task posts it, and refuses anything but the exact file he watched. No record, no post.

The cloud makes nothing by itself. The verse reel is built on the Mac with
`python3 tools/morning.py plan W --date D --format reel` and `render W`, then queued like any other
video, with `--bg <background>` so its scene rests before it comes back.

## The 7 AM post

`tools/morning.py` plans, draws (Mondays), renders, checks and records the post;
`docs/routine-prompt.md` holds the live routine's instructions: the cloud task reads
that file from main on every run, so an edit pushed to main is live the next morning.
Ric stopped everything the cloud made by itself on 2026-12-23; `WEEK` in `tools/morning.py` has
every day as `rest`, and the code and pools stay.

| Day | Format | What it is |
|---|---|---|
| Mon, stopped | Swipe to reveal | A candid photo of young women of faith, mosaic to sharp, the verse revealed inside it. The photo is drawn by gemini-3-pro-image each week (about $0.13), unless Ric approved one in advance in `studio/morning/staged/<date>-<moment>.jpg` |
| Tue, stopped | Follow the line | A question, four answers, four colored lines that tangle across slides to four verses |
| Wed, stopped | Swipe to zoom in | "You're THIS close to..." and a verse between the fingertips of a halftone hand |
| Queued by hand | Stop on your verse | An 11.5 second reel: 44 verses spin past over a slow moving scene with a wheel's tick, slow down and land on one that stays. Holding the screen stops on another |
| Fri, stopped | Hold the dots: sunrise | A ten-frame flipbook of a drawn sunrise that ends on a morning verse |
| Sun, stopped | The traveling dove | A carousel of short videos: a dove flies through a blessing, one verse per slide |

The formats are in `tools/formats/`, drawn in code with the app's colors and fonts
(Literata, Caveat, Inter; their OFL licences sit beside them) and the app's Lucide
icons (ISC). Everything they say comes from the pools in `studio/morning/`. After
editing a pool, run `python3 tools/check_morning.py`: it proves every verse word for
word against the app's BSB (`../chasten-bible-app/assets/bible/bible.db`) and
enforces each format's limits. The reel's scenes are AI footage from Google Flow in
`studio/spin/` (11.7 s, 1080 x 1920, 30 fps; add one and it joins the turn), each
shown once before any comes back. Every other AI clip goes through `tools/footage.py`, which limits
how soon footage and standout scenes may return; its music, tick and
chime are the `spin-*` files in `studio/audio/`, made with ElevenLabs.
Instagram accepts videos straight from raw.githubusercontent URLs (tested
2026-10-08), so reels and video carousels use the same hosting as images.

State: `studio/state/morning-pointer.json` remembers what each format used, so
nothing repeats until a pool's cycle ends. Slack hears about every post through
`morning/<date>/post.json`.

## The 11 AM post: Scripture in the world

A second routine, "Chasten 11 AM Instagram post" (`0 16 * * *`, 11:00am Central in
daylight time; move it to `0 17 * * *` on 2026-11-01), posts a carousel of photographs
with one short line placed in each scene: a billboard, a cafe chalkboard, a note on a
dashboard, a departure board. Its prompt is `docs/world-routine-prompt.md`, which must
match the live one.

Since 2026-10-08 the weekday decides two things:

| Day | 11 AM post |
|---|---|
| Mon | Scripture in the world, warm film color |
| Tue | Scripture in the world, black and white |
| Wed | Share: "Saw this and thought of you" |
| Thu | Share: "Send this to your person" |
| Fri | Scripture in the world, golden hour |
| Sat | Scripture in the world, warm film color |
| Sun | Share: "A blessing for your week" ("Hello, October." on a month's first Sunday) |

- **Looks** are `LOOKS` and `WEEK_LOOKS` in `tools/world_run.py`: the look sets both
  the drawing's style and the finish (`grade`). Black and white stays one day a week.
- **Share days are stopped** (Ric, 2026-12-23): `REST_DAYS` in `tools/world_run.py`. They ran `tools/share_run.py` (`world_run.py status` prints `share`). Each
  is one or two drawn photos with a line set in real type, then the verse on the
  app's dark card and a call to send it. Pools, prompts and caption rules live in
  `studio/share/`; every verse is checked by `tools/check_morning.py`. On Thursday the
  second photo is drawn from the first, so it is the same couple. If a share post
  cannot be finished, the routine falls back to a regular world post that day.
  State is `studio/state/share-pointer.json`; records still land in `world/<date>/`.

- **Lines** live in `studio/world/lines.json`. Most are word-for-word BSB fragments;
  `python3 tools/check_world_lines.py` checks every one against the app's Bible
  (`../chasten-bible-app/assets/bible/bible.db`) and must pass before a line ships.
  Two a day are our own conversational lines, printed with the verse they come from.
  Those are never signed "God", never presented as Scripture, and never promise what
  Scripture does not.
- **Scenes** live in `studio/world/scenes.json`. Every scene forbids other words, and
  boards state their row count, or the model adds headers and nonsense letters.
  Scenes never include a phone, app or website screen: Scripture on a screen must look
  like Chasten's own app.
- **Drawing** is Google's `gemini-3-pro-image`, about $0.13 a slide at 2K. The key is an
  API credential on the routines' shared cloud environment (header `x-goog-api-key`,
  host `generativelanguage.googleapis.com`), so no file or variable holds it. On a Mac,
  `tools/world_run.py` reads `GEMINI_API_KEY` or `--env-file`.
- **Checking:** the routine reads every slide back, and `world_run.py verify` compares
  the words with the plan. A failed slide is redrawn once and then left out.
- **Staging:** a post Ric approves in advance goes in `world/<date>/` with its cards
  and a `staged.json`; the routine publishes it as is that day.
- **State** is `studio/state/world-pointer.json` (theme rotation, the lines and scenes
  of the last posts). Records live in `world/<date>/post.json`, which triggers the
  Slack notice.

Try a day's plan without drawing: `python3 tools/world_run.py plan /tmp/w --date 2026-10-01`.

## Mood first: every picture feels like its verse

Ric, 2026-10-13, after friends found a turkey leg swung like a club beside "Taste and see that
the LORD is good" jarring: the image's mood must match the verse it carries. The rule is to
pair by mood, never by an object that echoes a word (food with "taste", flowers with
"flowers", fire with "light"), and no pranks or slapstick beside a verse that is not
lighthearted.

- **Monday reveal:** every moment in `studio/morning/monday.json` has a `mood`; the drawing
  prompt states it and the routine checks the photo carries it (a second miss fails the post).
- **Wednesday and Thursday shares:** each entry's `mood` picks the scene or the couple's moment
  (`studio/share/*.json`), and the prompt states it.
- **World posts:** `studio/world/scenes.json` tags the few scenes with a strong feel. "Lively"
  scenes never carry a comfort or rest line, "hushed" scenes never carry a joy line
  (`world_run.suits`).
- `tools/check_morning.py` fails on a missing mood, a gag word in a non-lighthearted moment, or
  a world line with no suitable scene; `tools/check_fresh.py` fails on any mood clash it plans.

## Fresh Scripture across both posts

Ric, 2026-10-08: "material should be fresh as much as possible." The rules live in
`tools/verses.py`, which reads what has gone out from the posts' own records
(`posts/`, `morning/`, `world/`), so there is no second state to keep in step:

- **Never twice in one post.** Every planner picks distinct verses.
- **Never in both of a day's posts,** a reel's 45 verses included.
- **Weekly pools take turns.** Each 7 AM format and share day runs its pool in order,
  the entry that went out longest ago first. A verse lives in one weekly pool, once
  (`tools/check_morning.py` fails otherwise), so fixed pools never collide.
- **The world post steers.** Its pool is the large, flexible one: it leaves alone
  every verse a weekly post will carry in the next 13 days (`world_run.upcoming`),
  rests each verse at least 21 days when it can (then 14, 7), and takes the
  longest-rested first.
- **Approved posts hold their verse** from the day they are staged.
- **Reels** rotate within their own pool and count for their own day only.

`python3 tools/check_fresh.py --weeks 26` plays both routines forward from the real
records with the planners themselves and fails on any repeat within a post or a day.
On 2026-10-08, over a simulated year, it showed: no repeats in a post or a day; verses
rest a median of 21 days; after the first two weeks (while the 11 AM leaves its old
daily pace) one verse came back within two weeks, once, at 10 days, from the 11 AM's
small set of our own lines. Back-to-back reels still share about 25 of their 45
verses: the reel pool (66) is the one to grow next.

## The word reel: the app's Hebrew or Greek word of the day

**Stopped 2026-12-23:** its cloud task is off. New word reels are made on the Mac and go out as
approved videos. What follows describes the old one.

A third daily post, at 7 AM Central beside the 7 AM post (Ric, 2026-11-10): a 14 second
reel of the app's own Verse of the Day with the Hebrew or Greek word behind one of its
words, the word said twice by the native voice the app plays, over one quiet theme. It is
set by code from the app's bank, so the Scripture is exact and the reel shows the verse the
app shows that day.

- **Made and posted each morning** (Ric, 2026-11-17: every day the app has a word, no
  approval step). `docs/word-routine-prompt.md` (must equal the live routine) checks out
  this repo and the app at release/next, runs `tools/word_render.py today`, which refuses a
  reel that fails any measured check (words equal the bank and the BSB, layout and ink in
  the safe area, every glyph in its face, an Instagram-ready mp4 with no edit list, the
  theme and the word at the approved levels), commits it to `word/<date>/`, posts it once
  with `tools/word_reel.py`, and leaves `word/<date>/post.json` for Slack. Dry run:
  `docs/word-routine-dry-run.md`.
- **On a Mac**, `word_render.py render` makes any run of days (or `--ids all`, every
  entry) and `review` puts them on one page, to look before they post.
- **Starts by itself.** Until production readers on both iPhone and Android have sent
  the app's `today_verse_cards_shown` event (counted in PostHog), it posts nothing. The
  first morning they have, `studio/state/word-switch.json` turns on and never turns off.
- **Fresh Scripture.** The app's calendar fixes the reel's verse, so `word/calendar.json`
  names the coming 90 days' verses and `tools/verses.py` holds each for its own day; the
  7 AM and 11 AM posts step around it. `tools/check_fresh.py` plays it forward.
- **Faces.** Literata and Inter as everywhere; Hebrew in Noto Serif Hebrew (OFL), a file
  here so the cloud and a Mac draw the same letters.

## The dashboard

The "Chasten Instagram Studio" artifact still holds the history written before
this migration. It is no longer updated by the run. Post records now live beside
their cards in `posts/<date>/post.json`.
