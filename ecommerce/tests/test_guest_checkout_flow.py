"""End-to-end guest cart and checkout-intent authentication tests."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ecommerce.models import Cart
from ecommerce.tests.factories import CustomerFactory, ProductFactory, StoreFactory


User = get_user_model()


class GuestCheckoutFlowTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, price='100.00', stock=10)
        self.customer = CustomerFactory()

    def add_guest_items(self, quantity=2):
        response = self.client.post(
            reverse('add_to_cart', args=[self.product.pk]),
            {'quantity': quantity},
        )
        self.assertEqual(response.status_code, 302)
        return Cart.objects.get(
            session_key=self.client.session['bizstore_guest_cart']
        )

    def begin_guest_checkout(self):
        response = self.client.get(reverse('checkout'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            f"{reverse('login')}?next={reverse('checkout')}",
        )
        return response.url

    def test_guest_navbar_cart_is_visible_before_and_after_adding_items(self):
        catalog_response = self.client.get(reverse('product_list'))

        self.assertContains(catalog_response, reverse('cart_detail'))
        self.assertContains(catalog_response, 'bi-cart3')

        self.add_guest_items(quantity=2)
        cart_response = self.client.get(reverse('cart_detail'))

        self.assertEqual(cart_response.status_code, 200)
        self.assertContains(cart_response, reverse('cart_detail'))
        self.assertContains(cart_response, 'bi-cart3')
        self.assertContains(cart_response, '>2</span>')
        self.assertContains(cart_response, self.product.name)

    def test_guest_signin_returns_to_checkout_and_merges_cart(self):
        guest_cart = self.add_guest_items(quantity=2)
        login_url = self.begin_guest_checkout()
        login_page = self.client.get(login_url)

        self.assertContains(login_page, 'name="next"')
        self.assertContains(login_page, f'value="{reverse("checkout")}"')

        response = self.client.post(
            login_url,
            {
                'username': self.customer.user.username,
                'password': 'testpass123',
                'next': reverse('checkout'),
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('checkout'))
        self.assertFalse(Cart.objects.filter(pk=guest_cart.pk).exists())
        user_cart = self.customer.user.cart
        self.assertEqual(user_cart.items.get().product, self.product)
        self.assertEqual(user_cart.items.get().quantity, 2)
        self.assertEqual(self.client.get(reverse('checkout')).status_code, 200)

    def test_guest_registration_signs_in_returns_to_checkout_and_merges_cart(self):
        guest_cart = self.add_guest_items(quantity=2)
        self.begin_guest_checkout()
        register_url = f"{reverse('register')}?next={reverse('checkout')}"
        register_page = self.client.get(register_url)

        self.assertContains(register_page, 'name="next"')
        self.assertContains(register_page, f'value="{reverse("checkout")}"')

        response = self.client.post(
            register_url,
            {
                'username': 'checkoutuser',
                'first_name': 'Checkout',
                'last_name': 'Customer',
                'email': 'checkout@example.com',
                'phone_number': '',
                'address': '',
                'password1': 'Str0ng-Pass!234',
                'password2': 'Str0ng-Pass!234',
                'next': reverse('checkout'),
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('checkout'))
        user = User.objects.get(username='checkoutuser')
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        self.assertFalse(Cart.objects.filter(pk=guest_cart.pk).exists())
        self.assertEqual(user.cart.items.get().product, self.product)
        self.assertEqual(user.cart.items.get().quantity, 2)
        self.assertEqual(self.client.get(reverse('checkout')).status_code, 200)

    def test_signin_without_checkout_intent_uses_dashboard(self):
        response = self.client.post(
            reverse('login'),
            {
                'username': self.customer.user.username,
                'password': 'testpass123',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('dashboard'))

    def test_registration_without_checkout_intent_uses_dashboard(self):
        response = self.client.post(
            reverse('register'),
            {
                'username': 'ordinaryuser',
                'first_name': 'Ordinary',
                'last_name': 'Customer',
                'email': 'ordinary@example.com',
                'phone_number': '',
                'address': '',
                'password1': 'Str0ng-Pass!234',
                'password2': 'Str0ng-Pass!234',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('dashboard'))
        user = User.objects.get(username='ordinaryuser')
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
