from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages
from django.urls import reverse

from .access import get_staff_flags


def manager_required(view_func):
    """Requires user to be manager or admin with active staff profile."""
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            next_url = request.GET.get('next', request.path)
            return redirect(f"{reverse('login')}?next={next_url}")

        flags = get_staff_flags(request.user)
        if not flags['is_manager']:
            messages.error(request, 'Access denied. Staff profile required.')
            next_url = request.GET.get('next', request.path)
            return redirect(f"{reverse('dashboard')}?next={next_url}")

        return view_func(request, *args, **kwargs)
    return wrapped


def admin_required(view_func):
    """Requires user to be admin with an active staff profile or superuser."""
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={request.path}")

        flags = get_staff_flags(request.user)
        if not flags['is_admin']:
            messages.error(request, 'Access denied. Admin role required.')
            return redirect('dashboard')

        return view_func(request, *args, **kwargs)
    return wrapped


def store_manager_required(view_func):
    """Requires manager/admin AND stores match (for object-level views).
    
    For managers, enforces that the manager's store matches the object's store.
    The object is retrieved from kwargs using 'pk' or 'object_pk' by default,
    or from query parameters.
    """
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={request.path}")

        flags = get_staff_flags(request.user)
        if not flags['is_manager']:
            messages.error(request, 'Access denied.')
            return redirect('dashboard')

        if flags['is_admin']:
            return view_func(request, *args, **kwargs)

        # For managers, enforce store matching
        # Try to get object from kwargs (pk or object_pk) or query parameters
        obj_pk = kwargs.get('pk') or kwargs.get('object_pk') or request.GET.get('pk') or request.GET.get('object_pk')
        if obj_pk:
            from django.shortcuts import get_object_or_404
            from ecommerce.models import Product, Order, Consignment, Expense
            
            # Try to find the object and check store match
            # Check common models that have store field
            for model in [Product, Order, Consignment, Expense]:
                try:
                    obj = model.objects.get(pk=obj_pk)
                    if hasattr(obj, 'store') and obj.store != flags['user_store']:
                        messages.error(request, 'Access denied. Object not in your store.')
                        return redirect('dashboard')
                    break
                except model.DoesNotExist:
                    continue
        
        return view_func(request, *args, **kwargs)
    return wrapped