"""
Tests for context processors.
"""
from django.test import TestCase, RequestFactory
from django.contrib.sessions.middleware import SessionMiddleware
from django.contrib.auth.middleware import AuthenticationMiddleware

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    CustomerFactory, ProductFactory, CartFactory, CartItemFactory,
)
from ecommerce.context_processors import cart_summary, staff_context


class CartSummaryContextProcessorTests(TestCase):
    """Tests for cart_summary context processor."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, price=Decimal('100.00'))
    
    def _add_middleware(self, request):
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        AuthenticationMiddleware(lambda req: None).process_request(request)
    
    def test_authenticated_user_with_cart(self):
        customer = CustomerFactory()
        user = customer.user
        
        cart = CartFactory(user=user)
        CartItemFactory(cart=cart, product=self.product, quantity=2)
        
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = user
        
        context = cart_summary(request)
        
        self.assertIn('cart_summary', context)
        summary = context['cart_summary']
        self.assertEqual(summary['cart'], cart)
        self.assertEqual(summary['item_count'], 2)
        self.assertEqual(summary['total'], Decimal('200.00'))
    
    def test_guest_user_with_cart(self):
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = UserFactory()
        request.user.is_authenticated = False
        
        cart = CartFactory(session_key=request.session.session_key)
        request.session['bizstore_guest_cart'] = cart.session_key
        CartItemFactory(cart=cart, product=self.product, quantity=3)
        
        context = cart_summary(request)
        
        summary = context['cart_summary']
        self.assertEqual(summary['cart'], cart)
        self.assertEqual(summary['item_count'], 3)
        self.assertEqual(summary['total'], Decimal('300.00'))
    
    def test_no_cart(self):
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = UserFactory()
        request.user.is_authenticated = False
        
        context = cart_summary(request)
        
        summary = context['cart_summary']
        self.assertIsNone(summary['cart'])
        self.assertEqual(summary['item_count'], 0)
        self.assertEqual(summary['total'], 0)


class StaffContextProcessorTests(TestCase):
    """Tests for staff_context context processor."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store = StoreFactory()
    
    def _add_middleware(self, request):
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        AuthenticationMiddleware(lambda req: None).process_request(request)
    
    def test_anonymous_user(self):
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = UserFactory()
        request.user.is_authenticated = False
        
        context = staff_context(request)
        
        self.assertFalse(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertIsNone(context['user_store'])
    
    def test_customer_user(self):
        customer = CustomerFactory()
        user = customer.user
        
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = user
        
        context = staff_context(request)
        
        self.assertFalse(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertIsNone(context['user_store'])
    
    def test_manager_user(self):
        manager = UserFactory()
        StaffProfileFactory(user=manager, role='manager', store=self.store, is_active=True)
        
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = manager
        
        context = staff_context(request)
        
        self.assertTrue(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertEqual(context['user_store'], self.store)
    
    def test_admin_user(self):
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin', store=None, is_active=True)
        
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = admin
        
        context = staff_context(request)
        
        self.assertTrue(context['is_manager'])  # Admin is also manager
        self.assertTrue(context['is_admin'])
        self.assertIsNone(context['user_store'])
    
    def test_inactive_staff_profile(self):
        manager = UserFactory()
        StaffProfileFactory(user=manager, role='manager', store=self.store, is_active=False)
        
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = manager
        
        context = staff_context(request)
        
        self.assertFalse(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertIsNone(context['user_store'])
    
    def test_user_without_staff_profile(self):
        user = UserFactory()
        
        request = self.factory.get('/')
        self._add_middleware(request)
        request.user = user
        
        context = staff_context(request)
        
        self.assertFalse(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertIsNone(context['user_store'])


from decimal import Decimal