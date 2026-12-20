"""Shared access helpers for staff role detection."""


def get_staff_flags(user):
    """Return normalized staff flags for a request user.

    A user counts as staff only when they are authenticated and have an
    active ``StaffProfile``. Superusers without a staff profile are treated
    as admins.
    """
    flags = {
        'is_manager': False,
        'is_admin': False,
        'user_store': None,
    }

    if not getattr(user, 'is_authenticated', False):
        return flags

    profile = getattr(user, 'staff_profile', None)
    if profile is not None:
        if not profile.is_active:
            return flags
        role = profile.role
        flags['user_store'] = profile.store
    elif getattr(user, 'is_superuser', False):
        role = 'admin'
    else:
        return flags

    flags['is_manager'] = role in ('manager', 'admin')
    flags['is_admin'] = role == 'admin'
    return flags
