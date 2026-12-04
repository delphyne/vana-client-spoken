# vana-client-spoken: Spoken, a vana-client mod that reads NPC dialogue aloud, and the pipeline that builds its
# audio packs.
#
# The mod (mod.toml, init.lua, lib/):
#   make install     check and test the mod, then link this folder into vana-client's mods folder as "spoken"
#   make uninstall   remove that link
#   make check       Lua syntax and stray globals (luac), mod.toml's rules (tools/check.py), then the tests of the
#                    mod and of the pipeline
#   make test        the mod's tests alone: test/run.lua under plain Lua (lib/, and init.lua against stand-ins)
#   make test-python the pipeline's tests alone (helper/ and tools/, unittest). On macOS the three that open a
#                    review window (which takes the focus there) run only when that window's code has
#                    uncommitted work, or with GUI=1
#   make stubs       LuaLS stubs of the client's API into stubs/ (and a .luarc.json), for an editor (needs vana-client)
#   make enable [PROFILE=cutscenes] [OTHER=1] [GRANTS=1]
#                    switch Spoken on in a client profile and grant it its permissions (tools/enable.py): the
#                    player's own profile, or the cutscene player's. With a client running it stops, since the
#                    client writes its config when it closes: OTHER=1 says that client uses another profile,
#                    GRANTS=1 writes only the grants
#
# tools/check.py uses the standard library only (3.11 or newer, for tomllib).
#
# MODS_DIR overrides where the client keeps its mods; MOD_NAME the link's name, which is the mod's id (/lua load spoken).
#
# The pipeline (helper/, tools/):
#   make venv        build .venv (Python 3.12 via uv) with the TTS engines and PyYAML
#   make venv-cuda   add the CUDA build of onnxruntime so Kokoro runs on an NVIDIA GPU
#   make voices      download the Kokoro model and a few Piper voices
#   make census      rebuild helper/census.json from a LandSandBoat checkout (LSB=path)
#   make nouns [MISSIONS=rov] [ONLY=1]
#                    rank the proper nouns in the game's dialogue for the lexicon (data/),
#                    a storyline's words first; ONLY=1 keeps just the words its cutscenes speak
#                    (ROV=1 is the old spelling of MISSIONS=rov ONLY=1)
#   make review-lexicon   go through them, listening, and build helper/lexicon.yaml: a window
#                    with a table of every word, new and in the lexicon, filtered by status,
#                    storyline, and speaker (CLI=1 for the terminal loop instead; ENTRIES=1
#                    reviews the existing entries, ENTRY=Word starts at one)
#   make pack VERSION=0.1 [PACK=rhapsodies] [MISSIONS=rov [CHAPTER=1] | SOURCE="quests/jeuno ..."] [LIMIT=N] [DRY=1] [FORCE=1] [BACKEND=moss]
#                    (SOURCE names tools/corpus.py sources in place of a mission folder; a line of
#                    dialogue with no speaker stops the build, and DRY=1 says where they are)
#                    (CHAPTER=1 packs one chapter of the storyline, the missions named 1-..., as a pack
#                    of its own called <pack>-ch1: make render, readiness, pack and release all take it,
#                    so a storyline can be rendered and released a chapter at a time)
#                    (BACKEND=moss runs under .venv-moss; MOSS_TEMPERATURE, MOSS_N_VQ, MOSS_INT8,
#                    MOSS_CODEC=cpu32|gpu16 tune it, see helper/moss.py)
#                    build an audio pack: audio/<pack>/<generator>/ (the engine's family), the zip beside it,
#                    and packs/<pack>/<version>/manifest.json plus packs/index.json to commit
#   make release VERSION=0.1 [PACK=rhapsodies] [CHAPTER=1] [GENERATOR=kokoro|moss|elevenlabs] [GH_REPO=owner/name]
#                    upload that zip as a GitHub Release (tag <pack>-<generator>-<version>) with gh
#   make helper      run the live speech helper for the mod's Helper mode ([PROFILE=cutscenes] for the
#                    cutscene player's client; BACKEND=piper to pick an engine; auto takes Kokoro on MLX on
#                    Apple silicon)
#   make venv-mlx    Apple silicon: build .venv-mlx (.venv's packages plus mlx-audio) for the kokoro-mlx
#                    (live) and moss-mlx (packs) backends
#   make say TEXT="..." [SPEAKER=Iroha] [RAW=1] [FRESH=1]   speak one line once; FRESH ignores the cache
#   make venv-qwen   build .venv-qwen (Python 3.12) with qwen-tts (torch, CUDA) and kokoro-onnx
#   make spike-qwen [LIMIT=N] [RAW=1] [FRESH=1]
#                    render a fixed set of Rhapsodies lines through Kokoro and Qwen3-TTS into
#                    data/spike/listen.html, to judge a Qwen3 backend by ear (tools/spike_qwen3.py)
#   make elevenlabs-key   store the ElevenLabs API key in the keyring (macOS Keychain or secret-tool); the
#                    keyring prompts for it, unseen. ELEVENLABS_API_KEY overrides it (helper/elevenlabs.py)
#   make elevenlabs-check   read the account, spending nothing: plan, characters left, voice slots, voices,
#                    models; says which permissions a restricted key still lacks
#   make elevenlabs-describe [ONLY=Name] [WRITE=1] [QUALITY=high]
#                    set the stored description of each voice in the ffxi collection to the prompt
#                    voice_designs.yaml composes; without WRITE it only lists what differs. Changes what
#                    is written about a voice, never how it sounds; needs a key with voices_write
#   make render [RENDER_SCENE=261:34 | MISSIONS=rov [CHAPTER=1] | SOURCE=quests/jeuno] [SPEAKER=Name] [BUDGET=N] [GO=1] [RELOCK=1]
#                    ElevenLabs for a pack's lines, each asked for with the script around it: reports per
#                    voice what is already kept in masters/elevenlabs/ and what the rest would cost, and
#                    with GO=1 sends for the rest (billed). Stops before sending on a speaker with no voice
#                    in the ffxi collection, or over BUDGET or the month's allowance (characters). Voice ids
#                    are locked in helper/elevenlabs_voices.json; RELOCK=1 takes a re-made voice's new id.
#                    Then make pack BACKEND=elevenlabs assembles from what is kept and never sends
#   make readiness [MISSIONS=rov [CHAPTER=1] | SOURCE=quests/jeuno]
#                    what stands between a storyline and its pack, a row a mission or quest in story order:
#                    its scenes, lines, lines with no speaker, speakers with no ElevenLabs voice, audio kept
#                    and characters still to send; then the scripts with no scene at all. Free: it reads the
#                    game's files, the voice lock and the masters, and asks the service nothing
#   make elevenlabs-compare [SCENE=261:34] [GO=1] [MODEL=eleven_v4] [DIALOGUE_MODEL=] [CONTEXT=any|same] [WAY=] [LIMIT=N]
#                    one scene through ElevenLabs three ways, to hear whether the script around a line
#                    improves its reading: each line alone, each line with the lines around it as context,
#                    and the scene as a dialogue cut back into lines (tools/elevenlabs_compare.py). Without
#                    GO it prints the plan and its characters and sends nothing; GO=1 is billed, and writes
#                    audio/compare/<zone>-<event>/index.html to listen from. Replies are kept, so a second
#                    run sends only what changed. Needs Iroha's and Balamor's voices in the ffxi collection
#   make voice-prompts [ONLY=Name] [QUALITY=high]
#                    print each own voice's prompt from helper/voice_designs.yaml in the form ElevenLabs
#                    asks for, to paste into its voice design. QUALITY is the level the prompt asks for
#                    ("High quality."); it also goes to the four targets below, which compose the same prompt
#   make design-voices [ONLY=Name] [CHANGED=1] [FRESH=1] [ADOPT=dir]
#                    turn helper/voice_designs.yaml into reference clips with Qwen3 VoiceDesign
#                    (helper/voices/moss/refs/); voices with no clip, plus changed ones with CHANGED
#   make audit-voices [ONLY=Name] [CHANGED=1] [FRESH=1]
#                    which voices lack a clip, which a design-voices run with those flags would
#                    design and why, which are stale but kept, and which are current
#   make listen-voices   a page with every designed voice and its description, to listen to
#   make review-voices   a window to edit the voices, grouped by race: each pool voice (shared by the
#                    speakers hashed onto it) and each own voice (with its accent, persona, and emotion);
#                    see and copy the prompt, audition, regenerate, accept, save with no take, or reset
#                    (auditions need .venv-qwen; without it the window opens under .venv to edit and save);
#                    move a pool speaker to another casting group (helper/cast_groups.yaml); filter by
#                    status for the burn-down of own voices whose prompt is still to do, or by race, gender,
#                    storyline, or a partial name; and hear a voice say one of its speaker's lines through
#                    MOSS (needs .venv-moss) (tools/voice_review.py)
#   make voice-stories   rebuild helper/voice_stories.json: each speaker's lines per storyline, and a few to hear
#   make cast-scenes [SOURCE=missions | SOURCE="missions/rov quests/jeuno"] [DRY=1]
#                    keep two speakers of one scene off the same pool voice, and report the scenes
#                    a pool is too small for, with what would clear them: per group, each pool size with
#                    the fewest who would then need a voice of their own (searched exhaustively), and the
#                    line with the fewest voices still to make: a voice in the ElevenLabs lock is made,
#                    and a speaker with lines already rendered stays on that voice, a voice of their own
#                    for one being the last choice (helper/cast_scenes.json; needs make corpus first). SOURCE
#                    keeps to part of the corpus (missions: every mission, no quest); a speaker named
#                    in helper/cast_voices.yaml (speaker: pool voice) is never moved
#   make corpus [SOURCE=missions/rov]
#                    extract what a source says (a mission folder, a quest region, a companion; all of
#                    them without SOURCE), each line classed: the text into data/corpus/, the counts
#                    into helper/corpus/ (tools/corpus.py; helper/exclude.yaml is what is never voiced)
#   make audit-corpus SOURCE=quests/jeuno [SHOW=narration] [SPEAKER=Name] [SAMPLES=12]
#                    what each exclude rule dropped, and samples of what stayed
#   make venv-moss   build .venv-moss with MOSS-TTS from a checkout (MOSS_DIR=~/scm/github/OpenMOSS/MOSS-TTS)
#   make spike-moss [LIMIT=N] [FRESH=1] [INT8=1]
#                    the same lines through MOSS-TTS-Local, cloned from the Qwen-designed clips, with
#                    the lexicon's IPA; adds columns to the same page (tools/spike_moss.py)

REPO := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))

MOD_NAME ?= spoken
PYTHON ?= python3
LUA ?= lua
LUAC ?= luac
# vana-client, for `make stubs`: the release build in a vana-client checkout beside this one by default.
VANA_CLIENT_REPO ?= $(CURDIR)/../vana-client
VANA_CLIENT ?= $(VANA_CLIENT_REPO)/target/release/vana-client
# vana-client's data folder (dirs::data_dir): macOS ~/Library/Application Support, Linux $XDG_DATA_HOME or
# ~/.local/share; its mods are in vana-client/mods there.
UNAME := $(shell uname -s)
ifeq ($(UNAME),Darwin)
  DATA_DIR := $(HOME)/Library/Application Support
else
  DATA_DIR := $(if $(XDG_DATA_HOME),$(XDG_DATA_HOME),$(HOME)/.local/share)
endif
MODS_DIR ?= $(DATA_DIR)/vana-client/mods
LINK = $(MODS_DIR)/$(MOD_NAME)
LUA_FILES := init.lua $(wildcard lib/*.lua)

# The TTS engines need onnxruntime, which has no wheel for the system
# Python yet, so they live in a Python 3.12 venv that uv builds. The helper
# runs with the venv's python when it exists and the system python3 otherwise
# (espeak-ng or dry run only).
UV ?= $(firstword $(wildcard $(HOME)/.local/bin/uv) $(shell command -v uv 2>/dev/null))
VENV := $(REPO)/.venv
VENV_QWEN := $(REPO)/.venv-qwen
VENV_MOSS := $(REPO)/.venv-moss
MOSS_DIR ?= $(HOME)/scm/github/OpenMOSS/MOSS-TTS
# Apple silicon: .venv-mlx (make venv-mlx) is .venv's packages plus mlx-audio, so it is used for everything once
# it exists; Kokoro and MOSS run on the Mac's GPU from it.
VENV_MLX := $(REPO)/.venv-mlx
PY := $(firstword $(wildcard $(VENV_MLX)/bin/python) $(wildcard $(VENV)/bin/python) python3)
# whose vana-client the helper serves: own (the player's profile) or cutscenes (the cutscene player's)
PROFILE ?= own
VOICES := $(REPO)/helper/voices
PIPER_VOICES ?= en_US-lessac-medium en_US-amy-medium en_GB-alan-medium
KOKORO_URL := https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
BACKEND ?= auto
# the quality level a voice's prompt asks for: "<Quality> quality." (helper/designs.py)
QUALITY ?= high
# The moss backend lives in its own venv (torch 2.9.1, transformers 5) with its
# models under helper/voices/moss/hf; every other backend uses .venv.
# moss-mlx (Apple silicon) keeps the same models folder and runs under .venv-mlx.
ENGINE_PY := $(if $(filter moss,$(BACKEND)),HF_HOME="$(VOICES)/moss/hf" PYTORCH_ALLOC_CONF=expandable_segments:True $(VENV_MOSS)/bin/python,$(if $(filter moss-mlx,$(BACKEND)),HF_HOME="$(VOICES)/moss/hf" $(VENV_MLX)/bin/python,$(PY)))

# onnxruntime-gpu 1.32 is built against CUDA 13; these pip packages supply the
# libraries and onnxruntime.preload_dlls() finds them, so no system CUDA is
# needed. The driver must support CUDA 13 (nvidia-smi shows the version).
CUDA_PKGS := onnxruntime-gpu "nvidia-cuda-runtime>=13,<14" nvidia-cudnn-cu13 "nvidia-cublas>=13,<14" \
	"nvidia-cufft>=12" "nvidia-curand>=10" "nvidia-cuda-nvrtc>=13,<14" "nvidia-nvjitlink>=13,<14"

# a whole LandSandBoat clone (the scripts' reader needs data/enums): the cutscene player's, else the older checkout
LSB ?= $(firstword $(wildcard $(HOME)/.cache/vana-cutscenes/lsb) $(HOME)/scm/github/LandSandBoat/server)
# The system python3 when it has PyYAML (Fedora's does), else the venv's
# (Homebrew's python3 has none and will not take one): for the tests and
# the tools that read the hand-kept YAML files.
SYS_PY := $(shell python3 -c 'import yaml' 2>/dev/null && echo python3 || echo "$(PY)")

.DEFAULT_GOAL := help
.PHONY: help install uninstall enable check check-python test test-python stubs helper say venv venv-mlx venv-cuda venv-qwen spike-qwen elevenlabs-key elevenlabs-check elevenlabs-describe elevenlabs-compare render readiness voice-prompts design-voices audit-voices listen-voices review-voices voice-stories cast-scenes corpus audit-corpus venv-moss spike-moss voices census nouns review-lexicon pack release

help:
	@echo "The mod:"
	@echo "  make install             check and test the mod, then link it into $(MODS_DIR) as '$(MOD_NAME)'"
	@echo "  make uninstall           remove that link"
	@echo "  make enable              switch Spoken on in a client profile and grant its permissions [PROFILE=cutscenes]"
	@echo "  make check               Lua syntax and globals, mod.toml's rules, the mod's tests and the pipeline's"
	@echo "  make test                the mod's tests alone ($(LUA) test/run.lua)"
	@echo "  make test-python         the pipeline's tests alone (helper/ and tools/) [GUI=1: the window tests even with their code unchanged, macOS]"
	@echo "  make stubs               LuaLS stubs of the client's API, for an editor"
	@echo ""
	@echo "Setup:"
	@echo "  make venv                build .venv (Python 3.12 via uv) with the TTS engines and PyYAML"
	@echo "  make venv-mlx            Apple silicon: .venv-mlx, for Kokoro (live), MOSS (packs) and Qwen3 (voice design) on the Mac's GPU"
	@echo "  make venv-cuda           add the CUDA build of onnxruntime to .venv (NVIDIA)"
	@echo "  make venv-qwen           build .venv-qwen for Qwen3 voice design (NVIDIA; on Apple silicon venv-mlx does this)"
	@echo "  make venv-moss           build .venv-moss with MOSS-TTS from a checkout (NVIDIA)"
	@echo "  make voices              download the Kokoro model and a few Piper voices"
	@echo ""
	@echo "What the game says:"
	@echo "  make corpus              extract and class every line of a source, or of all of them [SOURCE=missions/rov]"
	@echo "  make audit-corpus        what each exclude rule dropped, and samples of what stayed (SOURCE=quests/jeuno)"
	@echo "  make census              rebuild helper/census.json (each speaker's race, sex and model) from LandSandBoat"
	@echo "  make readiness           per mission, what its pack still lacks: voices, audio, speakers [MISSIONS=rov [CHAPTER=1] | SOURCE=...]"
	@echo ""
	@echo "Pronunciation:"
	@echo "  make nouns               rank the proper nouns in the dialogue for the lexicon [MISSIONS=rov] [ONLY=1]"
	@echo "  make review-lexicon      window: listen to each word and build helper/lexicon.yaml [CLI=1] [ENTRIES=1]"
	@echo ""
	@echo "Voices and casting:"
	@echo "  make review-voices       window: edit, audition and accept each pool and own voice; move speakers between groups"
	@echo "  make listen-voices       a page with every designed voice and its description, to listen to"
	@echo "  make audit-voices        which voices lack a clip, which are stale, which are current [ONLY=Name] [CHANGED=1]"
	@echo "  make design-voices       make the reference clips from helper/voice_designs.yaml with Qwen3 (.venv-qwen or .venv-mlx) [ONLY=Name] [CHANGED=1]"
	@echo "  make voice-prompts       print each own voice's prompt, to paste into ElevenLabs' voice design [ONLY=Name]"
	@echo "  make voice-stories       rebuild each speaker's lines per storyline, and a few to hear"
	@echo "  make cast-scenes         keep two speakers of one scene off the same pool voice [SOURCE=missions] [DRY=1]"
	@echo ""
	@echo "ElevenLabs:"
	@echo "  make elevenlabs-key      store the API key in the keyring"
	@echo "  make elevenlabs-check    read the account, spending nothing: plan, characters left, voices, models"
	@echo "  make elevenlabs-describe set each voice's stored description from its design [ONLY=Name] [WRITE=1]"
	@echo "  make render              report what is kept and what the rest costs; GO=1 sends (billed) [RENDER_SCENE=261:34 | MISSIONS=rov [CHAPTER=1]]"
	@echo "  make elevenlabs-compare  one scene three ways, to compare by ear; GO=1 sends (billed) [SCENE=261:34]"
	@echo ""
	@echo "Packs and speech:"
	@echo "  make pack                build an audio pack (VERSION=0.1) [PACK=rhapsodies] [MISSIONS=rov [CHAPTER=1]] [BACKEND=moss|elevenlabs] [DRY=1]"
	@echo "  make release             upload a pack's zip as a GitHub Release (VERSION=0.1) [CHAPTER=1] [GENERATOR=kokoro|moss|elevenlabs]"
	@echo "  make helper              run the live speech helper for the mod's Helper mode [PROFILE=cutscenes] [BACKEND=piper]"
	@echo "  make say                 speak one line once (TEXT=\"...\") [SPEAKER=Iroha] [RAW=1] [FRESH=1]"
	@echo "  make spike-qwen          a fixed set of lines through Kokoro and Qwen3, as a page to judge by ear"
	@echo "  make spike-moss          the same lines through MOSS, added to that page"
	@echo ""
	@echo "Every option of each target is described at the top of the Makefile."

check-python:
	@command -v $(PYTHON) >/dev/null || { echo "$(PYTHON) not found: install Python 3.11 or newer" >&2; exit 1; }
	@$(PYTHON) -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11 or newer is needed (tomllib); found " + sys.version.split()[0])'

check: check-python
	@if command -v $(LUAC) >/dev/null; then \
	  for f in $(LUA_FILES); do $(LUAC) -p $$f || exit 1; done && echo "Lua syntax ok" && tools/check-globals.sh $(LUAC); \
	else \
	  echo "$(LUAC) not found, Lua syntax not checked"; \
	fi
	@$(PYTHON) -I tools/check.py mod.toml
	@$(MAKE) --no-print-directory test
	@$(MAKE) --no-print-directory test-python

test:
	@command -v $(LUA) >/dev/null || { echo "$(LUA) not found: the tests need a Lua 5.4 (or newer) interpreter" >&2; exit 1; }
	@$(LUA) test/run.lua

# The pipeline's tests need PyYAML: the system python3 when it has it, else the venv's (make venv).
TEST_PY ?= $(SYS_PY)
test-python:
	@$(TEST_PY) -I -c 'import yaml' 2>/dev/null || { echo "$(TEST_PY) has no PyYAML: make venv builds a Python that has" >&2; exit 1; }
	$(if $(GUI),SPOKEN_GUI_TESTS=1 )$(TEST_PY) -I -m unittest discover -s helper -p 'test_*.py'
	$(if $(GUI),SPOKEN_GUI_TESTS=1 )$(TEST_PY) -I -m unittest discover -s tools -p 'test_*.py'

# A link, not a copy: `git pull` here updates the mod, and /lua reload $(MOD_NAME) loads it. An existing link is
# repointed; anything else under that name is left alone.
install: check
	@mkdir -p "$(MODS_DIR)"
	@if [ -L "$(LINK)" ]; then \
	  ln -sfn "$(CURDIR)" "$(LINK)" && echo "relinked $(LINK) -> $(CURDIR)"; \
	elif [ -e "$(LINK)" ]; then \
	  echo "$(LINK) exists and is not a link: move it away first, or install under another name: make install MOD_NAME=..." >&2; exit 1; \
	else \
	  ln -s "$(CURDIR)" "$(LINK)" && echo "linked $(LINK) -> $(CURDIR)"; \
	fi
	@echo "In the client: Config > Settings > Mods, switch on Spoken, grant it automation, then /lua load $(MOD_NAME) (or log in again)."

uninstall:
	@if [ -L "$(LINK)" ] && [ "$$(readlink "$(LINK)")" = "$(CURDIR)" ]; then \
	  rm "$(LINK)" && echo "removed $(LINK)"; \
	elif [ -e "$(LINK)" ] || [ -L "$(LINK)" ]; then \
	  echo "$(LINK) is not a link to this folder; left alone" >&2; exit 1; \
	else \
	  echo "$(LINK) is not installed"; \
	fi

enable: check-python
	@$(PYTHON) -I tools/enable.py $(if $(PROFILE),--profile $(PROFILE)) $(if $(OTHER),--other-profile) $(if $(GRANTS),--grants-only)

stubs:
	@[ -x "$(VANA_CLIENT)" ] || { echo "$(VANA_CLIENT) not found: build vana-client, or make stubs VANA_CLIENT_REPO=/path/to/vana-client" >&2; exit 1; }
	@mkdir -p stubs && "$(VANA_CLIENT)" lua-stubs --out stubs/vana.lua 2>/dev/null
	@printf '{\n  "runtime.version": "Lua 5.4",\n  "workspace.library": ["stubs"],\n  "workspace.ignoreDir": ["stubs"]\n}\n' > .luarc.json
	@echo "stubs/vana.lua and .luarc.json written (both ignored by git)"

# The pipeline. Each recipe below is one shell command, so an exit inside it ends the target.

# Run the live speech helper for the mod in a vana-client profile (the mod's Mode setting must be Helper).
helper:
	$(ENGINE_PY) -I helper/spoken_helper.py --profile $(PROFILE) --backend $(BACKEND)

# Apple silicon: Kokoro (live) and MOSS (packs) on the Mac's GPU through mlx-audio, with everything .venv has.
# Kokoro's text goes through kokoro-onnx's phonemiser, as on the other backends; misaki is only what mlx-audio's
# Kokoro imports. The models download from Hugging Face on first use.
venv-mlx:
	@if [ "$$(uname -sm)" != "Darwin arm64" ]; then echo "venv-mlx is for Apple silicon; use make venv here" >&2; exit 1; fi; \
	if [ -z "$(UV)" ]; then echo "uv not found; install it with: brew install uv" >&2; exit 1; fi; \
	[ -x "$(VENV_MLX)/bin/python" ] || "$(UV)" venv "$(VENV_MLX)" --python 3.12; \
	"$(UV)" pip install --python "$(VENV_MLX)/bin/python" mlx-audio "misaki[en]" kokoro-onnx piper-tts pyyaml

say:
	@if [ -z "$(TEXT)" ]; then echo 'usage: make say TEXT="Welcome to Vana'"'"'diel." [SPEAKER=Iroha] [RAW=1]' >&2; exit 1; fi; \
	$(ENGINE_PY) -I helper/spoken_helper.py --backend $(BACKEND) --say "$(TEXT)" --speaker "$(SPEAKER)" $(if $(RAW),--no-lexicon) $(if $(FRESH),--fresh)

venv:
	@if [ -z "$(UV)" ]; then \
		echo "uv not found; install it with: python3 -m pip install --user uv" >&2; exit 1; \
	fi; \
	[ -x "$(VENV)/bin/python" ] || "$(UV)" venv "$(VENV)" --python 3.12; \
	"$(UV)" pip install --python "$(VENV)/bin/python" piper-tts kokoro-onnx pyyaml

# System python3 (Fedora ships PyYAML); the venv works too once built.
census:
	$(SYS_PY) -I helper/census.py --lsb "$(LSB)" --client --report

# Reads the client's dialogue DATs and decodes one storyline's scenes
# (MISSIONS, the same folder name `make pack` takes); Kokoro IPA needs the
# venv. ONLY=1 limits the list to that pack's words.
nouns data/proper_nouns.tsv:
	$(PY) -I tools/proper_nouns.py --lsb "$(LSB)" --missions $(if $(ROV),rov,$(MISSIONS)) $(if $(or $(ROV),$(ONLY)),--only)

# One file per unique speaker and line, Opus, with a manifest; the WAV cache
# in helper/cache makes a rebuild cost only what changed.
# The audio itself is never committed (audio/ is ignored): the manifest and
# index are, and `make release` puts the zip on a GitHub Release whose URL the
# index already names. GH_REPO is the owner/name that URL points at.
PACK ?= rhapsodies
MISSIONS ?= rov
# CHAPTER=1 is one chapter of the storyline: the source missions/rov:1 (tools/storylines.py), and a pack of its
# own, <pack>-ch1, so that a storyline can be rendered, checked, packed and released a chapter at a time.
STORY = missions/$(MISSIONS)$(if $(CHAPTER),:$(CHAPTER))
PACK_NAME = $(PACK)$(if $(CHAPTER),-ch$(CHAPTER))
GH_REPO ?= delphyne/vana-client-spoken
# the generator a release is of: the engine's family, as the builder names the pack's folder
GENERATOR ?= $(if $(filter moss moss-mlx,$(BACKEND)),moss,$(if $(filter elevenlabs,$(BACKEND)),elevenlabs,kokoro))
RELEASE = $(PACK_NAME)-$(GENERATOR)-$(VERSION)
pack:
	@if [ -z "$(VERSION)" ]; then echo 'usage: make pack VERSION=0.1 [PACK=rhapsodies] [MISSIONS=rov] [CHAPTER=1] [LIMIT=N] [DRY=1] [FORCE=1]' >&2; exit 1; fi; \
	$(ENGINE_PY) -I tools/build_pack.py $(PACK_NAME) $(VERSION) $(if $(SOURCE),$(foreach s,$(SOURCE),--source $(s)),--source $(STORY)) --backend $(BACKEND) --lsb "$(LSB)" \
		--repo $(GH_REPO) $(if $(LIMIT),--limit $(LIMIT)) $(if $(DRY),--dry-run) $(if $(FORCE),--force)

release:
	@if [ -z "$(VERSION)" ]; then echo 'usage: make release VERSION=0.1 [PACK=rhapsodies] [CHAPTER=1] [GENERATOR=kokoro|moss|elevenlabs] [GH_REPO=owner/name]' >&2; exit 1; fi; \
	test -f audio/$(RELEASE).zip || { echo "audio/$(RELEASE).zip is missing; run make pack first" >&2; exit 1; }; \
	$(PY) -I tools/build_pack.py $(PACK_NAME) $(VERSION) --generator $(GENERATOR) --notes > audio/$(RELEASE).notes && \
	gh release create $(RELEASE) audio/$(RELEASE).zip \
		$(wildcard audio/$(RELEASE)-voices.zip) --repo $(GH_REPO) \
		--title "$(PACK_NAME) $(VERSION) ($(GENERATOR) voices)" --notes-file audio/$(RELEASE).notes

# Interactive: a accept, r repeat, j reject and type IPA, s skip, e example, q quit;
# a Tk window with buttons and an IPA palette when a display is there, else the
# terminal. Resumes where it left off (data/review_progress.json).
review-lexicon: data/proper_nouns.tsv data/word_stories.json
	$(PY) -I helper/review.py --backend $(BACKEND) $(if $(CLI),--cli) $(if $(ENTRIES),--entries) $(if $(ENTRY),--entry "$(ENTRY)")

venv-cuda: venv
	"$(UV)" pip uninstall --python "$(VENV)/bin/python" onnxruntime onnxruntime-gpu
	"$(UV)" pip install --python "$(VENV)/bin/python" $(CUDA_PKGS)
	"$(VENV)/bin/python" -c "import onnxruntime as o; o.preload_dlls(); print(o.get_available_providers())"

# Qwen3-TTS needs torch, which is several GB and brings its own CUDA runtime,
# so it gets a venv of its own; deleting .venv-qwen undoes the experiment.
# Kokoro goes in too (onnxruntime-gpu and the same CUDA 13 wheels as venv-cuda)
# so one interpreter renders both sides. The models (two 1.7B checkpoints,
# about 3.4 GB each) download from Hugging Face into helper/voices/qwen3/hf
# the first time the spike runs. torch and torchaudio must be the same
# release (qwen-tts pins neither, and a mismatched torchaudio fails to load
# its C library); the CUDA 12.8 wheels on PyPI still cover Turing cards.
# qwen-tts also pulls the CPU onnxruntime, which shares files with the GPU
# build, so both come out and the GPU one goes back in, as venv-cuda does.
QWEN_TORCH := torch==2.10.0 torchaudio==2.10.0
venv-qwen:
	@if [ -z "$(UV)" ]; then \
		echo "uv not found; install it with: python3 -m pip install --user uv" >&2; exit 1; \
	fi; \
	[ -x "$(VENV_QWEN)/bin/python" ] || "$(UV)" venv "$(VENV_QWEN)" --python 3.12; \
	"$(UV)" pip install --python "$(VENV_QWEN)/bin/python" $(QWEN_TORCH) qwen-tts soundfile pyyaml kokoro-onnx && \
	"$(UV)" pip uninstall --python "$(VENV_QWEN)/bin/python" onnxruntime onnxruntime-gpu && \
	"$(UV)" pip install --python "$(VENV_QWEN)/bin/python" $(CUDA_PKGS) && \
	"$(VENV_QWEN)/bin/python" -c "import torch, torchaudio; print('torch', torch.__version__, torchaudio.__version__, 'cuda', torch.cuda.is_available())"

spike-qwen:
	@test -x "$(VENV_QWEN)/bin/python" || { echo ".venv-qwen is missing; run make venv-qwen" >&2; exit 1; }; \
	HF_HOME="$(VOICES)/qwen3/hf" PYTORCH_ALLOC_CONF=expandable_segments:True \
		"$(VENV_QWEN)/bin/python" -I tools/spike_qwen3.py \
		$(if $(LIMIT),--limit $(LIMIT)) $(if $(RAW),--also-raw) $(if $(FRESH),--fresh)

# Standard library only, so the system python3 will do (docs/ElevenLabs-Handoff.md).
elevenlabs-key:
	@python3 -I helper/elevenlabs.py key

elevenlabs-check:
	@python3 -I helper/elevenlabs.py check

elevenlabs-describe:
	@$(PY) -I helper/elevenlabs.py describe --quality "$(QUALITY)" $(if $(ONLY),--only "$(ONLY)") $(if $(WRITE),--write)

# ElevenLabs for packs (tools/elevenlabs_render.py). Without GO it reports and sends nothing.
render:
	@$(PY) -I tools/elevenlabs_render.py $(if $(RENDER_SCENE),--scene $(RENDER_SCENE),$(if $(SOURCE),$(foreach s,$(SOURCE),--source $(s)),--source $(STORY))) \
		--lsb "$(LSB)" $(if $(SPEAKER),--speaker "$(SPEAKER)") $(if $(BUDGET),--budget $(BUDGET)) $(if $(GO),--go) $(if $(RELOCK),--relock) \
		$(if $(MODEL),--model $(MODEL))

# What a storyline's pack still lacks, mission by mission (tools/readiness.py). Reads; sends nothing.
readiness:
	@$(PY) -I tools/readiness.py $(if $(SOURCE),$(firstword $(SOURCE)),$(STORY)) --lsb "$(LSB)"

SCENE ?= 261:34
elevenlabs-compare:
	@$(PY) -I tools/elevenlabs_compare.py $(SCENE) $(if $(GO),--go) $(if $(MODEL),--model $(MODEL)) \
		$(if $(DIALOGUE_MODEL),--dialogue-model $(DIALOGUE_MODEL)) $(if $(CONTEXT),--context $(CONTEXT)) \
		$(if $(WAY),--way $(WAY)) $(if $(LIMIT),--limit $(LIMIT))

# The prompts ElevenLabs' voice design is given by hand (docs/ElevenLabs-Handoff.md).
voice-prompts:
	@$(PY) -I tools/design_voices.py --prompts --quality "$(QUALITY)" $(if $(ONLY),--only "$(ONLY)")

# Reference clips for the MOSS backend (docs/MOSS-Backend-Handoff.md), designed
# by Qwen3 in .venv-qwen. ADOPT=data/spike/ref keeps clips already heard.
# Under .venv-qwen (torch, NVIDIA) when it is there, else .venv-mlx (Apple silicon, Qwen through mlx-audio).
design-voices:
	@if [ -x "$(VENV_QWEN)/bin/python" ]; then py="$(VENV_QWEN)/bin/python"; \
	elif [ -x "$(VENV_MLX)/bin/python" ]; then py="$(VENV_MLX)/bin/python"; \
	else echo "no Qwen here: run make venv-qwen (NVIDIA) or make venv-mlx (Apple silicon)" >&2; exit 1; fi; \
	HF_HOME="$(VOICES)/qwen3/hf" PYTORCH_ALLOC_CONF=expandable_segments:True \
		"$$py" -I tools/design_voices.py --quality "$(QUALITY)" \
		$(if $(ONLY),--only "$(ONLY)") $(if $(CHANGED),--changed) $(if $(FRESH),--fresh) $(if $(ADOPT),--adopt "$(ADOPT)")

audit-voices:
	$(PY) -I tools/design_voices.py --audit --quality "$(QUALITY)" $(if $(ONLY),--only "$(ONLY)") $(if $(CHANGED),--changed) $(if $(FRESH),--fresh)

listen-voices:
	$(PY) -I tools/design_voices.py --review --quality "$(QUALITY)"

# Under .venv-qwen when it is there. Without it (a machine with no NVIDIA
# card cannot build it) the window still opens under .venv to edit the
# designs and show their prompts; only Audition and Regenerate need Qwen.
review-voices:
	@if [ -x "$(VENV_QWEN)/bin/python" ]; then py="$(VENV_QWEN)/bin/python"; \
	elif [ -x "$(VENV_MLX)/bin/python" ]; then py="$(VENV_MLX)/bin/python"; \
	elif [ -x "$(VENV)/bin/python" ]; then py="$(VENV)/bin/python"; \
		echo ".venv-qwen is missing: opening under .venv to edit designs and prompts; auditions need make venv-qwen" >&2; \
	else echo "no venv: run make venv (to edit) or make venv-qwen (to audition too)" >&2; exit 1; fi; \
	HF_HOME="$(VOICES)/qwen3/hf" PYTORCH_ALLOC_CONF=expandable_segments:True \
		"$$py" -I tools/voice_review.py --quality "$(QUALITY)"

# Needs the client and a LandSandBoat checkout, like make pack; system python3.
# Writes helper/voice_stories.json and data/word_stories.json (for review-lexicon).
voice-stories data/word_stories.json:
	$(SYS_PY) -I tools/voice_stories.py --lsb "$(LSB)"

# Reads the extracted corpus (make corpus) and moves pooled speakers who share
# a scene onto different voices of their pool: helper/cast_scenes.json, then
# helper/voices.json. DRY=1 only reports; SOURCE=missions reads only that part
# of the corpus; helper/cast_voices.yaml names the speakers who stay put.
cast-scenes:
	$(SYS_PY) -I tools/cast_scenes.py $(foreach s,$(SOURCE),--source $(s)) $(if $(DRY),--dry-run)

# The same needs. Without SOURCE every source is extracted and the exclude
# rules that matched nothing are named.
corpus:
	$(SYS_PY) -I tools/corpus.py --lsb "$(LSB)" extract $(if $(SOURCE),$(SOURCE),--all --stale)

audit-corpus:
	@if [ -z "$(SOURCE)" ]; then echo "usage: make audit-corpus SOURCE=quests/jeuno [SHOW=narration] [SPEAKER=Name]" >&2; exit 1; fi
	$(SYS_PY) -I tools/corpus.py --lsb "$(LSB)" audit $(SOURCE) $(if $(SHOW),--show $(SHOW)) \
		$(if $(SPEAKER),--speaker "$(SPEAKER)") $(if $(SAMPLES),--samples $(SAMPLES))

# MOSS-TTS is installed from its checkout (pip -e) because it is not on PyPI;
# it pins torch 2.9.1+cu128, so it cannot share .venv-qwen. The model
# (OpenMOSS-Team/MOSS-TTS-Local-Transformer, about 6 GB) downloads into
# helper/voices/moss/hf on the first run.
venv-moss:
	@if [ -z "$(UV)" ]; then \
		echo "uv not found; install it with: python3 -m pip install --user uv" >&2; exit 1; \
	fi; \
	[ -d "$(MOSS_DIR)" ] || git clone --depth 1 https://github.com/OpenMOSS/MOSS-TTS.git "$(MOSS_DIR)"; \
	[ -x "$(VENV_MOSS)/bin/python" ] || "$(UV)" venv "$(VENV_MOSS)" --python 3.12; \
	"$(UV)" pip install --python "$(VENV_MOSS)/bin/python" --torch-backend cu128 -e "$(MOSS_DIR)[torch-runtime]" soundfile pyyaml bitsandbytes && \
	"$(VENV_MOSS)/bin/python" -c "import torch, transformers; print('torch', torch.__version__, 'transformers', transformers.__version__, 'cuda', torch.cuda.is_available())"

spike-moss:
	@test -x "$(VENV_MOSS)/bin/python" || { echo ".venv-moss is missing; run make venv-moss" >&2; exit 1; }; \
	HF_HOME="$(VOICES)/moss/hf" PYTORCH_ALLOC_CONF=expandable_segments:True \
		"$(VENV_MOSS)/bin/python" -I tools/spike_moss.py \
		$(if $(LIMIT),--limit $(LIMIT)) $(if $(FRESH),--fresh) $(if $(INT8),--int8)

voices: venv
	mkdir -p "$(VOICES)/piper" "$(VOICES)/kokoro"
	"$(VENV)/bin/python" -m piper.download_voices --download-dir "$(VOICES)/piper" $(PIPER_VOICES)
	@for f in kokoro-v1.0.onnx voices-v1.0.bin; do \
		if [ ! -s "$(VOICES)/kokoro/$$f" ]; then \
			echo "downloading $$f"; curl -sSL -o "$(VOICES)/kokoro/$$f" "$(KOKORO_URL)/$$f" || exit 1; \
		fi; \
	done
