from email.utils import parseaddr

from ..models import Mailbox, Receiving


def for_sender(address: str) -> Mailbox | None:
    """The mailbox an address sends from: its own, else the default one."""
    _name, email = parseaddr(address or '')
    active = Mailbox.objects.filter(is_active=True)
    return (active.filter(email__iexact=email).first() if email else None) or active.filter(is_default=True).first()


def own_addresses() -> set[str]:
    return {address.lower() for address in Mailbox.objects.values_list('email', flat=True)}


def receiving_through(connector: str):
    return Mailbox.objects.filter(is_active=True, receiving=connector)


def telnyx_mailboxes():
    return receiving_through(Receiving.TELNYX)
