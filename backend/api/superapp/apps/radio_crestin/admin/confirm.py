"""Confirmations for admin actions that act on POST: the theme's small dialog over the record (a page without
scripts), whose POST with confirm=yes (and its CSRF token) does the work.

    if request.method == 'GET' or request.POST.get('confirm') != 'yes':
        return confirm(self, request, obj, title=_('Rotate preview token'), submit=_('Rotate token'),
                       lines=[_('The current preview links stop working.')])
    ...do it...
    return done(self, request, obj, _('Preview token rotated'))
"""
from django import forms
from django.contrib import messages
from django.contrib.messages import SUCCESS
from django.contrib.messages.storage.base import Message
from django.http import HttpResponse
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.urls import reverse

from superapp.apps.admin_portal.ui import containers, record_views

BODY = 'admin/radio_crestin/confirm_body.html'


class ConfirmForm(forms.Form):
    """Nothing to fill: the POST (with its CSRF token) is the yes."""
    confirm = forms.CharField(widget=forms.HiddenInput, initial='yes')


def change_url(model_admin, obj):
    opts = model_admin.model._meta
    return reverse(f'{model_admin.admin_site.name}:{opts.app_label}_{opts.model_name}_change', args=(obj.pk,))


def confirm(model_admin, request, obj, *, title, submit, lines=(), items=(), template=BODY, size='sm', cautious=False,
            **context):
    """The question: `lines` (sentences) and `items` (a list) by default, or the admin's own `template` (which
    writes the hidden confirm input itself); no `submit` leaves only Cancel; `cautious` for what can't be undone
    (Cancel has the focus, so Enter doesn't do it)."""
    return record_views.dialog_response(request, {
        **model_admin.admin_site.each_context(request),
        'opts': model_admin.model._meta,
        'original': obj,
        'form': ConfirmForm(),
        'title': title,
        'submit': submit,
        'lines': lines,
        'items': items,
        'template': template,
        'size': size,
        'cautious': cautious,
        'url': request.path,
        'cancel': change_url(model_admin, obj),
        **context,
    })


def done(model_admin, request, obj, text, *, shown=False):
    """After the POST: the dialog closes and the record page re-renders; `text` is a toast unless the page itself
    shows the result (`shown`). Without scripts: back to the record page with `text` as a message."""
    if containers.container_of(request):
        if shown:
            return record_views.saved_response(model_admin, request, obj)
        html = render_to_string('ui/shell/toasts_oob.html', {'messages': [Message(SUCCESS, text)]}, request=request)
        return HttpResponse(html, headers={'HX-Trigger': containers.saved()['HX-Trigger'], 'HX-Reswap': 'none'})
    messages.success(request, text)
    return redirect(change_url(model_admin, obj))


def refused(model_admin, request, obj_or_id, text, level=messages.ERROR):
    """The action can't run now: back to the record page with why (from a dialog too)."""
    messages.add_message(request, level, text)
    opts = model_admin.model._meta
    pk = getattr(obj_or_id, 'pk', obj_or_id)
    url = reverse(f'{model_admin.admin_site.name}:{opts.app_label}_{opts.model_name}_change', args=(pk,))
    return containers.go(url) if containers.container_of(request) else redirect(url)
