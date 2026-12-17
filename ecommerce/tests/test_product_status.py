"""Transactional product status service and audit-trail tests."""
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from ecommerce.models import Product, ProductStatusAudit, StockAdjustment
from ecommerce.services import (
    MAX_BULK_PRODUCTS_PER_REQUEST,
    bulk_change_product_status,
    change_product_status,
)
from ecommerce.tests.factories import (
    ProductFactory,
    StaffProfileFactory,
    StockAdjustmentFactory,
    StoreFactory,
    UserFactory,
    create_user_with_role,
)


class ProductStatusServiceTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.admin = create_user_with_role('admin')
        self.product = ProductFactory(
            store=self.store,
            name='Original name',
            price='125.50',
            stock=12,
        )

    def test_deactivate_changes_only_status_and_records_actor(self):
        StockAdjustmentFactory(
            product=self.product,
            adjusted_by=self.admin,
            adjustment_type='increase',
            quantity=3,
        )
        self.product.refresh_from_db()
        original_stock = self.product.stock
        original_adjustments = list(
            StockAdjustment.objects.filter(product=self.product)
            .values_list('id', 'quantity', 'reason')
        )

        result = change_product_status(
            product=self.product,
            target_status=Product.Status.INACTIVE,
            actor=self.admin,
        )

        self.product.refresh_from_db()
        self.assertTrue(result.changed)
        self.assertEqual(self.product.status, Product.Status.INACTIVE)
        self.assertEqual(self.product.stock, original_stock)
        self.assertEqual(self.product.name, 'Original name')
        self.assertEqual(str(self.product.price), '125.50')
        self.assertEqual(
            list(StockAdjustment.objects.filter(product=self.product)
                 .values_list('id', 'quantity', 'reason')),
            original_adjustments,
        )

        audit = result.audit
        self.assertEqual(audit.product, self.product)
        self.assertEqual(audit.product_id_snapshot, self.product.pk)
        self.assertEqual(audit.product_name, 'Original name')
        self.assertEqual(audit.previous_status, Product.Status.ACTIVE)
        self.assertEqual(audit.new_status, Product.Status.INACTIVE)
        self.assertEqual(audit.action, ProductStatusAudit.Action.DEACTIVATED)
        self.assertEqual(audit.changed_by, self.admin)
        self.assertEqual(audit.user_id_snapshot, self.admin.pk)
        self.assertEqual(audit.user_name, self.admin.username)
        self.assertEqual(audit.user_role, 'admin')
        self.assertIsNotNone(audit.created_at)

    def test_repeated_requests_are_idempotent_without_duplicate_audits(self):
        first = change_product_status(
            product=self.product,
            target_status=Product.Status.INACTIVE,
            actor=self.admin,
        )
        second = change_product_status(
            product=self.product,
            target_status=Product.Status.INACTIVE,
            actor=self.admin,
        )

        self.assertTrue(first.changed)
        self.assertFalse(second.changed)
        self.assertIsNone(second.audit)
        self.assertEqual(ProductStatusAudit.objects.count(), 1)

    def test_reactivate_preserves_product_information(self):
        change_product_status(
            product=self.product,
            target_status=Product.Status.INACTIVE,
            actor=self.admin,
        )
        result = change_product_status(
            product=self.product,
            target_status=Product.Status.ACTIVE,
            actor=self.admin,
        )

        self.product.refresh_from_db()
        self.assertTrue(result.changed)
        self.assertEqual(self.product.status, Product.Status.ACTIVE)
        self.assertEqual(self.product.stock, 12)
        self.assertEqual(self.product.name, 'Original name')
        self.assertEqual(ProductStatusAudit.objects.count(), 2)

    def test_invalid_status_does_not_modify_product(self):
        with self.assertRaises(ValidationError):
            change_product_status(
                product=self.product,
                target_status='archived',
                actor=self.admin,
            )

        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.ACTIVE)
        self.assertFalse(ProductStatusAudit.objects.exists())

    def test_customers_cannot_use_status_service(self):
        customer = UserFactory()

        with self.assertRaises(PermissionDenied):
            change_product_status(
                product=self.product,
                target_status=Product.Status.INACTIVE,
                actor=customer,
            )

    def test_inactive_staff_cannot_use_status_service(self):
        manager = create_user_with_role('manager', store=self.store)
        manager.staff_profile.is_active = False
        manager.staff_profile.save()

        with self.assertRaises(PermissionDenied):
            change_product_status(
                product=self.product,
                target_status=Product.Status.INACTIVE,
                actor=manager,
            )

    def test_status_change_rolls_back_if_audit_creation_fails(self):
        with patch(
            'ecommerce.services.ProductStatusAudit.objects.create',
            side_effect=RuntimeError('audit unavailable'),
        ):
            with self.assertRaises(RuntimeError):
                change_product_status(
                    product=self.product,
                    target_status=Product.Status.INACTIVE,
                    actor=self.admin,
                )

        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.ACTIVE)

    def test_audit_records_are_not_editable_or_deletable(self):
        result = change_product_status(
            product=self.product,
            target_status=Product.Status.INACTIVE,
            actor=self.admin,
        )
        audit = result.audit
        audit.product_name = 'Changed'

        with self.assertRaises(ValidationError):
            audit.save()
        with self.assertRaises(ValidationError):
            audit.delete()

    def test_audit_snapshots_survive_product_and_user_deletion(self):
        actor = StaffProfileFactory(role='admin', store=None).user
        result = change_product_status(
            product=self.product,
            target_status=Product.Status.INACTIVE,
            actor=actor,
        )
        audit_id = result.audit.pk
        product_id = self.product.pk
        user_id = actor.pk

        self.product.delete()
        actor.delete()
        audit = ProductStatusAudit.objects.get(pk=audit_id)

        self.assertIsNone(audit.product)
        self.assertIsNone(audit.changed_by)
        self.assertEqual(audit.product_id_snapshot, product_id)
        self.assertEqual(audit.user_id_snapshot, user_id)
        self.assertEqual(audit.product_name, 'Original name')


class BulkProductStatusServiceTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.products = [
            ProductFactory(store=self.store),
            ProductFactory(store=self.store),
            ProductFactory(store=self.store),
        ]

    def test_bulk_deactivation_records_each_changed_product(self):
        result = bulk_change_product_status(
            product_ids=[product.pk for product in self.products],
            target_status=Product.Status.INACTIVE,
            actor=self.manager,
            queryset=Product.objects.filter(store=self.store),
        )

        self.assertEqual(result.updated_count, 3)
        self.assertEqual(result.unchanged_count, 0)
        self.assertEqual(result.errors, [])
        audits = ProductStatusAudit.objects.all()
        self.assertEqual(audits.count(), 3)
        self.assertEqual(
            {audit.action for audit in audits},
            {ProductStatusAudit.Action.BULK_DEACTIVATED},
        )
        self.assertEqual(
            {audit.bulk_operation_id for audit in audits},
            {result.operation_id},
        )
        self.assertEqual(
            {audit.user_role for audit in audits},
            {'manager'},
        )

    def test_bulk_activation_skips_noop_products_and_duplicate_ids(self):
        self.products[0].status = Product.Status.INACTIVE
        self.products[0].save(update_fields=['status'])
        ids = [self.products[0].pk, self.products[0].pk, self.products[1].pk]

        result = bulk_change_product_status(
            product_ids=ids,
            target_status=Product.Status.ACTIVE,
            actor=self.manager,
            queryset=Product.objects.filter(store=self.store),
        )

        self.assertEqual(result.updated_count, 1)
        self.assertEqual(result.unchanged_count, 1)
        self.assertEqual(ProductStatusAudit.objects.count(), 1)
        self.assertEqual(
            ProductStatusAudit.objects.get().action,
            ProductStatusAudit.Action.BULK_ACTIVATED,
        )

    def test_out_of_scope_products_fail_without_affecting_allowed_products(self):
        other_product = ProductFactory()

        result = bulk_change_product_status(
            product_ids=[self.products[0].pk, other_product.pk, 999999],
            target_status=Product.Status.INACTIVE,
            actor=self.manager,
            queryset=Product.objects.filter(store=self.store),
        )

        self.assertEqual(result.updated_count, 1)
        self.assertEqual(len(result.errors), 2)
        other_product.refresh_from_db()
        self.assertEqual(other_product.status, Product.Status.ACTIVE)

    def test_partial_failure_preserves_successful_transactions(self):
        failing_product = self.products[1]
        original_change = change_product_status

        def fail_for_one_product(**kwargs):
            if kwargs['product'].pk == failing_product.pk:
                raise RuntimeError('simulated database failure')
            return original_change(**kwargs)

        with patch(
            'ecommerce.services.change_product_status',
            side_effect=fail_for_one_product,
        ):
            result = bulk_change_product_status(
                product_ids=[product.pk for product in self.products],
                target_status=Product.Status.INACTIVE,
                actor=self.manager,
                queryset=Product.objects.filter(store=self.store),
            )

        self.assertEqual(result.updated_count, 2)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(result.errors[0]['product_id'], failing_product.pk)
        self.assertEqual(ProductStatusAudit.objects.count(), 2)
        failing_product.refresh_from_db()
        self.assertEqual(failing_product.status, Product.Status.ACTIVE)

    def test_bulk_request_rejects_more_than_50_products_before_updating(self):
        product_ids = list(range(1, MAX_BULK_PRODUCTS_PER_REQUEST + 2))

        with self.assertRaises(ValidationError) as context:
            bulk_change_product_status(
                product_ids=product_ids,
                target_status=Product.Status.INACTIVE,
                actor=self.manager,
                queryset=Product.objects.filter(store=self.store),
            )

        self.assertIn('more than 50 products', str(context.exception))
        for product in self.products:
            product.refresh_from_db()
            self.assertEqual(product.status, Product.Status.ACTIVE)
        self.assertFalse(ProductStatusAudit.objects.exists())
