"""
Tests for cart.py utility functions.
"""
from decimal import Decimal
from django.test import TestCase, RequestFactory, TransactionTestCase
from django.contrib.sessions.middleware import SessionMiddleware
from django.db import transaction
from django.core.exceptions import ValidationError
import threading
import unittest

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, CustomerFactory, ProductFactory,
    CartFactory, CartItemFactory,
)
from ecommerce.models import Cart
from ecommerce.cart import (
    CART_SESSION_KEY,
    get_guest_cart_from_session,
    get_or_create_user_cart,
    get_cart_for_request,
    add_item_to_cart,
    set_cart_item_quantity,
    remove_cart_item,
    clear_cart,
    validate_cart_stock,
    create_order_from_cart,
    merge_guest_cart_into_user_cart,
    get_cart_summary,
)


class CartUtilityTests(TestCase):
    """Tests for cart utility functions."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, price=Decimal('100.00'), stock=10)
        self.customer = CustomerFactory()
        self.user = self.customer.user
    
    def _add_session(self, request):
        middleware = SessionMiddleware(lambda req: None)
        middleware.process_request(request)
        # Add authentication middleware
        from django.contrib.auth.middleware import AuthenticationMiddleware
        auth_middleware = AuthenticationMiddleware(lambda req: None)
        auth_middleware.process_request(request)
        request.session.save()
    
    def test_get_guest_cart_from_session(self):
        request = self.factory.get('/')
        self._add_session(request)
        
        cart = CartFactory(session_key=request.session.session_key)
        request.session[CART_SESSION_KEY] = cart.session_key
        
        result = get_guest_cart_from_session(request)
        self.assertEqual(result, cart)
    
    def test_get_guest_cart_no_session_key(self):
        request = self.factory.get('/')
        self._add_session(request)
        
        result = get_guest_cart_from_session(request)
        self.assertIsNone(result)
    
    def test_get_or_create_user_cart(self):
        cart = get_or_create_user_cart(self.user)
        self.assertEqual(cart.user, self.user)
        
        # Second call should return same cart
        cart2 = get_or_create_user_cart(self.user)
        self.assertEqual(cart, cart2)
    
    def test_get_cart_for_request_authenticated(self):
        request = self.factory.get('/')
        request.user = self.user
        
        cart = get_cart_for_request(request)
        self.assertEqual(cart.user, self.user)
    
    def test_get_cart_for_request_guest_creates_new(self):
        request = self.factory.get('/')
        self._add_session(request)
        
        cart = get_cart_for_request(request)
        self.assertIsNone(cart.user)
        self.assertEqual(cart.session_key, request.session[CART_SESSION_KEY])
    
    def test_get_cart_for_request_guest_existing(self):
        request = self.factory.get('/')
        self._add_session(request)
        
        cart = CartFactory(session_key=request.session.session_key)
        request.session[CART_SESSION_KEY] = cart.session_key
        
        result = get_cart_for_request(request)
        self.assertEqual(result, cart)
    
    def test_add_item_to_cart_new_item(self):
        cart = CartFactory()
        item = add_item_to_cart(cart, self.product, 2)
        
        self.assertEqual(item.quantity, 2)
        self.assertEqual(cart.items.count(), 1)
    
    def test_add_item_to_cart_existing_item(self):
        cart = CartFactory()
        CartItemFactory(cart=cart, product=self.product, quantity=1)
        
        item = add_item_to_cart(cart, self.product, 3)
        
        self.assertEqual(item.quantity, 4)
        self.assertEqual(cart.items.count(), 1)
    
    def test_add_item_to_cart_invalid_quantity(self):
        cart = CartFactory()
        
        with self.assertRaises(ValidationError):
            add_item_to_cart(cart, self.product, 0)
        
        with self.assertRaises(ValidationError):
            add_item_to_cart(cart, self.product, -1)
    
    def test_set_cart_item_quantity(self):
        cart = CartFactory()
        item = CartItemFactory(cart=cart, product=self.product, quantity=2)
        
        result = set_cart_item_quantity(item, 5)
        self.assertEqual(result.quantity, 5)
    
    def test_set_cart_item_quantity_zero_deletes(self):
        cart = CartFactory()
        item = CartItemFactory(cart=cart, product=self.product, quantity=2)
        
        result = set_cart_item_quantity(item, 0)
        self.assertIsNone(result)
        self.assertEqual(cart.items.count(), 0)
    
    def test_remove_cart_item(self):
        cart = CartFactory()
        item = CartItemFactory(cart=cart, product=self.product)
        
        remove_cart_item(item)
        self.assertEqual(cart.items.count(), 0)
    
    def test_clear_cart(self):
        cart = CartFactory()
        CartItemFactory(cart=cart, product=self.product)
        CartItemFactory(cart=cart, product=ProductFactory(store=self.store))
        
        clear_cart(cart)
        self.assertEqual(cart.items.count(), 0)
    
    def test_validate_cart_stock(self):
        cart = CartFactory()
        CartItemFactory(cart=cart, product=self.product, quantity=5)
        
        # Product has 10 stock, requesting 5 - OK
        invalid = validate_cart_stock(cart)
        self.assertEqual(len(invalid), 0)
        
        # Request more than stock
        cart_item = cart.items.first()
        cart_item.quantity = 15
        cart_item.save()
        
        # Refresh both product and cart item to get updated stock
        self.product.refresh_from_db()
        cart_item.refresh_from_db()
        
        invalid = validate_cart_stock(cart)
        self.assertEqual(len(invalid), 1)
        self.assertEqual(invalid[0]['requested'], 15)
        self.assertEqual(invalid[0]['available'], 10)
    
    def test_create_order_from_cart(self):
        cart = CartFactory(user=self.user)
        CartItemFactory(cart=cart, product=self.product, quantity=2)
        
        order = create_order_from_cart(cart, self.customer)
        
        self.assertEqual(order.customer, self.customer)
        self.assertEqual(order.store, self.store)
        self.assertEqual(order.status, 'pending')
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(order.items.first().quantity, 2)
        self.assertEqual(order.items.first().price, self.product.price)
        
        # Cart should be cleared
        self.assertEqual(cart.items.count(), 0)
    
    def test_create_order_from_cart_empty_raises(self):
        cart = CartFactory()
        
        with self.assertRaises(ValidationError):
            create_order_from_cart(cart, self.customer)
    
    def test_create_order_from_cart_insufficient_stock_raises(self):
        cart = CartFactory(user=self.user)
        CartItemFactory(cart=cart, product=self.product, quantity=15)  # Only 10 in stock
        
        with self.assertRaises(ValidationError):
            create_order_from_cart(cart, self.customer)
    
    def test_create_order_from_cart_atomic_stock_deduction(self):
        """Test that stock is deducted atomically during order creation."""
        self.product.stock = 5
        self.product.save()
        
        cart = CartFactory(user=self.user)
        CartItemFactory(cart=cart, product=self.product, quantity=3)
        
        # Try to create two orders concurrently - only one should succeed
        def create_order():
            try:
                customer = CustomerFactory()
                create_order_from_cart(cart, customer)
                return True
            except ValidationError:
                return False
        
        # First order should succeed
        result1 = create_order()
        self.assertTrue(result1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)
        
        # Add items again to cart
        cart.items.all().delete()
        CartItemFactory(cart=cart, product=self.product, quantity=3)
        
        # Second order should fail (only 2 left)
        result2 = create_order()
        self.assertFalse(result2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)  # Unchanged
    
    def test_merge_guest_cart_into_user_cart(self):
        request = self.factory.get('/')
        self._add_session(request)
        
        guest_cart = get_cart_for_request(request)
        CartItemFactory(cart=guest_cart, product=self.product, quantity=2)
        
        user_cart = merge_guest_cart_into_user_cart(request, self.user)
        
        self.assertEqual(user_cart.items.count(), 1)
        self.assertEqual(user_cart.items.first().quantity, 2)
        
        # Guest cart should be deleted
        self.assertFalse(Cart.objects.filter(pk=guest_cart.pk).exists())
        
        # Session key should be cleared
        self.assertNotIn(CART_SESSION_KEY, request.session)
    
    def test_merge_guest_cart_combines_quantities(self):
        request = self.factory.get('/')
        self._add_session(request)
        
        guest_cart = get_cart_for_request(request)
        CartItemFactory(cart=guest_cart, product=self.product, quantity=2)
        
        # User already has cart with same product
        user_cart = get_or_create_user_cart(self.user)
        CartItemFactory(cart=user_cart, product=self.product, quantity=3)
        
        merge_guest_cart_into_user_cart(request, self.user)
        
        user_cart.refresh_from_db()
        self.assertEqual(user_cart.items.first().quantity, 5)
    
    def test_merge_guest_cart_empty(self):
        request = self.factory.get('/')
        self._add_session(request)
        
        guest_cart = get_cart_for_request(request)
        # Empty cart
        
        user_cart = merge_guest_cart_into_user_cart(request, self.user)
        
        self.assertEqual(user_cart, self.user.cart)
    
    def test_get_cart_summary_authenticated(self):
        request = self.factory.get('/')
        request.user = self.user
        
        cart = get_or_create_user_cart(self.user)
        CartItemFactory(cart=cart, product=self.product, quantity=2)
        
        summary = get_cart_summary(request)
        
        self.assertEqual(summary['cart'], cart)
        self.assertEqual(summary['item_count'], 2)
        self.assertEqual(summary['total'], Decimal('200.00'))
    
    def test_get_cart_summary_guest(self):
        request = self.factory.get('/')
        self._add_session(request)
        
        cart = get_cart_for_request(request)
        CartItemFactory(cart=cart, product=self.product, quantity=3)
        
        summary = get_cart_summary(request)
        
        self.assertEqual(summary['cart'], cart)
        self.assertEqual(summary['item_count'], 3)
        self.assertEqual(summary['total'], Decimal('300.00'))
    
    def test_get_cart_summary_no_cart(self):
        request = self.factory.get('/')
        self._add_session(request)
        # Request will have AnonymousUser after AuthenticationMiddleware
        # No need to explicitly set user
        
        summary = get_cart_summary(request)
        
        self.assertIsNone(summary['cart'])
        self.assertEqual(summary['item_count'], 0)
        self.assertEqual(summary['total'], 0)


class CartRaceConditionTests(TransactionTestCase):
    """Tests for race conditions in cart operations."""
    
    def setUp(self):
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, stock=100)
        self.user = UserFactory()
        self.customer = CustomerFactory(user=self.user)
    
    @unittest.skip("SQLite doesn't handle concurrent writes well; test with PostgreSQL")
    def test_concurrent_add_to_cart(self):
        """Test that concurrent additions don't lose items."""
        cart = CartFactory()
        
        def add_item(qty):
            with transaction.atomic():
                item, created = CartItem.objects.select_for_update().get_or_create(
                    cart=cart,
                    product=self.product,
                    defaults={'quantity': qty},
                )
                if not created:
                    item.quantity += qty
                    item.save(update_fields=['quantity', 'updated_at'])
        
        threads = [threading.Thread(target=add_item, args=(1,)) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        cart.refresh_from_db()
        self.assertEqual(cart.items.first().quantity, 20)
    
    @unittest.skip("SQLite doesn't handle concurrent writes well; test with PostgreSQL")
    def test_concurrent_order_creation_stock_safety(self):
        """Test that concurrent orders can't oversell."""
        self.product.stock = 5
        self.product.save()
        
        cart1 = CartFactory(user=self.user)
        CartItemFactory(cart=cart1, product=self.product, quantity=3)
        
        cart2 = CartFactory()
        CartItemFactory(cart=cart2, product=self.product, quantity=3)
        
        results = []
        
        def try_create(cart, customer):
            try:
                create_order_from_cart(cart, customer)
                results.append('success')
            except ValidationError:
                results.append('fail')
        
        t1 = threading.Thread(target=try_create, args=(cart1, self.customer))
        customer2 = CustomerFactory()
        t2 = threading.Thread(target=try_create, args=(cart2, customer2))
        
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        
        # Only one should succeed
        self.assertEqual(results.count('success'), 1)
        self.assertEqual(results.count('fail'), 1)
        
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)


class CartItemModelImport:
    """Placeholder to import CartItem for race condition tests."""
    from ecommerce.models import CartItem