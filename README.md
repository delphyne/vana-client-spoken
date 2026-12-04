# Spoken for vana-client

> **Work in progress. Not usable yet.** The mod is written against two additions to vana-client's mod API that
> are not in the client yet (see "State"), and there is no audio pack in the new layout. There is no release.

A [vana-client](https://github.com/lenonk/vana-client) mod for Final Fantasy XI that reads NPC dialogue aloud with
AI-generated voices, inspired by the [Spoken](https://www.curseforge.com/wow/addons/spoken) addon for World of
Warcraft by rustykey ([source](https://github.com/rusty-key/spoken-wow), [site](https://spoken.quest/)). When an
NPC talks, you hear them. It began as a Windower 4 addon,
[ffxi-spoken](https://github.com/delphyne/ffxi-spoken); this repo carries that project's history and continues it.

## How it is meant to work

FFXI's dialogue is static text in the game's data files. The mod is told each message the client shows, with its
speaker, swaps your character's name for `<player>`, looks the speaker and text up in the audio packs installed
under `audio/`, and plays the file. A line no pack has is silent. Nothing is generated on the player's machine:
the voices are produced ahead of time from the game's own text and shipped as packs, one per storyline.

- A line is cut only when you move past it or the scene ends. A line that arrives by itself does not cut the one
  before it: where two people talk over one another, you hear both. Nobody talks over themself, though: a
  speaker's next line waits until their own line has ended.
- Narration (lines with no speaker) is spoken too; there is a setting to switch it off.
- A pack can be installed from more than one speech engine at once (`audio/<pack>/<engine>/`), and the Voices
  setting picks which you hear: ElevenLabs, MOSS or Kokoro, or the best installed. A line the chosen engine's
  packs lack is spoken from another's.
- Auto-advance (off by default) confirms a waiting line once everything sounding has finished.
- `Music Under Voices` caps the music (50% of full volume unless changed) from an event's first spoken line until the
  event ends, and leaves music that is already quieter alone. It needs the client's `audio.duck_music` (our branch
  `mod-music-duck`); without it the music is untouched.
- `Log Missed Lines` writes each line no pack has to `misses.jsonl` in the mod's data folder, with the zone, the
  event, the message id, and the nearest lines the packs do have.
- Settings are on the mod's page in the client (or `/lua set spoken <key> <value>`): `enabled`, `narration`,
  `auto_advance`, `volume`, `duck`, `log`, `generator`, `mode`. Commands: `//spoken stop | status | packs | reload |
  test <name> : <text> | debug`.

Two parts:

- **The mod** (`mod.toml`, `init.lua`, `lib/`).
- **The pipeline** (`tools/`, `helper/`), run by a developer: it reads the dialogue, the event scripts and the
  NPC names from the client's data files, works out who says each line, casts a voice for each speaker, and
  renders packs. `helper/spoken_helper.py` is also the live path behind the `helper` mode: the mod writes each
  line to a queue file, the helper synthesises it, and the mod plays the result as it plays a pack's line.

The designs: [docs/Audio-Packs.md](docs/Audio-Packs.md) (packs), [docs/Event-Decoding-Handoff.md](docs/Event-Decoding-Handoff.md)
(who says what), [docs/Voice-Handoff.md](docs/Voice-Handoff.md) (the original record),
[docs/Protocol.md](docs/Protocol.md) (the helper's files). The docs were written for the Windower addon and are
being brought over; where one disagrees with this page, this page is newer.

## State

| Piece | State |
| --- | --- |
| The mod's logic (`lib/`: pack index, the lines sounding, the miss log) | written, tested outside the game |
| The mod's glue (`init.lua`) | written; plays a test scene in the client from a pack |
| Client: a `message` / `message_end` event per line, with speaker, message id and whole text | on our fork's `mod-message-event` branch, not in a release |
| Client: `audio.play` returning a handle, `audio.stop` / `playing` / `volume`, Ogg Opus, the `sound_end` event | on our fork's `mod-audio-handles` branch, not in a release |
| Speaker attribution from the data files | works; names set by a scene itself (the rename opcodes Seekers of Adoulin uses for its cast) are decoded |
| Pack builder | writes the mod's layout, `audio/<pack>/<generator>/manifest.json`, for a whole storyline or one chapter of it (`make pack CHAPTER=1`); nothing is released yet |
| Packs | one test scene, built here with Kokoro and with MOSS. Rhapsodies of Vana'diel chapter 1 (missions 1-1 to 1-18, 528 lines) is built with ElevenLabs voices as `rhapsodies-ch1` 0.1, not released: it is still to be checked in game. Rhapsodies 0.1 with Kokoro exists in the Windower addon's layout only |
| Live speech (helper mode) | written, on Apple silicon too (Kokoro on MLX); not yet tried in the client |
| Pack engines on a Mac | MOSS and the Qwen3 voice designer run on MLX |

## Development

```
make install        # check, then link this folder into vana-client's mods folder as "spoken"
make enable         # switch Spoken on in the client's config and grant it automation (PROFILE=cutscenes for the cutscene player)
make check          # Lua syntax and globals, mod.toml's rules, the Lua and Python tests
make venv           # Python 3.12 venv with kokoro-onnx and piper-tts (needs uv)
make voices         # download the Kokoro model and three Piper voices (~500 MB)
make corpus         # extract and class what each storyline says (data/corpus/, never committed)
make venv-mlx       # Apple silicon: the same plus mlx-audio, for Kokoro and MOSS on the Mac's GPU
make helper         # run the live speech helper (PROFILE=cutscenes for the cutscene player); set the mod's Mode to Helper
make say TEXT="Welcome to Vana'diel." SPEAKER=Iroha   # hear one line: lexicon, casting, engine
```

The Makefile's head lists the rest. The pipeline expects the retail client's files (found under the Lumoria
flatpak on Linux or a CrossOver bottle on macOS), a [LandSandBoat](https://github.com/LandSandBoat/server) checkout
at `~/scm/github/LandSandBoat/server` (for which events belong to which mission or quest, and each NPC's race and
sex: the data files hold neither) and [XiEvents](https://github.com/atom0s/XiEvents) at
`~/scm/github/atom0s/XiEvents`. The game's text and the audio are never committed.

The engines need onnxruntime, which has no wheel for the system Python yet,
so `make venv` builds a Python 3.12 venv with
[uv](https://github.com/astral-sh/uv) (`python3 -m pip install --user uv`
if you don't have it). Models land in `helper/voices/<engine>/`, generated
audio in `helper/cache/`; both are gitignored. `helper/voices.json` maps a
speaker name to a voice per engine, with `default` as the fallback and `""`
for narration. It is generated by `helper/cast.py`, which groups every NPC in
Balloon's portrait set by race, sex, and age band and spreads each group over
its voice pool per engine; fix a miscast there and re-run it rather than
editing the JSON. A character with twenty lines or more has a voice of their
own in `helper/voice_designs.yaml` instead of a pool voice. Kokoro voice
names start with language and sex (`am_adam`, `bf_emma`, `jf_alpha`); Piper
voices are fetched by name with `python -m piper.download_voices`.

Speakers not named in voices.json are cast from `helper/census.json`, which
`make census` builds from a [LandSandBoat](https://github.com/LandSandBoat/server)
checkout (`LSB=path`): the server's NPC data carries each humanoid NPC's race
and sex, and `helper/casting.py` maps race to the same voice pools cast.py
uses. Non-humanoid models (moogles, beasts, Iroha's unique model) have no
race and fall through to the default until they are cast by name. The
report `make census` prints takes the Rhapsodies of Vana'diel speakers from
the event decoder and says which are still uncast.

Some cutscene lines are shown with no name, with `???`, or with a
placeholder: every zone keeps a `???` actor that speaks for whoever is still
off screen, usually just before that character's first named line.
`helper/cast_as.yaml` names who is really speaking, by zone and entity id,
and the pack builder renders the line in that voice while the lookup key
keeps the name the game shows.
### Pronunciation

`helper/lexicon.yaml` fixes words the engines mispronounce. An entry is
either a respelling, or `ipa:` in espeak-style IPA with an optional hand
`spell:`. Piper and Kokoro are sent the IPA as phonemes (Piper reads
`[[ipa]]` natively; for Kokoro the helper phonemises the rest of the line
and splices the IPA in); engines that cannot take phonemes get the
respelling, derived from the IPA by `helper/respell.py` when no `spell:` is
given. An entry applies to every engine unless it names the ones it is for
(`backends: [kokoro, piper, espeak]`): MOSS and Qwen say laughs and grunts
right on their own, so those entries are kept from them. It is applied before synthesis and before the cache key, so editing
an entry regenerates only the lines it touches, and the running helper
reloads the file within a second of a save. Stage directions in a line
("<Sigh>", "<Sniffle, sob>") are never given to an engine; they stay in
the text the addon looks audio up by. The lexicon is built from the game's own text rather than by waiting to be
surprised in play:

1. `make nouns` decodes every zone's dialogue table from the client, ranks
   the proper nouns by how often they are spoken with one storyline's text
   first (`MISSIONS=rov`, Rhapsodies of Vana'diel, by default; `wotg` for
   Wings of the Goddess), and writes `data/proper_nouns.tsv` with Kokoro's
   unaided IPA and an example line for each. `make nouns MISSIONS=wotg
   ONLY=1` keeps only the words that storyline's cutscenes actually speak,
   as decoded from the client's event files, so the review covers that
   pack's vocabulary and nothing else.
2. `make review-lexicon` opens a window with a table of every word: that
   list and every lexicon entry, with its status (new, lexicon, skipped,
   deleted, or covered by a longer entry), uses, storylines, speakers, and
   IPA. A search box finds a word by any part of it, filters narrow the
   table by status, storyline, and speaker (`data/word_stories.json`, which
   `make voice-stories` builds and the target builds when missing), and a
   column header sorts by that column. Picking a row shows the word, its
   counts, an example line, the engine's IPA and the lexicon's, and speaks
   it. `a` accepts the pronunciation (a new entry, or the existing one in
   place, its comment kept), `r` repeats it, `s` skips a word the engine
   already says right, `d` deletes an entry, `e` plays the example line;
   each then moves to the next row of the table, `b` back to the word
   looked at before (even one the filters now hide), Up and Down move
   through the table without choosing, and `q` quits. Each has a button
   too. To replace a reading, type IPA in the field (`j` jumps there) or
   click glyphs from the palette below it, which shows every symbol the
   lexicon accepts with a word that has that sound; Enter plays what you
   built, and `a` then accepts it. A check box per engine sets the entry's
   `backends:` limit (all checked is none; the Interjection button keeps a
   laugh or grunt from moss and qwen), written with the accept; the table's
   `for` column shows it. Without a display,
   or with `make review-lexicon CLI=1`, the same keys work in the terminal,
   one word at a time (`ENTRIES=1` walks the existing entries instead).
   Progress is kept in `data/review_progress.json`.
3. The running helper reloads the lexicon within a second of each accept,
   and `make say TEXT="..."` checks any line on demand. To hear an entry, `make say TEXT="..."` speaks one line
through the same lexicon, casting, and engine as live playback and prints
what the engine was given; add `RAW=1` to hear the unrespelled text for
comparison, `SPEAKER=<NPC name>` to hear it in that character's voice, and
`FRESH=1` to regenerate a line the cache already has.

`make venv-cuda` installs onnxruntime's CUDA 13 build and the NVIDIA runtime
libraries as pip packages, so nothing is needed system-wide beyond a driver
that supports CUDA 13. The helper prints which device Kokoro landed on at
start-up; without CUDA it falls back to the CPU silently.
