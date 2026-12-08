from django.db import models
from django.utils.translation import gettext_lazy as _


class SongFingerprintBucket(models.Model):
    """One entry of the index that finds a song by its sound (services/fingerprint_index.py).

    `key` is 18 bits of a fingerprint item (fingerprint_index.KEY_BITS); `postings` lists every place
    a recording's fingerprint has an item with that key: 6 bytes each, the recording's id (uint32)
    and the item's index in its fingerprint (uint16), little-endian. About 140 places per key with
    20,000 recordings, so a 20 s window of a station's audio reads ~161 rows of ~0.9 KB.
    Derived from the recordings' fingerprints (SongRecording.fingerprint), so the table is UNLOGGED
    (migration 0096): no WAL for its scattered writes; Postgres empties it after a crash, and
    fingerprint_index.upsert indexes every fingerprint again.
    """
    key = models.PositiveIntegerField(_("Key"), primary_key=True)
    postings = models.BinaryField(_("Places"), default=bytes)

    class Meta:
        verbose_name = _("Song fingerprint bucket")
        verbose_name_plural = _("Song fingerprint buckets")
        db_table = 'song_fingerprint_buckets'

    def __str__(self):
        return f"{self.key:05x} ({len(self.postings) // 6} places)"
