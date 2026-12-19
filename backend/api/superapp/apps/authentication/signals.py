"""Signal receivers of the authentication app, connected in apps.py."""

from allauth.account.signals import user_logged_in as allauth_user_logged_in
from allauth.mfa.signals import authentication_failed as mfa_authentication_failed
from allauth.mfa.signals import authenticator_added
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from . import invites, lockout, roles, scoping, second_factor, sessions, totp_once
from .models import User


@receiver(allauth_user_logged_in, dispatch_uid="superapp_authentication_second_factor_setup")
def hold_for_second_factor_setup(sender, request, user, **kwargs):
    """A sign-in through allauth (password, code, social, passkey): hold it on the setup if a factor is missing."""
    second_factor.mark_setup_needed(request, user)
    lockout.succeeded(user)


@receiver(authenticator_added, dispatch_uid="superapp_authentication_totp_activation_used")
def activation_code_used(sender, request, user, authenticator, **kwargs):
    """The code typed to set up an authenticator app can't be used again to sign in."""
    if authenticator.type == "totp":
        totp_once.remember_activation(request, authenticator)


@receiver(mfa_authentication_failed, dispatch_uid="superapp_authentication_mfa_failure_counts")
def second_factor_failed(sender, request, user, reauthentication=False, **kwargs):
    """A wrong second-factor code counts towards the account lockout like a wrong password."""
    reason = "second factor (reauthentication)" if reauthentication else "second factor"
    lockout.failed(request, user=user, reason=reason)


@receiver(user_logged_in, dispatch_uid="superapp_authentication_session_started")
def session_started(sender, request, user, **kwargs):
    """Every sign-in (allauth's or any other login()) starts the absolute and idle session timers."""
    sessions.start(request)


@receiver(pre_save, sender=User, dispatch_uid="superapp_authentication_invite_binding_before")
def remember_invite_binding(sender, instance, update_fields=None, **kwargs):
    """The email and active state before a save, to cancel invites when either changes (below)."""
    if instance.pk is None or (update_fields is not None and not {"email", "is_active"} & set(update_fields)):
        return
    instance._superapp_invite_binding = sender.objects.filter(pk=instance.pk).values("email", "is_active").first()


@receiver(post_save, sender=User, dispatch_uid="superapp_authentication_invite_binding_after")
def cancel_invites_on_change(sender, instance, created, **kwargs):
    """An invite belongs to the address it was sent to and to an active account: a change cancels it."""
    before = instance.__dict__.pop("_superapp_invite_binding", None)
    if not before:
        return
    if (before["email"] or "").strip().lower() != (instance.email or "").strip().lower():
        invites.cancel_pending(instance, reason="email changed")
    elif before["is_active"] != instance.is_active:
        invites.cancel_pending(instance, reason="active state changed")


@receiver(pre_save, sender=User, dispatch_uid="superapp_authentication_role_staff")
def role_decides_staff(sender, instance, update_fields=None, **kwargs):
    """An account with a role reaches the admin site as its role says (``staff``); one whose role was taken away no
    longer does (superusers keep theirs). Roles off: nothing changes."""
    if not roles.enabled() or (update_fields is not None and "role" not in update_fields):
        return
    before = sender.objects.filter(pk=instance.pk).values_list("role", flat=True).first() if instance.pk else None
    instance._superapp_role_changed = before != instance.role
    role = roles.get(instance.role)
    if role is not None:
        instance.is_staff = role.staff or instance.is_superuser
    elif roles.get(before) is not None and not instance.is_superuser:
        instance.is_staff = False


@receiver(post_save, sender=User, dispatch_uid="superapp_authentication_role_group")
def role_group_membership(sender, instance, created, update_fields=None, **kwargs):
    """The account is in its role's group and in no other role's (groups that are not roles stay)."""
    changed = instance.__dict__.pop("_superapp_role_changed", False)
    if roles.enabled() and (created or changed):
        roles.apply_to_user(instance)
        scoping.forget(instance)


@receiver(user_login_failed, dispatch_uid="superapp_authentication_directory_padding")
def pad_failed_signin(sender, credentials, request=None, **kwargs):
    """While directory sign-in is on, a failed sign-in that didn't ask the directory takes as long as one that did."""
    from .directory.backend import pad_failed_signin as pad

    pad(sender, credentials, request=request, **kwargs)


@receiver(pre_save, sender=User, dispatch_uid="superapp_authentication_directory_never_superuser")
def directory_accounts_are_never_superusers(sender, instance, **kwargs):
    """Superusers are local accounts: a directory account never holds is_superuser."""
    if instance.source == "directory":
        instance.is_superuser = False
