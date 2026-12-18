"""Publication checks for existing carts, checkout, and order confirmation."""
import threading
from unittest import skipUnless
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from ecommerce.cart import (
    UNAVAILABLE_PRODUCT_MESSAGE,
    add_item_to_cart,
    create_order_from_cart,
    get_or_create_user_cart,
    validate_cart_stock,
)
from ecommerce.models import Cart, Debt, Order, Product
from ecommerce.tests.factories import (
    CartFactory,
    CartItemFactory,
    CustomerFactory,
    ProductFactory,
    StoreFactory,
    create_user_with_role,
)


class CartProductStatusTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.customer = CustomerFactory()
        self.product = ProductFactory(
            store=self.store,
            name='Cart Product',
            price='50.00',
            stock=10,
        )
        self.cart = get_or_create_user_cart(self.customer.user)
        self.cart_item = CartItemFactory(
            cart=self.cart,
            product=self.product,
            quantity=2,
        )
        self.client.force_login(self.customer.user)

    def deactivate_product(self):
        self.product.status = Product.Status.INACTIVE
        self.product.save(update_fields=['status'])

    def test_cart_validation_marks_product_unavailable_without_deleting_it(self):
        self.deactivate_product()

        invalid_items = validate_cart_stock(self.cart)

        self.assertEqual(len(invalid_items), 1)
        self.assertEqual(invalid_items[0]['reason'], 'unavailable')
        self.assertEqual(invalid_items[0]['available'], 10)
        self.assertEqual(invalid_items[0]['message'], UNAVAILABLE_PRODUCT_MESSAGE)
        self.assertTrue(self.cart.items.filter(pk=self.cart_item.pk).exists())

    def test_cart_page_explains_unavailability_and_allows_removal(self):
        self.deactivate_product()

        response = self.client.get(reverse('cart_detail'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This product is currently unavailable')
        self.assertContains(response, 'Unavailable')
        self.assertContains(response, 'Resolve cart issues to checkout')
        self.assertContains(response, 'Remove')
        self.assertNotContains(
            response,
            reverse('product_detail', args=[self.product.pk]),
        )

        remove_response = self.client.post(
            reverse('remove_cart_item', args=[self.cart_item.pk])
        )
        self.assertEqual(remove_response.status_code, 302)
        self.assertFalse(self.cart.items.exists())

    def test_checkout_get_and_post_are_blocked_for_inactive_product(self):
        self.deactivate_product()

        for method in ('get', 'post'):
            with self.subTest(method=method):
                response = getattr(self.client, method)(reverse('checkout'))
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, reverse('cart_detail'))

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 10)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(Debt.objects.exists())
        self.assertTrue(self.cart.items.exists())

    def test_final_order_creation_rechecks_status_and_preserves_stock(self):
        self.deactivate_product()

        with self.assertRaises(ValidationError) as context:
            create_order_from_cart(self.cart, self.customer)

        self.assertIn(UNAVAILABLE_PRODUCT_MESSAGE, str(context.exception))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 10)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(self.cart.items.exists())

    def test_reactivation_restores_checkout_with_existing_stock(self):
        self.deactivate_product()
        self.product.status = Product.Status.ACTIVE
        self.product.save(update_fields=['status'])

        response = self.client.post(reverse('checkout'))

        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.items.get().product, self.product)
        self.assertEqual(order.items.get().quantity, 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)
        self.assertFalse(self.cart.items.exists())

    def test_inactive_cart_item_cannot_be_updated(self):
        self.deactivate_product()

        response = self.client.post(
            reverse('update_cart_item', args=[self.cart_item.pk]),
            {'quantity': 3},
        )

        self.assertEqual(response.status_code, 302)
        self.cart_item.refresh_from_db()
        self.assertEqual(self.cart_item.quantity, 2)

    def test_unavailable_item_blocks_mixed_cart_until_customer_removes_it(self):
        active_product = ProductFactory(store=self.store, stock=5)
        CartItemFactory(
            cart=self.cart,
            product=active_product,
            quantity=1,
        )
        self.deactivate_product()

        response = self.client.post(reverse('checkout'))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Order.objects.exists())

        self.client.post(reverse('remove_cart_item', args=[self.cart_item.pk]))
        response = self.client.post(reverse('checkout'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Order.objects.get().items.get().product, active_product)
        active_product.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(active_product.stock, 4)
        self.assertEqual(self.product.stock, 10)

    def test_add_item_helper_rejects_inactive_product(self):
        self.deactivate_product()
        cart = CartFactory()

        with self.assertRaises(ValidationError):
            add_item_to_cart(cart, self.product, 1)

        self.assertFalse(cart.items.exists())

    def test_existing_order_is_unchanged_by_later_deactivation(self):
        self.client.post(reverse('checkout'))
        order = Order.objects.get()
        order_item = order.items.get()
        original_values = (
            order.status,
            order_item.pk,
            order_item.price,
            order_item.quantity,
            order.get_total_amount(),
        )

        self.deactivate_product()
        order.refresh_from_db()
        order_item.refresh_from_db()
        response = self.client.get(reverse('order_detail', args=[order.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)
        self.assertEqual(
            (
                order.status,
                order_item.pk,
                order_item.price,
                order_item.quantity,
                order.get_total_amount(),
            ),
            original_values,
        )

    def test_add_item_rejects_a_different_store(self):
        other_store_product = ProductFactory()

        with self.assertRaises(ValidationError):
            add_item_to_cart(self.cart, other_store_product, 1)

        self.assertFalse(
            self.cart.items.filter(product=other_store_product).exists()
        )

    def test_final_order_creation_rejects_mixed_store_cart(self):
        other_store_product = ProductFactory(stock=5)
        CartItemFactory(cart=self.cart, product=other_store_product, quantity=1)

        with self.assertRaises(ValidationError):
            create_order_from_cart(self.cart, self.customer)

        self.assertFalse(Order.objects.exists())
        self.product.refresh_from_db()
        other_store_product.refresh_from_db()
        self.assertEqual(self.product.stock, 10)
        self.assertEqual(other_store_product.stock, 5)
        self.assertEqual(self.cart.items.count(), 2)

    def test_cart_change_during_lock_preparation_aborts_checkout(self):
        other_product = ProductFactory(store=self.store, stock=5)
        original_select_for_update = Product.objects.select_for_update

        def add_item_before_cart_lock():
            CartItemFactory(cart=self.cart, product=other_product, quantity=1)
            return original_select_for_update()

        with patch.object(
            Product.objects,
            'select_for_update',
            side_effect=add_item_before_cart_lock,
        ):
            with self.assertRaises(ValidationError) as context:
                create_order_from_cart(self.cart, self.customer)

        self.assertIn('cart changed', str(context.exception))
        self.assertFalse(Order.objects.exists())
        self.product.refresh_from_db()
        other_product.refresh_from_db()
        self.assertEqual(self.product.stock, 10)
        self.assertEqual(other_product.stock, 5)
        # The mocked insertion shares the rolled-back transaction; the
        # original cart row remains untouched.
        self.assertEqual(self.cart.items.count(), 1)


class CartVariationStatusTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.customer = CustomerFactory()
        self.parent = ProductFactory(store=self.store, stock=20)
        self.variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            name=self.parent.name,
            variant_attributes={'colour': 'Green'},
            stock=6,
        )
        self.cart = get_or_create_user_cart(self.customer.user)
        CartItemFactory(cart=self.cart, product=self.variation, quantity=2)

    def test_inactive_parent_blocks_variation_order_without_changing_child(self):
        self.parent.status = Product.Status.INACTIVE
        self.parent.save(update_fields=['status'])

        with self.assertRaises(ValidationError):
            create_order_from_cart(self.cart, self.customer)

        self.variation.refresh_from_db()
        self.assertEqual(self.variation.status, Product.Status.ACTIVE)
        self.assertEqual(self.variation.stock, 6)
        self.assertFalse(Order.objects.exists())

    def test_reactivated_parent_still_respects_inactive_variation(self):
        self.parent.status = Product.Status.INACTIVE
        self.parent.save(update_fields=['status'])
        self.parent.status = Product.Status.ACTIVE
        self.parent.save(update_fields=['status'])
        self.variation.status = Product.Status.INACTIVE
        self.variation.save(update_fields=['status'])

        with self.assertRaises(ValidationError):
            create_order_from_cart(self.cart, self.customer)

        self.assertFalse(Order.objects.exists())

    def test_active_parent_and_variation_allow_order(self):
        order = create_order_from_cart(self.cart, self.customer)

        self.assertEqual(order.items.get().product, self.variation)
        self.variation.refresh_from_db()
        self.parent.refresh_from_db()
        self.assertEqual(self.variation.stock, 4)
        self.assertEqual(self.parent.stock, 20)


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row-locking integration test')
class PostgreSQLProductStatusConcurrencyTests(TransactionTestCase):
    """Exercise real database locks; these behaviors cannot be tested on SQLite."""

    def _run_concurrently(self, first, second):
        barrier = threading.Barrier(3)
        errors = []

        def run(function):
            close_old_connections()
            try:
                barrier.wait()
                function()
            except ValidationError as exc:
                errors.append(exc)
            finally:
                close_old_connections()

        threads = [
            threading.Thread(target=run, args=(first,)),
            threading.Thread(target=run, args=(second,)),
        ]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(timeout=20)
            self.assertFalse(thread.is_alive(), 'Concurrent checkout deadlocked')
        return errors

    def test_parent_deactivation_and_variation_checkout_are_linearizable(self):
        store = StoreFactory()
        admin = create_user_with_role('admin')
        customer = CustomerFactory()
        parent = ProductFactory(store=store)
        variation = ProductFactory(parent=parent, store=store, stock=6)
        cart = get_or_create_user_cart(customer.user)
        CartItemFactory(cart=cart, product=variation, quantity=2)

        errors = self._run_concurrently(
            lambda: create_order_from_cart(cart, customer),
            lambda: change_parent_to_inactive(parent, admin),
        )

        parent.refresh_from_db()
        variation.refresh_from_db()
        self.assertEqual(parent.status, Product.Status.INACTIVE)
        order_count = Order.objects.count()
        if order_count:
            # Checkout won the lock before deactivation and committed a valid order.
            self.assertEqual(order_count, 1)
            self.assertEqual(variation.stock, 4)
            self.assertEqual(errors, [])
        else:
            # Deactivation won and checkout rejected the now-hidden variation.
            self.assertEqual(len(errors), 1)
            self.assertEqual(variation.stock, 6)
            self.assertTrue(cart.items.exists())

    def test_add_to_cart_and_deactivation_do_not_deadlock(self):
        store = StoreFactory()
        admin = create_user_with_role('admin')
        product = ProductFactory(store=store, stock=5)
        response_statuses = []

        def add_to_cart():
            client = Client()
            response = client.post(
                reverse('add_to_cart', args=[product.pk]),
                {'quantity': 1},
            )
            response_statuses.append(response.status_code)

        errors = self._run_concurrently(
            add_to_cart,
            lambda: change_parent_to_inactive(product, admin),
        )

        self.assertEqual(errors, [])
        self.assertEqual(len(response_statuses), 1)
        self.assertIn(response_statuses[0], (302, 404))
        product.refresh_from_db()
        self.assertEqual(product.status, Product.Status.INACTIVE)
        if response_statuses[0] == 302:
            self.assertTrue(Cart.objects.filter(items__product=product).exists())
        else:
            self.assertFalse(Cart.objects.filter(items__product=product).exists())

    def test_opposite_order_multi_product_carts_do_not_deadlock(self):
        store = StoreFactory()
        first_customer = CustomerFactory()
        second_customer = CustomerFactory()
        first_product = ProductFactory(store=store, stock=10)
        second_product = ProductFactory(store=store, stock=10)
        first_cart = get_or_create_user_cart(first_customer.user)
        second_cart = get_or_create_user_cart(second_customer.user)
        CartItemFactory(cart=first_cart, product=first_product, quantity=1)
        CartItemFactory(cart=first_cart, product=second_product, quantity=1)
        CartItemFactory(cart=second_cart, product=second_product, quantity=1)
        CartItemFactory(cart=second_cart, product=first_product, quantity=1)

        errors = self._run_concurrently(
            lambda: create_order_from_cart(first_cart, first_customer),
            lambda: create_order_from_cart(second_cart, second_customer),
        )

        self.assertEqual(errors, [])
        self.assertEqual(Order.objects.count(), 2)
        first_product.refresh_from_db()
        second_product.refresh_from_db()
        self.assertEqual(first_product.stock, 8)
        self.assertEqual(second_product.stock, 8)


def change_parent_to_inactive(parent, actor):
    """Small callable shared by the concurrency test's worker threads."""
    from ecommerce.services import change_product_status
    return change_product_status(
        product=parent,
        target_status=Product.Status.INACTIVE,
        actor=actor,
    )
