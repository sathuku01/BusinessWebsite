"""Staff-only product management API publication and variation tests."""
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from ecommerce.models import Product, ProductStatusAudit
from ecommerce.tests.factories import (
    ProductFactory,
    StoreFactory,
    create_user_with_role,
)


class ProductAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.store = StoreFactory()
        self.other_store = StoreFactory()
        self.admin = create_user_with_role('admin')
        self.manager = create_user_with_role('manager', store=self.store)
        self.customer = create_user_with_role('customer')
        self.active = ProductFactory(
            store=self.store,
            name='API Active',
            stock=7,
        )
        self.inactive = ProductFactory(
            store=self.store,
            name='API Inactive',
            stock=9,
            status=Product.Status.INACTIVE,
        )
        self.other_product = ProductFactory(store=self.other_store)

    def authenticate(self, user):
        self.client.force_authenticate(user)

    def product_ids(self, response):
        return {item['id'] for item in response.data}

    def test_admin_list_defaults_to_all_and_filters_by_status(self):
        self.authenticate(self.admin)

        all_response = self.client.get(reverse('product-list'))
        active_response = self.client.get(reverse('product-list'), {'status': 'active'})
        inactive_response = self.client.get(
            reverse('product-list'), {'status': 'inactive'}
        )

        self.assertEqual(all_response.status_code, 200)
        self.assertIn(self.active.pk, self.product_ids(all_response))
        self.assertIn(self.inactive.pk, self.product_ids(all_response))
        self.assertIn(self.other_product.pk, self.product_ids(all_response))
        self.assertEqual(self.product_ids(active_response), {self.active.pk, self.other_product.pk})
        self.assertEqual(self.product_ids(inactive_response), {self.inactive.pk})

    def test_invalid_status_filter_returns_400(self):
        self.authenticate(self.admin)

        response = self.client.get(reverse('product-list'), {'status': 'archived'})

        self.assertEqual(response.status_code, 400)

    def test_manager_is_store_scoped_for_list_and_detail(self):
        self.authenticate(self.manager)

        response = self.client.get(reverse('product-list'))
        other_response = self.client.get(
            reverse('product-detail', args=[self.other_product.pk])
        )
        inactive_response = self.client.get(
            reverse('product-detail', args=[self.inactive.pk])
        )

        self.assertNotIn(self.other_product.pk, self.product_ids(response))
        self.assertEqual(other_response.status_code, 404)
        self.assertEqual(inactive_response.status_code, 200)
        self.assertEqual(inactive_response.data['status'], Product.Status.INACTIVE)

    def test_customers_and_anonymous_users_cannot_access_management_products(self):
        anonymous_response = self.client.get(reverse('product-list'))
        self.authenticate(self.customer)
        customer_response = self.client.get(reverse('product-list'))
        action_response = self.client.post(
            reverse('product-deactivate', args=[self.active.pk])
        )

        self.assertIn(anonymous_response.status_code, (401, 403))
        self.assertEqual(customer_response.status_code, 403)
        self.assertEqual(action_response.status_code, 403)
        self.active.refresh_from_db()
        self.assertEqual(self.active.status, Product.Status.ACTIVE)

    def test_inactive_staff_cannot_access_management_products(self):
        self.manager.staff_profile.is_active = False
        self.manager.staff_profile.save()
        self.authenticate(self.manager)

        response = self.client.get(reverse('product-list'))

        self.assertEqual(response.status_code, 403)

    def test_admin_create_defaults_to_active_and_accepts_initial_stock(self):
        self.authenticate(self.admin)

        response = self.client.post(
            reverse('product-list'),
            {
                'name': 'Created by API',
                'description': 'New product',
                'price': '42.50',
                'stock': 6,
                'store': self.store.pk,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        product = Product.objects.get(pk=response.data['id'])
        self.assertEqual(product.status, Product.Status.ACTIVE)
        self.assertEqual(product.stock, 6)

    def test_manager_create_forces_own_store(self):
        self.authenticate(self.manager)

        response = self.client.post(
            reverse('product-list'),
            {
                'name': 'Manager product',
                'price': '20.00',
                'stock': 4,
                'store': self.other_store.pk,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Product.objects.get(pk=response.data['id']).store, self.store)

    def test_manager_cannot_create_variation_for_another_stores_parent(self):
        self.authenticate(self.manager)

        response = self.client.post(
            reverse('product-list'),
            {
                'name': 'Invalid variation',
                'price': '20.00',
                'stock': 4,
                'parent': self.other_product.pk,
                'variant_attributes': {'size': 'M'},
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Product.objects.filter(name='Invalid variation').exists())

    def test_variation_fields_are_returned_to_authorized_staff(self):
        self.authenticate(self.manager)

        response = self.client.post(
            reverse('product-list'),
            {
                'name': self.active.name,
                'price': '75.00',
                'stock': 3,
                'parent': self.active.pk,
                'variant_attributes': {'size': 'M', 'colour': 'Red'},
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['parent'], self.active.pk)
        self.assertEqual(
            response.data['variant_attributes'],
            {'size': 'M', 'colour': 'Red'},
        )
        self.assertEqual(response.data['status'], Product.Status.ACTIVE)

    def test_inactive_product_remains_editable_and_stock_is_read_only(self):
        self.authenticate(self.manager)

        response = self.client.patch(
            reverse('product-detail', args=[self.inactive.pk]),
            {
                'name': 'Edited inactive product',
                'stock': 999,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.inactive.refresh_from_db()
        self.assertEqual(self.inactive.name, 'Edited inactive product')
        self.assertEqual(self.inactive.status, Product.Status.INACTIVE)
        self.assertEqual(self.inactive.stock, 9)
        self.assertFalse(ProductStatusAudit.objects.exists())

    def test_direct_status_patch_returns_400_with_action_guidance(self):
        self.authenticate(self.manager)

        response = self.client.patch(
            reverse('product-detail', args=[self.inactive.pk]),
            {'status': Product.Status.ACTIVE},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('activate/deactivate endpoints', response.data['status'][0])
        self.inactive.refresh_from_db()
        self.assertEqual(self.inactive.status, Product.Status.INACTIVE)
        self.assertFalse(ProductStatusAudit.objects.exists())

    def test_individual_status_actions_are_idempotent_and_audited(self):
        self.authenticate(self.admin)
        deactivate_url = reverse('product-deactivate', args=[self.active.pk])

        first = self.client.post(deactivate_url)
        repeated = self.client.post(deactivate_url)
        activated = self.client.post(reverse('product-activate', args=[self.active.pk]))

        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.data['changed'])
        self.assertFalse(repeated.data['changed'])
        self.assertTrue(activated.data['changed'])
        self.assertEqual(ProductStatusAudit.objects.count(), 2)
        self.assertEqual(
            set(ProductStatusAudit.objects.values_list('source', flat=True)),
            {'api'},
        )

    def test_manager_can_change_own_status_but_not_another_stores_status(self):
        self.authenticate(self.manager)

        own_response = self.client.post(
            reverse('product-deactivate', args=[self.active.pk])
        )
        other_response = self.client.post(
            reverse('product-deactivate', args=[self.other_product.pk])
        )

        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(other_response.status_code, 404)
        self.other_product.refresh_from_db()
        self.assertEqual(self.other_product.status, Product.Status.ACTIVE)

    def test_parent_delete_returns_conflict_and_preserves_variations(self):
        variation = ProductFactory(parent=self.active, store=self.store)
        self.authenticate(self.manager)

        response = self.client.delete(
            reverse('product-detail', args=[self.active.pk])
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn('Deactivate it instead', response.data['detail'])
        self.assertTrue(Product.objects.filter(pk=self.active.pk).exists())
        self.assertTrue(Product.objects.filter(pk=variation.pk).exists())

    def test_bulk_status_reports_partial_failure_and_audits_changes(self):
        second_active = ProductFactory(store=self.store)
        self.authenticate(self.manager)

        response = self.client.post(
            reverse('product-bulk-status'),
            {
                'product_ids': [
                    self.active.pk,
                    second_active.pk,
                    self.inactive.pk,
                    self.other_product.pk,
                ],
                'status': Product.Status.INACTIVE,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 207, response.data)
        self.assertEqual(response.data['updated_count'], 2)
        self.assertEqual(response.data['unchanged_count'], 1)
        self.assertEqual(len(response.data['errors']), 1)
        self.assertEqual(response.data['errors'][0]['product_id'], self.other_product.pk)
        self.assertEqual(ProductStatusAudit.objects.count(), 2)
        self.assertEqual(
            set(ProductStatusAudit.objects.values_list('action', flat=True)),
            {ProductStatusAudit.Action.BULK_DEACTIVATED},
        )
        self.other_product.refresh_from_db()
        self.assertEqual(self.other_product.status, Product.Status.ACTIVE)

    def test_bulk_status_rejects_invalid_requests(self):
        self.authenticate(self.admin)

        empty_response = self.client.post(
            reverse('product-bulk-status'),
            {'product_ids': [], 'status': Product.Status.ACTIVE},
            format='json',
        )
        invalid_response = self.client.post(
            reverse('product-bulk-status'),
            {'product_ids': [self.active.pk], 'status': 'archived'},
            format='json',
        )
        all_failed_response = self.client.post(
            reverse('product-bulk-status'),
            {'product_ids': [999999], 'status': Product.Status.ACTIVE},
            format='json',
        )

        self.assertEqual(empty_response.status_code, 400)
        self.assertEqual(invalid_response.status_code, 400)
        self.assertEqual(all_failed_response.status_code, 400)

    def test_bulk_status_rejects_more_than_50_products(self):
        self.authenticate(self.admin)

        response = self.client.post(
            reverse('product-bulk-status'),
            {
                'product_ids': list(range(1, 52)),
                'status': Product.Status.INACTIVE,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('more than 50 products', str(response.data))
        self.active.refresh_from_db()
        self.assertEqual(self.active.status, Product.Status.ACTIVE)
        self.assertFalse(ProductStatusAudit.objects.exists())
