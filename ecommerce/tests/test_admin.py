"""
Admin interface tests.
Tests for Django Admin functionality and restrictions.
"""
from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.contrib.admin.sites import AdminSite

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    ProductFactory, CategoryFactory, BrandFactory
)
from ecommerce.models import Product, StockAdjustment
from ecommerce.admin import ProductAdmin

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