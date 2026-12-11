"""The overview's cache versions (widgets.py `version=`): a widget's kept numbers are left behind at once when staff or
visitors change what it shows (signals/overview_cache.py bumps the topic on save and delete). Numbers that change all
the time (uptime, now playing, listeners) have no version: their widgets keep them a short while instead."""

import time

from django.conf import settings
from django.core.cache import caches

STATIONS, INBOX, AGREEMENTS, ANNOUNCEMENTS, REVIEWS = 'stations', 'inbox', 'agreements', 'announcements', 'reviews'
LISTENING = 'listening'  # the stations' listening days (services/listening_days.py), for the partner portal
UPTIME = 'uptime'  # the outage log (services/uptime.py): moved when a station goes down or comes up


def _cache():
    return caches[getattr(settings, 'SUPERAPP_UI_CACHE', 'default')]


def _key(topic: str) -> str:
    return f'radio_crestin:overview-version:{topic}'


def version(topic: str) -> int:
    """The topic's current version (made now when the cache lost it)."""
    found = _cache().get(_key(topic))
    if found is None:
        _cache().add(_key(topic), time.time_ns(), None)
        found = _cache().get(_key(topic), 0)
    return int(found)


def bump(topic: str) -> None:
    _cache().set(_key(topic), time.time_ns(), None)


def versioned(topic: str):
    """A widget's `version` callable for the topic."""
    return lambda: version(topic)


def kept(key: str, timeout: int, compute, *topics: str):
    """`compute()`'s result, kept `timeout` seconds under `key` and left behind when a topic's version moves."""
    versioned_key = ':'.join([key, *(str(version(topic)) for topic in topics)])
    found = _cache().get(versioned_key)
    if found is None:
        found = compute()
        _cache().set(versioned_key, found, timeout)
    return found
