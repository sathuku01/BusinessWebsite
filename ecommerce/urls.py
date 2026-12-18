"""
Template URL configuration for ecommerce app.
These URLs are mounted at root (no /api/ prefix).
"""
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import redirect

from .views import (
    dashboard_view, orders_list_view, order_detail_view, debts_list_view,
    profile_view, change_password_view,
    custom_login, custom_complete, admin_dashboard, payment_list_view,
    update_order_status, add_product, update_product, delete_product,
    product_list, admin_products_list, reports_view,
    admin_update_order, admin_delete_order, adjust_stock, product_detail,
    mark_payment_paid, consignment_list, add_consignment, add_supplier,
    add_expense, expense_list, financial_report, staff_list,
    staff_create, staff_edit, staff_delete, verify_email,
    password_reset_request, password_reset_confirm,
    add_to_cart_view, cart_detail_view, update_cart_item_view,
    remove_cart_item_view, clear_cart_view, checkout_view,
    logout_view, add_payment_standalone, add_payment,
    update_payment, delete_payment, update_product_status,
    bulk_update_product_status, product_status_history
)

urlpatterns = [
    # Root redirect to product list
    path('', lambda request: redirect('product_list')),

    # Backwards-compat redirect: avoid DRF /api/debts/ intercepting template route
    path('debts/', lambda request: redirect('/api/my-debts/')),

    # Customer pages (template views)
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

    # Authentication (template views)
    path('auth/login-page/', custom_login, name='login'),            # custom login with redirect logic
    path('auth/logout/', logout_view, name='logout'),                # logout
    path('auth/verify-email/<str:token>/', verify_email, name='verify_email'),
    path('auth/password-reset/', password_reset_request, name='password_reset_request'),
    path('auth/password-reset/<str:token>/', password_reset_confirm, name='password_reset_confirm'),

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
    path("admin-dashboard/products/bulk-status/", bulk_update_product_status, name="bulk_update_product_status"),
    path("admin-dashboard/product/<int:pk>/status/", update_product_status, name="update_product_status"),
    path("admin-dashboard/product/<int:pk>/history/", product_status_history, name="product_status_history"),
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
]

if settings.DEBUG:
    from django.conf.urls.static import static
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)