"""The portal's Romanian words for fields and errors, as the website's update pages had them
(web/src/common/components/Agreement/copy.ts, before the portal): polite plural, correct diacritics."""

ERRORS = {
    'required': 'Completați acest câmp.',
    'too_long': 'Textul este prea lung.',
    'too_short': 'Textul este prea scurt.',
    'invalid_email': 'Verificați adresa de e-mail.',
    'invalid_url': 'Verificați adresa. Exemplu: exemplu.ro',
    'invalid_phone': 'Verificați numărul de telefon. Exemplu: 0712 345 678',
    'invalid_facebook': 'Verificați adresa paginii de Facebook. Exemplu: facebook.com/radio-exemplu',
    'invalid_choice': 'Alegeți una dintre variante.',
    'invalid_image': 'Alegeți o imagine în format PNG, JPG sau WebP.',
    'too_small': 'Alegeți o imagine de cel puțin 200 × 200 pixeli.',
    'too_large': 'Imaginea depășește 10 MB. Alegeți un fișier mai mic.',
    'need_website_or_listen_url': 'Completați cel puțin site-ul web sau adresa fluxului live.',
    'unsupported_image': 'Nu putem folosi acest fișier. Alegeți o imagine în format PNG, JPG sau WebP.',
    'file_too_large': 'Imaginea depășește 10 MB. Alegeți un fișier mai mic.',
    'image_too_large_dimensions': 'Imaginea este prea mare. Alegeți una cu dimensiuni mai mici.',
    'too_many_files': 'Puteți adăuga o singură imagine.',
}
DEFAULT_ERROR = 'Verificați acest câmp.'


def error(code: str) -> str:
    return ERRORS.get(code, DEFAULT_ERROR)


OWNER_TYPES = (
    ('organization', 'Asociație sau biserică', 'ONG, cult sau parohie'),
    ('company', 'Firmă', 'SRL, SA, PFA sau II'),
    ('individual', 'Persoană fizică', 'Titularul este o persoană'),
)

DENOMINATIONS = (
    ('pentecostal', 'Penticostal'),
    ('baptist', 'Baptist'),
    ('brethren', 'Creștini după Evanghelie'),
    ('adventist', 'Adventist'),
    ('orthodox', 'Ortodox'),
    ('lords_army', 'Oastea Domnului'),
    ('roman_catholic', 'Romano-Catolic'),
    ('greek_catholic', 'Greco-Catolic'),
    ('reformed', 'Reformat'),
    ('lutheran', 'Luteran'),
    ('evangelical', 'Biserica Evanghelică Română'),
    ('nondenominational', 'Interconfesional'),
    ('other', 'Altă confesiune'),
    ('unknown', 'Nu știu'),
)
