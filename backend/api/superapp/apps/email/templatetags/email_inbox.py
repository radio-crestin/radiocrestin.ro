"""The inbox templates' helpers: Gmail-style short dates, and a person's initial and colour."""
import hashlib

from django import template
from django.utils import timezone
from django.utils.dateformat import format as date_format

register = template.Library()


@register.filter
def mail_date(value) -> str:
    """10:41 today, 9 Dec this year, 9.12.2025 before."""
    if not value:
        return ''
    local = timezone.localtime(value)
    today = timezone.localdate()
    if local.date() == today:
        return date_format(local, 'H:i')
    return date_format(local, 'j M' if local.year == today.year else 'j.m.Y')


@register.filter
def initial(value) -> str:
    text = str(value or '').strip().lstrip('"\'')
    return (text[:1] or '?').upper()


@register.filter
def hue(value) -> int:
    """A steady colour for an address: the same person always gets the same avatar."""
    return hashlib.sha1(str(value or '').lower().encode()).digest()[0] * 360 // 256
