"""Dashboard bulk product activation and deactivation tests."""
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from ecommerce.models import Product, ProductStatusAudit
from ecommerce.services import change_product_status
from ecommerce.tests.factories import (
    ProductFactory,
    StoreFactory,
    create_user_with_role,
)


class ProductBulkManagementTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.other_store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.customer = create_user_with_role('customer')
        self.products = [
            ProductFactory(store=self.store, name='Bulk A', stock=4),
            ProductFactory(store=self.store, name='Bulk B', stock=7),
        ]
        self.other_product = ProductFactory(store=self.other_store)
        self.client.force_login(self.manager)

    def test_product_page_contains_accessible_bulk_controls_and_confirmations(self):
        from pathlib import Path

        from django.conf import settings

        response = self.client.get(reverse('admin_products_list'))

        self.assertContains(response, 'Select all on this page')
        self.assertContains(response, 'Bulk Activate')
        self.assertContains(response, 'Bulk Deactivate')
        self.assertContains(response, 'selectedProductCount')
        self.assertContains(response, 'form="bulkStatusForm"')
        self.assertContains(response, reverse('bulk_update_product_status'))

        script = Path(settings.BASE_DIR, 'static', 'js', 'admin-products-list.js').read_text()
        self.assertIn('Are you sure you want to deactivate ${count} selected products?', script)
        self.assertIn('Confirm Deactivation', script)

    def test_bulk_deactivate_updates_only_allowed_statuses_and_stock_is_unchanged(self):
        next_url = reverse('admin_products_list') + '?status=all&page=1'
        original_stock = [product.stock for product in self.products]

        response = self.client.post(
            reverse('bulk_update_product_status'),
            {
                'product_ids': [
                    self.products[0].pk,
                    self.products[1].pk,
                    self.other_product.pk,
                ],
                'status': Product.Status.INACTIVE,
                'next': next_url,
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, next_url)
        for product, stock in zip(self.products, original_stock):
            product.refresh_from_db()
            self.assertEqual(product.status, Product.Status.INACTIVE)
            self.assertEqual(product.stock, stock)
        self.other_product.refresh_from_db()
        self.assertEqual(self.other_product.status, Product.Status.ACTIVE)
        audits = ProductStatusAudit.objects.all()
        self.assertEqual(audits.count(), 2)
        self.assertEqual(
            set(audits.values_list('action', flat=True)),
            {ProductStatusAudit.Action.BULK_DEACTIVATED},
        )
        self.assertEqual(set(audits.values_list('source', flat=True)), {'dashboard'})

    def test_bulk_activation_is_idempotent_and_deduplicates_ids(self):
        self.products[0].status = Product.Status.INACTIVE
        self.products[0].save(update_fields=['status'])
        payload = {
            'product_ids': [
                self.products[0].pk,
                self.products[0].pk,
                self.products[1].pk,
            ],
            'status': Product.Status.ACTIVE,
        }

        first = self.client.post(reverse('bulk_update_product_status'), payload)
        repeated = self.client.post(reverse('bulk_update_product_status'), payload)

        self.assertEqual(first.status_code, 302)
        self.assertEqual(repeated.status_code, 302)
        self.assertEqual(ProductStatusAudit.objects.count(), 1)
        self.assertEqual(
            ProductStatusAudit.objects.get().action,
            ProductStatusAudit.Action.BULK_ACTIVATED,
        )

    def test_empty_invalid_and_non_post_requests_do_not_change_products(self):
        get_response = self.client.get(reverse('bulk_update_product_status'))
        empty_response = self.client.post(
            reverse('bulk_update_product_status'),
            {'status': Product.Status.INACTIVE},
        )
        invalid_id_response = self.client.post(
            reverse('bulk_update_product_status'),
            {'product_ids': ['not-a-number'], 'status': Product.Status.INACTIVE},
        )
        invalid_status_response = self.client.post(
            reverse('bulk_update_product_status'),
            {'product_ids': [self.products[0].pk], 'status': 'archived'},
        )

        self.assertEqual(get_response.status_code, 405)
        self.assertEqual(empty_response.status_code, 302)
        self.assertEqual(invalid_id_response.status_code, 302)
        self.assertEqual(invalid_status_response.status_code, 302)
        self.assertFalse(ProductStatusAudit.objects.exists())
        for product in self.products:
            product.refresh_from_db()
            self.assertEqual(product.status, Product.Status.ACTIVE)

    def test_partial_failure_reports_product_and_preserves_successes(self):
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
            response = self.client.post(
                reverse('bulk_update_product_status'),
                {
                    'product_ids': [product.pk for product in self.products],
                    'status': Product.Status.INACTIVE,
                },
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '1 product successfully deactivated')
        self.assertContains(response, '1 product could not be updated')
        self.assertContains(response, failing_product.name)
        self.products[0].refresh_from_db()
        failing_product.refresh_from_db()
        self.assertEqual(self.products[0].status, Product.Status.INACTIVE)
        self.assertEqual(failing_product.status, Product.Status.ACTIVE)
        self.assertEqual(ProductStatusAudit.objects.count(), 1)

    def test_bulk_parent_deactivation_does_not_rewrite_variation_status(self):
        parent = ProductFactory(store=self.store)
        variation = ProductFactory(parent=parent, store=self.store)

        response = self.client.post(
            reverse('bulk_update_product_status'),
            {
                'product_ids': [parent.pk],
                'status': Product.Status.INACTIVE,
            },
        )

        self.assertEqual(response.status_code, 302)
        variation.refresh_from_db()
        self.assertEqual(variation.status, Product.Status.ACTIVE)
        self.assertFalse(variation.is_customer_visible)

    def test_dashboard_bulk_action_rejects_more_than_50_products(self):
        response = self.client.post(
            reverse('bulk_update_product_status'),
            {
                'product_ids': list(range(1, 52)),
                'status': Product.Status.INACTIVE,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'more than 50 products')
        self.products[0].refresh_from_db()
        self.assertEqual(self.products[0].status, Product.Status.ACTIVE)
        self.assertFalse(ProductStatusAudit.objects.exists())

    def test_customer_cannot_execute_bulk_status_action(self):
        self.client.force_login(self.customer)

        response = self.client.post(
            reverse('bulk_update_product_status'),
            {
                'product_ids': [self.products[0].pk],
                'status': Product.Status.INACTIVE,
            },
        )

        self.assertEqual(response.status_code, 302)
        self.products[0].refresh_from_db()
        self.assertEqual(self.products[0].status, Product.Status.ACTIVE)
        self.assertFalse(ProductStatusAudit.objects.exists())
