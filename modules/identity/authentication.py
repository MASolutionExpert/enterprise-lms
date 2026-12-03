from django.contrib.auth import authenticate

from .throttle import allow_login


class LoginRateLimited(Exception):
    pass


def authenticate_manager(request, phone, password):
    if not allow_login(request, phone):
        raise LoginRateLimited
    user = authenticate(request, phone=phone, password=password)
    if not user or not user.is_staff:
        return None
    if (
        not user.is_superuser
        and not user.grants.filter(
            is_active=True, organization__is_active=True, role__is_active=True
        ).exists()
    ):
        return None
    return user
