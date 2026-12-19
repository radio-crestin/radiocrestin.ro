"""A station's new logo from its page, and the admin's review of what an answer changes on the station."""
from io import BytesIO
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from ..models import AgreementAnswer, AgreementAnswerStation
from ..services import agreement_artwork, agreement_changes, agreements
from .helpers import make_station
from .test_agreements import ANSWER_EMAILS, LOCMEM_CACHE, _post, accept, decline, titled_station, url


def picture(width=1200, height=800, mode='RGB', fmt='JPEG', exif=False) -> bytes:
    image = Image.new(mode, (width, height), (200, 30, 30, 128) if mode == 'RGBA' else (200, 30, 30))
    out = BytesIO()
    extra = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = 'Camera maker'
        extra['exif'] = data
    image.save(out, format=fmt, **extra)
    return out.getvalue()


def upload(data=None, name='logo.jpg', content_type='image/jpeg'):
    return SimpleUploadedFile(name, data if data is not None else picture(), content_type=content_type)


class StoredFilesTestCase(TestCase):
    """Deletes the files a test stored (answers' logos, stations' thumbnails)."""

    def tearDown(self):
        for answer in [*AgreementAnswer.objects.exclude(artwork=''), *AgreementAnswerStation.objects.exclude(artwork='')]:
            answer.artwork.storage.delete(answer.artwork.name)
        for station in type(self.station).objects.exclude(thumbnail=''):
            station.thumbnail.storage.delete(station.thumbnail.name)
        super().tearDown()

    def setUp(self):
        self.station = titled_station('radio-speranta', 'Radio Speranța', email='Contact@RadioSperanta.ro')
        self.agreement = agreements.for_station(self.station)

    def answer(self, files=None, **overrides):
        answer = agreements.validate(self.agreement, _post(accept(**overrides)), files or {})
        self.assertEqual(answer.errors, {})
        stored = agreements.record(self.agreement, answer)
        self.agreement.refresh_from_db()
        return stored


class CleanUploadTests(TestCase):
    def test_a_photo_comes_out_a_square_png_without_metadata(self):
        result = agreement_artwork.clean_upload(upload(picture(1200, 800, exif=True)))
        image = Image.open(BytesIO(result.read()))
        self.assertEqual((image.format, image.size, image.mode), ('PNG', (800, 800), 'RGB'))
        self.assertNotIn('exif', image.info)
        self.assertTrue(result.name.endswith('.png'))

    def test_a_large_one_is_shrunk_and_transparency_kept(self):
        result = agreement_artwork.clean_upload(upload(picture(3000, 3000, mode='RGBA', fmt='PNG'), 'logo.png'))
        image = Image.open(BytesIO(result.read()))
        self.assertEqual((image.size, image.mode), ((1024, 1024), 'RGBA'))

    def test_refuses_what_is_not_a_usable_picture(self):
        cases = {
            'invalid_image': upload(b'<svg onload="alert(1)"></svg>', 'logo.svg', 'image/svg+xml'),
            'too_small': upload(picture(150, 150)),
        }
        for code, file in cases.items():
            with self.subTest(code), self.assertRaises(agreement_artwork.ArtworkError) as raised:
                agreement_artwork.clean_upload(file)
            self.assertEqual(raised.exception.code, code)
        with patch.object(agreement_artwork, 'MAX_UPLOAD_BYTES', 100), \
                self.assertRaises(agreement_artwork.ArtworkError) as raised:
            agreement_artwork.clean_upload(upload())
        self.assertEqual(raised.exception.code, 'too_large')


@override_settings(CACHES=LOCMEM_CACHE)
class ArtworkApiTests(StoredFilesTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        patcher = patch(ANSWER_EMAILS)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, **data):
        return self.client.post(url(self.agreement.code), {**accept(), **data})

    def test_a_new_logo_is_kept_for_review_and_shown_back(self):
        response = self.post(artwork=upload())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['artwork']['pending'])
        self.agreement.refresh_from_db()
        self.assertTrue(self.agreement.latest_answer.stations.get().artwork)
        self.assertTrue(self.agreement.to_review)
        self.station.refresh_from_db()
        self.assertFalse(self.station.thumbnail)  # nothing reaches the station before the review

        pending = self.client.get(url(self.agreement.code) + 'artwork/?v=pending')
        self.assertEqual((pending.status_code, pending['Content-Type']), (200, 'image/png'))
        self.assertEqual(pending['Access-Control-Allow-Origin'], '*')
        self.assertEqual(Image.open(BytesIO(pending.content)).size, (800, 800))

    def test_a_bad_file_is_refused_and_nothing_stored(self):
        response = self.post(artwork=upload(b'not a picture'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['errors'], {'artwork': 'invalid_image'})
        self.assertFalse(AgreementAnswer.objects.exists())

    def test_the_next_answer_keeps_the_new_logo_only_when_asked(self):
        self.post(artwork=upload())
        first = AgreementAnswerStation.objects.get().artwork.name
        self.post(artwork_keep='1')
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.latest_answer.stations.get().artwork.name, first)
        response = self.post()
        self.assertFalse(response.json()['artwork']['pending'])

    def test_the_editor_gets_the_current_logo(self):
        missing = self.client.get(url(self.agreement.code) + 'artwork/')
        self.assertEqual(missing.status_code, 404)

        self.station.thumbnail_url = 'https://cdn.example.com/radio-speranta.png'
        self.station.save()
        fetched = MagicMock(status_code=200)
        fetched.raw.read.return_value = picture(400, 400, fmt='PNG')
        fetched.__enter__.return_value = fetched
        with patch.object(agreement_artwork.requests, 'get', return_value=fetched) as get:
            response = self.client.get(url(self.agreement.code) + 'artwork/?v=current')
        get.assert_called_once()
        self.assertEqual((response.status_code, response['Content-Type']), (200, 'image/png'))
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')

    def test_an_unknown_code_is_not_found(self):
        self.assertEqual(self.client.get(url('zzzzzzzzzz') + 'artwork/').status_code, 404)


class ChangesTests(StoredFilesTestCase):
    def test_lists_what_differs_from_the_station(self):
        stored = self.answer(name='Radio Speranța FM', website='https://example.com/')
        keys = {change.key.split(':')[1]: change for change in agreement_changes.changes(stored)}
        # The website is the same up to the scheme and slash; the email up to its case.
        self.assertEqual(set(keys), {'name', 'stream_url'})
        self.assertEqual((keys['name'].current, keys['name'].proposed), ('Radio Speranța', 'Radio Speranța FM'))
        self.assertEqual((keys['name'].key, keys['name'].group), (f'{self.station.pk}:name', 'Radio Speranța'))
        self.assertFalse(keys['stream_url'].can_apply)
        self.assertTrue(self.agreement.to_review)

    def test_an_answer_that_changes_nothing_needs_no_review(self):
        self.answer(website='example.com', stream_url=self.station.stream_url)
        self.assertFalse(self.agreement.to_review)

    def test_a_removal_request_changes_nothing(self):
        stored = agreements.record(self.agreement, agreements.validate(self.agreement, _post(decline())))
        self.assertEqual(agreement_changes.changes(stored), [])

    def test_applies_only_the_ticked_changes(self):
        logo = agreement_artwork.clean_upload(upload())
        stored = self.answer({'artwork': SimpleUploadedFile('a.png', logo.read(), 'image/png')},
                             name='Radio Speranța FM', website='radiosperanta.ro', stream_url=self.station.stream_url)
        admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')

        key = f'{self.station.pk}:'.__add__
        applied = agreement_changes.apply(stored, {key('name'), key('artwork'), key('stream_url')}, admin)

        self.assertEqual(applied, [key('name'), key('artwork')])
        self.station.refresh_from_db()
        self.assertEqual(self.station.title, 'Radio Speranța FM')
        self.assertEqual(self.station.website, 'https://example.com')  # not ticked
        self.assertTrue(self.station.thumbnail.name.startswith('stations/radio-speranta-'))
        self.assertEqual(self.station.thumbnail_url, self.station.thumbnail.url)
        stored.refresh_from_db()
        self.agreement.refresh_from_db()
        self.assertEqual((stored.applied_fields, stored.reviewed_by), ([key('name'), key('artwork')], admin))
        self.assertFalse(self.agreement.to_review)
        self.assertEqual(self.agreement.title, 'Radio Speranța')  # the owner's name, ours to choose


    def test_public_phones_and_the_facebook_page_go_to_the_station(self):
        stored = self.answer(website='example.com', stream_url=self.station.stream_url, phone='0264 123 456',
                             whatsapp='0712 345 678', facebook='https://www.facebook.com/radiosperanta/')
        changes = {change.key: change for change in agreement_changes.changes(stored)}
        key = f'{self.station.pk}:'.__add__
        self.assertEqual(set(changes), {key('phone'), key('whatsapp'), key('facebook')})
        self.assertEqual(changes[key('facebook')].proposed, 'https://www.facebook.com/radiosperanta')

        agreement_changes.apply(stored, set(changes), None)

        self.station.refresh_from_db()
        self.assertEqual((self.station.phone, self.station.whatsapp, self.station.facebook_page_id),
                         ('0264 123 456', '0712 345 678', 'radiosperanta'))
        self.assertEqual(agreement_changes.changes(stored), [])

    def test_the_same_facebook_page_is_no_change(self):
        self.station.facebook_page_id = 'RadioSperanta'
        self.station.save()
        self.answer(website='example.com', stream_url=self.station.stream_url,
                    facebook='facebook.com/radiosperanta')
        self.assertFalse(self.agreement.to_review)


class ReviewAdminTests(StoredFilesTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        self.review = reverse('admin:radio_crestin_agreement_review_changes', args=(self.agreement.pk,))

    def test_review_page_shows_each_change_then_applies_the_ticked(self):
        stored = self.answer({'artwork': upload()}, name='Radio Speranța FM', website='radiosperanta.ro')
        change_page = self.client.get(reverse('admin:radio_crestin_agreement_change', args=(self.agreement.pk,)))
        self.assertContains(change_page, self.review)
        listed = self.client.get(reverse('admin:radio_crestin_agreement_changelist') + '?to_review__exact=1')
        self.assertContains(listed, 'Radio Speranța')

        page = self.client.get(self.review)
        artwork = reverse('admin:radio_crestin_agreementanswer_station_artwork', args=(stored.stations.get().pk,))
        for text in ('Radio Speranța FM', 'radiosperanta.ro', f'value="{self.station.pk}:artwork"', artwork):
            self.assertContains(page, text)
        logo = self.client.get(artwork)
        self.assertEqual((logo.status_code, logo['Content-Type']), (200, 'image/png'))

        self.client.post(self.review, {'answer': stored.pk, 'apply': [f'{self.station.pk}:website']})
        self.station.refresh_from_db()
        self.assertEqual((self.station.title, self.station.website), ('Radio Speranța', 'https://radiosperanta.ro'))
        self.agreement.refresh_from_db()
        self.assertFalse(self.agreement.to_review)

    def test_applies_nothing_when_a_newer_answer_came_in_meanwhile(self):
        shown = self.answer(name='Radio Speranța FM')
        self.answer(name='Something else')
        self.client.post(self.review, {'answer': shown.pk, 'apply': [f'{self.station.pk}:name']})
        self.station.refresh_from_db()
        self.assertEqual(self.station.title, 'Radio Speranța')
        self.agreement.refresh_from_db()
        self.assertTrue(self.agreement.to_review)

    def test_the_logo_is_only_for_staff(self):
        stored = self.answer({'artwork': upload()})
        self.client.logout()
        response = self.client.get(reverse('admin:radio_crestin_agreementanswer_station_artwork',
                                           args=(stored.stations.get().pk,)))
        self.assertEqual(response.status_code, 302)


class StationThumbnailTests(TestCase):
    def test_a_station_without_an_agreement_logo_keeps_its_own(self):
        station = make_station('plain')
        station.thumbnail.save('plain.png', ContentFile(picture(300, 300, fmt='PNG')), save=True)
        self.addCleanup(station.thumbnail.storage.delete, station.thumbnail.name)
        agreement = agreements.for_station(station)
        self.assertIsNone(agreement_artwork.pending_picture(agreement))
        self.assertEqual(agreement_artwork.current_picture(agreement).content_type, 'image/png')
