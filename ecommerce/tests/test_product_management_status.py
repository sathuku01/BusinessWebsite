"""Staff product status filters, actions, pagination, and history tests."""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from ecommerce.models import Product, ProductStatusAudit
from ecommerce.tests.factories import (
    CategoryFactory,
    ProductFactory,
    StoreFactory,
    create_user_with_role,
)


class ProductManagementFilterTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.other_store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.category = CategoryFactory(name='Footwear')
        self.active = ProductFactory(
            store=self.store,
            name='Red Sneaker',
            category=self.category,
            price='20.00',
            stock=5,
        )
        self.inactive = ProductFactory(
            store=self.store,
            name='Old Sneaker',
            category=self.category,
            price='30.00',
            stock=0,
            status=Product.Status.INACTIVE,
        )
        self.other_product = ProductFactory(store=self.other_store)
        self.client.force_login(self.manager)

    def product_ids(self, response):
        return {product.pk for product in response.context['products']}

    def test_default_list_shows_all_statuses_with_badges_and_store_scoping(self):
        response = self.client.get(reverse('admin_products_list'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.product_ids(response), {self.active.pk, self.inactive.pk})
        self.assertEqual(response.context['selected_status'], 'all')
        self.assertContains(response, 'All Products')
        self.assertContains(response, 'Active')
        self.assertContains(response, 'Inactive')
        self.assertContains(response, reverse('update_product_status', args=[self.active.pk]))
        self.assertContains(response, reverse('product_status_history', args=[self.active.pk]))

    def test_active_and_inactive_filters(self):
        active_response = self.client.get(
            reverse('admin_products_list'), {'status': 'active'}
        )
        inactive_response = self.client.get(
            reverse('admin_products_list'), {'status': 'inactive'}
        )

        self.assertEqual(self.product_ids(active_response), {self.active.pk})
        self.assertEqual(self.product_ids(inactive_response), {self.inactive.pk})
        self.assertEqual(active_response.context['filtered_count'], 1)
        self.assertEqual(inactive_response.context['filtered_count'], 1)

    def test_combined_search_category_stock_and_status_filters_update_counts(self):
        response = self.client.get(
            reverse('admin_products_list'),
            {
                'q': 'Red',
                'category': self.category.slug,
                'stock': 'instock',
                'status': 'active',
            },
        )

        self.assertEqual(self.product_ids(response), {self.active.pk})
        self.assertEqual(response.context['filtered_count'], 1)
        self.assertEqual(response.context['in_stock_count'], 1)
        self.assertEqual(response.context['out_of_stock_count'], 0)
        self.assertEqual(response.context['total_value'], Decimal('100'))

    def test_invalid_filters_fall_back_to_all_products(self):
        response = self.client.get(
            reverse('admin_products_list'),
            {'status': 'archived', 'stock': 'unknown'},
        )

        self.assertEqual(response.context['selected_status'], 'all')
        self.assertEqual(response.context['selected_stock'], 'all')
        self.assertEqual(self.product_ids(response), {self.active.pk, self.inactive.pk})

    def test_pagination_preserves_filtered_totals_and_query_parameters(self):
        for index in range(13):
            ProductFactory(
                store=self.store,
                name=f'Inactive {index:02d}',
                status=Product.Status.INACTIVE,
            )

        first_page = self.client.get(
            reverse('admin_products_list'), {'status': 'inactive', 'page': 1}
        )
        second_page = self.client.get(
            reverse('admin_products_list'), {'status': 'inactive', 'page': 2}
        )
        out_of_range = self.client.get(
            reverse('admin_products_list'), {'status': 'inactive', 'page': 99}
        )

        self.assertEqual(len(first_page.context['products']), 12)
        self.assertEqual(len(second_page.context['products']), 2)
        self.assertEqual(first_page.context['filtered_count'], 14)
        self.assertEqual(second_page.context['page_obj'].number, 2)
        self.assertEqual(
            out_of_range.context['page_obj'].number,
            out_of_range.context['page_obj'].paginator.num_pages,
        )
        self.assertContains(first_page, 'status=inactive')
        self.assertContains(first_page, 'page=2')


class ProductManagementActionTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.other_store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.admin = create_user_with_role('admin')
        self.customer = create_user_with_role('customer')
        self.product = ProductFactory(store=self.store, stock=8)
        self.other_product = ProductFactory(store=self.other_store)

    def test_manager_can_deactivate_and_reactivate_with_audit(self):
        self.client.force_login(self.manager)
        next_url = reverse('admin_products_list') + '?status=active'

        response = self.client.post(
            reverse('update_product_status', args=[self.product.pk]),
            {'status': Product.Status.INACTIVE, 'next': next_url},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, next_url)
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.INACTIVE)
        self.assertEqual(self.product.stock, 8)
        audit = ProductStatusAudit.objects.get()
        self.assertEqual(audit.source, 'dashboard')
        self.assertEqual(audit.user_role, 'manager')

        self.client.post(
            reverse('update_product_status', args=[self.product.pk]),
            {'status': Product.Status.INACTIVE},
        )
        self.assertEqual(ProductStatusAudit.objects.count(), 1)

        self.client.post(
            reverse('update_product_status', args=[self.product.pk]),
            {'status': Product.Status.ACTIVE},
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.ACTIVE)
        self.assertEqual(ProductStatusAudit.objects.count(), 2)

    def test_admin_can_change_product_in_any_store(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse('update_product_status', args=[self.other_product.pk]),
            {'status': Product.Status.INACTIVE},
        )

        self.assertEqual(response.status_code, 302)
        self.other_product.refresh_from_db()
        self.assertEqual(self.other_product.status, Product.Status.INACTIVE)

    def test_manager_cannot_change_another_stores_product(self):
        self.client.force_login(self.manager)

        response = self.client.post(
            reverse('update_product_status', args=[self.other_product.pk]),
            {'status': Product.Status.INACTIVE},
        )

        self.assertEqual(response.status_code, 404)
        self.other_product.refresh_from_db()
        self.assertEqual(self.other_product.status, Product.Status.ACTIVE)

    def test_customer_and_get_requests_cannot_change_status(self):
        self.client.force_login(self.customer)
        customer_response = self.client.post(
            reverse('update_product_status', args=[self.product.pk]),
            {'status': Product.Status.INACTIVE},
        )
        self.client.force_login(self.manager)
        get_response = self.client.get(
            reverse('update_product_status', args=[self.product.pk])
        )

        self.assertEqual(customer_response.status_code, 302)
        self.assertEqual(get_response.status_code, 405)
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.ACTIVE)

    def test_invalid_status_is_rejected_without_changes(self):
        self.client.force_login(self.manager)

        response = self.client.post(
            reverse('update_product_status', args=[self.product.pk]),
            {'status': 'archived'},
        )

        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.ACTIVE)
        self.assertFalse(ProductStatusAudit.objects.exists())

    def test_history_is_read_only_and_store_scoped(self):
        self.client.force_login(self.manager)
        self.client.post(
            reverse('update_product_status', args=[self.product.pk]),
            {'status': Product.Status.INACTIVE},
        )

        own_response = self.client.get(
            reverse('product_status_history', args=[self.product.pk])
        )
        other_response = self.client.get(
            reverse('product_status_history', args=[self.other_product.pk])
        )

        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(own_response.context['history'].count(), 1)
        self.assertContains(own_response, self.manager.username)
        self.assertContains(own_response, 'Product deactivated')
        self.assertEqual(other_response.status_code, 404)
