from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import User


def role_required(*roles):
    allowed_roles = set(roles)

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def wrapped_view(request, *args, **kwargs):
            user = request.user
            has_required_role = user.role in allowed_roles or (
                user.is_superuser and User.Role.ADMINISTRATOR in allowed_roles
            )
            if (
                user.account_status != User.AccountStatus.ACTIVE
                or not has_required_role
            ):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapped_view

    return decorator
