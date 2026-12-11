"""Dates and numbers as Romanian writes them: "11 decembrie 2026" (Django's Romanian month names are capitalised),
"1.234", "20 de difuzări"."""
from zoneinfo import ZoneInfo

from django import template
from django.utils import formats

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


MISSING = '—'


@register.filter
def ro_number(value, decimals=0) -> str:
    """1.234 or 4,5: Romanian grouping and decimal comma; "—" when there is no number."""
    if value is None or value == '':
        return MISSING
    return formats.number_format(value, decimal_pos=int(decimals), use_l10n=True, force_grouping=True)


@register.filter
def ro_hours(value) -> str:
    """Listening hours: one decimal under 10, whole hours above."""
    if value is None or value == '':
        return MISSING
    return ro_number(value, 1 if value < 10 else 0)


@register.filter
def ro_count(count, forms: str) -> str:
    """"1 difuzare", "5 difuzări", "20 de difuzări": `forms` is "singular|plural"; Romanian puts "de" before the
    plural from 20 (and after 100, 200…), not for 101-119."""
    singular, plural = forms.split('|')
    if count == 1:
        return f'1 {singular}'
    with_de = count and (count % 100 == 0 or count % 100 >= 20)
    return f'{ro_number(count)} {"de " if with_de else ""}{plural}'


@register.filter
def ro_short_day(moment) -> str:
    """"10 dec." (the charts' and the notes' short dates)."""
    if not moment:
        return ''
    return f'{moment.day} {SHORT_MONTHS[moment.month - 1]}'


SHORT_MONTHS = ('ian.', 'feb.', 'mar.', 'apr.', 'mai', 'iun.', 'iul.', 'aug.', 'sept.', 'oct.', 'nov.', 'dec.')


@register.filter
def ro_stars(stars) -> str:
    """★★★★☆ for 4 of 5 (screen readers get the number beside it)."""
    stars = max(0, min(int(stars or 0), 5))
    return '★' * stars + '☆' * (5 - stars)
