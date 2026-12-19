"""The theme's form inputs: Django widgets (and the fields some of them clean to), each drawn by its template in
themes/base/templates/components/inputs/, looking like DESIGN_SYSTEM.md §11 in every theme, working without JavaScript,
inside htmx-swapped forms and under the strict CSP. components/README.md lists them with an example each.

    from superapp.apps.admin_portal.components.inputs import CurrencyInput, DateRangeField, RadioCards, TagsField
"""

from .affix import AffixInput
from .checkbox import CheckboxInput
from .choice_cards import CheckboxCards, RadioCards
from .color import ColorField, ColorInput
from .currency import CurrencyAmountField, CurrencyAmountWidget, CurrencyInput, Money
from .date import DateInput, SplitDateTimeInput, TimeInput
from .date_range import DateRangeField, DateRangeWidget
from .date_range_picker import DateRangePickerField, DateRangePickerWidget, date_range_picker, read_range
from .file_drop import FileDropInput
from .otp import OTPInput
from .percent import PercentInput
from .search import SearchInput
from .segmented import SegmentedControl
from .select import ComboSelect, ComboSelectMultiple, SelectInput
from .switch import SwitchInput
from .tags import TagsField, TagsInput
from .textarea import AutoTextarea

__all__ = [
    "AffixInput",
    "AutoTextarea",
    "CheckboxCards",
    "CheckboxInput",
    "ColorField",
    "ColorInput",
    "ComboSelect",
    "ComboSelectMultiple",
    "CurrencyAmountField",
    "CurrencyAmountWidget",
    "CurrencyInput",
    "DateInput",
    "DateRangeField",
    "DateRangePickerField",
    "DateRangePickerWidget",
    "DateRangeWidget",
    "FileDropInput",
    "Money",
    "OTPInput",
    "PercentInput",
    "RadioCards",
    "SearchInput",
    "SegmentedControl",
    "SplitDateTimeInput",
    "SelectInput",
    "SwitchInput",
    "TagsField",
    "TagsInput",
    "TimeInput",
    "date_range_picker",
    "read_range",
]
