"""The words the lyrics worker's AI describes songs with are counted over every song; enough songs make a word
established (services/song_terms.py)."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ..models import Artists, RecordingStatus, SongRecording, Songs, SongTerm
from ..services import song_terms


def described(name, **details):
    song = Songs.objects.create(name=name, artist=Artists.objects.get_or_create(name='Elim')[0])
    return SongRecording.objects.create(song=song, status=RecordingStatus.DONE, details=details)


class SongTermTests(TestCase):
    def test_each_term_counts_the_songs_it_describes_and_enough_of_them_establish_it(self):
        for number in range(SongTerm.ESTABLISHED_AT):
            described(f'Har {number}', genres=['hymn', 'hymn'], instruments=['pipe organ'], occasion='')
        described('Colind', genres=['carol'], occasion='christmas', moods=['joyous'])
        song_terms.upsert()
        terms = {(t.kind, t.name): t for t in SongTerm.objects.all()}
        self.assertEqual(terms[('genre', 'hymn')].songs, SongTerm.ESTABLISHED_AT)
        self.assertTrue(terms[('genre', 'hymn')].established)
        self.assertFalse(terms[('genre', 'carol')].established)
        self.assertEqual({key for key in terms if key[0] == 'occasion'}, {('occasion', 'christmas')})

    def test_a_term_no_song_has_any_more_drops_to_zero(self):
        recording = described('Colind', genres=['carol'])
        song_terms.upsert()
        recording.details = {'genres': ['christmas carol']}
        recording.save()
        song_terms.upsert()
        self.assertEqual(SongTerm.objects.get(name='carol').songs, 0)
        self.assertEqual(SongTerm.objects.get(name='christmas carol').songs, 1)

    def test_editors_see_the_terms(self):
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        described('Har', genres=['hymn'])
        song_terms.upsert()
        self.assertContains(self.client.get(reverse('admin:radio_crestin_songterm_changelist')), 'hymn')
