"""FFXI dialogue text, the Python side (docs/Event-Decoding-Handoff.md, step 5).

Two jobs, both on raw Shift-JIS bytes:

- `clean(raw)` is `text.lua`'s `text.clean` ported step for step, so a
  line taken from the client's dialogue DAT cleans to the same string the
  addon writes to its queue when the chat log shows that line. That
  equality is what lets a pack file be found by speaker plus text.
  Substitution order mirrors text.lua and Balloon: prompt bytes, element
  symbols and private Shift-JIS codes while still bytes, then decode, then
  colour codes, line breaks, other control bytes, and whitespace.

- `expand(raw)` turns a DAT entry, which still holds the client's parameter
  codes, into every rendering the chat log can show. `0x0C n [a/b]` and
  `0x7F 0x85 [his/her]` (gender) and `0x7F 0x92 n [has/have]` (plural)
  become one variant per alternative; `0x08` (the player's name) becomes
  PLAYER so the addon can put the same token back before hashing; numbers
  (`0x0A n`) and item or key item names (`0x01 len bytes`) cannot be
  enumerated and make the entry live-only.

Codes come from the client's `0x24` menu handler and from reading the DATs
(see the handoff). `variants(raw)` chains the two: cleaned text per
rendering, or none when the entry is live-only.
"""

import re
from itertools import product

PLAYER = "<player>"
# What vana-client's `message` event calls the parts of a line the game fills in at play time (its `template`:
# dat/dialog.rs `Fill::token`). A line whose item only the server knows is kept in a pack under its template
# ("procure some <item> from..."), and these are the words said in the token's place, as "adventurer" is for the
# player (the user, 2026-12-04). The words are a first choice, to be heard and changed: "items" reads after
# "some" and after "three", which is how the scripts mostly ask for one.
STAND_INS = {"<item>": "items", "<key item>": "the key item"}


def stand_in(text, player_word):
    """A line's key as it is to be said: the player's word and the stand-ins in their tokens' places. Before
    anything that takes `<...>` for a stage direction."""
    text = text.replace(PLAYER, player_word)
    for token, word in STAND_INS.items():
        text = text.replace(token, word)
    return text

# 0x7F 0x31..0x33, 0x37: the game waits for the player; 0x7F 0x34..0x36 s: continues after s seconds
PROMPT = re.compile(rb"\x7f[\x31-\x33\x37]")
PROMPT_END = re.compile(rb"\x7f[\x31-\x33\x37]$")
AUTO_PROMPT = re.compile(rb"\x7f[\x34-\x36].", re.S)
# 0x7F 0x38 lo hi: continues after a wait of sixteen bits (vana-client's dat/dialog.rs sub_code: four bytes).
# Left in, its two number bytes came out as text: "...within your soul!8ﾈ" for a wait of 200
LONG_WAIT = re.compile(rb"\x7f\x38..", re.S)
# the "Name : " prefix of a chat-log line; Lua's `^.- : ` with the match ending before column 32
SPEAKER = re.compile(rb"^(.*?) : ", re.S)

# The text is cleaned the way vana-client cleans what it hands a mod (its
# dat/font.rs: decode_sjis, then plain), because a pack line is looked up by
# the text of the client's message event:
# - the game's own glyphs that Shift-JIS has no character for become their
#   Unicode: its curly double quotes, and the Latin letters and marks its
#   font holds in two rows Shift-JIS leaves empty (`_latin`): the apostrophe,
#   German's and French's marks, the accented letters (the English files
#   write e-acute as 0x8869, the German and French ones as 0x85C8);
# - every other pair Shift-JIS lacks is dropped, the game's own music note
#   (0x81ED) among them;
# - the element symbols (0xEF 0x1F..0x26, gaiji) are dropped, not spelled out;
# - what Shift-JIS does have is kept: the music note, the stars, sharp, flat;
# - full-width forms become ASCII (the wave dash a tilde) and the ideographic
#   space a space.
# The Windower addon's text.lua spelled the elements out, dropped the notes
# and stars and made every quote a straight one; packs built before
# 2026-12-01 are keyed that way. Until 2026-12-03 the client dropped the
# accented letters too ("caf" for "café"); packs built in between are keyed
# without them.
GAME_GLYPHS = {
    b"\x87\xb2": "\u201c",    # centred left double quote
    b"\x87\xb3": "\u201d",    # centred right double quote
}


def _latin(pair):
    """vana-client's `latin_pair` (dat/font.rs): the font lays Windows-1252's
    upper half out twice. 85 40..7E are 0x80..0xBE, 85 80 is 0xBF, 85 9F..DE
    are 0xC0..0xFF; 88 40..7E are 0xC0..0xFE and 88 80 is 0xFF. None for the
    five cells Windows-1252 leaves empty and for the rest of both rows."""
    lead, trail = pair
    if lead == 0x85 and 0x40 <= trail <= 0x7E:
        byte = trail + 0x40
    elif lead == 0x85 and trail == 0x80:
        byte = 0xBF
    elif lead == 0x85 and 0x9F <= trail <= 0xDE:
        byte = trail + 0x21
    elif lead == 0x88 and 0x40 <= trail <= 0x7E:
        byte = trail + 0x80
    elif lead == 0x88 and trail == 0x80:
        byte = 0xFF
    else:
        return None
    if byte in (0x81, 0x8D, 0x8F, 0x90, 0x9D):
        return None
    return bytes([byte]).decode("cp1252")

# 0x7F followed by a byte >= 0x80: sizes from the 0x24 menu handler's skip table.
SEVEN_F_3 = {0x80, 0x84, 0x86, 0x8C, 0x92}
SEVEN_F_4 = {0x38}


def _lead(b):
    return 0x81 <= b <= 0x9F or 0xE0 <= b <= 0xFC


def _decode(b):
    """Shift-JIS bytes as vana-client shows them to a mod (see above)."""
    out, i = [], 0
    while i < len(b):
        c = b[i]
        if c in (0x1E, 0x1F) and i + 1 < len(b):
            i += 2                              # a colour code and its operand, read in order as the client does
        elif _lead(c) and i + 1 < len(b):
            pair = bytes(b[i:i + 2])
            i += 2
            if pair in GAME_GLYPHS:
                out.append(GAME_GLYPHS[pair])
            elif _latin(pair):                  # the font's Latin rows
                out.append(_latin(pair))
            elif pair[0] != 0xEF:               # 0xEF pairs are gaiji: dropped
                try:
                    ch = pair.decode("cp932")   # the client's codec (encoding_rs) is the Windows one
                except UnicodeDecodeError:
                    continue                    # a pair Shift-JIS lacks: dropped
                out.append(ch)
        else:
            i += 1
            if c < 0x80:
                out.append(chr(c))
            else:
                try:
                    out.append(bytes([c]).decode("cp932"))
                except UnicodeDecodeError:
                    pass
    text = "".join(out)
    return "".join(" " if ch == "\u3000" else chr(ord(ch) - 0xFEE0) if "\uff01" <= ch <= "\uff5e" else ch
                   for ch in text)


def player_token(speaker, line, name):
    """text.player_token: the player's name, whole words only, becomes
    PLAYER in a cleaned line, and as the speaker. The addon does this
    before writing its queue; a pack key already holds the token."""
    if not name:
        return speaker, line
    line = re.sub(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", PLAYER, line)
    if speaker == name:
        speaker = PLAYER
    return speaker, line


def clean(raw, with_speaker=True):
    """text.clean: returns (speaker, line, prompted) for a Shift-JIS line.

    with_speaker=False skips the "Name : " prefix rule, for DAT entries
    whose speaker comes from the event decoder."""
    if isinstance(raw, str):
        raw = raw.encode("cp932", "replace")
    prompted = PROMPT_END.search(raw) is not None
    line = PROMPT.sub(b"", raw)
    line = AUTO_PROMPT.sub(b"", line)
    line = LONG_WAIT.sub(b"", line)

    speaker = ""
    if with_speaker:
        m = SPEAKER.match(line)
        if m and m.end() < 32:
            speaker = _decode(m.group(1).lstrip(b" \t\n\v\f\r"))
            line = line[m.end():]

    text = _decode(line)
    text = text.replace("\x07", " ")
    text = re.sub("[\x00-\x1f\x7f]", "", text)
    text = re.sub("[ \t\n\v\f\r]+", " ", text).strip(" \t\n\v\f\r")
    return speaker, text, prompted


class Expansion:
    """`variants`: every byte rendering of a DAT entry; `live_only`: why it
    cannot be enumerated (empty when it can)."""

    def __init__(self):
        self.variants = [b""]
        self.live_only = []

    def append(self, piece):
        self.variants = [v + piece for v in self.variants]

    def choose(self, alternatives):
        self.variants = [v + a for v, a in product(self.variants, alternatives)]


def _alternatives(raw, i):
    """At raw[i] == b'[': the alternatives up to ']' and the index after."""
    j = raw.find(b"]", i)
    if j < 0:
        return None, i
    return raw[i + 1:j].split(b"/"), j + 1


def expand(raw, max_variants=32):
    out = Expansion()
    i, n = 0, len(raw)
    while i < n:
        c = raw[i]
        if c == 0x0C and i + 2 < n and raw[i + 2] == 0x5B:          # 0C n [a/b]: choice n
            alts, i = _alternatives(raw, i + 2)
            if alts is None:
                out.live_only.append("unterminated choice")
                break
            out.choose(alts)
        elif c == 0x7F and i + 1 < n and raw[i + 1] >= 0x80:
            hi = raw[i + 1]
            size = 4 if hi in SEVEN_F_4 else 3 if hi in SEVEN_F_3 else 2
            if i + size < n and raw[i + size] == 0x5B:              # 7F 85 [his/her], 7F 92 n [has/have]
                alts, i = _alternatives(raw, i + size)
                if alts is None:
                    out.live_only.append("unterminated choice")
                    break
                out.choose(alts)
            else:
                out.live_only.append(f"7f{hi:02x}")
                i += size
        elif c == 0x08:                                              # the player's name
            out.append(PLAYER.encode())
            i += 1
        elif c == 0x0A and i + 1 < n:                                # 0A n: number n
            out.live_only.append("number")
            i += 2
        elif c == 0x01 and i + 1 < n:                                # 01 len bytes: item, key item
            out.live_only.append("item")
            i += 2 + raw[i + 1]
        else:
            out.append(raw[i:i + 1])
            i += 1
        if len(out.variants) > max_variants:
            out.live_only.append("too many variants")
            break
    if out.live_only:
        out.variants = []
    return out


def variants(raw):
    """Cleaned text for each rendering of a DAT entry; [] when live-only."""
    seen, out = set(), []
    for v in expand(raw).variants:
        text = clean(v, with_speaker=False)[1]
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out
