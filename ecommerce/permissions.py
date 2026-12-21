from rest_framework import permissions

from .access import get_staff_flags


class IsManagerOrAdmin(permissions.BasePermission):
    """
    Allows access to managers and admins.
    Managers only see their store's data (handled in queryset filtering).
    """
    def has_permission(self, request, view):
        flags = get_staff_flags(request.user)
        return flags['is_manager']


class IsAdmin(permissions.BasePermission):
    """Allows access only to admins."""
    def has_permission(self, request, view):
        flags = get_staff_flags(request.user)
        return flags['is_admin']


class IsStoreManager(permissions.BasePermission):
    """Allows access to managers of the same store as the object."""
    def has_object_permission(self, request, view, obj):
        flags = get_staff_flags(request.user)
        if flags['is_admin']:
            return True
        if not flags['is_manager']:
            return False

        store = getattr(obj, 'store', None)
        return bool(store) and store == flags['user_store']
