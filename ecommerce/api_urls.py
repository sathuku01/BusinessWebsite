"""
API URL configuration for ecommerce app.
These URLs are mounted under /api/ prefix.
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.authtoken.views import obtain_auth_token

from .views import (
    CustomerViewSet, ProductViewSet, OrderViewSet, OrderItemViewSet,
    PaymentViewSet, DebtViewSet,
    register_view, login_view, logout_view, csp_report_view,
    ProfileView, change_password_view,
    verify_email, password_reset_request, password_reset_confirm,
    add_to_cart_view, cart_detail_view, update_cart_item_view,
    remove_cart_item_view, clear_cart_view, checkout_view,
    health_check,
)

router = DefaultRouter()
router.register(r'customers', CustomerViewSet, basename='customer')
router.register(r'products', ProductViewSet, basename='product')
router.register(r'orders', OrderViewSet, basename='order')
router.register(r'order-items', OrderItemViewSet, basename='orderitem')
router.register(r'payments', PaymentViewSet, basename='payment')
router.register(r'debts', DebtViewSet, basename='debt')

urlpatterns = [
    # DRF router endpoints
    path('', include(router.urls)),

    # Authentication endpoints
    path('auth/login/', obtain_auth_token, name='api_token_auth'),   # token login
    path('auth/register/', register_view, name='register'),          # function view
    path('auth/verify-email/<str:token>/', verify_email, name='verify_email'),
    path('auth/password-reset/', password_reset_request, name='password_reset_request'),
    path('auth/password-reset/<str:token>/', password_reset_confirm, name='password_reset_confirm'),
    path('auth/login-page/', login_view, name='login'),              # custom login with redirect logic
    path('auth/logout/', logout_view, name='logout'),                # logout
    path('auth/profile/', ProfileView.as_view(), name='profile'),    # APIView class
    path('auth/change-password/', change_password_view, name='change_password'),

    # Browser-posted CSP violation reports (no CSRF token, logs only)
    path('csp-report/', csp_report_view, name='csp_report'),

    # Health check endpoint (for load balancers / orchestration)
    path('health/', health_check, name='health_check'),

    # Customer API endpoints
    path('cart/add/<int:product_id>/', add_to_cart_view, name='add_to_cart'),
    path('cart/', cart_detail_view, name='cart_detail'),
    path('cart/items/<int:pk>/update/', update_cart_item_view, name='update_cart_item'),
    path('cart/items/<int:pk>/remove/', remove_cart_item_view, name='remove_cart_item'),
    path('cart/clear/', clear_cart_view, name='clear_cart'),
    path('checkout/', checkout_view, name='checkout'),

    # browsable API login/logout
    path('auth/', include('rest_framework.urls')),
]