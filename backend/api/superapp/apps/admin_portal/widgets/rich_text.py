import re
from html import unescape
from typing import Any

from django.utils.html import format_html, strip_tags
from django.utils.safestring import SafeString
from unfold.contrib.forms.widgets import WysiwygWidget

BLOCK_END = re.compile(r"<br\s*/?>|</(?:div|p|h[1-6]|li|blockquote|pre|figure)\s*>", re.IGNORECASE)


class RichTextWidget(WysiwygWidget):
    """unfold.contrib.forms' rich-text editor (WysiwygWidget: its toolbar, template and trix.config.js) on the Trix
    this component vendors (vendor.json), never the Trix 2.1.1 unfold ships: that one is open to eight published XSS
    advisories, fixed by 2.1.18 (stored scripts through an attachment's data-trix-attachment, GHSA-g9jg-w8vm-g96v;
    attributes of pasted HTML, GHSA-53g2-mvcc-q9x3; ...).

    A field gets it only when asked for: a SuperAppModelAdmin's or inline's TextField is unfold's plain textarea unless
    the admin lists it in ``rich_text_fields`` (admin/rich_text.py) or sets this widget itself (``formfield_overrides``,
    a form's ``Meta.widgets``). Use it instead of WysiwygWidget, which loads unfold's Trix. The field keeps the HTML
    Trix writes, unchecked on the server: show it elsewhere escaped, or sanitized.

    Its template (admin/rich_text_widget.html) puts unfold's inside an element with ``x-ignore`` and ``hx-disable``:
    Trix draws the stored HTML there, and Alpine and htmx never read it as directives. ``extend = False`` keeps
    unfold's Trix off the page. In an inline, a row added in the browser gets an editor tied to its own field
    (admin_portal/js/rich_text.js), and Duplicate copies the value (container_inlines.js)."""

    template_name = "admin/rich_text_widget.html"

    class Media:
        extend = False
        css = {"all": ("admin_portal/vendor/trix/trix.css",)}
        js = (
            "admin_portal/vendor/trix/trix.umd.min.js",
            "unfold/forms/js/trix.config.js",
            "admin_portal/js/rich_text.js",
        )


def plain_text(html: str, *, lines: bool = False) -> str:
    """The words of the HTML a rich-text field stores: tags dropped (Django's strip_tags), entities read, each block
    (a paragraph, heading, list item, line break) on a line of its own with ``lines``, else all on one line. Text, for
    an escaped place: an inline's summary row (ui/containers.py), a read-only value (rich_text_html), a list cell."""
    text = unescape(strip_tags(BLOCK_END.sub("\n", html)))
    kept = [" ".join(line.split()) for line in text.splitlines()]
    return ("\n" if lines else " ").join(line for line in kept if line)


def rich_text_html(html: str) -> SafeString:
    """A rich-text field's value where a record is read: its words, escaped, a block per line; never its markup."""
    return format_html('<span class="whitespace-pre-line">{}</span>', plain_text(html, lines=True))


def shows_rich_text(model_admin: Any, field: Any) -> bool:
    """Whether ``model_admin`` (an admin or inline) edits the model field ``field`` in the rich-text editor: it names
    it in ``rich_text_fields`` (admin/rich_text.py), or gives its kind RichTextWidget in ``formfield_overrides`` (the
    first of the field's classes found there, as Django's formfield_for_dbfield reads them). Read-only displays then
    show its words: the record page, its related tables, the rail's details, list cells (rich_text_html, plain_text)."""
    if model_admin is None or field is None:
        return False
    if field.name in (getattr(model_admin, "rich_text_fields", None) or ()):
        return True
    overrides = getattr(model_admin, "formfield_overrides", None) or {}
    for kind in type(field).__mro__:
        if kind in overrides:
            widget = overrides[kind].get("widget")
            kind_of_widget = widget if isinstance(widget, type) else type(widget)
            return issubclass(kind_of_widget, RichTextWidget)
    return False
