"""The widgets' script and stylesheet (static/radio_crestin/widgets/), one copy for the three.

The script must run before Alpine starts (it registers its components on "alpine:init"): `{{ form.media }}` in the
page's own HTML does that, as a plain <script> (not deferred). Scripts in HTML that htmx swaps in never run.
"""
from django import forms

WIDGET_MEDIA = forms.Media(
    css={'all': ['radio_crestin/widgets/widgets.css']},
    js=['radio_crestin/widgets/widgets.js'],
)


def with_class(attrs, css_class):
    """`attrs` with `css_class` in front of the classes it has."""
    return {**attrs, 'class': ' '.join(filter(None, [css_class, attrs.get('class')]))}
