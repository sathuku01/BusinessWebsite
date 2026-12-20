from .cart import get_cart_summary
from .models import Debt


def cart_summary(request):
    return {'cart_summary': get_cart_summary(request)}


def staff_context(request):
    """Add staff role flags and debt visibility flag to all templates."""
    context = {
        'is_manager': False,
        'is_admin': False,
        'user_store': None,
        'has_unpaid_debt': False,
    }

    if request.user.is_authenticated and hasattr(request.user, 'staff_profile'):
        profile = request.user.staff_profile
        if profile.is_active:
            context['is_manager'] = profile.role in ['manager', 'admin']
            context['is_admin'] = profile.role == 'admin'
            context['user_store'] = profile.store

    if (
        request.user.is_authenticated
        and not context['is_manager']
        and not context['is_admin']
    ):
        context['has_unpaid_debt'] = Debt.objects.filter(
            customer__user=request.user,
            is_paid=False,
            outstanding_balance__gt=0,
        ).exists()

    return context