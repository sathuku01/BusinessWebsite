"""
Admin interface tests.
Tests for Django Admin functionality and restrictions.
"""
from decimal import Decimal
from unittest.mock import patch
from django.test import TestCase, RequestFactory
from django.contrib.auth import get_user_model
from django.contrib.admin.sites import AdminSite

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    ProductFactory, CategoryFactory, BrandFactory
)
from ecommerce.models import Product, ProductStatusAudit, StockAdjustment
from ecommerce.admin import ProductAdmin, ProductStatusAuditAdmin

User = get_user_model()


class ProductAdminTests(TestCase):
    """Tests for ProductAdmin configuration."""

    def setUp(self):
        self.site = AdminSite()
        self.admin = ProductAdmin(Product, self.site)
        self.admin_user = UserFactory(is_superuser=True, is_staff=True)
        self.store = StoreFactory()
        self.category = CategoryFactory()
        self.brand = BrandFactory()
        self.product = ProductFactory(
            store=self.store,
            category=self.category,
            brand=self.brand,
            stock=20,
            price=Decimal('100.00')
        )

    def test_stock_is_readonly_field(self):
        """Stock should be a readonly field in admin."""
        self.assertIn('stock', self.admin.readonly_fields)

    def test_stock_not_in_editable_fields(self):
        """Stock should not be in the default form fields (read-only)."""
        # readonly_fields makes stock read-only in the admin form
        # This test ensures the configuration is correct
        self.assertIn('stock', self.admin.readonly_fields)

    def test_status_is_readonly_so_admin_actions_own_status_changes(self):
        self.assertIn('status', self.admin.readonly_fields)

    def test_admin_status_action_uses_audited_bulk_service(self):
        request = RequestFactory().post('/admin/ecommerce/product/')
        request.user = self.admin_user

        with patch.object(self.admin, 'message_user'):
            self.admin.deactivate_products(
                request,
                Product.objects.filter(pk=self.product.pk),
            )

        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.INACTIVE)
        audit = ProductStatusAudit.objects.get()
        self.assertEqual(audit.source, 'django_admin')
        self.assertEqual(audit.action, ProductStatusAudit.Action.BULK_DEACTIVATED)
        self.assertEqual(audit.user_role, 'admin')

    def test_parent_delete_is_blocked_without_affecting_other_products(self):
        variation = ProductFactory(parent=self.product, store=self.store)
        standalone = ProductFactory(store=self.store)
        request = RequestFactory().post('/admin/ecommerce/product/')
        request.user = self.admin_user

        self.assertFalse(self.admin.has_delete_permission(request, self.product))
        with patch.object(self.admin, 'message_user'):
            self.admin.delete_model(request, self.product)
            self.admin.delete_queryset(
                request,
                Product.objects.filter(pk__in=[self.product.pk, standalone.pk]),
            )

        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())
        self.assertTrue(Product.objects.filter(pk=variation.pk).exists())
        self.assertFalse(Product.objects.filter(pk=standalone.pk).exists())

    def test_audit_admin_is_read_only_and_not_deletable(self):
        audit_admin = ProductStatusAuditAdmin(ProductStatusAudit, self.site)
        request = RequestFactory().get('/admin/ecommerce/productstatusaudit/')
        request.user = self.admin_user

        self.assertFalse(audit_admin.has_add_permission(request))
        self.assertTrue(audit_admin.has_view_permission(request))
        self.assertFalse(audit_admin.has_change_permission(request))
        self.assertFalse(audit_admin.has_delete_permission(request))
        self.assertIn('created_at', audit_admin.readonly_fields)
        self.assertIn('previous_status', audit_admin.readonly_fields)
        self.assertIn('bulk_operation_id', audit_admin.list_display)


class StockAdjustmentAdminCreationTests(TestCase):
    """Tests for StockAdjustment creation via admin/shell."""

    def setUp(self):
        self.admin_user = UserFactory(is_superuser=True, is_staff=True)
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, stock=20)

    def test_stock_adjustment_via_orm_creates_audit_and_updates_stock(self):
        """Creating StockAdjustment via ORM should update stock and create audit record."""
        # Increase stock by 5
        adj = StockAdjustment.objects.create(
            product=self.product,
            adjusted_by=self.admin_user,
            adjustment_type='increase',
            quantity=5,
            reason='Admin restock'
        )

        self.product.refresh_from_db()
        # Stock should be updated: 20 + 5 = 25
        self.assertEqual(self.product.stock, 25)
        # Audit record should exist
        self.assertEqual(StockAdjustment.objects.count(), 1)
        self.assertEqual(adj.adjustment_type, 'increase')
        self.assertEqual(adj.quantity, 5)
        self.assertEqual(adj.reason, 'Admin restock')

    def test_stock_adjustment_decrease_via_orm(self):
        """Decrease stock via ORM should work correctly."""
        adj = StockAdjustment.objects.create(
            product=self.product,
            adjusted_by=self.admin_user,
            adjustment_type='decrease',
            quantity=8,
            reason='Damaged goods'
        )

        self.product.refresh_from_db()
        # Stock should be updated: 20 - 8 = 12
        self.assertEqual(self.product.stock, 12)
        self.assertEqual(adj.adjustment_type, 'decrease')
        self.assertEqual(adj.quantity, 8)

    def test_stock_adjustment_decrease_not_below_zero_via_orm(self):
        """Stock should not go below zero when decreased via ORM."""
        adj = StockAdjustment.objects.create(
            product=self.product,
            adjusted_by=self.admin_user,
            adjustment_type='decrease',
            quantity=50,  # More than available stock
            reason='Test over-decrease'
        )

        self.product.refresh_from_db()
        # Stock should be 0 (not negative)
        self.assertEqual(self.product.stock, 0)

    def test_multiple_stock_adjustments_via_orm(self):
        """Multiple sequential adjustments via ORM should work correctly."""
        # Increase by 10
        StockAdjustment.objects.create(
            product=self.product,
            adjusted_by=self.admin_user,
            adjustment_type='increase',
            quantity=10,
            reason='Restock 1'
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 30)

        # Decrease by 5
        StockAdjustment.objects.create(
            product=self.product,
            adjusted_by=self.admin_user,
            adjustment_type='decrease',
            quantity=5,
            reason='Sale'
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 25)

        # Increase by 3
        StockAdjustment.objects.create(
            product=self.product,
            adjusted_by=self.admin_user,
            adjustment_type='increase',
            quantity=3,
            reason='Return'
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 28)

        # Verify all audit records exist
        adjustments = StockAdjustment.objects.filter(product=self.product).order_by('created_at')
        self.assertEqual(adjustments.count(), 3)
        self.assertEqual(adjustments[0].adjustment_type, 'increase')
        self.assertEqual(adjustments[0].quantity, 10)
        self.assertEqual(adjustments[1].adjustment_type, 'decrease')
        self.assertEqual(adjustments[1].quantity, 5)
        self.assertEqual(adjustments[2].adjustment_type, 'increase')
        self.assertEqual(adjustments[2].quantity, 3)