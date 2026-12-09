from ..models import Contact


def upsert(email: str, name: str = '') -> Contact | None:
    if not email or '@' not in email:
        return None
    contact, created = Contact.objects.get_or_create(email=email.lower()[:254], defaults={'name': name[:255]})
    if not created and name and not contact.name:
        contact.name = name[:255]
        contact.save(update_fields=['name', 'updated_at'])
    return contact
