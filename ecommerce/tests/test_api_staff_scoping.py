"""Tests that DRF ViewSets scope stores consistently with the UI.

Managers (active StaffProfile, manager role) only see their own store's
data; admins and superusers see everything — including superusers that
also carry a manager profile, matching ``get_staff_flags()``.
"""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from ecommerce.models import Customer, Debt, Order, Product
from ecommerce.tests.factories import (
    CustomerFactory,
    OrderFactory,
    OrderItemFactory,
    ProductFactory,
    StaffProfileFactory,
    StoreFactory,
    UserFactory,
)


class ApiStaffScopingTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.store = StoreFactory()
        self.other_store = StoreFactory()
        self.product = ProductFactory(store=self.store, price=Decimal('100.00'))
        self.other_product = ProductFactory(store=self.other_store, price=Decimal('50.00'))
        self.customer = CustomerFactory()
        self.other_customer = CustomerFactory()
        self.order = OrderFactory(customer=self.customer, store=self.store)
        OrderItemFactory(order=self.order, product=self.product, quantity=1)
        self.other_order = OrderFactory(customer=self.other_customer, store=self.other_store)
        OrderItemFactory(order=self.other_order, product=self.other_product, quantity=1)

    def _ids(self, response):
        return {item['id'] for item in response.data}

    def test_superuser_with_manager_profile_is_not_store_scoped(self):
        """Regression: a superuser with a manager profile must see all stores."""
        user = UserFactory(is_staff=True, is_superuser=True)
        StaffProfileFactory(user=user, role='manager', store=self.store, is_active=True)
        self.client.force_authenticate(user)

        response = self.client.get(reverse('product-list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.other_product.pk, self._ids(response))

        response = self.client.get(reverse('order-list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.other_order.pk, self._ids(response))

        response = self.client.get(reverse('debt-list'))
        self.assertEqual(response.status_code, 200)
        debt_order_ids = {item['order']['id'] for item in response.data}
        self.assertIn(self.other_order.pk, debt_order_ids)

    def test_superuser_without_profile_is_not_store_scoped(self):
        user = UserFactory(is_staff=True, is_superuser=True)
        self.client.force_authenticate(user)

        response = self.client.get(reverse('product-list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.other_product.pk, self._ids(response))

        response = self.client.get(reverse('order-list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.other_order.pk, self._ids(response))

        response = self.client.get(reverse('customer-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), Customer.objects.count())

    def test_manager_stays_store_scoped(self):
        user = UserFactory()
        StaffProfileFactory(user=user, role='manager', store=self.store, is_active=True)
        self.client.force_authenticate(user)

        response = self.client.get(reverse('product-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._ids(response), {self.product.pk})

        response = self.client.get(reverse('order-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._ids(response), {self.order.pk})

        response = self.client.get(reverse('debt-list'))
        self.assertEqual(response.status_code, 200)
        debt_order_ids = {item['order']['id'] for item in response.data}
        self.assertEqual(debt_order_ids, {self.order.pk})

    def test_manager_create_product_is_forced_into_own_store(self):
        user = UserFactory()
        StaffProfileFactory(user=user, role='manager', store=self.store, is_active=True)
        self.client.force_authenticate(user)

        payload = {
            'name': 'Manager API Product',
            'description': 'Created via API',
            'price': '25.00',
            'stock': 5,
        }
        response = self.client.post(reverse('product-list'), payload, format='json')

        self.assertEqual(response.status_code, 201)
        product = Product.objects.get(pk=response.data['id'])
        self.assertEqual(product.store, self.store)

    def test_admin_profile_sees_all_stores(self):
        user = UserFactory()
        StaffProfileFactory(user=user, role='admin', store=None, is_active=True)
        self.client.force_authenticate(user)

        response = self.client.get(reverse('product-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), Product.objects.count())

        response = self.client.get(reverse('order-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), Order.objects.count())

    def test_regular_customer_only_sees_own_customer_record(self):
        user = self.customer.user
        self.client.force_authenticate(user)

        response = self.client.get(reverse('customer-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item['id'] for item in response.data},
            {self.customer.pk},
        )
