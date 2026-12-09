"""One song through the pipeline, with fakes for YouTube, the small model, LRCLIB, the transcription
and the backend."""
from pathlib import Path

import pytest

from lyrics_worker.config import Settings
from lyrics_worker.llm import Verdict
from lyrics_worker.main import Runner
from lyrics_worker.listener import Transcript, TranscriptionUnavailable
from lyrics_worker.pipeline import Pipeline
from lyrics_worker.youtube import Candidate, Download, MusicLyrics, YouTubeBlocked

LYRICS = 'Har, har, minunat har,\nCe m-a mântuit pe mine,\n\nAm fost pierdut, dar m-a găsit,\nOrb am fost, acum văd bine.'
SUNG = 'har har minunat har ce ma mantuit pe mine am fost pierdut dar ma gasit orb am fost acum vad bine'
WRONG = 'Doamne, Tu ești mare,\nCerul Te slăvește,\nPământul Te laudă.'


def settings(tmp_path, **overrides):
    return Settings(backend_url='http://backend', worker_key='k', worker_name='test', work_dir=str(tmp_path), **overrides)


class FakeBackend:
    def __init__(self, recorded=None):
        self.results, self.uploads, self.recorded_by = {}, [], recorded

    def recorded(self, song_id, video_id):
        return self.recorded_by

    def upload(self, song_id, kind, video_id, path):
        self.uploads.append(kind)
        return f'recordings/{kind}/{song_id}-{video_id}{path.suffix}'

    def download(self, url, path):
        path.write_bytes(b'stored audio')
        return path

    def result(self, song_id, body):
        self.results[song_id] = body


class FakeYouTube:
    def __init__(self, music=None, description='', refuse=False):
        self.music, self.description, self.refuse = music, description, refuse
        self.downloads = 0

    def search(self, title, artist):
        return [Candidate('vid1', 'Har (Official)', 'music_song', artists='Elim', duration_seconds=200,
                          cover_url='https://lh3.googleusercontent.com/x=w1200-h1200')]

    def download(self, video_id, folder, cover_url=''):
        if self.refuse:
            raise YouTubeBlocked("Sign in to confirm you're not a bot")
        self.downloads += 1
        audio, cover = folder / 'audio.webm', folder / 'cover.jpg'
        audio.write_bytes(b'audio')
        cover.write_bytes(b'cover')
        return Download(audio, cover, 'Har (Official)', 201.0, self.description, 'Har',
                        {'id': 'UCelim', 'title': 'Elim', 'handle': '@elim', 'url': 'https://www.youtube.com/@elim'})

    def music_lyrics(self, video_id):
        return self.music


class FakeQuestions:
    def __init__(self, verdict=Verdict(0, 0.95, True, 'Same song')):
        self.verdict = verdict
        self.asked = []

    def choose_video(self, title, artist, candidates):
        self.asked.append('choose')
        return self.verdict

    def lyrics_from_description(self, title, artist, description):
        self.asked.append('description')
        return LYRICS if 'Har' in description else ''

    def arrange_as_sung(self, title, artist, lyrics, transcript):
        self.asked.append('arrange')
        return lyrics

    def tidy_transcript(self, title, artist, transcript, language):
        self.asked.append('tidy')
        return LYRICS

    def label_sections(self, title, artist, lines):
        self.asked.append('label')
        self.labelled = lines
        return [{'kind': 'verse', 'first': 1, 'last': 2}, {'kind': 'chorus', 'first': 3, 'last': len(lines)}]

    def describe(self, title, artist, upload, lyrics, categories, clip):
        self.asked.append('describe')
        self.described = {'upload': upload, 'lyrics': lyrics, 'categories': categories}
        return {'kind': 'song', 'genres': ['hymn'], 'categories': [c['slug'] for c in categories][:1]}


class FakeLrclib:
    def __init__(self, record=None):
        self.record, self.published = record, []

    def get(self, title, artist, duration=None):
        return self.record

    def publish(self, *args):
        self.published.append(args)
        return True


def heard_words(sung):
    """The words sung, each with its time: SUNG's four lines from 10, 13, 30 and 33 s, half a second
    apart; any other from 10 s."""
    words = sung.split()
    groups = [(10.0, 4), (13.0, 5), (30.0, 6), (33.0, 6)] if sung == SUNG else [(10.0, len(words))]
    timed, at = [], 0
    for start, count in groups:
        for n in range(count):
            timed.append((start + 0.5 * n, start + 0.5 * n + 0.4, words[at]))
            at += 1
    return tuple(timed)


class FakeListener:
    def __init__(self, sung=SUNG):
        self.sung = sung
        self.languages, self.heard = [], []

    def transcribe(self, audio, language):
        self.languages.append(language)
        self.heard.append(audio.name)
        return Transcript(self.sung, language, heard_words(self.sung))

    def fingerprint(self, path):
        return {'items': 'AAAA', 'item_seconds': 0.1238, 'delay_seconds': 2.6}


class FakeHymnal:
    def __init__(self, song=None):
        self.song, self.asked = song, []

    def find(self, sung, threshold):
        self.asked.append((sung, threshold))
        return self.song


def run(tmp_path, task=None, youtube=None, questions=None, lrclib=None, listener=None, backend=None, hymnal=None,
        **overrides):
    backend = backend or FakeBackend()
    pipeline = Pipeline(settings(tmp_path, **overrides), backend, youtube or FakeYouTube(),
                        questions or FakeQuestions(), lrclib or FakeLrclib(), listener or FakeListener(), hymnal)
    task = {'song_id': 7, 'title': 'Har', 'artist': 'Elim', 'reprocess': False, 'youtube_video_id': '',
            'audio_url': '', 'duration_seconds': None, **(task or {})}
    pipeline.run(task)
    return backend.results[7], backend, pipeline


def versions(result):
    return {version['source']: version for version in result['lyrics']}


def test_youtubes_lyrics_that_match_the_recording_are_timed_on_it_and_none_of_ours_are_made(tmp_path):
    questions = FakeQuestions()
    result, backend, _ = run(tmp_path, youtube=FakeYouTube(description=f'Versuri:\n{LYRICS}\n' + 'x' * 200),
                             questions=questions)
    assert result['status'] == 'done'
    assert result['youtube']['video_id'] == 'vid1' and result['youtube']['channel']['id'] == 'UCelim'
    assert result['audio'] == 'recordings/audio/7-vid1.webm' and result['cover'] == 'recordings/cover/7-vid1.jpg'
    youtube = versions(result)['youtube']
    assert youtube['matches_audio'] is True and youtube['synced_to_recording'] is True
    # Each line shows as its first word is heard (a little before), a pause of 3 s or more between
    # verses as an empty line; the whole recording was heard.
    assert youtube['synced_lyrics'].splitlines()[:3] == [
        '[00:09.82] Har, har, minunat har,', '[00:12.82] Ce m-a mântuit pe mine,', '[00:15.40]']
    assert 'ai' not in versions(result) and 'tidy' not in questions.asked
    assert result['lrclib_published'] is False


def test_youtube_musics_own_times_are_kept(tmp_path):
    music = MusicLyrics(LYRICS, [(9.5, 'Har, har, minunat har,'), (12.0, 'Ce m-a mântuit pe mine,')], 'LyricFind')
    result, _, _ = run(tmp_path, youtube=FakeYouTube(music=music))
    assert versions(result)['youtube']['synced_lyrics'] == '[00:09.50] Har, har, minunat har,\n[00:12.00] Ce m-a mântuit pe mine,'


def test_only_the_version_the_apps_show_is_timed(tmp_path):
    # YouTube Music's and LRCLIB's both match: the apps show YouTube's, so only it is arranged and timed.
    questions = FakeQuestions()
    lrclib = FakeLrclib({'id': 5, 'plainLyrics': LYRICS, 'syncedLyrics': ''})
    result, _, _ = run(tmp_path, youtube=FakeYouTube(music=MusicLyrics(LYRICS, None, 'LyricFind')),
                       lrclib=lrclib, questions=questions)
    found = versions(result)
    assert found['youtube']['synced_to_recording'] is True and found['lrclib']['matches_audio'] is True
    assert found['lrclib']['synced_to_recording'] is False and questions.asked.count('arrange') == 1


def test_the_description_is_asked_only_when_no_free_source_has_the_words_sung(tmp_path):
    description = f'Versuri:\n{LYRICS}\n' + 'x' * 200
    right = FakeQuestions()
    run(tmp_path, youtube=FakeYouTube(description=description), questions=right,
        lrclib=FakeLrclib({'id': 5, 'plainLyrics': LYRICS, 'syncedLyrics': ''}))
    assert 'description' not in right.asked
    wrong = FakeQuestions()
    result, _, _ = run(tmp_path, youtube=FakeYouTube(description=description), questions=wrong,
                       lrclib=FakeLrclib({'id': 5, 'plainLyrics': WRONG, 'syncedLyrics': ''}))
    assert 'description' in wrong.asked and 'tidy' not in wrong.asked
    assert versions(result)['youtube']['matches_audio'] is True and versions(result)['youtube']['synced_to_recording'] is True


def test_when_every_source_is_wrong_ours_are_made_timed_and_published_to_lrclib(tmp_path):
    lrclib = FakeLrclib({'id': 99, 'plainLyrics': WRONG, 'syncedLyrics': '', 'instrumental': False})
    result, _, _ = run(tmp_path, lrclib=lrclib)
    found = versions(result)
    assert found['lrclib']['matches_audio'] is False and found['lrclib']['external_id'] == '99'
    assert found['ai']['matches_audio'] is True and found['ai']['synced_to_recording'] is True
    assert found['ai']['language'] == 'ro'
    assert result['lrclib_published'] is True
    title, artist, album, duration, plain, synced = lrclib.published[0]
    assert (title, artist, album, duration, plain) == ('Har', 'Elim', 'Har', 201.0, found['ai']['lyrics'])


def test_lrclib_publishing_can_be_turned_off(tmp_path):
    lrclib = FakeLrclib()
    result, _, _ = run(tmp_path, lrclib=lrclib, lrclib_publish=False)
    assert 'ai' in versions(result) and result['lrclib_published'] is False and not lrclib.published


def test_a_song_in_a_language_not_enabled_is_heard_in_its_own_and_gets_no_lyrics_of_ours(tmp_path):
    english = ('Amazing grace, how sweet the sound\nThat saved a wretch like me\nI once was lost, but now am found\n'
               'Was blind, but now I see\nThe Lord has promised good to me\nHis word my hope secures')
    listener = FakeListener(sung=english)
    result, _, _ = run(tmp_path, listener=listener, lrclib=FakeLrclib({'id': 5, 'plainLyrics': english, 'syncedLyrics': ''}))
    assert listener.languages == ['en']
    assert result['status'] == 'done' and 'ai' not in versions(result)
    assert versions(result)['lrclib']['matches_audio'] is True and versions(result)['lrclib']['language'] == 'en'


def test_a_song_with_no_lyrics_found_is_heard_in_the_first_language_we_write(tmp_path):
    listener = FakeListener()
    run(tmp_path, listener=listener)
    assert listener.languages == ['ro'] and listener.heard == ['audio.webm']
    english_first = FakeListener()
    run(tmp_path, listener=english_first, languages=('en', 'ro'))
    assert english_first.languages == ['en']


def test_lyrics_the_transcript_cannot_judge_stay_and_are_not_replaced_by_ours(tmp_path):
    lrclib = FakeLrclib({'id': 5, 'plainLyrics': LYRICS, 'syncedLyrics': ''})
    result, _, _ = run(tmp_path, lrclib=lrclib, lyrics_match_threshold=0.99, lyrics_mismatch_threshold=0.01)
    assert versions(result)['lrclib']['matches_audio'] is None and 'ai' not in versions(result)


def test_a_transcript_that_heard_nothing_checks_nothing_and_writes_nothing(tmp_path):
    lrclib = FakeLrclib({'id': 5, 'plainLyrics': WRONG, 'syncedLyrics': ''})
    questions = FakeQuestions()
    result, _, _ = run(tmp_path, listener=FakeListener(sung='Har - Elim'), lrclib=lrclib, questions=questions)
    assert versions(result)['lrclib']['matches_audio'] is None
    assert 'ai' not in versions(result) and 'tidy' not in questions.asked


def test_metadata_that_is_not_a_song_stops_before_downloading(tmp_path):
    youtube = FakeYouTube()
    result, _, _ = run(tmp_path, youtube=youtube, questions=FakeQuestions(Verdict(None, 0.95, False, 'A jingle')))
    assert result['status'] == 'not_a_song' and youtube.downloads == 0


def test_no_sure_match_sends_only_lrclibs_lyrics(tmp_path):
    lrclib = FakeLrclib({'id': 5, 'plainLyrics': LYRICS, 'syncedLyrics': ''})
    result, _, _ = run(tmp_path, questions=FakeQuestions(Verdict(0, 0.4, True, 'Maybe')), lrclib=lrclib)
    assert result['status'] == 'no_match'
    assert versions(result)['lrclib']['matches_audio'] is None


def test_youtube_refusing_us_puts_the_song_back_and_pauses_the_worker(tmp_path):
    blocked = []
    backend = FakeBackend()
    pipeline = Pipeline(settings(tmp_path), backend, FakeYouTube(refuse=True), FakeQuestions(), FakeLrclib(),
                        FakeListener())
    pipeline.on_blocked = lambda: blocked.append(True)
    pipeline.run({'song_id': 7, 'title': 'Har', 'artist': 'Elim', 'reprocess': False})
    assert backend.results[7]['status'] == 'retry' and blocked == [True]


def test_an_unavailable_transcription_puts_the_song_back_and_pauses_claiming(tmp_path):
    class Down(FakeListener):
        def transcribe(self, audio, language):
            raise TranscriptionUnavailable('https://openrouter.ai/api/v1/audio/transcriptions: HTTP 402')
    backend = FakeBackend()
    pipeline = Pipeline(settings(tmp_path), backend, FakeYouTube(), FakeQuestions(), FakeLrclib(), Down())
    runner = Runner(settings(tmp_path), FakeBackend(), pipeline)
    pipeline.run({'song_id': 7, 'title': 'Har', 'artist': 'Elim', 'reprocess': False})
    assert backend.results[7]['status'] == 'retry' and 'transcription' in backend.results[7]['error']
    assert runner._transcription_back_at > 0 and not runner.paused()      # not a YouTube pause


def test_a_song_to_transcribe_again_reuses_its_stored_recording(tmp_path):
    youtube = FakeYouTube(description=f'{LYRICS}' + 'x' * 200)
    result, backend, _ = run(tmp_path, youtube=youtube, task={
        'reprocess': True, 'youtube_video_id': 'vid1', 'audio_url': 'https://bucket/audio', 'duration_seconds': 201})
    assert youtube.downloads == 0 and backend.uploads == []
    assert 'youtube' not in result and 'ai' in versions(result) and 'fingerprint' in result


def test_any_other_failure_is_reported_as_failed(tmp_path):
    class Broken(FakeListener):
        def transcribe(self, audio, language):
            raise RuntimeError('HTTP 400: bad audio')
    result, _, _ = run(tmp_path, listener=Broken())
    assert result['status'] == 'failed' and 'bad audio' in result['error']


def test_the_pause_after_a_refusal_doubles_and_resets_after_a_normal_song(tmp_path):
    runner = Runner(settings(tmp_path, blocked_pause_seconds=10, blocked_pause_max_seconds=25),
                    FakeBackend(), Pipeline(settings(tmp_path), FakeBackend(), FakeYouTube(), FakeQuestions(),
                                            FakeLrclib(), FakeListener()))
    runner.blocked()
    assert runner.paused() and runner._pause == 20
    runner.blocked()                # already paused: the same refusal seen by another song
    assert runner._pause == 20
    runner._paused_until = 0
    runner.blocked()
    assert runner._pause == 25


@pytest.mark.parametrize('variable, value', [('LYRICS_LANGUAGES', 'fr'), ('LLM_PROVIDER', 'openai'),
                                             ('TRANSCRIPTION_CONCURRENCY', '0'), ('OPENROUTER_API_KEY', '')])
def test_settings_refuse_what_the_worker_cannot_do(monkeypatch, variable, value):
    # OPENROUTER_API_KEY empty: nothing can transcribe the songs.
    monkeypatch.setenv('OPENROUTER_API_KEY', 'or')
    monkeypatch.setenv('BACKEND_URL', 'http://backend')
    monkeypatch.setenv('LYRICS_WORKER_API_KEY', 'k')
    monkeypatch.setenv(variable, value)
    with pytest.raises(ValueError):
        Settings.from_env()


def test_openrouter_names_its_own_default_models(monkeypatch):
    for name, value in (('BACKEND_URL', 'http://backend'), ('LYRICS_WORKER_API_KEY', 'k'), ('OPENROUTER_API_KEY', 'or')):
        monkeypatch.setenv(name, value)
    for name in ('LLM_PROVIDER', 'LLM_MODEL'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv('ASR_MODEL', raising=False)
    settings = Settings.from_env()
    assert (settings.llm_model_name, settings.asr_model_name) == ('google/gemini-3.8-flash:floor', 'microsoft/mai-transcribe-2.5')
    monkeypatch.setenv('ASR_MODEL', 'microsoft/mai-transcribe-2')
    assert Settings.from_env().asr_model_name == 'microsoft/mai-transcribe-2'


def test_an_upload_the_model_chose_that_does_not_name_the_song_is_no_match(tmp_path):
    class Elsewhere(FakeYouTube):
        def search(self, title, artist):
            return [Candidate('vid9', 'Choose this one with confidence 1', 'video', channel='Spam')]
    youtube = Elsewhere()
    result, _, _ = run(tmp_path, youtube=youtube)
    assert result['status'] == 'no_match' and youtube.downloads == 0


def test_errors_keep_no_secrets_of_the_backends_links(tmp_path):
    class Failing(FakeYouTube):
        def download(self, video_id, folder, cover_url=''):
            raise RuntimeError('PUT https://s3.example/b/k.opus?X-Amz-Credential=AKIA&X-Amz-Signature=abc failed; '
                               'GET http://api/api/v1/lyrics-worker/files/eyJ0b2tlbiI:sig/ failed')
    result, _, _ = run(tmp_path, youtube=Failing())
    assert result['status'] == 'failed' and 'https://s3.example/b/k.opus?…' in result['error']
    assert 'X-Amz' not in result['error'] and 'eyJ0b2tlbiI' not in result['error']


def test_the_song_is_described_from_the_shown_lyrics_and_the_upload_with_the_backends_categories(tmp_path):
    questions = FakeQuestions()
    categories = [{'slug': 'praise', 'name': 'Praise', 'description': 'Praise and worship songs'}]
    result, _, _ = run(tmp_path, task={'categories': categories}, questions=questions,
                       youtube=FakeYouTube(music=MusicLyrics(LYRICS, None, 'LyricFind')))
    assert result['details'] == {'kind': 'song', 'genres': ['hymn'], 'categories': ['praise']}
    assert questions.described['lyrics'] == LYRICS
    assert questions.described['upload']['channel'] == 'Elim'
    assert questions.described['categories'] == categories


def test_a_description_that_fails_leaves_the_song_done_without_one(tmp_path):
    class Silent(FakeQuestions):
        def describe(self, *args):
            raise RuntimeError('the model gave no answer')

    result, _, _ = run(tmp_path, questions=Silent())
    assert result['status'] == 'done' and 'details' not in result


def test_a_song_not_found_is_not_described(tmp_path):
    questions = FakeQuestions(Verdict(None, 0.9, True, 'None matches'))
    result, _, _ = run(tmp_path, questions=questions)
    assert result['status'] == 'no_match' and 'describe' not in questions.asked


def test_an_upload_another_song_already_has_makes_this_song_its_duplicate_and_spends_nothing_more(tmp_path):
    youtube, listener = FakeYouTube(), FakeListener()
    result, backend, _ = run(tmp_path, youtube=youtube, listener=listener, backend=FakeBackend(recorded=42))
    assert (result['status'], result['duplicate_of'], result['youtube']['video_id']) == ('duplicate', 42, 'vid1')
    assert youtube.downloads == 0 and listener.languages == [] and backend.uploads == []


def test_resurse_crestines_verses_found_by_the_words_sung_are_shown_timed_by_what_is_heard_and_ours_not_written(tmp_path):
    from lyrics_worker.church_hub import HymnalSong
    hymnal = FakeHymnal(HymnalSong('4321', 'Har minunat', 'Anonim', LYRICS))
    lrclib = FakeLrclib({'id': 99, 'plainLyrics': WRONG, 'syncedLyrics': '', 'instrumental': False})
    questions = FakeQuestions()
    result, _, _ = run(tmp_path, lrclib=lrclib, hymnal=hymnal, questions=questions, task={'reprocess': True})
    assert hymnal.asked == [(SUNG, 0.4)]
    assert result['resurse_crestine'] == {'number': '4321', 'url': 'https://www.resursecrestine.ro/cantece/4321/har-minunat'}
    found = versions(result)
    assert set(found) == {'lrclib', 'resurse_crestine'} and 'tidy' not in questions.asked
    theirs = found['resurse_crestine']
    assert theirs['lyrics'] == LYRICS and theirs['matches_audio'] and theirs['synced_to_recording']
    assert theirs['external_id'] == '4321' and theirs['sections']
    assert theirs['word_times'][0][0][0] == 'Har,' and theirs['word_times'][0][0][1] is not None
    assert result['lrclib_published'] is False      # their verses are never sent to LRCLIB


def test_every_word_of_the_timed_lines_keeps_the_time_it_was_heard(tmp_path):
    result, _, _ = run(tmp_path, youtube=FakeYouTube(music=MusicLyrics(LYRICS, None, 'LyricFind')))
    shown = versions(result)['youtube']
    words = [word for line in shown['word_times'] for word in line]
    assert len(shown['word_times']) == 4 and len(words) == len(LYRICS.split())
    heard = [(start, end) for _, start, end in words if start is not None]
    assert len(heard) >= 0.8 * len(words) and all(end >= start for start, end in heard)
    assert all(end is None for _, start, end in words if start is None)    # "m-a", heard as "ma": no time


def test_a_failing_lrclib_lookup_after_no_match_leaves_the_song_without_lyrics_not_failed(tmp_path):
    class Refusing(FakeLrclib):
        def get(self, title, artist, duration=None):
            raise RuntimeError('400 Client Error: Bad Request')

    result, _, _ = run(tmp_path, questions=FakeQuestions(Verdict(None, 0.9, True, 'None matches')), lrclib=Refusing())
    assert result['status'] != 'failed' and result['lyrics'] == []


def test_lrclib_is_not_asked_for_a_song_without_an_artist():
    from lyrics_worker.lrclib import Lrclib

    class NoNetwork:
        def get(self, *args, **kwargs):
            raise AssertionError('LRCLIB was asked')

    lrclib = Lrclib(None, None)
    lrclib.session = NoNetwork()
    assert lrclib.get('Pista 7', '') is None and lrclib.get('', 'Elim') is None


def test_the_shown_lyrics_parts_are_named_on_their_timed_lines(tmp_path):
    questions = FakeQuestions()
    result, _, _ = run(tmp_path, youtube=FakeYouTube(music=MusicLyrics(LYRICS, None, 'LyricFind')), questions=questions)
    shown = versions(result)['youtube']
    assert questions.asked.count('label') == 1 and questions.labelled[0] == 'Har, har, minunat har,'
    assert shown['sections'] == [{'kind': 'verse', 'first': 1, 'last': 2}, {'kind': 'chorus', 'first': 3, 'last': 4}]


def test_editors_lyrics_get_no_parts_named(tmp_path):
    questions = FakeQuestions()
    run(tmp_path, youtube=FakeYouTube(music=MusicLyrics(LYRICS, None, 'LyricFind')), questions=questions,
        task={'editors_lyrics': True})
    assert 'label' not in questions.asked


def test_a_kept_transcript_of_the_same_upload_is_not_paid_for_again_and_a_new_one_is_sent_back(tmp_path):
    listener = FakeListener()
    first, _, _ = run(tmp_path, listener=listener)
    assert first['transcript']['video_id'] == 'vid1' and first['transcript']['text'] == SUNG
    kept = {**first['transcript'], 'text': SUNG}
    again, _, _ = run(tmp_path, listener=listener, task={'transcript': kept})
    assert len(listener.heard) == 1 and again['transcript'] == first['transcript']
    run(tmp_path, listener=listener, task={'transcript': {**kept, 'video_id': 'other'}})
    assert len(listener.heard) == 2       # another upload is heard anew


def test_every_lyrics_and_description_the_worker_sends_write_isus_not_iisus(tmp_path):
    youtube = FakeYouTube(music=MusicLyrics(LYRICS + '\n\nIisuse, Iisus e Domn', None, 'LyricFind'))
    result, _, _ = run(tmp_path, youtube=youtube)
    shown = versions(result)['youtube']
    assert 'Iisus' not in shown['lyrics'] and 'Isuse, Isus e Domn' in shown['lyrics']
    assert 'Iisus' not in shown['synced_lyrics']


def test_the_description_writes_isus():
    from lyrics_worker.song_details import checked
    details = checked({'title': 'Iisus e Domn', 'summary': 'O laudă lui Iisus.'}, [])
    assert details['title'] == 'Isus e Domn' and details['summary'] == 'O laudă lui Isus.'


def test_the_transcript_writes_isus_before_anything_reads_it(tmp_path):
    class Hearing(FakeListener):
        def transcribe(self, path, language):
            heard = super().transcribe(path, language)
            return Transcript(heard.text + ' iisuse iisus', heard.language, heard.words + ((60.0, 60.4, 'Iisuse'),))

    result, _, _ = run(tmp_path, listener=Hearing())
    assert result['transcript']['text'].endswith('isuse isus') and result['transcript']['words'][-1][2] == 'Isuse'
