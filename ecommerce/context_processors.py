from django.conf import settings

from .access import get_staff_flags
from .cart import get_cart_summary
from .models import Debt


def brand(request):
    """Expose the configured brand name and hero wordmark to every template."""
    return {
        'brand': {
            'name': getattr(settings, 'BRAND_NAME', 'Revive Enterprises'),
            'hero_logo': getattr(settings, 'BRAND_HERO_LOGO', 'img/revive-logo.jpeg'),
        }
    }


def cart_summary(request):
    return {'cart_summary': get_cart_summary(request)}


def staff_context(request):
    """Add staff role flags and customer debt-visibility flag to templates."""
    context = get_staff_flags(request.user)
    context['has_unpaid_debt'] = False

    if request.user.is_authenticated and not context['is_manager']:
        context['has_unpaid_debt'] = Debt.objects.unpaid_for(request.user).exists()

    context['show_balance_ui'] = (
        context['is_admin'] or context['is_manager'] or context['has_unpaid_debt']
    )

    return context
