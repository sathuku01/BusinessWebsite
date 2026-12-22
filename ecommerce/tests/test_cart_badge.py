"""Navbar cart-count rendering and AJAX update regression tests."""
from django.test import TestCase
from django.urls import reverse

from ecommerce.models import Cart
from ecommerce.tests.factories import CustomerFactory, ProductFactory, StoreFactory


class CartBadgeTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, stock=20)

    def add_guest_items(self, quantity, ajax=False):
        headers = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'} if ajax else {}
        return self.client.post(
            reverse('add_to_cart', args=[self.product.pk]),
            {'quantity': quantity},
            **headers,
        )

    def test_empty_cart_has_no_count_badge(self):
        response = self.client.get(reverse('product_list'))

        self.assertContains(response, 'cart-nav-link')
        self.assertNotContains(response, 'id="cartCountBadge"')

    def test_standard_add_displays_total_quantity_on_badge(self):
        self.add_guest_items(quantity=3)

        response = self.client.get(reverse('cart_detail'))

        self.assertContains(response, 'cart-count-badge')
        self.assertContains(response, '>3</span>')

    def test_ajax_add_returns_total_quantity_and_updates_rendered_badge(self):
        first = self.add_guest_items(quantity=2, ajax=True)
        second = self.add_guest_items(quantity=3, ajax=True)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()['cart_count'], 2)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()['cart_count'], 5)

        response = self.client.get(reverse('product_list'))
        self.assertContains(response, 'cart-count-badge')
        self.assertContains(response, '>5</span>')

    def test_cart_update_and_remove_refresh_badge_visibility(self):
        self.add_guest_items(quantity=4)
        cart = Cart.objects.get(session_key=self.client.session['bizstore_guest_cart'])
        item = cart.items.get()

        self.client.post(
            reverse('update_cart_item', args=[item.pk]),
            {'quantity': 1},
        )
        updated_response = self.client.get(reverse('cart_detail'))
        self.assertContains(updated_response, 'cart-count-badge')
        self.assertContains(updated_response, '>1</span>')

        self.client.post(reverse('remove_cart_item', args=[item.pk]))
        empty_response = self.client.get(reverse('product_list'))
        self.assertNotContains(empty_response, 'id="cartCountBadge"')

    def test_authenticated_customer_sees_quantity_badge(self):
        customer = CustomerFactory()
        self.client.force_login(customer.user)
        self.add_guest_items(quantity=2, ajax=True)

        response = self.client.get(reverse('cart_detail'))

        self.assertContains(response, 'cart-count-badge')
        self.assertContains(response, '>2</span>')

    def test_ajax_script_uses_rendered_cart_link_and_creates_missing_badge(self):
        from pathlib import Path

        from django.conf import settings

        response = self.client.get(reverse('product_list'))
        content = response.content.decode()

        self.assertIn('cart-nav-link', content)

        script = Path(settings.BASE_DIR, 'static', 'js', 'product-list.js').read_text()
        self.assertIn('cart-count-badge', script)
        self.assertIn("document.querySelector('.cart-nav-link')", script)
        self.assertIn("newBadge.id = 'cartCountBadge'", script)
        self.assertNotIn('href*="cart_detail"', script)
