import uuid

from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from guardian.mixins import GuardianUserMixin


def default_is_staff() -> bool:
    """Default of User.is_staff for new users: never staff (an admin grants it). Kept for migration 0007."""
    return False


class AccountSource(models.TextChoices):
    LOCAL = "local", _("Password here")
    DIRECTORY = "directory", _("Directory (LDAP)")


class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None):
        """
        Creates and saves a User with the given email, date of
        birth and password.
        """
        if not email:
            raise ValueError("Users must have an email address")

        user = self.model(
            email=self.normalize_email(email),
        )

        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None):
        """
        Creates and saves a superuser with the given email, date of
        birth and password.
        """
        user = self.create_user(
            email,
            password=password,
        )
        user.is_staff = True
        user.is_superuser = True
        user.save(using=self._db)
        return user

    def get_by_natural_key(self, *args):
        """
        Get a user by their natural key (email, phone number, or anonymous ID).
        """
        if len(args) == 1:
            key = args[0]
        else:
            # Handle case where natural key is unpacked as individual characters
            key = "".join(args)

        return self.get(Q(email=key) | Q(phone_number=key) | Q(anonymous_id=key))


class User(AbstractUser, GuardianUserMixin):
    username = None
    password = models.CharField(_("password"), max_length=128, blank=True, null=False)

    anonymous_id = models.CharField(_("Anonymous ID"), max_length=512, blank=True, null=True, unique=True)
    anonymous_id_verified = models.DateTimeField(_("Anonymous ID verified"), blank=True, null=True)

    email = models.EmailField(_("email address"), blank=True, null=True, unique=True)
    email_verified = models.DateTimeField(_("Email verified"), blank=True, null=True)

    phone_number = models.CharField(_("Phone number"), max_length=255, blank=True, null=True, unique=True)
    phone_number_verified = models.DateTimeField(_("Phone number verified"), blank=True, null=True)
    checkout_phone_number = models.CharField(_("Checkout phone number"), max_length=255, blank=True, null=True)  # noqa: DJ001
    photo_url = models.CharField(max_length=255, blank=True, null=True)  # noqa: DJ001

    address = models.CharField(max_length=1024, blank=True, null=True)  # noqa: DJ001

    is_staff = models.BooleanField(
        _("staff status"),
        default=default_is_staff,
        help_text=_("Designates whether the user can log into this admin site."),
    )

    # The account's role (roles.py): the key of one of SUPERAPP_ROLES, empty for none. Kept in sync with the role's
    # group on every save; the choices come from the settings, so a changed list needs no migration.
    role = models.CharField(_("role"), max_length=64, blank=True, default="", db_index=True)

    # Where the account signs in (directory/): "local" with its own password here, "directory" with the password of
    # its directory account (Active Directory or another LDAP directory), checked by the directory and never stored.
    source = models.CharField(_("signs in with"), max_length=16, choices=AccountSource.choices, default="local")
    # The directory object the account belongs to (objectGUID, else entryUUID, as hex), pinned at its first directory
    # sign-in: another object with the same email (deleted and made again, a reused mailbox) is refused.
    directory_object_id = models.CharField(_("directory object"), max_length=32, blank=True, default="")

    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    modified_at = models.DateTimeField(_("modified at"), auto_now=True)

    objects = CustomUserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["anonymous_id"], name="unique_anonymous_id", condition=~Q(anonymous_id=None)
            ),
            models.UniqueConstraint(fields=["email"], name="unique_email", condition=~Q(email=None)),
            models.UniqueConstraint(
                fields=["phone_number"], name="unique_phone_number", condition=~Q(phone_number=None)
            ),
        ]
        verbose_name = _("user")
        verbose_name_plural = _("users")
        permissions = (
            ("can_view_dashboard", "Can view dashboard"),
            ("can_view_custom_page", "Can view custom page"),
            ("is_normal_user", "Is a normal user?"),
        )

    def __str__(self):
        if self.email or self.phone_number:
            if self.full_name:
                return f"{self.full_name} {self.email or self.phone_number}"
            return f"{self.email or self.phone_number}"

        return f"Anonymous {self.pk}"

    def save(self, *args, **kwargs):
        if not self.password:
            self.password = uuid.uuid4().hex

        super().save(*args, **kwargs)

    def check_password(self, raw_password):
        # A directory account's password is the directory's: never one stored here (set_unusable_password at its
        # sign-in), also not one set afterwards through a reset or the admin.
        if self.source == AccountSource.DIRECTORY:
            return False
        return super().check_password(raw_password)

    @property
    def is_directory_account(self) -> bool:
        return self.source == AccountSource.DIRECTORY

    @property
    def full_name(self):
        if self.first_name and self.last_name:
            return f"{self.last_name} {self.first_name}"

        return None

    @property
    def is_normal_user(self):
        return not self.is_superuser and self.has_perm("authentication.is_normal_user")

    @property
    def is_unverified(self) -> bool:
        """Neither the email address nor the phone number is verified yet.

        This used to be ``is_anonymous``, which Django reserves for AnonymousUser: with it True, Django's and
        guardian's backends gave such users no permissions at all, so a staff user whose email was never verified
        saw an empty admin. Every row of this model is a real user, so ``is_anonymous`` is False (Django's default).
        """
        return not self.email_verified and not self.phone_number_verified

    def natural_key(self):
        """Return a natural key for serialization."""
        if self.email:
            return (self.email,)
        elif self.phone_number:
            return (self.phone_number,)
        else:
            return (self.anonymous_id or f"anonymous-{self.pk}",)


class SignInLockout(models.Model):
    """Failed sign-ins and the lock of one account, or of one email address without an account (lockout.py).

    ``key`` is ``user:<pk>`` for an account and ``email:<sha256 of the normalised address>`` otherwise, so an email
    without an account locks exactly like one with (the answer never tells whether an account exists) and the
    address itself is not stored. Kept in the database, not the cache: a full or evicting cache never drops a lock.
    """

    key = models.CharField(_("key"), max_length=80, unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("user"),
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="sign_in_lockouts",
    )
    failures = models.PositiveIntegerField(_("failed sign-ins in a row"), default=0)
    last_failure_at = models.DateTimeField(_("last failed sign-in"), null=True, blank=True, db_index=True)
    locked_until = models.DateTimeField(_("locked until"), null=True, blank=True)
    locks = models.PositiveIntegerField(_("locks in a row"), default=0)

    class Meta:
        verbose_name = _("sign-in lockout")
        verbose_name_plural = _("sign-in lockouts")

    def __str__(self):
        return str(self.user) if self.user_id else _("Address without an account")


class InviteQuerySet(models.QuerySet):
    def pending(self):
        return self.filter(used_at__isnull=True, cancelled_at__isnull=True, expires_at__gt=timezone.now())


class Invite(models.Model):
    """A one-time link that lets a user choose a password (invites.py).

    Bound to the email address it was sent to: it works only while the account still has that address and is
    active, and it is cancelled when either changes. Only the SHA-256 of the token is stored.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("user"), on_delete=models.CASCADE, related_name="invites"
    )
    email = models.EmailField(_("sent to"))
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    expires_at = models.DateTimeField(_("expires at"))
    used_at = models.DateTimeField(_("used at"), null=True, blank=True)
    cancelled_at = models.DateTimeField(_("cancelled at"), null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("created by"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    objects = InviteQuerySet.as_manager()

    class Meta:
        verbose_name = _("invite")
        verbose_name_plural = _("invites")
        ordering = ["-created_at"]

    def __str__(self):
        return self.email

    @property
    def is_pending(self) -> bool:
        return self.used_at is None and self.cancelled_at is None and self.expires_at > timezone.now()


class RoleGroup(models.Model):
    """Which Django group is which role (roles.py): renaming a role renames its group, and the group of a role taken
    out of SUPERAPP_ROLES loses its permissions and members instead of keeping them under an old name."""

    key = models.CharField(_("role"), max_length=64, unique=True)
    group = models.OneToOneField(
        "auth.Group", verbose_name=_("group"), on_delete=models.CASCADE, related_name="superapp_role"
    )

    class Meta:
        verbose_name = _("role group")
        verbose_name_plural = _("role groups")

    def __str__(self):
        return self.key


class DirectoryConnection(models.Model):
    """The connection to the directory for directory sign-in (directory/): one row, edited in the admin. Directory
    sign-in is off while there is no row or it is not enabled; nothing then talks to a directory."""

    KIND_ACTIVE_DIRECTORY = "ad"
    KIND_GROUP_OF_NAMES = "groupOfNames"
    KINDS = [
        (KIND_ACTIVE_DIRECTORY, _("Active Directory")),
        (KIND_GROUP_OF_NAMES, _("Other LDAP directory (groupOfNames)")),
    ]

    enabled = models.BooleanField(_("directory sign-in on"), default=False)
    server_urls = models.TextField(
        _("servers"),
        blank=True,
        default="",
        help_text=_("One URL per line, tried in order: ldaps://dc1.example.org, or ldap://... with StartTLS."),
    )
    start_tls = models.BooleanField(
        _("StartTLS"), default=False, help_text=_("For ldap:// URLs: upgrade the connection to TLS before binding.")
    )
    ca_certificate = models.TextField(
        _("CA certificate (PEM)"),
        blank=True,
        default="",
        help_text=_("The CA that signed the servers' certificates. Empty: the system's trusted CAs."),
    )
    bind_dn = models.CharField(
        _("service account (bind DN)"),
        max_length=500,
        blank=True,
        default="",
        help_text=_("A read-only account that finds users and their groups."),
    )
    bind_password = models.CharField(
        _("service account password"),
        max_length=500,
        blank=True,
        default="",
        help_text=_("Or set SUPERAPP_DIRECTORY_BIND_PASSWORD in the environment, which wins."),
    )
    user_base = models.CharField(_("users base DN"), max_length=500, blank=True, default="")
    user_filter = models.CharField(
        _("user filter"),
        max_length=500,
        default="(&(objectClass=person)(|(mail={email})(userPrincipalName={email})))",
        help_text=_("{email} is replaced by the typed email, escaped."),
    )
    group_base = models.CharField(_("groups base DN"), max_length=500, blank=True, default="")
    kind = models.CharField(_("kind of directory"), max_length=16, choices=KINDS, default=KIND_ACTIVE_DIRECTORY)
    nested_groups = models.BooleanField(
        _("nested groups"),
        default=True,
        help_text=_("Active Directory: a member of a group inside a mapped group counts as a member."),
    )
    timeout_seconds = models.PositiveSmallIntegerField(
        _("timeout (seconds)"), default=5, help_text=_("To connect, and for each answer.")
    )
    changed_at = models.DateTimeField(_("changed at"), auto_now=True)

    class Meta:
        verbose_name = _("directory connection")
        verbose_name_plural = _("directory connection")

    def __str__(self):
        return str(_("Directory connection"))

    def clean(self):
        from .directory.config import problems

        found = problems(self, mappings=None)
        if found:
            from django.core.exceptions import ValidationError

            raise ValidationError(found)


class DirectoryGroup(models.Model):
    """A directory group whose members may sign in, and the role they get (the highest of their groups')."""

    connection = models.ForeignKey(
        DirectoryConnection, on_delete=models.CASCADE, related_name="groups", verbose_name=_("connection")
    )
    group_dn = models.CharField(_("group DN"), max_length=500)
    role = models.CharField(
        _("role"),
        max_length=64,
        blank=True,
        default="",
        help_text=_("Empty: members may sign in, without a role."),
    )

    class Meta:
        verbose_name = _("directory group")
        verbose_name_plural = _("directory groups")
        constraints = [models.UniqueConstraint(fields=["connection", "group_dn"], name="unique_directory_group")]

    def __str__(self):
        return self.group_dn
