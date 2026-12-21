"""Shared access helpers for staff role detection."""


def get_staff_flags(user):
    """Return normalized staff flags for a request user.

    Superusers always get admin flags, regardless of any staff profile they
    may have. Other users count as staff only when they are authenticated and
    have an active ``StaffProfile``.
    """
    flags = {
        'is_manager': False,
        'is_admin': False,
        'user_store': None,
    }

    if not getattr(user, 'is_authenticated', False):
        return flags

    if getattr(user, 'is_superuser', False):
        flags['is_manager'] = True
        flags['is_admin'] = True
        return flags

    profile = getattr(user, 'staff_profile', None)
    if profile is None or not profile.is_active:
        return flags

    role = profile.role
    flags['user_store'] = profile.store
    flags['is_manager'] = role in ('manager', 'admin')
    flags['is_admin'] = role == 'admin'
    return flags


def get_scoped_store(user):
    """Return the store a pure manager is scoped to, or None.

    Managers (active ``StaffProfile`` with the manager role) only see their
    own store's data; admins and superusers see everything, so ``None`` is
    returned for them. Mirrors the UI-side store scoping.
    """
    flags = get_staff_flags(user)
    if flags['is_manager'] and not flags['is_admin']:
        return flags['user_store']
    return None
