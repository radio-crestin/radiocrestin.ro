"""Privileged account protection: what one admin may do to another admin's sign-in.

Setting a password or resetting the second factor of someone else takes their account over: whoever does it can
then sign in as that person (review finding M1). So, for another staff or superuser account:

- only a superuser sets its password, resets its second factor, removes one of its second factors, sends it an
  invite or changes its email address (a new address plus a password reset is a takeover too), in the User admin
  and in the email address admin alike;
- only a superuser adds, changes or removes one of its connected social accounts (a Google account of one's own
  connected to it signs in as that person);
- nobody sets the password or resets the second factor of an account with a pending invite, superusers included:
  the invite is how that person chooses their password, and an admin who set one first would hold a second account.

Only superusers can make someone a superuser (``is_superuser`` is read only for everyone else in the admin).
Plain Django permissions on top: ``authentication.change_user`` for the user actions, ``mfa.delete_authenticator``
to remove a single factor.
"""

from django.utils.translation import gettext as _

from . import invites

PASSWORD = "password"
SECOND_FACTOR = "second_factor"
INVITE = "invite"
EMAIL = "email"
SOCIAL_ACCOUNT = "social_account"


def is_privileged(user) -> bool:
    return bool(user.is_staff or user.is_superuser)


def refusal(actor, target, action: str) -> str | None:
    """Why ``actor`` may not do ``action`` to ``target``'s account, or None when allowed."""
    if action in (PASSWORD, SECOND_FACTOR) and invites.pending_invite(target) is not None:
        return _(
            "%(user)s has a pending invite: they choose their password with it. Cancel the invite (Invites) first."
        ) % {"user": target}
    if target.pk != actor.pk and is_privileged(target) and not actor.is_superuser:
        return {
            PASSWORD: _("Only a superuser can set the password of another staff account (%(user)s)."),
            SECOND_FACTOR: _("Only a superuser can reset the second factor of another staff account (%(user)s)."),
            INVITE: _("Only a superuser can send an invite to another staff account (%(user)s)."),
            EMAIL: _("Only a superuser can change the email address of another staff account (%(user)s)."),
            SOCIAL_ACCOUNT: _(
                "Only a superuser can change the connected accounts of another staff account (%(user)s)."
            ),
        }[action] % {"user": target}
    return None


def reset_second_factor(user) -> int:
    """Remove every authenticator app, passkey and recovery code of ``user``; how many were removed.

    The next sign-in of a staff user then leads to the setup of a new factor (second_factor.py).
    """
    from allauth.mfa.models import Authenticator

    removed, _details = Authenticator.objects.filter(user_id=user.pk).delete()
    return removed
