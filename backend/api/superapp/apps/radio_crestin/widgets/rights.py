"""Rights and licences: what lets a station carry what it broadcasts, or a producer give us its songs, as a list of
choices (the user: "a list of options, for each one, and then an option others"). A station's:

- a licence from each Romanian collective management body a radio needs (ORDA's radio broadcasting methodologies:
  UCMR-ADA for the music's authors, CREDIDAM for its performers, UPFR for the recordings' producers), each with its
  licence or contract number (optional);
- "Am obținut aprobarea compozitorilor" (the user, 2026-12-12);
- "Difuzăm doar conținut propriu", which leaves the others out;
- "Altele", with its text.

A producer's: "Dețin drepturile asupra melodiilor trimise" (as their author, performer or producer), "Prin casa de
discuri sau distribuitor" with its name, "Altele" with its text.

It is kept as text (StationOwner.rights_info, AgreementAnswer.rights_info: the evidence, which staff, the emails and
"Evidence for the App Store" read), one line per choice, in Romanian whatever the page's language, so that it reads
back into the choices (`read`); an older free text reads back as "Altele" with that text. No migration.

    rights_info = RightsField(label=_('Rights and licences'))   # kind='producer': a producer's; cleans to that text
"""
from dataclasses import dataclass, field

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _, pgettext_lazy

from .media import WIDGET_MEDIA

DETAIL_MAX = 80
TEXT_MAX = 500


@dataclass(frozen=True)
class Choice:
    key: str
    line: str  # its line in the text, before ": <detail>" (stored: never translated)
    label: str
    hint: str = ''
    detail: str = ''  # '' | 'short' (an input) | 'text' (a box)
    detail_required: bool = False
    detail_label: str = ''
    detail_placeholder: str = ''
    detail_error: str = ''  # when its required detail is missing
    alone: bool = False  # leaves the other choices out


def _licence(key, body, covers):
    # detail_label is filled in with the body's name when drawn, in the page's language
    return Choice(key, body, body, covers, detail='short', detail_placeholder=_('e.g. no. 123/2025'),
                  detail_label=_('%(body)s licence or contract number (optional)'))


OTHER_KEY = 'other'


def _other(placeholder):
    return Choice(OTHER_KEY, 'Altele', pgettext_lazy('rights', 'Other'), detail='text', detail_required=True,
                  detail_label=_('Other rights or licences'), detail_placeholder=placeholder,
                  detail_error=_('Write which other rights or licences.'))


CHOICES = {
    'station': (
        _licence('ucmr_ada', 'UCMR-ADA', _("The music's authors: composers and lyricists")),
        _licence('credidam', 'CREDIDAM', _('The performers: singers and musicians')),
        _licence('upfr', 'UPFR', _("The recordings' producers")),
        Choice('composers', 'Am obținut aprobarea compozitorilor', _("We obtained the composers' approval")),
        Choice('own_content', 'Difuzăm doar conținut propriu', _('We broadcast only our own content'),
               _('We hold the rights to everything we broadcast: no licence needed.'), alone=True),
        _other(_('e.g. a contract with each artist we broadcast')),
    ),
    'producer': (
        Choice('own_rights', 'Dețin drepturile asupra melodiilor trimise', _('I hold the rights to the songs I send'),
               _('As their author, performer or producer.')),
        Choice('label', 'Prin casa de discuri sau distribuitor', _('Through a record label or distributor'),
               detail='short', detail_required=True, detail_label=_("The record label's or distributor's name"),
               detail_placeholder=_('e.g. Elim Music'),
               detail_error=_("Write the record label's or distributor's name.")),
        _other(_('e.g. a contract with each artist')),
    ),
}


@dataclass
class Rights:
    ticked: tuple = ()
    details: dict = field(default_factory=dict)


def read(text: str, kind: str = 'station') -> Rights:
    """The choices a text holds: our lines, and anything else as "Altele"."""
    choices = {choice.line: choice for choice in CHOICES[kind]}
    ticked, details, other = [], {}, []
    for line in (text or '').splitlines():
        line = line.strip()
        start, colon, detail = line.partition(':')
        choice = choices.get(start.strip())
        if choice is not None and choice.key != OTHER_KEY and (colon or line == start):
            ticked.append(choice.key)
            details[choice.key] = detail.strip()
        elif choice is not None and colon:  # "Altele: …"
            other.append(detail.strip())
        elif line:
            other.append(line)
    if any(other):
        ticked.append(OTHER_KEY)
        details[OTHER_KEY] = '\n'.join(filter(None, other))
    return Rights(tuple(choice.key for choice in CHOICES[kind] if choice.key in ticked), details)


def write(rights: Rights, kind: str = 'station') -> str:
    """The text of the choices, one line each, in the list's order."""
    lines = []
    for choice in CHOICES[kind]:
        if choice.key in rights.ticked:
            detail = rights.details.get(choice.key, '') if choice.detail else ''
            lines.append(f'{choice.line}: {detail}' if detail else choice.line)
    return '\n'.join(lines)


def _plain(value) -> str:
    return ' '.join(str(value or '').split())


class RightsInput(forms.Widget):
    """A box per choice; a ticked one shows its detail's input (rcRights in widgets.js; without the script they all
    show). Its inputs: `<name>` (the boxes) and `<name>-<choice>` (the details)."""

    template_name = 'radio_crestin/widgets/rights.html'
    media = WIDGET_MEDIA
    use_fieldset = True

    def __init__(self, attrs=None, kind='station'):
        super().__init__({'class': 'el-input', **(attrs or {})})
        self.kind = kind

    @property
    def skeleton_px(self):
        """Its height while a dialog's form loads (admin_portal containers.field_height), wide and on a phone: a box
        and its hint per choice, none ticked."""
        return 43 * len(CHOICES[self.kind]), 46 * len(CHOICES[self.kind])

    def value_from_datadict(self, data, files, name):
        ticked = data.getlist(name) if hasattr(data, 'getlist') else data.get(name) or []
        choices = CHOICES[self.kind]
        details = {choice.key: str(data.get(f'{name}-{choice.key}') or '').strip() if choice.detail == 'text'
                   else _plain(data.get(f'{name}-{choice.key}')) for choice in choices if choice.detail}
        return Rights(tuple(choice.key for choice in choices if choice.key in ticked), details)

    def value_omitted_from_data(self, data, files, name):
        return False  # no box ticked sends nothing: that is an answer too

    def format_value(self, value):
        return value if isinstance(value, Rights) else read(value, self.kind)

    def id_for_label(self, id_):
        return f'{id_}_0' if id_ else id_

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        rights = context['widget']['value']
        own_id = context['widget']['attrs'].get('id') or f'id_{name}'
        options = [{'choice': choice, 'id': f'{own_id}_{index}', 'ticked': choice.key in rights.ticked,
                    'detail_name': f'{name}-{choice.key}', 'detail': rights.details.get(choice.key, ''),
                    'detail_label': choice.detail_label and choice.detail_label % {'body': choice.line}}
                   for index, choice in enumerate(CHOICES[self.kind])]
        context['widget'].update(options=options, alone=' '.join(o.key for o in CHOICES[self.kind] if o.alone),
                                 detail_max=DETAIL_MAX, text_max=TEXT_MAX)
        return context


class RightsField(forms.Field):
    """The choices, checked: at least one (when required), each detail a choice needs, and a choice that goes alone
    ("conținut propriu") alone. Cleans to their text (`write`)."""

    widget = RightsInput
    default_error_messages = {
        'required': _('Choose at least one option.'),
        'detail': _('Fill in what “%(choice)s” asks for.'),
        'alone': _('“%(choice)s” leaves the other options out: untick one or the other.'),
        'too_long': _('Write at most %(limit_value)d characters.'),
    }

    def __init__(self, *, kind='station', **kwargs):
        super().__init__(**kwargs)
        self.set_kind(kind)

    def set_kind(self, kind):
        """A station's choices or a producer's (an OwnerForm learns its agreement's kind after it is made)."""
        self.kind = self.widget.kind = kind

    def to_python(self, value):
        return value if isinstance(value, Rights) else read(value, self.kind)

    def validate(self, value):
        if not value.ticked:
            if self.required:
                raise ValidationError(self.error_messages['required'], code='required')
            return
        chosen = [choice for choice in CHOICES[self.kind] if choice.key in value.ticked]
        for choice in chosen:
            if choice.alone and len(chosen) > 1:
                raise ValidationError(self.error_messages['alone'], code='alone', params={'choice': choice.label})
        for choice in chosen:
            if choice.detail_required and not value.details.get(choice.key):
                if choice.detail_error:
                    raise ValidationError(choice.detail_error, code='detail')
                raise ValidationError(self.error_messages['detail'], code='detail', params={'choice': choice.label})
        for choice in chosen:
            limit = TEXT_MAX if choice.detail == 'text' else DETAIL_MAX
            if len(value.details.get(choice.key, '')) > limit:
                raise ValidationError(self.error_messages['too_long'], code='too_long', params={'limit_value': limit})

    def clean(self, value):
        rights = self.to_python(value)
        self.validate(rights)
        return write(rights, self.kind)

    def has_changed(self, initial, data):
        return write(self.to_python(initial), self.kind) != write(self.to_python(data), self.kind)
