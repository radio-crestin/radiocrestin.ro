"""The partner forms' words for errors and choices (Romanian in the admin's catalogue, as the website's update pages
had them: polite plural, correct diacritics)."""
from django.utils.translation import gettext_lazy as _

ERRORS = {
    'required': _('Fill in this field.'),
    'too_long': _('The text is too long.'),
    'too_short': _('The text is too short.'),
    'invalid_email': _('Check the email address.'),
    'invalid_url': _('Check the address. Example: example.ro'),
    'invalid_phone': _('Check the phone number. Example: 0712 345 678'),
    'invalid_facebook': _('Check the Facebook page address. Example: facebook.com/radio-example'),
    'invalid_choice': _('Choose one of the options.'),
    'invalid_image': _('Choose a PNG, JPG or WebP image.'),
    'too_small': _('Choose an image of at least 200 × 200 pixels.'),
    'too_large': _('The image is over 10 MB. Choose a smaller file.'),
    'need_website_or_listen_url': _('Fill in at least the website or the live stream address.'),
    'unsupported_image': _("We can't use this file. Choose a PNG, JPG or WebP image."),
    'file_too_large': _('The image is over 10 MB. Choose a smaller file.'),
    'image_too_large_dimensions': _('The image is too large. Choose a smaller one.'),
    'too_many_files': _('You can add one image only.'),
}
DEFAULT_ERROR = _('Check this field.')


def error(code: str) -> str:
    return ERRORS.get(code, DEFAULT_ERROR)


# Who owns it: (value, label, hint), as radio_crestin's OwnerType.
OWNER_TYPES = (
    ('organization', _('Organization'), _('A company, an association, a church or another legal entity')),
    ('individual', _('Individual'), _('The owner is a person')),
)

DENOMINATIONS = (
    ('pentecostal', _('Pentecostal')),
    ('baptist', _('Baptist')),
    ('brethren', _('Christian Brethren')),
    ('adventist', _('Adventist')),
    ('orthodox', _('Orthodox')),
    ('lords_army', _("The Lord's Army")),
    ('roman_catholic', _('Roman Catholic')),
    ('greek_catholic', _('Greek Catholic')),
    ('reformed', _('Reformed')),
    ('lutheran', _('Lutheran')),
    ('evangelical', _('Romanian Evangelical Church')),
    ('nondenominational', _('Interdenominational')),
    ('other', _('Another denomination')),
    ('unknown', _("I don't know")),
)
