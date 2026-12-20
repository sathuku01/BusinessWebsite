"""
Tests for decorators and permission classes.
"""
from decimal import Decimal
from django.test import TestCase, RequestFactory, override_settings
from django.urls import reverse
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    CustomerFactory, ProductFactory,
    create_user_with_role,
)
from ecommerce.decorators import manager_required, admin_required, store_manager_required
from ecommerce.permissions import IsManagerOrAdmin, IsAdmin, IsStoreManager


class ManagerRequiredDecoratorTests(TestCase):
    """Tests for @manager_required decorator."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.admin = create_user_with_role('admin')
        self.customer = create_user_with_role('customer')
    
    def _add_session_and_messages(self, request):
        """Add session and messages to request."""
        middleware = SessionMiddleware(lambda req: None)
        middleware.process_request(request)
        request.session.save()
        
        # Add messages framework
        request._messages = FallbackStorage(request)
    
    def test_allows_manager(self):
        @manager_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        request.user = self.manager
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 200)
    
    def test_allows_admin(self):
        @manager_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        request.user = self.admin
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 200)
    
    def test_redirects_customer(self):
        @manager_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        request.user = self.customer
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 302)
        # Redirects to dashboard (may have /api/ prefix in test env)
        self.assertIn('/dashboard/', response.url)
        # Should preserve next parameter
        self.assertIn('next=/test/', response.url)
    
    def test_redirects_anonymous(self):
        @manager_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        # Use AnonymousUser for unauthenticated requests
        from django.contrib.auth.models import AnonymousUser
        request.user = AnonymousUser()
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 302)
        # Login URL may have /api/ prefix in test env
        self.assertIn('/login', response.url)
    
    def test_redirects_inactive_staff(self):
        @manager_required
        def view(request):
            return HttpResponse('OK')
        
        user = create_user_with_role('manager', store=self.store)
        user.staff_profile.is_active = False
        user.staff_profile.save()
        
        request = self.factory.get('/test/')
        request.user = user
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 302)
        # Redirects to dashboard (may have /api/ prefix in test env)
        self.assertIn('/dashboard/', response.url)
        # Should preserve next parameter
        self.assertIn('next=/test/', response.url)
    
    def test_preserves_next_parameter(self):
        @manager_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/?next=/admin-dashboard/')
        request.user = self.customer
        self._add_session_and_messages(request)
        
        response = view(request)
        # Check that next parameter is preserved in redirect
        self.assertIn('next=', response.url)
    
    def test_allows_superuser_without_staff_profile(self):
        @manager_required
        def view(request):
            return HttpResponse('OK')
        
        superuser = UserFactory(is_superuser=True, is_staff=True)
        request = self.factory.get('/test/')
        request.user = superuser
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 200)


class AdminRequiredDecoratorTests(TestCase):
    """Tests for @admin_required decorator."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store = StoreFactory()
        self.admin = create_user_with_role('admin')
        self.manager = create_user_with_role('manager', store=self.store)
        self.customer = create_user_with_role('customer')
    
    def _add_session_and_messages(self, request):
        middleware = SessionMiddleware(lambda req: None)
        middleware.process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
    
    def test_allows_admin(self):
        @admin_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        request.user = self.admin
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 200)
    
    def test_redirects_manager(self):
        @admin_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        request.user = self.manager
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 302)
    
    def test_redirects_customer(self):
        @admin_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        request.user = self.customer
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 302)
    
    def test_allows_superuser_without_staff_profile(self):
        @admin_required
        def view(request):
            return HttpResponse('OK')
        
        superuser = UserFactory(is_superuser=True, is_staff=True)
        request = self.factory.get('/test/')
        request.user = superuser
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 200)


class StoreManagerRequiredDecoratorTests(TestCase):
    """Tests for @store_manager_required decorator."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store1 = StoreFactory(code='STORE1')
        self.store2 = StoreFactory(code='STORE2')
        self.admin = create_user_with_role('admin')
        self.manager1 = create_user_with_role('manager', store=self.store1)
        self.manager2 = create_user_with_role('manager', store=self.store2)
    
    def _add_session_and_messages(self, request):
        middleware = SessionMiddleware(lambda req: None)
        middleware.process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
    
    def test_allows_admin_for_any_store(self):
        @store_manager_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        request.user = self.admin
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 200)
    
    def test_allows_manager_for_own_store(self):
        @store_manager_required
        def view(request):
            return HttpResponse('OK')
        
        request = self.factory.get('/test/')
        request.user = self.manager1
        self._add_session_and_messages(request)
        
        response = view(request)
        self.assertEqual(response.status_code, 200)
    
    def test_denies_manager_for_other_store(self):
        """Manager should be denied access to objects from other stores."""
        @store_manager_required
        def view(request):
            return HttpResponse('OK')
        
        # Create a product in store2
        product = ProductFactory(store=self.store2)
        
        request = self.factory.get(f'/test/?pk={product.pk}')
        request.user = self.manager1  # Manager from store1 trying to access store2's product
        self._add_session_and_messages(request)
        
        response = view(request)
        # Should be denied and redirected
        self.assertEqual(response.status_code, 302)
        self.assertIn('/dashboard/', response.url)


class IsManagerOrAdminPermissionTests(TestCase):
    """Tests for IsManagerOrAdmin DRF permission class."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store = StoreFactory()
        self.admin = create_user_with_role('admin')
        self.manager = create_user_with_role('manager', store=self.store)
        self.customer = create_user_with_role('customer')
    
    def test_allows_manager(self):
        permission = IsManagerOrAdmin()
        request = self.factory.get('/api/test/')
        request.user = self.manager
        
        self.assertTrue(permission.has_permission(request, None))
    
    def test_allows_admin(self):
        permission = IsManagerOrAdmin()
        request = self.factory.get('/api/test/')
        request.user = self.admin
        
        self.assertTrue(permission.has_permission(request, None))
    
    def test_denies_customer(self):
        permission = IsManagerOrAdmin()
        request = self.factory.get('/api/test/')
        request.user = self.customer
        
        self.assertFalse(permission.has_permission(request, None))
    
    def test_denies_anonymous(self):
        permission = IsManagerOrAdmin()
        request = self.factory.get('/api/test/')
        from django.contrib.auth.models import AnonymousUser
        request.user = AnonymousUser()
        
        self.assertFalse(permission.has_permission(request, None))
    
    def test_denies_user_without_staff_profile(self):
        permission = IsManagerOrAdmin()
        request = self.factory.get('/api/test/')
        request.user = UserFactory()
        
        self.assertFalse(permission.has_permission(request, None))
    
    def test_allows_superuser_without_staff_profile(self):
        permission = IsManagerOrAdmin()
        request = self.factory.get('/api/test/')
        request.user = UserFactory(is_superuser=True, is_staff=True)
        
        self.assertTrue(permission.has_permission(request, None))


class IsAdminPermissionTests(TestCase):
    """Tests for IsAdmin DRF permission class."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store = StoreFactory()
        self.admin = create_user_with_role('admin')
        self.manager = create_user_with_role('manager', store=self.store)
    
    def test_allows_admin(self):
        permission = IsAdmin()
        request = self.factory.get('/api/test/')
        request.user = self.admin
        
        self.assertTrue(permission.has_permission(request, None))
    
    def test_denies_manager(self):
        permission = IsAdmin()
        request = self.factory.get('/api/test/')
        request.user = self.manager
        
        self.assertFalse(permission.has_permission(request, None))
    
    def test_allows_superuser_without_staff_profile(self):
        permission = IsAdmin()
        request = self.factory.get('/api/test/')
        request.user = UserFactory(is_superuser=True, is_staff=True)
        
        self.assertTrue(permission.has_permission(request, None))


class IsStoreManagerPermissionTests(TestCase):
    """Tests for IsStoreManager DRF permission class (object-level)."""
    
    def setUp(self):
        self.factory = RequestFactory()
        self.store1 = StoreFactory(code='STORE1')
        self.store2 = StoreFactory(code='STORE2')
        self.admin = create_user_with_role('admin')
        self.manager1 = create_user_with_role('manager', store=self.store1)
        self.manager2 = create_user_with_role('manager', store=self.store2)
        
        self.product1 = ProductFactory(store=self.store1)
        self.product2 = ProductFactory(store=self.store2)
    
    def test_allows_admin_for_any_object(self):
        permission = IsStoreManager()
        request = self.factory.get('/api/test/')
        request.user = self.admin
        
        self.assertTrue(permission.has_object_permission(request, None, self.product1))
        self.assertTrue(permission.has_object_permission(request, None, self.product2))
    
    def test_allows_manager_for_own_store_object(self):
        permission = IsStoreManager()
        request = self.factory.get('/api/test/')
        request.user = self.manager1
        
        self.assertTrue(permission.has_object_permission(request, None, self.product1))
    
    def test_denies_manager_for_other_store_object(self):
        permission = IsStoreManager()
        request = self.factory.get('/api/test/')
        request.user = self.manager1
        
        self.assertFalse(permission.has_object_permission(request, None, self.product2))
    
    def test_denies_for_object_without_store(self):
        permission = IsStoreManager()
        request = self.factory.get('/api/test/')
        request.user = self.manager1
        
        # Create object without store attribute
        class NoStoreObj:
            pass
        
        obj = NoStoreObj()
        self.assertFalse(permission.has_object_permission(request, None, obj))


from django.http import HttpResponse