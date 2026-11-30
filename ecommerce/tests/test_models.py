"""
Model validation, constraint, and method tests.
Tests model clean(), save(), properties, and business logic.
"""
from decimal import Decimal
from django.test import TestCase, TransactionTestCase
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.db.models import ProtectedError
import unittest
import threading

from ecommerce.models import Store, Debt, Customer, StaffProfile, ProductImage, OrderItem, Payment
from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    CategoryFactory, BrandFactory, CustomerFactory,
    ProductFactory, OrderFactory, OrderItemFactory,
    PaymentFactory, DebtFactory, StockAdjustmentFactory,
    SupplierFactory, ConsignmentFactory, ConsignmentItemFactory,
    ExpenseCategoryFactory, ExpenseFactory,
    EmailVerificationTokenFactory, PasswordResetTokenFactory,
    CartFactory, CartItemFactory, ProductImageFactory,
    create_user_with_role,
)
from ecommerce.models import ConsignmentItem


class UserModelTests(TestCase):
    """Tests for custom User model."""
    
    def test_email_normalized_on_save(self):
        user = UserFactory(email='TEST@EXAMPLE.COM')
        self.assertEqual(user.email, 'test@example.com')
    
    def test_email_unique_case_insensitive(self):
        UserFactory(email='test@example.com')
        with self.assertRaises(IntegrityError):
            UserFactory(email='TEST@EXAMPLE.COM')
    
    def test_str_returns_username(self):
        user = UserFactory(username='john')
        self.assertEqual(str(user), 'john')


class StoreModelTests(TestCase):
    """Tests for Store model."""
    
    def test_str_returns_name(self):
        store = StoreFactory(name='Main Store')
        self.assertEqual(str(store), 'Main Store')
    
    def test_code_unique(self):
        StoreFactory(code='MAIN')
        # Use model directly to test unique constraint (factory has get_or_create)
        with self.assertRaises(IntegrityError):
            Store.objects.create(code='MAIN', name='Another Store')
    
    def test_default_ordering_by_name(self):
        StoreFactory(name='Z Store', code='Z')
        StoreFactory(name='A Store', code='A')
        stores = list(Store.objects.exclude(code='DEFAULT').order_by('name'))
        self.assertEqual(stores[0].name, 'A Store')
        self.assertEqual(stores[1].name, 'Z Store')


class StaffProfileModelTests(TestCase):
    """Tests for StaffProfile model."""
    
    def test_manager_requires_store(self):
        user = UserFactory()
        profile = StaffProfileFactory.build(user=user, role='manager', store=None)
        with self.assertRaises(ValidationError):
            profile.clean()
    
    def test_admin_can_have_no_store(self):
        user = UserFactory()
        profile = StaffProfileFactory(user=user, role='admin', store=None)
        # Should not raise
        profile.clean()
    
    def test_is_manager_property(self):
        profile = StaffProfileFactory(role='manager')
        self.assertTrue(profile.is_manager)
        self.assertFalse(profile.is_admin)
    
    def test_is_admin_property(self):
        profile = StaffProfileFactory(role='admin')
        self.assertTrue(profile.is_admin)
        self.assertFalse(profile.is_manager)
    
    def test_str_returns_username_and_role(self):
        profile = StaffProfileFactory(user__username='john', role='manager')
        self.assertEqual(str(profile), 'john - Store Manager')


class CategoryBrandModelTests(TestCase):
    """Tests for Category and Brand slug generation."""
    
    def test_category_slug_auto_generated(self):
        cat = CategoryFactory(name='Test Category')
        self.assertEqual(cat.slug, 'test-category')
    
    def test_category_slug_uniqueness(self):
        CategoryFactory(name='Test')
        # Create another category with different name but same slug base
        from ecommerce.models import Category
        cat2 = Category.objects.create(name='Test ')  # trailing space -> same slug
        self.assertEqual(cat2.slug, 'test-1')
    
    def test_brand_slug_auto_generated(self):
        brand = BrandFactory(name='Test Brand')
        self.assertEqual(brand.slug, 'test-brand')
    
    def test_brand_slug_uniqueness(self):
        BrandFactory(name='Test')
        # Create another brand with different name but same slug base
        from ecommerce.models import Brand
        brand2 = Brand.objects.create(name='Test ')  # trailing space -> same slug
        self.assertEqual(brand2.slug, 'test-1')
        self.assertEqual(brand2.slug, 'test-1')


class ProductModelTests(TestCase):
    """Tests for Product model."""
    
    def test_store_auto_assigned_on_save(self):
        product = ProductFactory(store=None)
        self.assertIsNotNone(product.store)
        self.assertEqual(product.store.code, 'DEFAULT')
    
    def test_store_not_overridden_if_provided(self):
        store = StoreFactory(code='CUSTOM')
        product = ProductFactory(store=store)
        self.assertEqual(product.store, store)
    
    def test_str_returns_name(self):
        product = ProductFactory(name='Test Product')
        self.assertEqual(str(product), 'Test Product')


class CartModelTests(TestCase):
    """Tests for Cart model."""
    
    def test_item_count_property(self):
        cart = CartFactory()
        CartItemFactory(cart=cart, quantity=2)
        CartItemFactory(cart=cart, quantity=3)
        self.assertEqual(cart.item_count, 5)
    
    def test_subtotal_property(self):
        cart = CartFactory()
        product = ProductFactory(price=Decimal('100.00'))
        CartItemFactory(cart=cart, product=product, quantity=2)
        self.assertEqual(cart.subtotal, Decimal('200.00'))
    
    def test_total_property(self):
        cart = CartFactory()
        product = ProductFactory(price=Decimal('100.00'))
        CartItemFactory(cart=cart, product=product, quantity=2)
        self.assertEqual(cart.total, Decimal('200.00'))
    
    def test_str_user_cart(self):
        user = UserFactory()
        cart = CartFactory(user=user)
        self.assertEqual(str(cart), f'Cart for {user.username}')
    
    def test_str_guest_cart(self):
        cart = CartFactory(session_key='abc123')
        self.assertEqual(str(cart), 'Guest cart abc123')


class CartItemModelTests(TestCase):
    """Tests for CartItem model."""
    
    def test_subtotal_property(self):
        product = ProductFactory(price=Decimal('50.00'))
        item = CartItemFactory(product=product, quantity=3)
        self.assertEqual(item.subtotal, Decimal('150.00'))
    
    def test_unique_cart_product_constraint(self):
        cart = CartFactory()
        product = ProductFactory()
        CartItemFactory(cart=cart, product=product)
        with self.assertRaises(IntegrityError):
            CartItemFactory(cart=cart, product=product)


class OrderModelTests(TestCase):
    """Tests for Order model."""
    
    def test_store_inferred_from_items_on_save(self):
        store = StoreFactory()
        product = ProductFactory(store=store)
        customer = CustomerFactory()
        # Create order without saving (build), then add item, then save
        order = OrderFactory.build(customer=customer, store=None)
        order.save()  # First save to get pk
        OrderItemFactory(order=order, product=product)
        order.save()  # Second save should infer store from items
        self.assertEqual(order.store, store)
    
    def test_store_fallback_to_default(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer, store=None)
        # No items, should get default store
        order.save()
        self.assertEqual(order.store.code, 'DEFAULT')
    
    def test_get_total_amount(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        self.assertEqual(order.get_total_amount(), Decimal('200.00'))
    
    def test_get_total_paid(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=1, price=Decimal('100.00'))
        PaymentFactory(order=order, amount=Decimal('50.00'), status='completed')
        PaymentFactory(order=order, amount=Decimal('30.00'), status='pending')  # also counted (pending is included)
        self.assertEqual(order.get_total_paid(), Decimal('80.00'))
    
    def test_get_outstanding_balance(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        PaymentFactory(order=order, amount=Decimal('50.00'), status='completed')
        self.assertEqual(order.get_outstanding_balance(), Decimal('150.00'))
    
    def test_status_choices_constraint(self):
        order = OrderFactory()
        order.status = 'invalid'
        with self.assertRaises(ValidationError):
            order.full_clean()


class OrderItemModelTests(TestCase):
    """Tests for OrderItem model."""
    
    def test_clean_prevents_overselling(self):
        product = ProductFactory(stock=5)
        order = OrderFactory()
        item = OrderItemFactory.build(order=order, product=product, quantity=10)
        with self.assertRaises(ValidationError) as cm:
            item.clean()
        self.assertIn('Only 5 items left in stock', str(cm.exception))
    
    def test_clean_allows_within_stock(self):
        product = ProductFactory(stock=10)
        order = OrderFactory()
        item = OrderItemFactory.build(order=order, product=product, quantity=5)
        # Should not raise
        item.clean()
    
    def test_clean_includes_old_quantity_when_updating(self):
        product = ProductFactory(stock=5)
        order = OrderFactory()
        # Create item with quantity 3 (stock becomes 2)
        item = OrderItemFactory(order=order, product=product, quantity=3)
        product.refresh_from_db()
        self.assertEqual(product.stock, 2)
        
        # Try to update to 10 (would need 7 more, but only 2 available)
        item.quantity = 10
        with self.assertRaises(ValidationError):
            item.clean()
    
    def test_save_atomic_stock_deduction(self):
        """Test that stock is deducted atomically on save."""
        product = ProductFactory(stock=10)
        order = OrderFactory()
        
        item = OrderItemFactory(order=order, product=product, quantity=3)
        product.refresh_from_db()
        self.assertEqual(product.stock, 7)
    
    def test_delete_restores_stock(self):
        """Test that stock is restored on delete."""
        product = ProductFactory(stock=10)
        order = OrderFactory()
        item = OrderItemFactory(order=order, product=product, quantity=3)
        product.refresh_from_db()
        self.assertEqual(product.stock, 7)
        
        item.delete()
        product.refresh_from_db()
        self.assertEqual(product.stock, 10)
    
    def test_unique_order_product_constraint(self):
        order = OrderFactory()
        product = ProductFactory()
        OrderItemFactory(order=order, product=product)
        with self.assertRaises(IntegrityError):
            OrderItemFactory(order=order, product=product)


class PaymentModelTests(TestCase):
    """Tests for Payment model."""
    
    def test_clean_prevents_exceeding_order_total(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        # Total = 200
        
        PaymentFactory(order=order, amount=Decimal('150.00'), status='completed')
        
        # Order must be saved for clean() to access order.payments
        payment = PaymentFactory.build(order=order, amount=Decimal('100.00'), status='completed')
        with self.assertRaises(ValidationError) as cm:
            payment.clean()
        self.assertIn('exceeds order total', str(cm.exception))
    
    def test_clean_allows_exact_total(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        payment = PaymentFactory.build(order=order, amount=Decimal('200.00'), status='completed')
        payment.clean()  # Should not raise
    
    def test_save_sets_status_completed_when_fully_paid(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        payment = PaymentFactory(order=order, amount=Decimal('200.00'), status='pending')
        self.assertEqual(payment.status, 'completed')
    
    def test_save_sets_status_pending_when_partial(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        payment = PaymentFactory(order=order, amount=Decimal('50.00'), status='pending')
        self.assertEqual(payment.status, 'pending')
    
    def test_payment_method_choices_constraint(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=1, price=Decimal('100.00'))
        payment = PaymentFactory.build(order=order, payment_method='invalid')
        with self.assertRaises(ValidationError):
            payment.full_clean()
    
    def test_status_choices_constraint(self):
        order = OrderFactory()
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=1, price=Decimal('100.00'))
        payment = PaymentFactory.build(order=order, status='invalid')
        with self.assertRaises(ValidationError):
            payment.full_clean()


class DebtModelTests(TestCase):
    """Tests for Debt model."""
    
    def test_calculate_outstanding_balance(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        # Debt is automatically created by signal when order is created
        debt = Debt.objects.get(order=order)
        # Override the balance for testing
        debt.outstanding_balance = Decimal('200.00')
        debt.save(update_fields=['outstanding_balance'])
        
        # No payments yet
        debt.calculate_outstanding_balance()
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        self.assertFalse(debt.is_paid)
    
    def test_calculate_outstanding_balance_after_payment(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        debt.outstanding_balance = Decimal('200.00')
        debt.save(update_fields=['outstanding_balance'])
        
        PaymentFactory(order=order, amount=Decimal('50.00'), status='completed')
        debt.calculate_outstanding_balance()
        self.assertEqual(debt.outstanding_balance, Decimal('150.00'))
        self.assertFalse(debt.is_paid)
    
    def test_calculate_marks_paid_when_zero(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        product = ProductFactory(price=Decimal('100.00'))
        OrderItemFactory(order=order, product=product, quantity=2, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        debt.outstanding_balance = Decimal('200.00')
        debt.save(update_fields=['outstanding_balance'])
        
        PaymentFactory(order=order, amount=Decimal('200.00'), status='completed')
        debt.calculate_outstanding_balance()
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))
        self.assertTrue(debt.is_paid)
        self.assertIsNotNone(debt.paid_at)
    
    def test_unique_debt_per_order_customer(self):
        customer = CustomerFactory()
        order = OrderFactory(customer=customer)
        # Debt is created by signal
        debt1 = Debt.objects.get(order=order)
        with self.assertRaises(IntegrityError):
            DebtFactory(customer=customer, order=order)
    
    def test_balance_nonnegative_constraint(self):
        debt = DebtFactory.build(outstanding_balance=Decimal('-10.00'))
        with self.assertRaises(ValidationError):
            debt.full_clean()


class StockAdjustmentModelTests(TestCase):
    """Tests for StockAdjustment model."""
    
    def test_str_returns_adjustment_info(self):
        adj = StockAdjustmentFactory(adjustment_type='increase', quantity=20)
        self.assertIn('increase 20', str(adj))
    
    def test_adjustment_type_choices(self):
        adj = StockAdjustmentFactory.build(adjustment_type='invalid')
        with self.assertRaises(ValidationError):
            adj.full_clean()
    
    def test_increase_adjustment_updates_stock(self):
        """Increase adjustments should increase product stock."""
        product = ProductFactory(stock=10)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        StockAdjustmentFactory(
            product=product,
            adjusted_by=admin,
            adjustment_type='increase',
            quantity=20,
            reason='Restock'
        )
        
        product.refresh_from_db()
        self.assertEqual(product.stock, 30)
    
    def test_decrease_adjustment_updates_stock(self):
        """Decrease adjustments should decrease product stock."""
        product = ProductFactory(stock=50)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        StockAdjustmentFactory(
            product=product,
            adjusted_by=admin,
            adjustment_type='decrease',
            quantity=10,
            reason='Damaged'
        )
        
        product.refresh_from_db()
        self.assertEqual(product.stock, 40)
    
    def test_decrease_not_below_zero(self):
        """Stock should not go below zero on decrease."""
        product = ProductFactory(stock=5)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        StockAdjustmentFactory(
            product=product,
            adjusted_by=admin,
            adjustment_type='decrease',
            quantity=10,
            reason='Test'
        )
        
        product.refresh_from_db()
        self.assertEqual(product.stock, 0)


class StockAdjustmentRaceConditionTests(TransactionTestCase):
    """Tests for race conditions in stock adjustments."""
    
    def setUp(self):
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, stock=100)
        self.admin = UserFactory()
        StaffProfileFactory(user=self.admin, role='admin')
    
    @unittest.skip("SQLite doesn't handle concurrent writes well; test with PostgreSQL")
    def test_concurrent_increase_adjustments(self):
        """Test that concurrent increase adjustments don't lose stock."""
        self.product.stock = 10
        self.product.save()
        
        def increase_stock(qty):
            with transaction.atomic():
                adj = StockAdjustment.objects.create(
                    product=self.product,
                    adjusted_by=self.admin,
                    adjustment_type='increase',
                    quantity=qty,
                    reason='Concurrent restock'
                )
        
        threads = [threading.Thread(target=increase_stock, args=(1,)) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 30)
    
    @unittest.skip("SQLite doesn't handle concurrent writes well; test with PostgreSQL")
    def test_concurrent_decrease_adjustments(self):
        """Test that concurrent decrease adjustments don't oversell."""
        self.product.stock = 20
        self.product.save()
        
        def decrease_stock(qty):
            with transaction.atomic():
                adj = StockAdjustment.objects.create(
                    product=self.product,
                    adjusted_by=self.admin,
                    adjustment_type='decrease',
                    quantity=qty,
                    reason='Concurrent sale'
                )
        
        threads = [threading.Thread(target=decrease_stock, args=(1,)) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)
    
    @unittest.skip("SQLite doesn't handle concurrent writes well; test with PostgreSQL")
    def test_concurrent_mixed_adjustments(self):
        """Test that mixed increase/decrease adjustments are atomic."""
        self.product.stock = 50
        self.product.save()
        
        results = []
        
        def adjust_stock(adj_type, qty):
            try:
                with transaction.atomic():
                    StockAdjustment.objects.create(
                        product=self.product,
                        adjusted_by=self.admin,
                        adjustment_type=adj_type,
                        quantity=qty,
                        reason='Concurrent test'
                    )
                results.append('success')
            except Exception:
                results.append('fail')
        
        # 10 increases of 5, 10 decreases of 5
        threads = []
        for _ in range(10):
            threads.append(threading.Thread(target=adjust_stock, args=('increase', 5)))
            threads.append(threading.Thread(target=adjust_stock, args=('decrease', 5)))
        
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        self.product.refresh_from_db()
        # Net change should be 0 (10 * 5 - 10 * 5 = 0)
        self.assertEqual(self.product.stock, 50)
        self.assertEqual(results.count('success'), 20)


class ConsignmentModelTests(TestCase):
    """Tests for Consignment model."""
    
    def test_get_total_quantity(self):
        consignment = ConsignmentFactory()
        ConsignmentItemFactory(consignment=consignment, quantity=10)
        ConsignmentItemFactory(consignment=consignment, quantity=5)
        self.assertEqual(consignment.get_total_quantity(), 15)
    
    def test_get_total_cost(self):
        consignment = ConsignmentFactory()
        # Use units_per_box=0 to use cost_per_unit directly
        ConsignmentItemFactory(consignment=consignment, quantity=2, cost_per_unit=Decimal('50.00'), units_per_box=0)
        ConsignmentItemFactory(consignment=consignment, quantity=3, cost_per_unit=Decimal('30.00'), units_per_box=0)
        # 2*50 + 3*30 = 100 + 90 = 190
        self.assertEqual(consignment.get_total_cost(), Decimal('190.00'))
    
    def test_str_returns_reference(self):
        consignment = ConsignmentFactory(reference_number='CON-001')
        self.assertEqual(str(consignment), 'Consignment CON-001')


class ConsignmentItemModelTests(TestCase):
    """Tests for ConsignmentItem model."""
    
    def test_total_cost_per_unit(self):
        # When units_per_box=0, total_cost uses cost_per_unit directly
        item = ConsignmentItemFactory(quantity=5, cost_per_unit=Decimal('20.00'), units_per_box=0)
        self.assertEqual(item.total_cost, Decimal('100.00'))
    
    def test_total_cost_with_boxes(self):
        item = ConsignmentItemFactory(
            quantity=25,
            units_per_box=10,
            cost_per_box=Decimal('150.00'),
            cost_per_unit=Decimal('20.00')
        )
        # 2 boxes * 150 + 5 units * 20 = 300 + 100 = 400
        self.assertEqual(item.total_cost, Decimal('400.00'))
    
    def test_str_returns_quantity_and_product(self):
        item = ConsignmentItemFactory(quantity=10, product__name='Test Product')
        self.assertEqual(str(item), '10 x Test Product')


class ExpenseModelTests(TestCase):
    """Tests for Expense and ExpenseCategory models."""
    
    def test_expense_category_str(self):
        cat = ExpenseCategoryFactory(name='Rent')
        self.assertEqual(str(cat), 'Rent')
    
    def test_expense_str(self):
        expense = ExpenseFactory(category__name='Rent', amount=Decimal('1000.00'))
        self.assertEqual(str(expense), 'Rent: KSh 1000.00')


class TokenModelTests(TestCase):
    """Tests for EmailVerificationToken and PasswordResetToken."""
    
    def test_email_verification_token_is_valid(self):
        from django.utils import timezone
        from datetime import timedelta
        
        token = EmailVerificationTokenFactory(
            expires_at=timezone.now() + timedelta(hours=1)
        )
        self.assertTrue(token.is_valid())
    
    def test_email_verification_token_expired(self):
        from django.utils import timezone
        from datetime import timedelta
        
        token = EmailVerificationTokenFactory(
            expires_at=timezone.now() - timedelta(hours=1)
        )
        self.assertFalse(token.is_valid())
    
    def test_password_reset_token_is_valid(self):
        from django.utils import timezone
        from datetime import timedelta
        
        token = PasswordResetTokenFactory(
            expires_at=timezone.now() + timedelta(minutes=30)
        )
        self.assertTrue(token.is_valid())
    
    def test_password_reset_token_expired(self):
        from django.utils import timezone
        from datetime import timedelta
        
        token = PasswordResetTokenFactory(
            expires_at=timezone.now() - timedelta(minutes=30)
        )
        self.assertFalse(token.is_valid())


class ModelRelationshipTests(TestCase):
    """Tests for model relationships and cascades."""
    
    def test_user_delete_cascades_to_customer(self):
        user = UserFactory()
        CustomerFactory(user=user)
        user_pk = user.pk
        user.delete()
        self.assertFalse(Customer.objects.filter(user_id=user_pk).exists())
    
    def test_user_delete_cascades_to_staff_profile(self):
        user = UserFactory()
        StaffProfileFactory(user=user)
        user_pk = user.pk
        user.delete()
        self.assertFalse(StaffProfile.objects.filter(user_id=user_pk).exists())
    
    def test_store_delete_protects_products(self):
        store = StoreFactory()
        ProductFactory(store=store)
        with self.assertRaises(ProtectedError):
            store.delete()
    
    def test_store_delete_protects_orders(self):
        store = StoreFactory()
        OrderFactory(store=store)
        with self.assertRaises(ProtectedError):
            store.delete()
    
    def test_product_delete_cascades_to_images(self):
        product = ProductFactory()
        ProductImageFactory(product=product)
        product_pk = product.pk
        product.delete()
        self.assertFalse(ProductImage.objects.filter(product_id=product_pk).exists())
    
    def test_order_delete_cascades_to_items(self):
        order = OrderFactory()
        product = ProductFactory()
        OrderItemFactory(order=order, product=product)
        order_pk = order.pk
        order.delete()
        self.assertFalse(OrderItem.objects.filter(order_id=order_pk).exists())
    
    def test_order_delete_cascades_to_payments(self):
        order = OrderFactory()
        product = ProductFactory()
        OrderItemFactory(order=order, product=product)
        PaymentFactory(order=order)
        order_pk = order.pk
        order.delete()
        self.assertFalse(Payment.objects.filter(order_id=order_pk).exists())
    
    def test_order_delete_cascades_to_debt(self):
        order = OrderFactory()
        product = ProductFactory()
        OrderItemFactory(order=order, product=product)
        order_pk = order.pk
        order.delete()
        self.assertFalse(Debt.objects.filter(order_id=order_pk).exists())
    
    def test_consignment_delete_cascades_to_items(self):
        consignment = ConsignmentFactory()
        ConsignmentItemFactory(consignment=consignment)
        consignment_pk = consignment.pk
        consignment.delete()
        self.assertFalse(ConsignmentItem.objects.filter(consignment_id=consignment_pk).exists())