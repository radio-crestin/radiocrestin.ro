"""
Radio Crestin Celery tasks.
"""

# Import focused cleanup tasks
from .delete_stale_listening_sessions import delete_stale_listening_sessions
from .forget_old_outages import forget_old_outages
from .delete_old_anonymous_users import delete_old_anonymous_users
from .delete_old_now_playing_history import delete_old_now_playing_history
from .copy_thumbnail import copy_thumbnail
from .copy_picture import copy_background_image, copy_daily_verse_image
from .send_announcement_push import (
    advance_announcement_push_tests, send_announcement_push, send_announcement_push_winner,
    send_scheduled_announcement_pushes,
)
from .delete_old_announcement_events import delete_old_announcement_events
from .trigger_web_deploy import trigger_web_deploy
from .notify_contact_message import notify_contact_message
from .update_announcement_stat_buckets import update_announcement_stat_buckets
from .sync_daily_verses import sync_daily_verses
from .fill_in_song_lyrics import fill_in_song_lyrics
from .queue_song_recordings import queue_song_recordings
from .count_song_terms import count_song_terms
from .dedupe_songs import dedupe_songs
from .index_song_fingerprints import index_song_fingerprints
from .update_listening_days import update_listening_days
from .record_hls_listeners import record_hls_listeners
from .agreement_emails import send_agreement_answer_emails, send_agreement_request
from .restore_station_logos import restore_station_logos
from .update_story_stat_buckets import update_story_stat_buckets
from .delete_old_story_events import delete_old_story_events
from .refresh_story_embeds import refresh_story_embeds

__all__ = [
    'delete_stale_listening_sessions',
    'forget_old_outages',
    'delete_old_anonymous_users',
    'delete_old_now_playing_history',
    'copy_thumbnail',
    'copy_background_image',
    'copy_daily_verse_image',
    'send_announcement_push',
    'send_scheduled_announcement_pushes',
    'send_announcement_push_winner',
    'advance_announcement_push_tests',
    'delete_old_announcement_events',
    'trigger_web_deploy',
    'notify_contact_message',
    'update_announcement_stat_buckets',
    'update_story_stat_buckets',
    'delete_old_story_events',
    'refresh_story_embeds',
    'sync_daily_verses',
    'fill_in_song_lyrics',
    'queue_song_recordings',
    'count_song_terms',
    'dedupe_songs',
    'index_song_fingerprints',
    'update_listening_days',
    'record_hls_listeners',
    'send_agreement_request',
    'send_agreement_answer_emails',
    'restore_station_logos',
]
