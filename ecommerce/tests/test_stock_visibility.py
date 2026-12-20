"""Stock visibility: only Store Manager and Admin see remaining-stock counts.

Customers must see availability ("In Stock" / "Out of Stock" / "Options available")
but never the numeric remaining-stock count, and must not be able to read it
from HTML attributes, query strings or error messages.
"""
import re

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from ecommerce.cart import get_or_create_user_cart, set_cart_item_quantity
from ecommerce.models import Cart, CartItem
from ecommerce.tests.factories import (
    OrderFactory,
    OrderItemFactory,
    ProductFactory,
    StoreFactory,
    create_user_with_role,
)


def stock_badge_texts(html):
    return re.findall(
        r'class="stock-badge[^"]*"[^>]*>(.*?)</span>', html, flags=re.DOTALL
    )


class StockVisibilityCustomerTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.customer = create_user_with_role('customer')
        self.product = ProductFactory(
            store=self.store, name='Visible Widget', stock=7, price='100.00',
        )
        self.out_of_stock = ProductFactory(
            store=self.store, name='Sold Out Widget', stock=0, price='50.00',
        )
        self.parent = ProductFactory(
            store=self.store, name='Choice Parent', stock=0,
        )
        self.variation = ProductFactory(
            parent=self.parent, store=self.store, name='Choice Parent',
            variant_attributes={'size': 'M'}, stock=4,
        )
        self.client.force_login(self.customer)

    def test_list_badge_hidden_for_in_stock_items(self):
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        badges = stock_badge_texts(response.content.decode())
        texts = [badge.strip() for badge in badges]
        # No in-stock badge at all: no badges for the in-stock and variable
        # products, and no numeric counts anywhere.
        self.assertFalse(any('In Stock' in t for t in texts))
        self.assertFalse(any('Options available' in t for t in texts))
        for badge in badges:
            with self.subTest(badge=badge):
                self.assertNotRegex(badge, r'\d')
        # The out-of-stock badge is visible to everyone.
        self.assertTrue(any('Out of Stock' in t for t in texts))

    def test_list_does_not_leak_stock_count_via_attributes(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()
        # No raw numeric stock attribute anywhere.
        self.assertNotContains(response, 'data-stock="')
        # The status-only attribute is still there for the JS filter.
        self.assertContains(response, 'data-stock-status="instock"')

    def test_detail_page_hides_count_for_customers(self):
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertEqual(response.status_code, 200)
        # The badge is hidden entirely for in-stock items (not even a count-free label).
        self.assertNotContains(response, 'In Stock')
        self.assertNotContains(response, '7 in stock')
        self.assertNotContains(response, 'max="7"')
        badges = stock_badge_texts(response.content.decode())
        self.assertEqual(len(badges), 0)

    def test_detail_out_of_stock_badge_still_shows_without_count(self):
        response = self.client.get(reverse('product_detail', args=[self.out_of_stock.pk]))
        self.assertEqual(response.status_code, 200)
        badges = stock_badge_texts(response.content.decode())
        self.assertEqual(len(badges), 1)
        self.assertIn('Out of Stock', badges[0])
        self.assertNotRegex(badges[0], r'\d')

    def test_detail_variation_hides_count_for_customers(self):
        response = self.client.get(reverse('product_detail', args=[self.parent.pk]))
        self.assertEqual(response.status_code, 200)
        # In-stock variations: no badge, no variation count line, no numeric max.
        self.assertNotContains(response, 'Choose a variation')
        self.assertNotContains(response, 'In Stock')
        self.assertNotContains(response, '4 in stock')
        self.assertNotContains(response, 'max="4"')
        badges = stock_badge_texts(response.content.decode())
        self.assertEqual(len(badges), 0)

    def test_cart_quantity_input_hides_max_for_customers(self):
        cart = get_or_create_user_cart(self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=2)
        response = self.client.get(reverse('cart_detail'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'max="7"')

    def test_add_to_cart_error_hides_stock_count_for_customers(self):
        response = self.client.post(
            reverse('add_to_cart', args=[self.product.pk]),
            data={'quantity': 20},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(b'Insufficient stock', response.content)
        self.assertNotIn(b'Only 7', response.content)

    def test_set_cart_item_quantity_error_hides_stock_count(self):
        cart = get_or_create_user_cart(self.customer)
        item = CartItem.objects.create(cart=cart, product=self.product, quantity=2)
        with self.assertRaises(ValidationError) as ctx:
            set_cart_item_quantity(item, 999)
        self.assertIn('Insufficient stock', str(ctx.exception))
        self.assertNotRegex(str(ctx.exception), r'\d')

    def test_model_stock_error_hides_count(self):
        order = OrderFactory()
        item = OrderItemFactory.build(
            order=order, product=self.product, quantity=999,
        )
        with self.assertRaises(ValidationError) as ctx:
            item.clean()
        self.assertIn('Insufficient stock', str(ctx.exception))
        self.assertNotRegex(str(ctx.exception), r'\d')

class StockVisibilityAnonymousTests(TestCase):
    """Anonymous visitors must see the Out of Stock badge but never the
    badge for in-stock items (and badges never carry counts anyway)."""

    def setUp(self):
        self.store = StoreFactory()
        self.product = ProductFactory(
            store=self.store, name='Visible Widget', stock=7, price='100.00',
        )
        self.out_of_stock = ProductFactory(
            store=self.store, name='Sold Out Widget', stock=0, price='50.00',
        )
        self.parent = ProductFactory(
            store=self.store, name='Choice Parent', stock=0,
        )
        self.variation = ProductFactory(
            parent=self.parent, store=self.store, name='Choice Parent',
            variant_attributes={'size': 'M'}, stock=4,
        )

    def test_list_badge_hidden_for_in_stock_items_when_anonymous(self):
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        badges = stock_badge_texts(response.content.decode())
        texts = [badge.strip() for badge in badges]
        self.assertFalse(any('In Stock' in t for t in texts))
        self.assertFalse(any('Options available' in t for t in texts))
        for badge in badges:
            with self.subTest(badge=badge):
                self.assertNotRegex(badge, r'\d')
        self.assertTrue(any('Out of Stock' in t for t in texts))

    def test_detail_badge_hidden_for_in_stock_items_when_anonymous(self):
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'In Stock')
        self.assertNotContains(response, '7 in stock')
        self.assertNotContains(response, 'max="7"')
        badges = stock_badge_texts(response.content.decode())
        self.assertEqual(len(badges), 0)

    def test_detail_out_of_stock_badge_shows_for_anonymous(self):
        response = self.client.get(reverse('product_detail', args=[self.out_of_stock.pk]))
        self.assertEqual(response.status_code, 200)
        badges = stock_badge_texts(response.content.decode())
        self.assertEqual(len(badges), 1)
        self.assertIn('Out of Stock', badges[0])
        self.assertNotRegex(badges[0], r'\d')

    def test_detail_variation_badge_hidden_for_anonymous(self):
        response = self.client.get(reverse('product_detail', args=[self.parent.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Choose a variation')
        self.assertNotContains(response, 'In Stock')
        self.assertNotContains(response, '4 in stock')
        self.assertNotContains(response, 'max="4"')
        badges = stock_badge_texts(response.content.decode())
        self.assertEqual(len(badges), 0)


class StockVisibilityStaffTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.product = ProductFactory(
            store=self.store, name='Visible Widget', stock=7, price='100.00',
        )
        self.parent = ProductFactory(
            store=self.store, name='Choice Parent', stock=0,
        )
        self.variation = ProductFactory(
            parent=self.parent, store=self.store, name='Choice Parent',
            variant_attributes={'size': 'M'}, stock=4,
        )

    def _staff_user(self, role):
        if role == 'manager':
            return create_user_with_role('manager', store=self.store)
        return create_user_with_role('admin')

    def test_list_badge_shows_count_for_staff(self):
        for role in ('manager', 'admin'):
            with self.subTest(role=role):
                self.client.force_login(self._staff_user(role))
                response = self.client.get(reverse('product_list'))
                self.assertEqual(response.status_code, 200)
                badges = stock_badge_texts(response.content.decode())
                self.assertTrue(any('7 left' in b for b in badges))
                self.assertNotContains(response, 'data-stock="')

    def test_detail_page_shows_count_for_staff(self):
        for role in ('manager', 'admin'):
            with self.subTest(role=role):
                self.client.force_login(self._staff_user(role))
                response = self.client.get(reverse('product_detail', args=[self.product.pk]))
                self.assertContains(response, '7 in stock')
                self.assertContains(response, 'max="7"')

    def test_detail_variation_shows_count_for_staff(self):
        for role in ('manager', 'admin'):
            with self.subTest(role=role):
                self.client.force_login(self._staff_user(role))
                response = self.client.get(reverse('product_detail', args=[self.parent.pk]))
                self.assertContains(response, '4 in stock')
                self.assertContains(response, 'max="4"')

    def test_cart_quantity_input_allows_max_for_staff(self):
        user = create_user_with_role('manager', store=self.store)
        self.client.force_login(user)
        cart = get_or_create_user_cart(user)
        CartItem.objects.create(cart=cart, product=self.product, quantity=2)
        response = self.client.get(reverse('cart_detail'))
        self.assertContains(response, 'max="7"')

    def test_add_to_cart_is_numeric_for_staff(self):
        for role in ('manager', 'admin'):
            with self.subTest(role=role):
                self.client.force_login(self._staff_user(role))
                response = self.client.post(
                    reverse('add_to_cart', args=[self.product.pk]),
                    data={'quantity': 20},
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn(b'Only 7 available', response.content)
