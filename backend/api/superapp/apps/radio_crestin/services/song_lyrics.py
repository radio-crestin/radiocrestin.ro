"""A song's lyrics as the apps get them (`/api/v1/songs/<id>/lyrics/`), and LRC parsing."""
import re

# A time tag: [mm:ss], [mm:ss.xx], [mm:ss.xxx] or [mm:ss:xx].
TIME_TAG = re.compile(r'\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]')
OFFSET_TAG = re.compile(r'^\[offset:\s*([+-]?\d+)\s*\]$', re.IGNORECASE)
# Enhanced LRC's word times, "<00:12.34>"; the apps light up whole lines.
WORD_TAG = re.compile(r'<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>')


def parse_lrc(text: str) -> list[dict]:
    """The timed lines of LRC `text`, in time order: `{"time": seconds, "text": str}`.

    A line with several times ("[00:12.00][01:30.00] Aleluia", a chorus) is sung at each.
    Tags without a time ([ar:], [ti:]) are skipped; [offset:+500] (milliseconds) makes every
    line come that much earlier, as LRC players do. An empty line keeps its time: a pause.
    """
    offset = 0.0
    lines = []
    for raw in (text or '').splitlines():
        rest = raw.strip()
        if match := OFFSET_TAG.match(rest):
            offset = int(match.group(1)) / 1000
            continue
        times = []
        while match := TIME_TAG.match(rest):
            minutes, seconds, fraction = match.groups()
            fraction_seconds = int(fraction) / 10 ** len(fraction) if fraction else 0
            times.append(int(minutes) * 60 + int(seconds) + fraction_seconds)
            rest = rest[match.end():].lstrip()
        words = ' '.join(WORD_TAG.sub('', rest).split())
        lines += [{'time': time, 'text': words} for time in times]
    lines.sort(key=lambda line: line['time'])
    return [{'time': round(max(0.0, line['time'] - offset), 3), 'text': line['text']} for line in lines]


def plain_text(lines: list[dict]) -> str:
    """Synced lines as plain lyrics: a pause becomes the blank line between verses."""
    text = '\n'.join(line['text'] for line in lines)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def payload(song) -> dict:
    """What the apps get: plain lyrics to read, timed lines to follow, where they came from, and
    whether the timed lines count from the start of the song's recording.

    Plain lyrics come from the synced ones when only those were given, so an app that cannot
    follow the audio still has the words.
    """
    synced = parse_lrc(song.synced_lyrics) or None
    lyrics = song.lyrics.strip() or (plain_text(synced) if synced else '')
    has_any = bool(lyrics or synced)
    return {
        'id': song.id,
        'lyrics': lyrics or None,
        'synced': synced,
        'source': (song.lyrics_source or None) if has_any else None,
        # The parts, [{"kind": "verse"|"pre_chorus"|"chorus"|"bridge"|"intro"|"outro"|"spoken", "first", "last"}] by
        # line number from 1 of `synced` when there are timed lines, else of the lyrics' non-empty lines; null unknown.
        'sections': (song.lyrics_sections or None) if has_any else None,
        # The times count from 0:00 of the song's recording: time them from now_playing's
        # `recording_started_at`, at its `recording_rate` (1 while null), when it is there, else
        # from its `timestamp`.
        'synced_to_recording': bool(synced) and song.synced_lyrics_on_recording,
    }
