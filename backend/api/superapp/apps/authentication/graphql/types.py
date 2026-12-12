import datetime

import strawberry_django

from superapp.apps.authentication.models import User


# Everything but the password hash.
@strawberry_django.type(User, exclude=["password"])
class UserType:
    email_verified: datetime.datetime | None
    phone_verified: datetime.datetime | None
    is_unverified: bool

    @strawberry_django.field(deprecation_reason="Use isUnverified; User.is_anonymous is always False now.")
    def is_anonymous(self) -> bool:
        # Keeps the field's old meaning for API clients (neither email nor phone number verified).
        return self.is_unverified
