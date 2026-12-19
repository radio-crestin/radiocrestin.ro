"""Lyrics lines timed by the words the transcription heard, with their times (word_timing.py)."""
from lyrics_worker import word_timing
from lyrics_worker.word_timing import LEAD_SECONDS

LINES = ['Har, har, minunat har,', 'Ce m-a mântuit pe mine,', 'Am fost pierdut, dar m-a găsit,', 'Orb am fost, acum văd bine.']


def heard(*spans):
    """(start, end, word) for each word of `text`, `spacing` apart from `start`."""
    words = []
    for start, said in spans:
        for n, word in enumerate(said.split()):
            words.append((start + 0.5 * n, start + 0.5 * n + 0.4, word))
    return words


def test_each_line_starts_at_its_first_word_heard_a_little_before_it_is_sung():
    words = heard((10.0, 'Har har minunat har'), (13.0, 'Ce ma mântuit pe mine'),
                  (20.0, 'am fost pierdut dar ma găsit'), (24.0, 'orb am fost acum văd bine'))
    alignment = word_timing.aligned(LINES, words)
    assert [line.start for line in alignment.lines] == [round(s - LEAD_SECONDS, 2) for s in (10.0, 13.0, 20.0, 24.0)]
    assert alignment.lines[0].end == 11.9 and alignment.score == 1.0
    assert [line.text for line in alignment.lines] == LINES


def test_a_line_none_of_whose_words_was_heard_takes_its_place_between_its_neighbours():
    words = heard((10.0, 'Har har minunat har'), (13.0, 'Ce ma mântuit pe mine'), (24.0, 'orb am fost acum văd bine'))
    starts = [line.start for line in word_timing.aligned(LINES, words).lines]
    assert starts[1] < starts[2] < starts[3] and 15.0 <= starts[2] <= 24.0


def test_a_transcript_of_something_else_times_nothing():
    assert word_timing.aligned(LINES, heard((5.0, 'Doamne Tu ești mare cerul Te slăvește'))) is None
    assert word_timing.aligned(LINES, []) is None


def test_a_chorus_sung_twice_is_placed_twice_in_order():
    lines = ['Har, har, minunat har,', 'Ce m-a mântuit pe mine,', 'Har, har, minunat har,']
    words = heard((10.0, 'Har har minunat har'), (13.0, 'Ce ma mântuit pe mine'), (30.0, 'Har har minunat har'))
    starts = [line.start for line in word_timing.aligned(lines, words).lines]
    assert starts == [round(s - LEAD_SECONDS, 2) for s in (10.0, 13.0, 30.0)]


def test_each_word_keeps_its_heard_time_and_an_unheard_word_none():
    from lyrics_worker.word_timing import aligned
    heard = [(1.0, 1.3, 'har'), (1.4, 1.7, 'har'), (1.8, 2.4, 'minunat'), (5.0, 5.3, 'ce'), (5.4, 5.9, 'mântuit')]
    alignment = aligned(['Har, har, minunat', 'Ce m-a mântuit'], heard)
    assert alignment.words[0] == [['Har,', 1.0, 1.3], ['har,', 1.4, 1.7], ['minunat', 1.8, 2.4]]
    assert alignment.words[1] == [['Ce', 5.0, 5.3], ['m-a', None, None], ['mântuit', 5.4, 5.9]]
