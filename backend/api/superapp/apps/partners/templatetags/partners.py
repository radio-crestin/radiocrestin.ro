"""Dates as Romanian writes them: "11 decembrie 2026" (Django's Romanian month names are capitalised)."""
from zoneinfo import ZoneInfo

from django import template

register = template.Library()

ROMANIA = ZoneInfo('Europe/Bucharest')
MONTHS = ('ianuarie', 'februarie', 'martie', 'aprilie', 'mai', 'iunie', 'iulie', 'august', 'septembrie',
          'octombrie', 'noiembrie', 'decembrie')


@register.filter
def ro_day(moment) -> str:
    if not moment:
        return ''
    local = moment.astimezone(ROMANIA) if hasattr(moment, 'astimezone') and getattr(moment, 'tzinfo', None) else moment
    return f'{local.day} {MONTHS[local.month - 1]} {local.year}'


@register.filter
def ro_time(moment) -> str:
    if not moment:
        return ''
    local = moment.astimezone(ROMANIA)
    return f'{ro_day(local)}, ora {local:%H:%M}'


@register.filter
def stars(count) -> str:
    """★★★★☆ for 4 of 5 (the label for screen readers is the template's)."""
    count = max(0, min(5, int(count or 0)))
    return '★' * count + '☆' * (5 - count)
