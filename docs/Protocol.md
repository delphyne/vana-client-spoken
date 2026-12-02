# Mod to helper protocol

For helper mode only (the mod's Mode setting set to Helper): the developer's live-speech path. In audio mode, the
default, the mod plays installed packs and writes nothing but `misses.jsonl` when logging is on.

The helper **makes** each line's audio; the mod **plays** it, through the client, exactly as it plays a pack's
line. So everything about when a line sounds is the mod's and is the same in both modes: two speakers may talk over
one another, a speaker's next line waits for their own, a confirm cuts a line, the event's end stops everything,
auto-advance waits for the audio.

Both sides are on one machine and share two files in the mod's data folder
(`<client data>/mod-data/spoken/files/`; `make helper PROFILE=cutscenes` for the cutscene player's profile). The
audio itself is written to `helper/cache/` in this checkout, which the client sees as part of the mod's folder
because `make install` links the checkout into its mods folder. No sockets.

## `queue.jsonl` (the mod writes, the helper reads)

One JSON object per line, appended. The mod empties the file when it loads. The helper tails it and keeps its own
offset; if the file shrinks it starts over from the top, and on start-up it skips whatever is already there, so
old dialogue is never made.

A line to make:

```json
{"id": "1796180000-12", "speaker": "Iroha", "text": "Welcome, <player>.", "player": "Lion", "prompted": true, "message": 8317, "zone": 261, "t": 1796180042}
```

- `id` names the line in the helper's answers: the time the mod loaded and a count, so a reloaded mod's lines are
  never mistaken for an earlier load's.
- `speaker` is the name the client shows, `""` for narration, or `<player>` when the player's own character is
  the one talking.
- `text` is the line as a pack keys it: one line, the player's name replaced by `<player>` wherever it stands as a
  whole word. `player` is that name, so the live voice can say it; without it the helper says "adventurer", as
  a pack does.
- `prompted`, `message` (the message id), `zone` and `t` are for whoever reads the file; the helper ignores them.

Not wanted any more:

```json
{"cancel": "1796180000-12"}
{"stop": true, "reason": "release"}
```

`cancel` drops one line the helper has not made yet (the player confirmed past it). `stop` drops every line not
yet made (`reason`: `release` when the event ended, `command`, `mode`). A line already made is simply not played.

## `status.json` (the helper writes, the mod reads)

Rewritten whole, atomically (a temporary file, then a rename).

```json
{"state": "generating", "id": "1796180000-14", "backend": "kokoro-mlx", "t": 1796180043.2,
 "ready": {"1796180000-12": "helper/cache/6cd4...e7.wav", "1796180000-13": "helper/cache/dc81...5b.wav"},
 "failed": {"1796180000-11": "stage direction only"}}
```

- `ready`: line id to its audio, a path relative to the mod's folder (what `audio.play` takes). The file is whole
  before it is named.
- `failed`: line id to why it has no audio (a line that is only a stage direction, an engine error). The mod logs
  it as a miss with the reason `helper`.
- Both remember the latest 64 lines.
- `state` is `idle` or `generating`, with `id` the line being made; `backend` is the engine; `t` is when the file
  was written. `//spoken status` shows them.
- `lexicon_error` is present while the helper's last attempt to reload `helper/lexicon.yaml` failed; it holds the
  message, and the previous lexicon stays in use.

The mod reads this ten times a second while it waits on any line, and not at all otherwise.

## Order

The helper makes lines one at a time, oldest first. The mod gives a line its place in its speaker's turn when the
line arrives, not when its audio does, so a speaker's lines sound in the order they were said even if a later one
is made first (a cached line is instant). The helper never advances the game; only the mod sends input.
