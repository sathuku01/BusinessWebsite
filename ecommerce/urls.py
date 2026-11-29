from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.authtoken.views import obtain_auth_token
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import redirect


from .views import (
    CustomerViewSet, ProductViewSet, OrderViewSet, OrderItemViewSet,
    PaymentViewSet, DebtViewSet, add_payment, add_payment_standalone, update_payment, delete_payment,
    register_view, login_view, logout_view, csp_report_view,
    dashboard_view, orders_list_view, order_detail_view, debts_list_view,
    profile_view, ProfileView, change_password_view,
    custom_login, admin_dashboard, payment_list_view, update_order_status, add_product, update_product, delete_product, product_list, admin_products_list, reports_view,
    admin_update_order, admin_delete_order, adjust_stock, product_detail, mark_payment_paid,
    consignment_list, add_consignment, add_supplier, add_expense, expense_list, financial_report,
    add_to_cart_view, cart_detail_view, update_cart_item_view, remove_cart_item_view, clear_cart_view, checkout_view,
    staff_list, staff_create, staff_edit, staff_delete,
    health_check, verify_email, password_reset_request, password_reset_confirm
)


router = DefaultRouter()
router.register(r'customers', CustomerViewSet, basename='customer')
router.register(r'products', ProductViewSet, basename='product')
router.register(r'orders', OrderViewSet, basename='order')
router.register(r'order-items', OrderItemViewSet, basename='orderitem')
router.register(r'payments', PaymentViewSet, basename='payment')
router.register(r'debts', DebtViewSet, basename='debt')

urlpatterns = [
    # Backwards-compat redirect: avoid DRF /api/debts/ intercepting template route
    path('debts/', lambda request: redirect('/api/my-debts/')),

    # DRF router endpoints
    path('', include(router.urls)),


    # Social auth (Google OAuth)
    path('auth/', include('social_django.urls', namespace='social')),

    # Authentication endpoints
    # Social auth (Google OAuth) - separate namespace for API routes
    path('auth/', include('social_django.urls', namespace='social_api')),
    path('auth/login/', obtain_auth_token, name='api_token_auth'),   # token login
    path('auth/register/', register_view, name='register'),          # function view
    path('auth/verify-email/<str:token>/', verify_email, name='verify_email'),
    path('auth/password-reset/', password_reset_request, name='password_reset_request'),
    path('auth/password-reset/<str:token>/', password_reset_confirm, name='password_reset_confirm'),
    path('auth/login-page/', custom_login, name='login'),            # custom login with redirect logic
    path('auth/logout/', logout_view, name='logout'),                # logout
    path('auth/profile/', ProfileView.as_view(), name='profile'),    # APIView class

    # Browser-posted CSP violation reports (no CSRF token, logs only)
    path('csp-report/', csp_report_view, name='csp_report'),

    # Health check endpoint (for load balancers / orchestration)
    path('health/', health_check, name='health_check'),

    # Customer pages
    path('dashboard/', dashboard_view, name='dashboard'),
    path('orders/list', orders_list_view, name='orders_list'),
    path('orders/detail/<int:pk>/', order_detail_view, name='order_detail'),
    path('my-debts/', debts_list_view, name='debts_list'),
    path('profile-page/', profile_view, name='profile_page'),        # template profile
     path('auth/change-password/', change_password_view, name='change_password'),
    path('cart/add/<int:product_id>/', add_to_cart_view, name='add_to_cart'),
    path('cart/', cart_detail_view, name='cart_detail'),
    path('cart/items/<int:pk>/update/', update_cart_item_view, name='update_cart_item'),
    path('cart/items/<int:pk>/remove/', remove_cart_item_view, name='remove_cart_item'),
    path('cart/clear/', clear_cart_view, name='clear_cart'),
    path('checkout/', checkout_view, name='checkout'),
    path('store/products/', product_list, name='product_list'),
     path('webcat/', product_list, name='webcat'),
     path('store/products/<int:pk>/', product_detail, name='product_detail'),


    # Admin dashboard (protected by @staff_member_required)
    path('admin-dashboard/', admin_dashboard, name='admin_dashboard'),
    path('admin-dashboard/reports/', reports_view, name='reports'),
    path('admin-dashboard/update-order/<int:pk>/', update_order_status, name='update_order_status'),
    path('admin-dashboard/orders/<int:pk>/mark-paid/', mark_payment_paid, name='mark_payment_paid'),
    path('admin-dashboard/orders/<int:pk>/update/', admin_update_order, name='admin_update_order'),
    path('admin-dashboard/orders/<int:pk>/delete/', admin_delete_order, name='admin_delete_order'),

    # Payments
    path('admin-dashboard/payments/add/',
         add_payment_standalone,
         name='add_payment_standalone'),
    path("admin-dashboard/orders/<int:order_id>/payments/add/", add_payment, name="add_payment"),
    path("admin-dashboard/payments/", payment_list_view, name="payment_list"),
    path("admin-dashboard/payments/<int:pk>/edit/", update_payment, name="edit_payment"),
    path("admin-dashboard/payments/<int:pk>/delete/", delete_payment, name="delete_payment"),



    # Products
    path("admin-dashboard/add-product/", add_product, name="add_product"),
    path("admin-dashboard/product/<int:pk>/edit/", update_product, name="update_product"),
    path("admin-dashboard/product/<int:pk>/delete/", delete_product, name="delete_product"),
    path("admin-dashboard/products/", admin_products_list, name="admin_products_list"),
    path("admin-dashboard/product/<int:pk>/adjust-stock/", adjust_stock, name="adjust_stock"),

# Consignments & Expenses
    path("admin-dashboard/consignments/", consignment_list, name="consignment_list"),
    path("admin-dashboard/consignment/add/", add_consignment, name="add_consignment"),
    path("admin-dashboard/supplier/add/", add_supplier, name="add_supplier"),
    path("admin-dashboard/expenses/", expense_list, name="expense_list"),
    path("admin-dashboard/expense/add/", add_expense, name="add_expense"),
    path("admin-dashboard/financial-report/", financial_report, name="financial_report"),

    # Staff Management (Admin Only)
    path("admin-dashboard/staff/", staff_list, name="staff_list"),
    path("admin-dashboard/staff/add/", staff_create, name="staff_create"),
    path("admin-dashboard/staff/<int:pk>/edit/", staff_edit, name="staff_edit"),
    path("admin-dashboard/staff/<int:pk>/delete/", staff_delete, name="staff_delete"),


    # browsable API login/logout
    path('api-auth/', include('rest_framework.urls')),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
