"""Signing in and out, and a forgotten password, as portal pages in Romanian. They are allauth's own views and forms
with the portal's templates, so the authentication app's lockout, allauth's rate limits and the session limits all
apply. After signing in a partner goes to the portal, staff to the admin (adapters.py)."""
from allauth.account.forms import ChangePasswordForm
from allauth.account.internal.flows.password_change import finalize_password_change
from allauth.account.views import LoginView, PasswordResetDoneView, PasswordResetFromKeyView, PasswordResetView
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.debug import sensitive_post_parameters

from .access import LOGIN_EMAIL_KEY
from .base import PartnerView, no_store


class PortalPage:
    def dispatch(self, request, *args, **kwargs):
        return no_store(super().dispatch(request, *args, **kwargs))


class PartnerLoginView(PortalPage, LoginView):
    template_name = 'partners/login.html'

    def get_initial(self):
        return {**super().get_initial(), 'login': self.request.session.get(LOGIN_EMAIL_KEY, '')}

    def form_valid(self, form):
        self.request.session.pop(LOGIN_EMAIL_KEY, None)
        return super().form_valid(form)


class PartnerLogoutView(View):
    http_method_names = ['post']

    def post(self, request):
        logout(request)
        messages.info(request, 'Ați ieșit din cont.')
        return redirect('partners:login')


class PartnerPasswordResetView(PortalPage, PasswordResetView):
    template_name = 'partners/password_reset.html'
    success_url = reverse_lazy('partners:password_reset_done')


class PartnerPasswordResetDoneView(PortalPage, PasswordResetDoneView):
    template_name = 'partners/password_reset_done.html'


class PartnerPasswordResetFromKeyView(PortalPage, PasswordResetFromKeyView):
    template_name = 'partners/password_reset_key.html'
    success_url = reverse_lazy('partners:login')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['action_url'] = reverse('partners:password_reset_key',
                                        kwargs={'uidb36': self.kwargs['uidb36'], 'key': self.kwargs['key']})
        return context


@method_decorator(sensitive_post_parameters('oldpassword', 'password1', 'password2'), name='dispatch')
class PasswordChangeView(PartnerView):
    """Contul meu › Schimbați parola: allauth's form (the current password, then the new one twice)."""

    def get(self, request):
        return self.render('partners/password_change.html', {'form': self.form()})

    def post(self, request):
        form = self.form(request.POST)
        if not form.is_valid():
            return self.render('partners/password_change.html', {'form': form})
        form.save()
        finalize_password_change(request, request.user)
        return redirect('partners:account')

    def form(self, data=None):
        form = ChangePasswordForm(data, user=self.request.user)
        for field in form.fields.values():
            field.widget.attrs['class'] = 'el-input el-input-lg'
        form.fields['oldpassword'].label = 'Parola de acum'
        form.fields['password1'].label = 'Parola nouă'
        form.fields['password2'].label = 'Parola nouă, din nou'
        return form
