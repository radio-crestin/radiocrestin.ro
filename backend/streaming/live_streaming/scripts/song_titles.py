"""
Song-title hygiene shared by metadata_monitor and scraper_engine.

* `title_from_ffmpeg_line` reads a StreamTitle out of ffmpeg's stderr. The
  dump line ("    StreamTitle     : <value>") is matched only at the start of
  a line: ffmpeg continues a log line without its "[ctx @ 0x..]" prefix when
  the previous message had no newline, which is how the AAC decoder error
  "ChannelElement 3.1 missing" became alt-fm's song title on 2026-09-02.
* `title_from_icy_block` reads it out of an ICY metadata block
  (input_relay), as ffmpeg's http protocol does.
* `decode` turns a station's bytes into text.
* `clean_title` rejects values that are not song titles at all.
* `titles_match` decides whether a scraped title is the song ICY announced,
  which tells scraper_engine whether ICY's start time dates that song.
"""

from __future__ import annotations

import re
import unicodedata

_UPDATE_RE = re.compile(r"Metadata update for StreamTitle:\s*(.*)$")
_DUMP_RE = re.compile(r"^\s*StreamTitle\s*:\s*(.*)$")

# ffmpeg messages that can end up after "StreamTitle :" on one line.
_FFMPEG_MESSAGES = (
    # "[aac @ 0x55d5c8a3e2c0]": a context and its address, which is 0x-hex
    # or 16 bare hex digits (Windows), so "[Live @ 2024] Isus" is a title.
    re.compile(r"^\[[\w:.-]+ @ (0x[0-9a-fA-F]+|[0-9a-fA-F]{16})\]"),
    re.compile(r"\bChannelElement \d+\.\d+ missing\b", re.IGNORECASE),
    re.compile(r"\bchannel element \d+\.\d+ (is not allocated|duplicate)\b",
               re.IGNORECASE),
    re.compile(r"\b(Error while decoding|Invalid data found when processing input)\b",
               re.IGNORECASE),
)
_PLACEHOLDERS = {"", "-", "--", "n/a", "na", "null", "none", "undefined"}


# One run of two or more spaces between words: the separator of a station that sends "Artist  Title"
# (cross-one: "Harvest Arad  Toata inima"), lost once whitespace is collapsed.
_SPACES_SEPARATOR = re.compile(r"(?<=\S) {2,}(?=\S)")


def clean_title(raw: object, whole: bool = False) -> str | None:
    """The title with whitespace collapsed, or None if it is not a title.

    `whole`: `raw` is a whole "Artist - Title" (an ICY StreamTitle), so a lone
    double space with no " - " is its separator and becomes " - ".
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if whole and " - " not in text and len(_SPACES_SEPARATOR.findall(text)) == 1:
        text = _SPACES_SEPARATOR.sub(" - ", text)
    text = " ".join(text.split())
    if text.casefold() in _PLACEHOLDERS:
        return None
    if any(p.search(text) for p in _FFMPEG_MESSAGES):
        return None
    return text


def title_from_ffmpeg_line(line: str) -> str | None:
    """StreamTitle carried by one ffmpeg stderr line, if any."""
    m = _UPDATE_RE.search(line) or _DUMP_RE.match(line)
    return clean_title(m.group(1), whole=True) if m else None


# "StreamTitle='Artist - Song';StreamUrl='';" padded with NULs; the value ends
# at the first "';", as ffmpeg's http protocol reads it.
_ICY_TITLE_RE = re.compile(rb"StreamTitle='(.*?)';", re.DOTALL)


def title_from_icy_block(block: bytes) -> str | None:
    """StreamTitle carried by one ICY metadata block, if any."""
    m = _ICY_TITLE_RE.search(block)
    return clean_title(decode(m.group(1)), whole=True) if m else None


def decode(raw: bytes) -> str:
    """A station's bytes as text: many Romanian stations send Windows-1250
    (ş, ţ, â, î), not UTF-8, and ffmpeg prints them as they come."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1250", errors="replace")


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed.casefold() if c.isalnum())


def titles_match(a: str | None, b: str | None) -> bool:
    """True when two raw titles name the same song.

    Sources format the same song differently ("Artist - Title", extra
    station tags, diacritics), so the comparison ignores case, accents,
    punctuation and spacing, and accepts one containing the other.
    """
    na, nb = _normalize(a or ""), _normalize(b or "")
    if not na or not nb:
        return False
    if na == nb:
        return True
    return min(len(na), len(nb)) >= 6 and (na in nb or nb in na)
