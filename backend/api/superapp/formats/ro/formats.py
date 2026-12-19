"""Romanian dates for the admin, in the theme's way (day first, short month, 24-hour clock): "15 oct 2026, 11:21",
"15.10.2026". Django's Romanian formats give the rest (numbers "1.234,5", the date inputs "15.10.2026"). Its long
month names are capitalised ("Octombrie"), wrong inside a date: the short lowercase ones are used instead."""

DATE_FORMAT = "j b Y"
DATETIME_FORMAT = "j b Y, H:i"
TIME_FORMAT = "H:i"
SHORT_DATE_FORMAT = "d.m.Y"
SHORT_DATETIME_FORMAT = "d.m.Y, H:i"
YEAR_MONTH_FORMAT = "F Y"
MONTH_DAY_FORMAT = "j b"
