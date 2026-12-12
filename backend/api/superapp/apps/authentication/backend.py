import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

logger = logging.getLogger(__name__)

UserModel = get_user_model()


class EmailBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or password is None:
            return None  # allauth passes email=..., its own backend checks those
        try:
            user = UserModel.objects.filter(email=username).first()
            if not user:
                logger.debug("EmailBackend: no user with the given email")
                # Hash anyway, so the answer takes as long as for an existing account (as Django's ModelBackend).
                UserModel().set_password(password)
                return None
        except UserModel.DoesNotExist:
            return None
        else:
            if user.check_password(password):
                logger.debug("EmailBackend: password check passed for user=%s", user.pk)
                return user
            logger.debug("EmailBackend: password check failed for user=%s", user.pk)
        return None
