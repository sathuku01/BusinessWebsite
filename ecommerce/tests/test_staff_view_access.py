"""Regression tests for staff page views and superuser access.

``manager_required`` allows superusers, so the staff pages behind it must
not assume a ``StaffProfile`` exists on the user.
"""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from ecommerce.tests.factories import (
    ProductFactory,
    StaffProfileFactory,
    StoreFactory,
    UserFactory,
)


class StaffPageSuperuserAccessTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, price=Decimal('100.00'))
        self.urls = [
            reverse('admin_dashboard'),
            reverse('reports'),
            reverse('product_status_history', args=[self.product.pk]),
        ]

    def _assert_all_pages_ok(self):
        for url in self.urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_superuser_without_profile_can_open_staff_pages(self):
        """Regression: profile-less superusers must not hit AttributeError."""
        user = UserFactory(is_staff=True, is_superuser=True)
        self.client.force_login(user)
        self._assert_all_pages_ok()

    def test_superuser_with_inactive_profile_can_open_staff_pages(self):
        user = UserFactory(is_staff=True, is_superuser=True)
        StaffProfileFactory(user=user, role='admin', store=self.store, is_active=False)
        self.client.force_login(user)
        self._assert_all_pages_ok()

    def test_manager_can_open_own_store_staff_pages(self):
        user = UserFactory()
        StaffProfileFactory(user=user, role='manager', store=self.store, is_active=True)
        self.client.force_login(user)

        response = self.client.get(
            reverse('product_status_history', args=[self.product.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['is_admin'])

    def test_admin_profile_gets_is_admin_flag_on_history_page(self):
        user = UserFactory()
        StaffProfileFactory(user=user, role='admin', store=None, is_active=True)
        self.client.force_login(user)

        response = self.client.get(
            reverse('product_status_history', args=[self.product.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_admin'])
