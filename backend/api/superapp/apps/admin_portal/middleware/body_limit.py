"""How large a request body may be, decided before the body is read.

Always on, with the limits below (``DEFAULTS``); ``SUPERAPP_BODY_LIMITS``, a dict with only the keys to change, raises
or lowers them::

    SUPERAPP_BODY_LIMITS = {
        "signed_in": 20 * 1024 * 1024,
        "uploads": [(r"/portal/files/document/import/", 50 * 1024 * 1024)],
        "api": [(r"/api/v1/.*", 1024 * 1024)],
    }

A value that is no limit (``False`` included: raise a limit instead) stops ``manage.py check`` (``admin_portal.E002``).
The middleware is always in ``MIDDLEWARE`` (right after the session and locale middleware, before the CSRF check
reads the form).

Every request that carries a body is measured by its declared length (``Content-Length``) alone, before
anything reads the body (the CSRF check reads the form, Django spools a file to /tmp then):

    not signed in (no session of an active account)   "anonymous"   64 KB  (sign-in, a second factor, a passkey)
    not signed in: a path that matches "api"          its own limit       (an API that takes a token or a key)
    signed in: a POST whose path matches "uploads"    its own limit       (an import page, a large upload)
    signed in: anything else                          "signed_in"   10 MB  (every admin form, its file fields)

A signed-in limit is the largest file or form the page takes; the form around it (fields, boundaries, the CSRF
token) gets ``FORM`` more, so a file just over the page's own limit still reaches the page and gets its words.
"uploads" and "api" are lists of ``(regex, bytes)``; the regex must match the whole path as the request wrote it
(not decoded: ``%2F`` for a slash is no way to a larger limit). An app with an API adds its path to "api" in its own
settings (the graphql app: /graphql); its requests still get the deadline below. A body without a length (chunked),
or with a length that is no plain number, is refused before any read: its size is unknown until it is read. A length
that doesn't match the body can't smuggle more: the server reads exactly the declared length.

Without a session, the whole body must arrive within ``anonymous_seconds`` (one deadline, not per read), so a slow
sender holds a thread for seconds, not the proxy's timeout. With a session, within ``anonymous_seconds`` plus its
declared length at ``signed_bytes_per_second`` (32 KB/s: about 330 seconds for the largest 10 MB body), so a large
upload on a slow line still fits. That is a budget per declared length, not a check on progress: a sender that
declares a large body has its budget whatever it actually sends, and can connect again after. The deadlines work
under gunicorn only (they need its socket). Files spooled to /tmp are removed when the request ends, also when it
failed (``SpoolingHandler``, when the project lists it in ``FILE_UPLOAD_HANDLERS``).

A refusal is answered at once with 413 (``errors.too_large_answer``: the page with a way back, the sign-in page
when the session ended, or JSON for a script), the body unread. The answer carries its length, and under gunicorn
the connection is shut both ways after it and closed half a second later (``_linger``), so the worker's thread is
free at once and the proxy still reads the answer.

Threads a body may hold while it arrives ("places"): a request whose body is still arriving takes a place of
"every body" and one of its kind's pool, each with a share per client address (``REMOTE_ADDR``):

    every body        readers 4             at most address_readers 2 from one address
    without session   anonymous_readers 2   at most address_anonymous_readers 1 from one address
    with a session    signed_readers 3      at most address_signed_readers 2 from one address,
                                            and account_signed_readers 2 for one account (the session's user)

None free: 503 at once, the body unread (``errors.busy_answer``); when it is the person's own account that holds
its share (a third upload while two are still arriving), the answer says to try again once the other upload has
finished. So slow senders never hold every thread of a process (the defaults suit gunicorn's 6 threads per
process), one address never fills a pool, one account (a view-only one too) never holds every signed place while
account_signed_readers is below signed_readers, and senders of one kind never take the other kind's last place. A
form's body (at most DATA_UPLOAD_MAX_MEMORY_SIZE, held in memory by Django anyway) is read whole right here, so its
places are given back as soon as it is in; a larger upload's when its last byte is in, or when the request ends.
``"places": None`` turns the pools off. The pools live in this process's memory on purpose: they count this
process's own threads.

Under an ASGI server (uvicorn) the server has received the whole body before Django runs, so the limits still
refuse it before the CSRF check, the form parsing and the view, but can't spare the server reading it: limit the
raw body size at the reverse proxy as well. The places are then given back at once.

The places and deadlines bound what one slow sender holds; senders with several accounts and addresses that keep
within their budgets can still fill the pools of a threaded WSGI server. The robust fix is on the host: a reverse
proxy that buffers whole request bodies, with a body timeout (nginx: ``proxy_request_buffering on``,
``client_body_timeout``), or an ASGI server, so that no thread waits on a slow body.
"""

from __future__ import annotations

import contextlib
import re
import socket
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadhandler import TemporaryFileUploadHandler

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest, HttpResponse

KB: Final = 1024
MB: Final = 1024 * 1024
FORM: Final = 64 * KB  # the form around the largest file: fields, boundaries, the CSRF token
WITHOUT_BODY: Final = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
SESSION_USER: Final = "_auth_user_id"  # django.contrib.auth's SESSION_KEY
LINGER: Final = 0.5  # seconds a refused connection stays open after its answer, unread
ANONYMOUS_KEY: Final = "body_limit.anonymous"
DEADLINE_KEY: Final = "body_limit.deadline"
HOOKS_KEY: Final = "body_limit.when_in"
# A declared length longer than any number of ours: past every limit (never made a number: int() refuses
# strings of thousands of digits).
PAST_EVERY_LIMIT: Final = 2**63
MOST_DIGITS: Final = 18
_DIGITS: Final = re.compile(r"[0-9]+")
# A signed-in body's time budget per declared byte (see the module's docstring): 32 KB/s.
DEFAULT_SIGNED_BYTES_PER_SECOND: Final = 32 * KB
DEFAULT_PLACES: Final = {
    "readers": 4,
    "address_readers": 2,
    "anonymous_readers": 2,
    "address_anonymous_readers": 1,
    "signed_readers": 3,
    "address_signed_readers": 2,
    "account_signed_readers": 2,
}
DEFAULTS: Final = {
    "anonymous": 64 * KB,
    "signed_in": 10 * MB,
    "uploads": (),
    "api": (),
    "anonymous_seconds": 10.0,
    "signed_bytes_per_second": DEFAULT_SIGNED_BYTES_PER_SECOND,
    "places": DEFAULT_PLACES,
}


@dataclass(frozen=True)
class Limits:
    anonymous: int
    signed_in: int
    uploads: tuple[tuple[re.Pattern[str], int], ...]
    anonymous_seconds: float
    api: tuple[tuple[re.Pattern[str], int], ...] = ()
    places: dict[str, int] | None = field(default=None)
    signed_bytes_per_second: int = DEFAULT_SIGNED_BYTES_PER_SECOND

    def signed_seconds(self, length: int) -> float:
        """A signed-in body's time budget: `anonymous_seconds`, plus its declared length at the signed rate."""
        return self.anonymous_seconds + length / self.signed_bytes_per_second


def _positive_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ImproperlyConfigured(f"SUPERAPP_BODY_LIMITS[{name!r}] must be a whole number of bytes above 0.")
    return value


def _paths(name: str, value: Any) -> tuple[tuple[re.Pattern[str], int], ...]:
    paths = []
    for item in value or ():
        if not (isinstance(item, list | tuple) and len(item) == 2 and isinstance(item[0], str)):
            raise ImproperlyConfigured(f"SUPERAPP_BODY_LIMITS[{name!r}] holds (path regex, bytes) pairs.")
        try:
            pattern = re.compile(item[0])
        except re.error as exc:
            raise ImproperlyConfigured(f"SUPERAPP_BODY_LIMITS[{name!r}]: {item[0]!r} is no regex ({exc}).") from exc
        paths.append((pattern, _positive_int(name, item[1])))
    return tuple(paths)


def parse_limits(value: Any) -> Limits:
    """The limits in force: the defaults (None or True), updated with a dict's keys. A value that is no limit raises
    ImproperlyConfigured: never "no limit" (False included: the limits are always on, raise one instead)."""
    if value is None or value is True:
        value = {}
    if not isinstance(value, dict):
        raise ImproperlyConfigured(
            "SUPERAPP_BODY_LIMITS must be a dict with the limits to change: the body limits are always on."
        )
    unknown = sorted(set(value) - set(DEFAULTS))
    if unknown:
        raise ImproperlyConfigured(f"SUPERAPP_BODY_LIMITS has unknown keys: {', '.join(unknown)}.")
    merged = {**DEFAULTS, **value}
    seconds = merged["anonymous_seconds"]
    if isinstance(seconds, bool) or not isinstance(seconds, int | float) or not 0 < seconds <= 300:
        raise ImproperlyConfigured("SUPERAPP_BODY_LIMITS['anonymous_seconds'] must be above 0 and at most 300.")
    places = merged["places"]
    if places is not None:
        if not isinstance(places, dict) or set(places) - set(DEFAULT_PLACES):
            raise ImproperlyConfigured(
                f"SUPERAPP_BODY_LIMITS['places'] must be None or a dict with {', '.join(DEFAULT_PLACES)}."
            )
        places = {key: _positive_int(f"places.{key}", number) for key, number in {**DEFAULT_PLACES, **places}.items()}
    return Limits(
        anonymous=_positive_int("anonymous", merged["anonymous"]),
        signed_in=_positive_int("signed_in", merged["signed_in"]),
        uploads=_paths("uploads", merged["uploads"]),
        anonymous_seconds=float(seconds),
        places=places,
        api=_paths("api", merged["api"]),
        signed_bytes_per_second=_positive_int("signed_bytes_per_second", merged["signed_bytes_per_second"]),
    )


def limit_of(limits: Limits, path: str, method: str = "POST") -> int:
    """The largest body a signed-in person may send to this path (without the FORM around it). The upload limits
    are for POST only; any other method gets the signed-in limit."""
    if method == "POST":
        for pattern, most in limits.uploads:
            if pattern.fullmatch(path):
                return most
    return limits.signed_in


def anonymous_limit_of(limits: Limits, path: str) -> int:
    """The largest body a request without a session may send to this path: an API path's own limit, else
    "anonymous"."""
    for pattern, most in limits.api:
        if pattern.fullmatch(path):
            return most
    return limits.anonymous


def raw_path(request: HttpRequest) -> str:
    """The path as the request line wrote it (gunicorn's RAW_URI, without the query); Django's own `path` (decoded)
    where there is none."""
    raw = str(request.META.get("RAW_URI") or "")
    return raw.split("?", 1)[0] if raw.startswith("/") else request.path


def signed_in(request: HttpRequest) -> bool:
    """Whether the session names an account that may act (active): from the session and the account, never the
    body."""
    session = getattr(request, "session", None)
    if session is None or not session.get(SESSION_USER):
        return False
    from django.contrib.auth import get_user  # noqa: PLC0415

    user = get_user(request)  # anonymous for an inactive or removed account
    return bool(user.is_authenticated and user.is_active)


class BodyLimitMiddleware:
    """After the session and locale middleware (settings.py): nothing before it reads a body."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        limits = parse_limits(getattr(settings, "SUPERAPP_BODY_LIMITS", None))
        self.get_response = get_response
        self.limits = limits
        self.pools = _Pools(limits.places) if limits.places else None

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.method in WITHOUT_BODY:
            return self.get_response(request)
        refused = self.refusal(request)
        if refused is not None:
            return self._refuse(request, refused[0])
        anonymous = bool(request.META.pop(ANONYMOUS_KEY, False))
        places = None
        if self.pools is not None and _declared(request):
            places = self.pools.take(request, anonymous=anonymous)
            if places is None:  # (its deadline's timer was never started)
                request.META.pop(DEADLINE_KEY, None)
                return self._busy(request, own_uploads=not anonymous and self.pools.account_full(request))
        timer = request.META.pop(DEADLINE_KEY, None)
        if timer is not None:
            timer.start()
        try:
            if places is not None:
                unread = _read_form(request, places)
                if unread is not None:
                    return unread
            return self.get_response(request)
        finally:
            if timer is not None:
                timer.cancel()
            if places is not None:
                places.give_back()
            _remove_spooled(request)

    def refusal(self, request: HttpRequest) -> tuple[int | None] | None:
        """None: it may go on; else (`most`): 0 sign in first, None no length, else the bytes the page takes."""
        meta = request.META
        length = _length(request)
        if meta.get("HTTP_TRANSFER_ENCODING") or length is None:
            return (None,)
        if not signed_in(request):
            most = anonymous_limit_of(self.limits, raw_path(request))
            if length > most:
                return (0,) if most == self.limits.anonymous else (most,)
            meta[ANONYMOUS_KEY] = True
            # Its body may come slowly: then it holds a thread anonymous_seconds at most.
            if length > 0:
                _deadline(request, self.limits.anonymous_seconds)
            return None
        most = limit_of(self.limits, raw_path(request), str(request.method))
        if length > most + FORM:
            return (most,)
        if length > 0:
            _deadline(request, self.limits.signed_seconds(length))
        return None

    @staticmethod
    def _refuse(request: HttpRequest, most: int | None) -> HttpResponse:
        """413 in words (`most`: the bytes the page takes; 0: sign in first; None: no length)."""
        from ..errors import too_large_answer  # noqa: PLC0415

        return _closed_after(request, too_large_answer(request, most))

    @staticmethod
    def _busy(request: HttpRequest, *, own_uploads: bool) -> HttpResponse:
        """503 in words, at once, the body unread (no place free; `own_uploads`: none left for this account)."""
        from ..errors import busy_answer  # noqa: PLC0415

        return _closed_after(request, busy_answer(request, own_uploads=own_uploads))


def _length(request: HttpRequest) -> int | None:
    """The body's declared length (none: 0), or None when it is no plain number (ASCII digits only)."""
    raw = str(request.META.get("CONTENT_LENGTH") or "0").strip() or "0"
    if not _DIGITS.fullmatch(raw):
        return None
    return int(raw) if len(raw) <= MOST_DIGITS else PAST_EVERY_LIMIT


def _declared(request: HttpRequest) -> int:
    """The body's declared length (refusal() let only digits through)."""
    return _length(request) or 0


def client_address(request: HttpRequest) -> str:
    """The connection's own address: a header could name any."""
    return str(request.META.get("REMOTE_ADDR") or "")


class _Pool:
    """Places of one kind in this process: `size` in all, `share` for one holder (an address, or an account)."""

    def __init__(self, size: int, share: int) -> None:
        self.size, self.share = size, share
        self.taken = 0
        self.by_holder: dict[str, int] = {}

    def free_for(self, holder: str) -> bool:
        return self.taken < self.size and not self.holds_its_share(holder)

    def holds_its_share(self, holder: str) -> bool:
        return self.by_holder.get(holder, 0) >= self.share

    def take(self, holder: str) -> None:
        self.taken += 1
        self.by_holder[holder] = self.by_holder.get(holder, 0) + 1

    def give(self, holder: str) -> None:
        self.taken -= 1
        left = self.by_holder[holder] - 1
        if left:
            self.by_holder[holder] = left
        else:
            del self.by_holder[holder]


class _Pools:
    """The three pools of one process (one middleware instance), and the signed places each account holds."""

    def __init__(self, places: dict[str, int]) -> None:
        self.bodies = _Pool(places["readers"], places["address_readers"])
        self.anonymous = _Pool(places["anonymous_readers"], places["address_anonymous_readers"])
        self.signed = _Pool(places["signed_readers"], places["address_signed_readers"])
        self.accounts = _Pool(places["signed_readers"], places["account_signed_readers"])
        self.lock = threading.Lock()

    def take(self, request: HttpRequest, *, anonymous: bool) -> _Places | None:
        """The places, or None when one isn't free (never waits)."""
        address = client_address(request)
        wanted = [(self.bodies, address)]
        if anonymous:
            wanted.append((self.anonymous, address))
        else:
            wanted += [(self.signed, address), (self.accounts, account_of(request))]
        with self.lock:
            if not all(pool.free_for(holder) for pool, holder in wanted):
                return None
            for pool, holder in wanted:
                pool.take(holder)
        return _Places(self, tuple(wanted))

    def account_full(self, request: HttpRequest) -> bool:
        """Whether this signed-in account's own bodies hold all the places it may."""
        with self.lock:
            return self.accounts.holds_its_share(account_of(request))


def account_of(request: HttpRequest) -> str:
    """The signed-in account a session names (signed_in() checked it)."""
    return str(request.session.get(SESSION_USER))


class _Places:
    """The places a request whose body is arriving holds, given back once: when its body is in, or when the
    request ends."""

    def __init__(self, pools: _Pools, held: tuple[tuple[_Pool, str], ...]) -> None:
        self._pools = pools
        self._held = held

    def give_back(self) -> None:
        with self._pools.lock:
            held, self._held = self._held, ()
            for pool, holder in held:
                pool.give(holder)


def _read_form(request: HttpRequest, places: _Places) -> HttpResponse | None:
    """A body Django holds in memory anyway (DATA_UPLOAD_MAX_MEMORY_SIZE: forms, the sign-in) is read whole now,
    and its places given back once it is in; a larger one (an upload, spooled to /tmp as it is read) gives them
    back when its last byte is in (`_when_in`), at once when the server has read it already (ASGI), or when the
    request ends. None: go on; else the answer to a body that didn't arrive (400)."""
    most = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
    if most is not None and _declared(request) > most:
        if not _when_in(request, places.give_back):
            places.give_back()  # no socket stream to watch: the body is in already
        return None
    try:
        request.body  # noqa: B018 - read now, kept on the request for the form
    except OSError:  # (UnreadablePostError: the sender went away, or its time was up)
        from ..errors import bad_request  # noqa: PLC0415

        return bad_request(request)
    finally:
        places.give_back()
    return None


def _when_in(request: HttpRequest, hook: Callable[[], None]) -> bool:
    """`hook` called once the body's last byte is read (Django's LimitedStream over the WSGI server's body; a check
    between Django's reads would come too late). False: no stream to watch."""
    stream = getattr(request, "_stream", None)
    if stream is None or not hasattr(stream, "_read") or not hasattr(stream, "limit"):
        return False
    hooks: list[Callable[[], None]] | None = request.META.get(HOOKS_KEY)
    if hooks is None:
        hooks = []
        request.META[HOOKS_KEY] = hooks
        read = stream._read

        def watched_read(size: int = -1, /) -> bytes:
            data: bytes = read(size)
            if stream._pos + len(data) >= stream.limit:
                for each in hooks:
                    each()
                hooks.clear()
            return data

        stream._read = watched_read
    hooks.append(hook)
    return True


def _deadline(request: HttpRequest, seconds: float) -> None:
    """The whole body within `seconds`: each read waits at most that long, and a timer shuts the connection's
    reading side when the time is up (gunicorn's reader loops on the socket until it has what it asked for, so a
    check between Django's reads would not cut a sender that trickles a byte at a time). Called off once the body
    is in, or when the request ends. Only under gunicorn (its socket in the request)."""
    sock = request.META.get("gunicorn.socket")
    stream = getattr(request, "_stream", None)
    if sock is None or stream is None:
        return
    with contextlib.suppress(OSError):
        sock.settimeout(seconds)

    def cut() -> None:
        with contextlib.suppress(OSError):
            sock.shutdown(socket.SHUT_RD)

    timer = threading.Timer(seconds, cut)
    timer.daemon = True
    _when_in(request, timer.cancel)  # all of it is in: nothing left to cut
    request.META[DEADLINE_KEY] = timer  # started by the middleware once the body has its places


def _closed_after(request: HttpRequest, response: HttpResponse) -> HttpResponse:
    """The connection closed after this answer, its body unread (`_linger`). The answer says its length: without
    one a proxy that flushes a chunked answer at once can stop before its end."""
    if not response.streaming and not response.has_header("Content-Length"):
        response["Content-Length"] = str(len(response.content))
    sock = request.META.get("gunicorn.socket")
    if sock is not None:
        # Django calls these once the answer is written (HttpResponseBase.close).
        closers: list[Callable[[], None]] = response._resource_closers  # type: ignore[attr-defined]
        closers.append(lambda: _linger(sock))
    return response


def _linger(sock: socket.socket) -> None:
    """After the refusal's answer is written: no more from us and nothing more read (shut both ways), and the
    connection itself closed LINGER seconds later by a timer, the body still unread; the worker's thread goes on at
    once. Closing at once, with the body's next bytes unread, makes the kernel reset the connection, and a proxy
    can lose the answer to that reset (a bare 502)."""
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_WR)
        kept = sock.dup()  # the connection stays open while this copy does
        sock.shutdown(socket.SHUT_RD)
        timer = threading.Timer(LINGER, kept.close)
        timer.daemon = True
        timer.start()


class SpoolingHandler(TemporaryFileUploadHandler):
    """Django's handler for files spooled to /tmp, which notes each file on its request, so the middleware removes
    them all when the request ends: also a failed or refused upload's. Opt-in, in place of Django's
    ``TemporaryFileUploadHandler``::

        FILE_UPLOAD_HANDLERS = [
            "django.core.files.uploadhandler.MemoryFileUploadHandler",
            "superapp.apps.admin_portal.middleware.body_limit.SpoolingHandler",
        ]
    """

    def new_file(self, *args: Any, **kwargs: Any) -> None:
        super().new_file(*args, **kwargs)
        spooled = getattr(self.request, "spooled_files", None)
        if spooled is None:
            spooled = []
            self.request.spooled_files = spooled  # type: ignore[union-attr]
        spooled.append(self.file)


def _remove_spooled(request: HttpRequest) -> None:
    """Every file this request spooled, closed (a temporary file goes when closed)."""
    for spooled in getattr(request, "spooled_files", ()):
        with contextlib.suppress(OSError, ValueError):
            spooled.close()
