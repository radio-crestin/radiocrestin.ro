"""admin_portal's delete check on record pages (ui/containers.delete_blocked, ui/deletion.py): it says why a record
can't be deleted with one EXISTS per relation that could stop it, and never reads the related rows (Django's collector
read them all on every record page view)."""
from datetime import timedelta
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.db import connection, models
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext, isolate_apps
from django.urls import reverse
from django.utils import timezone

from superapp.apps.admin_portal.ui import containers, deletion

from ..models import Artists, Songs, StationsNowPlayingHistory
from .helpers import make_station

PLAIN = SimpleNamespace()
ARCHIVABLE = SimpleNamespace(ui_archive_field='is_active')
LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@isolate_apps('superapp.apps.radio_crestin')
class DeleteCheckTests(TestCase):
    """Models of the test only: a parent, a child it cascades to, and a related model for each kind of on_delete."""

    def setUp(self):
        class Parent(models.Model):
            is_active = models.BooleanField(default=True)

            class Meta:
                app_label = 'radio_crestin'
                verbose_name = 'parent'
                verbose_name_plural = 'parents'

        class Child(models.Model):
            parent = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'radio_crestin'

        class Guard(models.Model):  # protects a parent through its child: two levels down
            child = models.ForeignKey(Child, models.PROTECT)

            class Meta:
                app_label = 'radio_crestin'

        class Raw(models.Model):  # no on_delete in Django: the check leaves it to the database (it refuses here)
            parent = models.ForeignKey(Parent, models.DO_NOTHING)

            class Meta:
                app_label = 'radio_crestin'

        class Unchecked(models.Model):  # DO_NOTHING without a constraint: nothing refuses
            parent = models.ForeignKey(Parent, models.DO_NOTHING, db_constraint=False, related_name='+')

            class Meta:
                app_label = 'radio_crestin'

        class Loose(models.Model):
            parent = models.ForeignKey(Parent, models.SET_NULL, null=True)

            class Meta:
                app_label = 'radio_crestin'

        class Keeper(models.Model):  # RESTRICT: stops it unless deleting the parent deletes the keeper too
            child = models.ForeignKey(Child, models.RESTRICT)
            owner = models.ForeignKey(Parent, models.CASCADE, null=True)

            class Meta:
                app_label = 'radio_crestin'

        self.models = SimpleNamespace(Parent=Parent, Child=Child, Guard=Guard, Raw=Raw, Unchecked=Unchecked,
                                      Loose=Loose, Keeper=Keeper)
        with connection.schema_editor() as editor:
            for model in (Parent, Child, Guard, Raw, Unchecked, Loose, Keeper):
                editor.create_model(model)
        deletion.paths.cache_clear()
        self.addCleanup(deletion.paths.cache_clear)

    def test_the_relations_that_can_stop_a_delete(self):
        m = self.models
        keepers, exact = deletion.paths(m.Parent)
        found = {(keeper.model.__name__, keeper.lookup, keeper.sure) for keeper in keepers}
        # PROTECT is sure; RESTRICT depends on the other rows; DO_NOTHING is the database's to answer (v0.20.0).
        self.assertEqual(found, {('Guard', 'child__parent', True), ('Keeper', 'child__parent', False)})
        self.assertTrue(exact)

    def test_nothing_related_or_only_cascades_and_set_null(self):
        m = self.models
        parent = m.Parent.objects.create()
        self.assertEqual(containers.delete_blocked(PLAIN, None, parent), '')
        m.Child.objects.create(parent=parent)
        m.Loose.objects.create(parent=parent)
        m.Unchecked.objects.create(parent=parent)
        self.assertEqual(containers.delete_blocked(PLAIN, None, parent), '')

    def test_a_protect_two_levels_down_stops_it(self):
        m = self.models
        parent = m.Parent.objects.create()
        m.Guard.objects.create(child=m.Child.objects.create(parent=parent))
        self.assertEqual(containers.delete_blocked(PLAIN, None, parent),
                         "Other records still use this parent, so it can't be deleted.")

    def test_do_nothing_never_stops_it(self):
        # As Django's collector, which skips DO_NOTHING: the database answers when someone deletes. Our only such keys
        # are admin_portal's audit trail's, whose events nobody may delete.
        m = self.models
        parent = m.Parent.objects.create()
        m.Raw.objects.create(parent=parent)
        self.assertEqual(containers.delete_blocked(PLAIN, None, parent), '')

    def test_restrict_stops_it_only_when_the_row_stays(self):
        m = self.models
        parent, other = m.Parent.objects.create(), m.Parent.objects.create()
        child = m.Child.objects.create(parent=parent)
        keeper = m.Keeper.objects.create(child=child, owner=parent)  # deleted with the parent too
        self.assertEqual(containers.delete_blocked(PLAIN, None, parent), '')
        keeper.owner = other
        keeper.save()
        self.assertIn("can't be deleted", containers.delete_blocked(PLAIN, None, parent))

    def test_an_archivable_admin_archives_what_is_in_use(self):
        m = self.models
        parent = m.Parent.objects.create()
        m.Loose.objects.create(parent=parent)  # SET_NULL: deleting it deletes nothing else
        self.assertEqual(containers.delete_blocked(ARCHIVABLE, None, parent), '')
        m.Child.objects.create(parent=parent)
        self.assertEqual(containers.delete_blocked(ARCHIVABLE, None, parent),
                         'Parents that are in use can only be archived.')

    def test_its_queries_dont_grow_with_the_related_rows(self):
        m = self.models
        few, many = m.Parent.objects.create(), m.Parent.objects.create()
        m.Child.objects.create(parent=few)
        m.Child.objects.bulk_create([m.Child(parent=many) for _ in range(200)])
        for admin in (PLAIN, ARCHIVABLE):
            with self.subTest(archivable=admin is ARCHIVABLE):
                containers.delete_blocked(admin, None, few)  # builds the cached paths
                with CaptureQueriesContext(connection) as small:
                    containers.delete_blocked(admin, None, few)
                with CaptureQueriesContext(connection) as large:
                    containers.delete_blocked(admin, None, many)
                self.assertEqual(len(small), len(large))
                self.assertTrue(all('LIMIT 1' in query['sql'] for query in large.captured_queries))


@override_settings(CACHES=LOCMEM_CACHE)
class RecordPageQueryTests(TestCase):
    """A song's page costs the same queries however many plays it has: none per play (Delete's check included)."""

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        self.station = make_station('delete-check')
        self.song = Songs.objects.create(name='Test Song', artist=Artists.objects.create(name='Test Artist'))
        self.url = reverse('admin:radio_crestin_songs_change', args=(self.song.pk,))

    def play(self, count):
        first = StationsNowPlayingHistory.objects.count()
        start = timezone.now() - timedelta(days=1)
        StationsNowPlayingHistory.objects.bulk_create([
            StationsNowPlayingHistory(station=self.station, song=self.song, timestamp=start + timedelta(minutes=index),
                                      song_started_at=start + timedelta(minutes=index))
            for index in range(first, first + count)
        ])

    def test_many_plays_add_no_queries(self):
        self.play(3)
        self.client.get(self.url)  # warms per-process caches
        with CaptureQueriesContext(connection) as small:
            self.assertEqual(self.client.get(self.url).status_code, 200)
        self.play(300)
        with CaptureQueriesContext(connection) as large:
            self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(len(small), len(large))
