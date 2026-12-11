"""The logo a station (or producer) sends from its page, and the images its page's editor opens.

An upload comes from outside: it is decoded with Pillow, cropped square, shrunk to at most 1024 px and saved
again as PNG, so only pixels are kept (no metadata, nothing a browser could run).
"""
import logging
import uuid
from dataclasses import dataclass
from io import BytesIO

import requests
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

from ..models import Agreement, AgreementAnswer, AgreementAnswerStation, Stations
from . import station_owners

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
SIDE = 1024
MIN_SIDE = 200
FORMATS = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp', 'GIF': 'image/gif'}
FETCH_TIMEOUT_SECONDS = 5


class ArtworkError(ValueError):
    """`code` is the form's error code: too_large, invalid_image or too_small."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Picture:
    data: bytes
    content_type: str


DECODE_ERRORS = (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError)


def _decode(data: bytes) -> Image.Image:
    """The image, read only when it is a picture format and not too many pixels, or ArtworkError."""
    try:
        with Image.open(BytesIO(data)) as probe:
            probe.verify()
        image = Image.open(BytesIO(data))
        if image.format in FORMATS and image.width * image.height <= MAX_PIXELS:
            image.load()
            return ImageOps.exif_transpose(image)
    except DECODE_ERRORS as error:
        raise ArtworkError('invalid_image') from error
    raise ArtworkError('invalid_image')


def _square(image: Image.Image) -> Image.Image:
    side = min(image.size)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    return image.crop((left, top, left + side, top + side))


def _pixels(image: Image.Image) -> Image.Image:
    has_alpha = image.mode in ('RGBA', 'LA', 'PA') or (image.mode == 'P' and 'transparency' in image.info)
    try:
        return image.convert('RGBA' if has_alpha else 'RGB')
    except DECODE_ERRORS as error:
        raise ArtworkError('invalid_image') from error


def clean_upload(upload) -> ContentFile:
    """The uploaded file as a square PNG of at most 1024 px, or ArtworkError."""
    if upload.size > MAX_UPLOAD_BYTES:
        raise ArtworkError('too_large')
    image = _decode(upload.read())
    if min(image.size) < MIN_SIDE:
        raise ArtworkError('too_small')
    image = _square(_pixels(image))
    if image.width > SIDE:
        image = image.resize((SIDE, SIDE), Image.LANCZOS)
    out = BytesIO()
    image.save(out, format='PNG', optimize=True)
    return ContentFile(out.getvalue(), name=f'{uuid.uuid4().hex}.png')


# What the page's editor opens ---------------------------------------------------------------------------

def pending_answer(agreement: Agreement) -> AgreementAnswer | None:
    """A producer's latest answer, when it carries a picture nobody reviewed yet."""
    answer = agreement.latest_answer
    if answer and answer.artwork and answer.reviewed_at is None:
        return answer
    return None


def pending_station(agreement: Agreement, station: Stations) -> AgreementAnswerStation | None:
    """The station's part of the owner's latest answer, when it carries a logo nobody reviewed yet."""
    answer = agreement.latest_answer
    if answer is None or answer.reviewed_at is not None:
        return None
    return answer.stations.filter(station=station).exclude(artwork='').first()


def _primary(agreement: Agreement, station: Stations | None) -> Stations | None:
    """The station asked for; for an owner, else its primary station (what the page before owners shows)."""
    if station is not None or not agreement.owner_id:
        return station
    stations = station_owners.stations_of(agreement.owner)
    return stations[0] if stations else None


def pending_picture(agreement: Agreement, station: Stations | None = None) -> Picture | None:
    station = _primary(agreement, station)
    found = pending_station(agreement, station) if station else pending_answer(agreement)
    if found is None:
        return None
    with found.artwork.open('rb') as file:
        return Picture(file.read(), 'image/png')


def current_picture(agreement: Agreement, station: Stations | None = None) -> Picture | None:
    """The logo the apps show now (the station's, or the linked artist's), checked to be an image."""
    pictured = _primary(agreement, station) or agreement.artist
    if pictured is None:
        return None
    data = _read_file(pictured.thumbnail) if pictured.thumbnail else _fetch(pictured.thumbnail_url or '')
    if not data:
        return None
    try:
        image = _decode(data)
    except ArtworkError:
        return None
    return Picture(data, FORMATS[image.format] if image.format in FORMATS else 'image/png')


def _read_file(field) -> bytes | None:
    try:
        with field.open('rb') as file:
            return file.read(MAX_UPLOAD_BYTES + 1)
    except (OSError, ValueError) as error:
        logger.warning('Could not read the logo %s: %s', field.name, error)
        return None


def _fetch(url: str) -> bytes | None:
    if not url.startswith(('https://', 'http://')):
        return None
    try:
        with requests.get(url, timeout=FETCH_TIMEOUT_SECONDS, stream=True) as response:
            if response.status_code != 200:
                return None
            data = response.raw.read(MAX_UPLOAD_BYTES + 1, decode_content=True)
    except requests.RequestException as error:
        logger.warning('Could not fetch the logo %s: %s', url, error)
        return None
    return data if len(data) <= MAX_UPLOAD_BYTES else None
