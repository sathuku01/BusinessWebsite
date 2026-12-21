"""
Signal handler tests.
Tests all post_save, pre_save, and post_delete signal receivers.
"""
from decimal import Decimal
from django.test import TestCase
from django.db import transaction
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    CustomerFactory, ProductFactory, OrderFactory,
    OrderItemFactory, PaymentFactory, DebtFactory,
    ProductImageFactory,
    create_user_with_role,
)
from ecommerce.models import Cart, Customer, Debt, Order, OrderItem, Payment, ProductImage
from ecommerce.signals import (
    set_price_from_product,
    update_debt_after_payment,
    create_debt_for_order,
    update_debt_after_orderitem,
    create_customer,
    merge_guest_cart_on_login,
    delete_product_image_file,
)
from ecommerce.cart import merge_guest_cart_into_user_cart, get_cart_for_request

User = get_user_model()


class OrderItemSignalTests(TestCase):
    """Tests for OrderItem pre_save signal."""
    
    def test_set_price_from_product_on_create(self):
        product = ProductFactory(price=Decimal('150.00'))
        order = OrderFactory()
        
        item = OrderItem(order=order, product=product, quantity=1)
        item.save()
        
        self.assertEqual(item.price, Decimal('150.00'))
    
    def test_set_price_from_product_on_update(self):
        product = ProductFactory(price=Decimal('100.00'))
        order = OrderFactory()
        item = OrderItemFactory(order=order, product=product, quantity=1, price=Decimal('100.00'))
        
        # Change product price
        product.price = Decimal('200.00')
        product.save()
        
        # Re-save item (simulating update)
        item.save()
        
        self.assertEqual(item.price, Decimal('200.00'))


class PaymentSignalTests(TestCase):
    """Tests for Payment post_save signal."""
    
    def test_update_debt_after_payment_created(self):
        """Full payment reduces debt to zero."""
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        # Debt created by Order signal
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        
        # Create full payment - status will be set to 'completed' by model save()
        PaymentFactory(order=order, amount=Decimal('200.00'))
        
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))
        self.assertTrue(debt.is_paid)
    
    def test_update_debt_after_partial_payment(self):
        """Partial payment becomes 'pending' and does NOT reduce debt."""
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        
        # Partial payment - model will set status to 'pending'
        PaymentFactory(order=order, amount=Decimal('50.00'))
        
        debt.refresh_from_db()
        # Debt unchanged because payment is pending
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.status, 'pending')
    
    def test_multiple_payments_update_debt(self):
        """Multiple payments - only completed payments reduce debt.
        
        After the fix: when total payments >= order total, ALL pending payments
        are marked 'completed' and debt is fully reduced.
        """
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        
        # First payment: 50 (pending)
        PaymentFactory(order=order, amount=Decimal('50.00'))
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        
        # Second payment: 100 (total 150, still pending)
        PaymentFactory(order=order, amount=Decimal('100.00'))
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        
        # Third payment: 50 (total 200, now completed - ALL payments marked completed)
        PaymentFactory(order=order, amount=Decimal('50.00'))
        debt.refresh_from_db()
        # FIXED: All payments now completed, debt fully reduced
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))
        self.assertTrue(debt.is_paid)
        
        # All payments should now be 'completed'
        completed_payments = Payment.objects.filter(order=order, status='completed')
        self.assertEqual(completed_payments.count(), 3)
        total_completed = sum(p.amount for p in completed_payments)
        self.assertEqual(total_completed, Decimal('200.00'))


        # All payments should now be 'completed'
        completed_payments = Payment.objects.filter(order=order, status='completed')
        self.assertEqual(completed_payments.count(), 3)
        total_completed = sum(p.amount for p in completed_payments)
        self.assertEqual(total_completed, Decimal('200.00'))

    def test_update_debt_after_completed_payment_deleted(self):
        """Deleting a completed payment restores the debt via post_delete."""
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))

        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))

        payment = PaymentFactory(order=order, amount=Decimal('200.00'))
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))
        self.assertTrue(debt.is_paid)

        payment.delete()

        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        self.assertFalse(debt.is_paid)
        self.assertIsNone(debt.paid_at)

    def test_update_debt_after_partial_completed_payment_deleted(self):
        """Deleting one of several completed payments recalculates the balance."""
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))

        first = PaymentFactory(order=order, amount=Decimal('120.00'), status='completed')
        second = PaymentFactory(order=order, amount=Decimal('80.00'), status='completed')

        debt = Debt.objects.get(order=order)
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))

        first.delete()

        debt.refresh_from_db()
        # Only the second payment (80) remains completed: 200 - 80 = 120.
        self.assertEqual(debt.outstanding_balance, Decimal('120.00'))
        self.assertFalse(debt.is_paid)

        second.delete()

        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        self.assertFalse(debt.is_paid)

    def test_order_deletion_cascades_without_debt_orphans(self):
        """Deleting an order (cascading payments) leaves no recreated debts."""
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        PaymentFactory(order=order, amount=Decimal('200.00'))

        order.delete()

        self.assertEqual(Debt.objects.filter(order_id=order.id).count(), 0)


class OrderSignalTests(TestCase):
    """Tests for Order post_save signal."""
    
    def test_create_debt_for_new_order(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.customer, customer)
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        self.assertFalse(debt.is_paid)
        self.assertIsNone(debt.paid_at)
    
    def test_no_debt_for_existing_order_update(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        # Update order status
        order.status = 'shipped'
        order.save()
        
        # Should still have only one debt
        self.assertEqual(Debt.objects.filter(order=order).count(), 1)
    
    def test_debt_created_even_without_items(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer, status='pending')
        # No items
        
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))


class OrderItemPostSaveSignalTests(TestCase):
    """Tests for OrderItem post_save signal."""
    
    def test_update_debt_after_orderitem_added(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        
        # Create first item
        product1 = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product1, quantity=1, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('100.00'))
        
        # Add second item
        product2 = ProductFactory(price=Decimal('50.00'))
        OrderItemFactory(order=order, product=product2, quantity=2, price=Decimal('50.00'))
        
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
    
    def test_update_debt_after_orderitem_updated(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        item = OrderItemFactory(order=order, product=product, quantity=1, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('100.00'))
        
        # Update quantity
        item.quantity = 3
        item.save()
        
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('300.00'))
    
    def test_update_debt_after_orderitem_deleted(self):
        """Deleting OrderItem updates debt via post_delete signal."""
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        
        # Delete item
        order.items.first().delete()
        
        debt.refresh_from_db()
        # Debt IS updated because of post_delete signal
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))


class UserSignalTests(TestCase):
    """Tests for User post_save signal."""
    
    def test_create_customer_on_user_creation(self):
        user = UserFactory()
        
        self.assertTrue(Customer.objects.filter(user=user).exists())
        customer = Customer.objects.get(user=user)
        self.assertEqual(customer.user, user)
    
    def test_no_duplicate_customer_on_user_update(self):
        user = UserFactory()
        customer = Customer.objects.get(user=user)
        original_pk = customer.pk
        
        user.first_name = 'Updated'
        user.save()
        
        customer.refresh_from_db()
        self.assertEqual(customer.pk, original_pk)
        self.assertEqual(Customer.objects.filter(user=user).count(), 1)


class CartMergeSignalTests(TestCase):
    """Tests for user_logged_in signal (cart merge)."""
    
    def _make_request(self):
        """Create a request with session and auth middleware."""
        from django.test import RequestFactory
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.contrib.auth.middleware import AuthenticationMiddleware
        
        factory = RequestFactory()
        request = factory.get('/')
        SessionMiddleware(lambda req: None).process_request(request)
        AuthenticationMiddleware(lambda req: None).process_request(request)
        request.session.save()
        return request
    
    def test_merge_guest_cart_on_login(self):
        user = UserFactory()
        request = self._make_request()
        # DON'T set request.user yet - create guest cart first
        
        # Create guest cart with items (user is anonymous at this point)
        guest_cart = get_cart_for_request(request)
        product = ProductFactory(stock=10)
        from ecommerce.cart import add_item_to_cart
        add_item_to_cart(guest_cart, product, 3)
        
        # Verify guest cart has items
        self.assertEqual(guest_cart.items.count(), 1)
        self.assertEqual(guest_cart.items.first().quantity, 3)
        guest_cart_pk = guest_cart.pk
        guest_session_key = request.session.get('bizstore_guest_cart')
        
        # NOW set the authenticated user
        request.user = user
        
        # Trigger login signal
        user_logged_in.send(sender=User, request=request, user=user)
        
        # Guest cart should be deleted
        self.assertFalse(Cart.objects.filter(pk=guest_cart_pk).exists())
        
        # User cart should have the items
        from ecommerce.cart import get_or_create_user_cart
        user_cart = get_or_create_user_cart(user)
        self.assertEqual(user_cart.items.count(), 1)
        self.assertEqual(user_cart.items.first().quantity, 3)
        
        # Session key should be cleared
        self.assertNotIn('bizstore_guest_cart', request.session)
    
    def test_merge_when_user_already_has_cart(self):
        user = UserFactory()
        from ecommerce.cart import get_or_create_user_cart, add_item_to_cart
        user_cart = get_or_create_user_cart(user)
        product = ProductFactory(stock=10)
        add_item_to_cart(user_cart, product, 2)
        
        request = self._make_request()
        request.user = user
        
        guest_cart = get_cart_for_request(request)
        add_item_to_cart(guest_cart, product, 3)
        
        user_logged_in.send(sender=User, request=request, user=user)
        
        # Quantities should be combined
        user_cart.refresh_from_db()
        self.assertEqual(user_cart.items.first().quantity, 5)
    
    def test_merge_skips_deleted_product(self):
        user = UserFactory()
        request = self._make_request()
        request.user = user
        
        guest_cart = get_cart_for_request(request)
        product = ProductFactory(stock=10)
        from ecommerce.cart import add_item_to_cart
        add_item_to_cart(guest_cart, product, 1)
        
        # Delete the product
        product.delete()
        
        # Should not crash
        user_logged_in.send(sender=User, request=request, user=user)
        
        from ecommerce.cart import get_or_create_user_cart
        user_cart = get_or_create_user_cart(user)
        self.assertEqual(user_cart.items.count(), 0)


class ProductImageSignalTests(TestCase):
    """Tests for ProductImage post_delete signal."""
    
    def test_delete_product_image_file_called(self):
        """Test that destroy_cloudinary_asset is called on delete."""
        from unittest.mock import patch
        
        product = ProductFactory()
        image = ProductImageFactory(product=product)
        
        with patch('ecommerce.signals.destroy_cloudinary_asset') as mock_destroy:
            image.delete()
            mock_destroy.assert_called_once_with(image.image)
    
    def test_queryset_delete_triggers_signal(self):
        """Test that bulk delete also triggers cleanup."""
        from unittest.mock import patch
        
        product = ProductFactory()
        ProductImageFactory(product=product)
        ProductImageFactory(product=product)
        
        with patch('ecommerce.signals.destroy_cloudinary_asset') as mock_destroy:
            ProductImage.objects.filter(product=product).delete()
            self.assertEqual(mock_destroy.call_count, 2)