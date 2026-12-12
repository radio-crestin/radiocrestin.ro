from typing import Optional, Dict, Any
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.dispatch import Signal
import logging

from ..models import Reviews, SongVariant, Stations, Songs
from . import song_names, song_variants

logger = logging.getLogger(__name__)

MAX_EMAIL_LENGTH = 254
# Romanian, as the website and the apps show it (the API contract: REVIEWS_CONTRACT in the team's notes).
INVALID_EMAIL_MESSAGE = 'Adresa de e-mail nu pare corectă. Verifică adresa sau lasă câmpul gol.'

# Sent after a review gets its first message (a new review with one, or a star-only one that gets one), with
# `review`: the partners app emails the station's owner once the transaction commits.
review_written = Signal()


class InvalidReviewEmail(ValueError):
    """The reviewer's email is not an address: nothing is saved."""

    def __init__(self):
        super().__init__(INVALID_EMAIL_MESSAGE)


def clean_email(value) -> str:
    """The reviewer's optional email, trimmed ('' for none); InvalidReviewEmail when it isn't an address."""
    if value is None:
        return ''
    if not isinstance(value, str):
        raise InvalidReviewEmail()
    value = value.strip()
    if not value:
        return ''
    if len(value) > MAX_EMAIL_LENGTH:
        raise InvalidReviewEmail()
    try:
        validate_email(value)
    except ValidationError:
        raise InvalidReviewEmail()
    return value


class ReviewService:
    """Service for managing station reviews."""

    @staticmethod
    @transaction.atomic
    def upsert(
        station_id: int,
        ip_address: str,
        stars: int,
        message: Optional[str] = None,
        user_identifier: Optional[str] = None,
        song_id: Optional[int] = None,
        email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create or update a review for a station, optionally for a specific song.

        Reviews are unique per (station, ip_address, song). A user can leave one
        review per station without a song, and one review per station+song combination.
        Updating a review keeps the station's reply.

        Args:
            station_id: The ID of the station being reviewed
            ip_address: The IP address of the reviewer
            stars: Rating from 0 to 5
            message: Optional review message
            user_identifier: Optional unique identifier from the client
            song_id: Optional song ID to associate the review with
            email: Optional reviewer email (private: only to send the station's reply). Empty or None keeps the
                one given before, and so does an update from another device (see may_set_email);
                InvalidReviewEmail when it isn't an address.

        Returns:
            Dict containing review info and whether it was created or updated
        """
        email = clean_email(email)
        try:
            station = Stations.objects.get(id=station_id)
        except Stations.DoesNotExist:
            raise ValueError(f"Station with ID {station_id} not found")

        song = None
        if song_id:
            try:
                song = Songs.objects.get(id=song_variants.current_id(song_id))
            except Songs.DoesNotExist:
                raise ValueError(f"Song with ID {song_id} not found")

        # Clamp stars between 0 and 5
        stars = max(0, min(5, stars))

        review_data = {
            'stars': stars,
            'message': message,
        }

        existing = Reviews.objects.filter(station=station, ip_address=ip_address, song=song).first()
        had_message = bool(existing and existing.message)
        if email and may_set_email(existing, user_identifier):
            review_data['email'] = email
        # A review with an address keeps its device: otherwise a first update could take the device's id and a
        # second one the address.
        if user_identifier and not (existing and existing.email):
            review_data['user_identifier'] = user_identifier

        review, created = Reviews.objects.update_or_create(
            station=station,
            ip_address=ip_address,
            song=song,
            **({} if song else {'song_title': ''}),     # a station's review, not a song's that lost its song
            defaults=review_data
        )

        action = "created" if created else "updated"
        logger.info(
            f"Review {action} for station {station.title} (song={song_id}) from IP {ip_address}"
        )
        if review.message and review.verified and not had_message:
            review_written.send(sender=Reviews, review=review)

        return {
            'review': {
                'id': review.id,
                'station_id': review.station_id,
                'song_id': review.song_id,
                'stars': review.stars,
                'message': review.message,
                'created_at': review.created_at.isoformat(),
                'updated_at': review.updated_at.isoformat(),
                'verified': review.verified,
                'station_reply': review.public_reply or None,
                'station_reply_at': reply_time(review),
            },
            'created': created,
        }

    @staticmethod
    @transaction.atomic
    def delete(station_id: int, ip_address: str, song_id: Optional[int] = None) -> bool:
        """
        Delete a review by station, IP address, and optionally song.

        Args:
            station_id: The ID of the station
            ip_address: The IP address of the reviewer
            song_id: Optional song ID

        Returns:
            True if deleted, False if not found
        """
        try:
            review = Reviews.objects.get(
                station_id=station_id,
                ip_address=ip_address,
                song_id=song_id,
                **({} if song_id else {'song_title': ''}),
            )
            review.delete()
            logger.info(
                f"Review deleted for station {station_id} (song={song_id}) from IP {ip_address}"
            )
            return True
        except Reviews.DoesNotExist:
            return False


def rejoin_songs() -> int:
    """Song reviews whose song was deleted (the catalogue rebuilt on December 9, 2026) join the song of the
    title and artist they kept, once a station plays it again; a listener's own review of that song stays
    first. Returns how many joined."""
    waiting = list(Reviews.objects.filter(song__isnull=True).exclude(song_title='')
                   .only('id', 'station_id', 'ip_address', 'song_title', 'song_artist'))
    if not waiting:
        return 0
    keys = {review.pk: _keys(review.song_title, review.song_artist) for review in waiting}
    song_of = dict(SongVariant.objects
                   .filter(key__in={key for found in keys.values() for key in found})
                   .values_list('key', 'song_id'))
    joined = 0
    for review in waiting:
        song_id = next((song_of[key] for key in keys[review.pk] if key in song_of), None)
        if song_id is None or Reviews.objects.filter(station_id=review.station_id, ip_address=review.ip_address,
                                                     song_id=song_id).exists():
            continue
        Reviews.objects.filter(pk=review.pk).update(song_id=song_id, song_title='', song_artist='')
        joined += 1
    if joined:
        logger.info('Song reviews joined their song again: %s', joined)
    return joined


def _keys(title: str, artist: str) -> list[str]:
    """The keys a kept title and artist may have now: as written, and as the naming rules tidy them."""
    tidied_title, tidied_artist = song_names.tidy(title, artist)
    keys = [song_variants.key_of(title, artist), song_variants.key_of(tidied_title, tidied_artist)]
    return [key for key in dict.fromkeys(keys) if key]


def may_set_email(existing: Optional[Reviews], user_identifier: Optional[str]) -> bool:
    """A review takes an address when it has none, or when the update comes from the device that wrote it: the same
    IP (the upsert's key) and the same `user_identifier`, which the API never serves. Anyone else behind that IP
    can't replace the reviewer's address with theirs."""
    if existing is None or not existing.email:
        return True
    return bool(user_identifier) and user_identifier == existing.user_identifier


def reply_time(review: Reviews) -> Optional[str]:
    """When the public reply was written or last edited (ISO 8601); None without one."""
    if not review.public_reply or review.station_reply_at is None:
        return None
    return review.station_reply_at.isoformat()
