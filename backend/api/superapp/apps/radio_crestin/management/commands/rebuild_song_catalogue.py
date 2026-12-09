"""Deletes every song and artist, so the catalogue is rebuilt from what the stations send, by today's naming
rules and variants (decided December 9, 2026). Open it before running or changing that rebuild.

It first copies what it deletes into the schema --backup (songs, artists, the tables made from songs, and
which song each review, play and station's now playing pointed at), then, in short batches:
  - a song review keeps the title and artist it was for and loses its song; review_service.rejoin_songs
    joins it to the song of that name once a station plays it again, so station ratings stay as they are;
  - plays and now playing lose their song;
  - variants, recordings, lyrics versions and categories of those songs are deleted;
  - the songs and artists made before the command started are deleted.
Songs a station sends while it runs are made by today's rules, and stay, with their artists.

Batched SQL rather than the ORM: deleting 242,000 songs one collector at a time takes hours.

    python manage.py rebuild_song_catalogue            # counts only: changes nothing
    python manage.py rebuild_song_catalogue --apply

Run again after an interruption: the first copy is kept and every step picks up where it stopped.
Undo: the copy in the backup schema has every row and link this deleted.
"""
import time

from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.db import connection, transaction

BATCH = 20_000
# Tables made from songs, deleted with them: (table, column naming the song).
SONG_TABLES = [('song_variants', 'song_id'), ('song_lyrics_versions', 'song_id'),
               ('song_recordings', 'song_id'), ('song_categories', 'songs_id')]
# Tables that keep their rows and lose the song: (table, its key).
SONG_LINKS = [('stations_now_playing_history', 'id'), ('stations_now_playing', 'id'), ('reviews', 'id')]


class Command(BaseCommand):
    help = 'Delete every song and artist (copied first), so the catalogue is rebuilt from what stations send.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Delete; without it, only count.')
        parser.add_argument('--backup', default='catalogue_backup_20261209', help='Schema the copy goes in.')
        parser.add_argument('--batch', type=int, default=BATCH)

    def handle(self, *args, apply, backup, batch, **options):
        self.batch, self.started = batch, time.monotonic()
        last_song, last_artist = self._cutoffs(backup)
        self._say(f'songs up to id {last_song:,} and artists up to id {last_artist:,}: '
                  f'{self._count("songs", last_song):,} songs, {self._count("artists", last_artist):,} artists')
        for table, column in SONG_TABLES:
            self._say(f'{table}: {self._scalar(f"select count(*) from {table} where {column} <= %s", last_song):,} rows')
        self._say(f'song reviews: {self._scalar("select count(*) from reviews where song_id <= %s", last_song):,}; '
                  f'plays with a song: {self._scalar("select count(*) from stations_now_playing_history where song_id <= %s", last_song):,}')
        if not apply:
            self._say('Nothing changed: run with --apply to delete.')
            return
        self._back_up(backup, last_song, last_artist)
        self._detach_reviews(last_song)
        for table, key in SONG_LINKS:
            self._batched(f'{table} lose their song', f"""
                update {table} set song_id = null where {key} in (
                    select {key} from {table} where song_id <= %s limit %s)""", last_song)
        for table, column in SONG_TABLES:
            self._batched(f'{table} deleted', f"""
                delete from {table} where ctid = any(array(
                    select ctid from {table} where {column} <= %s limit %s))""", last_song)
        with connection.cursor() as cursor:     # derived from the recordings: rebuilt from those left
            cursor.execute('truncate song_fingerprint_buckets')
            cursor.execute('update song_recordings set fingerprint_indexed_at = null')
        self._batched('songs deleted', """
            delete from songs where id in (select id from songs where id <= %s limit %s)""", last_song)
        self._batched('artists deleted', """
            delete from artists where id in (
                select a.id from artists a where a.id <= %s
                and not exists (select 1 from songs s where s.artist_id = a.id) limit %s)""", last_artist)
        self._forget_cached_counts()
        self._say(f'Done. Songs now: {self._scalar("select count(*) from songs"):,}, '
                  f'artists: {self._scalar("select count(*) from artists"):,}. Copy in schema {backup}.')

    def _cutoffs(self, backup):
        """The last song and artist made before the first run: kept with the copy, so a second run deletes
        the same rows, never the songs made since by today's rules."""
        if self._schema_exists(backup):
            return (self._scalar(f'select coalesce(max(id), 0) from {backup}.songs'),
                    self._scalar(f'select coalesce(max(id), 0) from {backup}.artists'))
        return (self._scalar('select coalesce(max(id), 0) from songs'),
                self._scalar('select coalesce(max(id), 0) from artists'))

    def _back_up(self, schema, last_song, last_artist):
        if self._schema_exists(schema):
            self._say(f'copy kept from the first run, in {schema}')
            return
        statements = [
            f'create schema {schema}',
            f'create table {schema}.songs as select * from songs where id <= {last_song}',
            f'create table {schema}.artists as select * from artists where id <= {last_artist}',
            *(f'create table {schema}.{table} as select * from {table} where {column} <= {last_song}'
              for table, column in SONG_TABLES),
            *(f'create table {schema}.{table}_songs as select {key}, song_id from {table} where song_id is not null'
              for table, key in SONG_LINKS),
        ]
        with transaction.atomic(), connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
        self._say(f'copied into {schema}')

    def _detach_reviews(self, last_song):
        with connection.cursor() as cursor:
            cursor.execute("""
                update reviews r set song_title = s.name, song_artist = coalesce(a.name, '')
                from songs s left join artists a on a.id = s.artist_id
                where r.song_id = s.id and s.id <= %s and r.song_title = ''""", [last_song])
            self._say(f'song reviews kept their song\'s title and artist: {cursor.rowcount:,}')

    def _batched(self, what, sql, last_id):
        done = 0
        while True:
            with connection.cursor() as cursor:
                cursor.execute(sql, [last_id, self.batch])
                done += cursor.rowcount
            if cursor.rowcount < self.batch:
                break
        self._say(f'{what}: {done:,}')

    def _forget_cached_counts(self):
        """known_artist caches how many songs name an artist: those counts are of the deleted songs."""
        delete_pattern = getattr(cache, 'delete_pattern', None)
        if delete_pattern:
            delete_pattern('known-artist:*')

    def _schema_exists(self, schema):
        return bool(self._scalar('select count(*) from information_schema.schemata where schema_name = %s', schema))

    def _count(self, table, last_id):
        return self._scalar(f'select count(*) from {table} where id <= %s', last_id)

    def _scalar(self, sql, *params):
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchone()[0]

    def _say(self, text):
        self.stdout.write(f'{time.monotonic() - self.started:7.1f} s  {text}')
