"""The first steps, in order, none skipped: (a) a password (the account itself), (b) the terms, (c) who owns it and
who represents it. Worked out from the data each time, so a partner resumes where it left."""
from ..models import PartnerAccount
from . import accounts, answers, terms

TERMS = 'terms'
OWNERSHIP = 'ownership'
STEPS = (TERMS, OWNERSHIP)


def step(account: PartnerAccount) -> str | None:
    """The step to do now; None once every step is done."""
    agreement = account.agreement
    if not terms.has_accepted(agreement):
        return TERMS
    if not answers.ownership_complete(agreement):
        return OWNERSHIP
    accounts.mark_onboarded(account)
    return None


def progress(account: PartnerAccount | None, agreement=None) -> list[tuple[str, bool]]:
    """For staff: each step and whether it is done (password, terms, ownership)."""
    agreement = agreement or (account.agreement if account else None)
    has_terms = agreement is not None and terms.has_accepted(agreement)
    return [
        ('password', account is not None),
        (TERMS, has_terms),
        (OWNERSHIP, has_terms and agreement is not None and answers.ownership_complete(agreement)),
    ]
