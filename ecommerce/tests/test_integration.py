"""
Integration tests for critical user flows.
Tests end-to-end scenarios across multiple components.
"""
import pytest
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    CustomerFactory, ProductFactory, OrderFactory,
    OrderItemFactory, PaymentFactory, DebtFactory,
    CartItemFactory, ConsignmentItemFactory, ExpenseFactory,
    create_user_with_role, setup_three_tier_users,
)
from ecommerce.models import Order, Payment, Debt, Customer, Cart, CartItem, StockAdjustment, Consignment


class GuestToCustomerFlowTests(TestCase):
    """Test the complete guest → login → checkout flow."""
    
    def setUp(self):
        self.client = Client()
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, price=Decimal('100.00'), stock=10)
        self.customer = CustomerFactory()
    
    def test_guest_add_to_cart_login_merge_checkout(self):
        """Full flow: guest adds to cart → logs in → cart merges → checkout."""
        # 1. Guest adds item to cart
        response = self.client.post(
            reverse('add_to_cart', args=[self.product.pk]),
            {'quantity': 2}
        )
        self.assertEqual(response.status_code, 302)
        
        # Verify guest cart exists
        guest_cart = Cart.objects.get(session_key=self.client.session['bizstore_guest_cart'])
        self.assertEqual(guest_cart.items.first().quantity, 2)
        
        # 2. Guest goes to checkout (redirects to login)
        response = self.client.get(reverse('checkout'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)
        
        # 3. Guest logs in
        response = self.client.post(reverse('login'), {
            'username': self.customer.user.username,
            'password': 'testpass123',  # default from factory
        })
        self.assertEqual(response.status_code, 302)
        
        # 4. Verify cart merged to user cart
        user_cart = self.customer.user.cart
        self.assertEqual(user_cart.items.first().quantity, 2)
        
        # Guest cart should be deleted
        self.assertFalse(Cart.objects.filter(pk=guest_cart.pk).exists())
        
        # 5. Complete checkout
        response = self.client.post(reverse('checkout'))
        self.assertEqual(response.status_code, 302)
        
        # 6. Verify order created
        order = Order.objects.filter(customer=self.customer).first()
        self.assertIsNotNone(order)
        self.assertEqual(order.items.first().quantity, 2)
        self.assertEqual(order.status, 'pending')
        
        # 7. Verify debt created
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        self.assertFalse(debt.is_paid)
    
    def test_guest_cart_persists_across_sessions(self):
        """Guest cart should persist in session across requests."""
        # Add to cart
        self.client.post(reverse('add_to_cart', args=[self.product.pk]), {'quantity': 1})
        
        # New request (simulating page navigation)
        cart = Cart.objects.get(session_key=self.client.session['bizstore_guest_cart'])
        self.assertEqual(cart.items.count(), 1)
    
    def test_cart_merge_combines_quantities(self):
        """If user already has cart, quantities should combine."""
        from ecommerce.cart import get_or_create_user_cart
        # Create user cart with item
        user_cart = get_or_create_user_cart(self.customer.user)
        CartItemFactory(cart=user_cart, product=self.product, quantity=3)
        
        # Guest adds same product
        self.client.post(reverse('add_to_cart', args=[self.product.pk]), {'quantity': 2})
        
        # Login
        self.client.post(reverse('login'), {
            'username': self.customer.user.username,
            'password': 'testpass123',
        })
        
        # Quantities should combine
        user_cart.refresh_from_db()
        self.assertEqual(user_cart.items.first().quantity, 5)


class ManagerOrderFlowTests(TestCase):
    """Test manager order management flow."""
    
    def setUp(self):
        self.client = Client()
        self.store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.customer = CustomerFactory()
        self.product = ProductFactory(store=self.store, price=Decimal('100.00'), stock=10)
        
        self.order = OrderFactory(customer=self.customer, store=self.store, status='pending')
        OrderItemFactory(order=self.order, product=self.product, quantity=2, price=Decimal('100.00'))
        
        self.client.force_login(self.manager)
    
    def test_manager_can_update_order_status(self):
        """Manager can update order status from pending to shipped to delivered."""
        # Update to shipped
        response = self.client.post(
            reverse('update_order_status', args=[self.order.pk]),
            {'status': 'shipped'}
        )
        self.assertEqual(response.status_code, 302)
        
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'shipped')
        
        # Update to delivered
        response = self.client.post(
            reverse('update_order_status', args=[self.order.pk]),
            {'status': 'delivered'}
        )
        self.assertEqual(response.status_code, 302)
        
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'delivered')
        self.assertIsNotNone(self.order.shipped_date)
    
    def test_manager_can_mark_order_paid(self):
        """Manager can mark order as fully paid."""
        response = self.client.post(
            reverse('mark_payment_paid', args=[self.order.pk])
        )
        self.assertEqual(response.status_code, 302)
        
        # Payment created
        payment = Payment.objects.get(order=self.order)
        self.assertEqual(payment.amount, Decimal('200.00'))
        self.assertEqual(payment.status, 'completed')
        
        # Debt updated
        debt = Debt.objects.get(order=self.order)
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))
        self.assertTrue(debt.is_paid)
    
    def test_manager_cannot_access_other_store_order(self):
        """Manager cannot access orders from other stores."""
        other_store = StoreFactory()
        other_customer = CustomerFactory()
        other_order = OrderFactory(customer=other_customer, store=other_store)
        
        response = self.client.get(reverse('order_detail', args=[other_order.pk]))
        self.assertEqual(response.status_code, 404)


class PaymentDebtFlowTests(TestCase):
    """Test payment and debt calculation flows."""
    
    def setUp(self):
        self.store = StoreFactory()
        self.customer = CustomerFactory()
        self.product = ProductFactory(store=self.store, price=Decimal('100.00'), stock=10)
    
    def test_partial_payments_update_debt_correctly(self):
        """Multiple partial payments should correctly reduce debt."""
        order = OrderFactory(customer=self.customer, store=self.store)
        OrderItemFactory(order=order, product=self.product, quantity=3, price=Decimal('100.00'))
        # Total = 300
        
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('300.00'))
        
        # First payment: 100
        PaymentFactory(order=order, amount=Decimal('100.00'), status='completed')
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        
        # Second payment: 150
        PaymentFactory(order=order, amount=Decimal('150.00'), status='completed')
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('50.00'))
        
        # Third payment: 50 (full)
        PaymentFactory(order=order, amount=Decimal('50.00'), status='completed')
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('0.00'))
        self.assertTrue(debt.is_paid)
    
    def test_pending_payment_does_not_reduce_debt(self):
        """Pending payments should not reduce outstanding balance."""
        order = OrderFactory(customer=self.customer, store=self.store)
        OrderItemFactory(order=order, product=self.product, quantity=2, price=Decimal('100.00'))
        
        debt = Debt.objects.get(order=order)
        
        PaymentFactory(order=order, amount=Decimal('100.00'), status='pending')
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        
        # Change to completed
        payment = Payment.objects.first()
        payment.status = 'completed'
        payment.save()
        
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, Decimal('100.00'))
    
    def test_payment_validation_prevents_overpayment(self):
        """Payment validation should prevent exceeding order total."""
        order = OrderFactory(customer=self.customer, store=self.store)
        OrderItemFactory(order=order, product=self.product, quantity=2, price=Decimal('100.00'))
        
        PaymentFactory(order=order, amount=Decimal('150.00'), status='completed')
        
        # Try to add payment that would exceed total
        from django.core.exceptions import ValidationError
        payment = PaymentFactory.build(order=order, amount=Decimal('100.00'), status='completed')
        
        with self.assertRaises(ValidationError):
            payment.full_clean()


class FinancialReportFlowTests(TestCase):
    """Test financial report calculations."""
    
    def setUp(self):
        self.store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.client.force_login(self.manager)
        
        self.supplier = SupplierFactory()
        self.product = ProductFactory(store=self.store, price=Decimal('100.00'), stock=10)
    
    def test_financial_report_cogs_calculation(self):
        """COGS should use weighted average from period consignments."""
        from datetime import date, timedelta
        from ecommerce.models import Consignment, ConsignmentItem
        
        # Old consignment (outside 30-day window)
        old_consignment = Consignment.objects.create(
            reference_number='OLD-001',
            supplier=self.supplier,
            store=self.store,
            date_received=date.today() - timedelta(days=40),
            freight_cost=0, customs_tax=0, other_expenses=0
        )
        ConsignmentItemFactory(
            consignment=old_consignment,
            product=self.product,
            quantity=100,
            cost_per_unit=Decimal('50.00'),
            units_per_box=0,  # Use cost_per_unit directly
        )
        
        # Recent consignment (inside 30-day window)
        recent_consignment = Consignment.objects.create(
            reference_number='NEW-001',
            supplier=self.supplier,
            store=self.store,
            date_received=date.today() - timedelta(days=5),
            freight_cost=0, customs_tax=0, other_expenses=0
        )
        ConsignmentItemFactory(
            consignment=recent_consignment,
            product=self.product,
            quantity=10,
            cost_per_unit=Decimal('80.00'),
            units_per_box=0,  # Use cost_per_unit directly
        )
        
        # Create order with sale
        customer = CustomerFactory()
        order = OrderFactory(customer=customer, store=self.store, status='delivered')
        OrderItemFactory(order=order, product=self.product, quantity=5, price=Decimal('100.00'))
        
        # Generate report with date range covering last 30 days
        start_date = (date.today() - timedelta(days=30)).strftime('%Y-%m-%d')
        end_date = date.today().strftime('%Y-%m-%d')
        response = self.client.get(reverse('financial_report'), {
            'start_date': start_date,
            'end_date': end_date,
        })
        self.assertEqual(response.status_code, 200)
        
        # COGS should use recent consignment cost (80) not old (50)
        # 5 units * 80 = 400
        context = response.context
        self.assertEqual(context['cogs'], Decimal('400.00'))
    
    def test_financial_report_net_profit(self):
        """Net profit = Gross profit - Expenses."""
        from ecommerce.models import Expense, ExpenseCategory
        
        # Create sale
        customer = CustomerFactory()
        order = OrderFactory(customer=customer, store=self.store, status='delivered')
        OrderItemFactory(order=order, product=self.product, quantity=10, price=Decimal('100.00'))
        # Revenue = 1000
        
        # Create consignment for COGS
        consignment = Consignment.objects.create(
            reference_number='CON-001',
            supplier=self.supplier,
            store=self.store,
            date_received=date.today(),
        )
        ConsignmentItemFactory(
            consignment=consignment,
            product=self.product,
            quantity=10,
            cost_per_unit=Decimal('60.00'),
            units_per_box=0,  # Use cost_per_unit directly
        )
        # COGS = 600, Gross = 400
        
        # Add expense
        category = ExpenseCategoryFactory()
        ExpenseFactory(
            category=category,
            amount=Decimal('100.00'),
            date=date.today(),
            store=self.store
        )
        
        # Generate report with date range covering today
        start_date = date.today().strftime('%Y-%m-%d')
        end_date = date.today().strftime('%Y-%m-%d')
        response = self.client.get(reverse('financial_report'), {
            'start_date': start_date,
            'end_date': end_date,
        })
        
        context = response.context
        self.assertEqual(context['total_sales'], Decimal('1000.00'))
        self.assertEqual(context['cogs'], Decimal('600.00'))
        self.assertEqual(context['gross_profit'], Decimal('400.00'))
        self.assertEqual(context['total_expenses'], Decimal('100.00'))
        self.assertEqual(context['net_profit'], Decimal('300.00'))


class StockAdjustmentFlowTests(TestCase):
    """Test stock adjustment audit trail."""
    
    def test_stock_adjustment_creates_audit_record(self):
        """Stock adjustments should create audit records."""
        product = ProductFactory(stock=10)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        # Increase stock
        from ecommerce.models import StockAdjustment
        StockAdjustment.objects.create(
            product=product,
            adjusted_by=admin,
            adjustment_type='increase',
            quantity=20,
            reason='Restock'
        )
        
        product.refresh_from_db()
        self.assertEqual(product.stock, 30)
        
        # Verify audit record
        adj = StockAdjustment.objects.get(product=product)
        self.assertEqual(adj.adjustment_type, 'increase')
        self.assertEqual(adj.quantity, 20)
        self.assertEqual(adj.reason, 'Restock')
    
    def test_stock_decrease_adjustment(self):
        """Decrease adjustments should reduce stock."""
        product = ProductFactory(stock=50)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        StockAdjustment.objects.create(
            product=product,
            adjusted_by=admin,
            adjustment_type='decrease',
            quantity=10,
            reason='Damaged'
        )
        
        product.refresh_from_db()
        self.assertEqual(product.stock, 40)
    
    def test_stock_decrease_not_below_zero(self):
        """Stock should not go below zero."""
        product = ProductFactory(stock=5)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        StockAdjustment.objects.create(
            product=product,
            adjusted_by=admin,
            adjustment_type='decrease',
            quantity=10,
            reason='Test'
        )
        
        product.refresh_from_db()
        self.assertEqual(product.stock, 0)

    def test_adjust_stock_view_increase(self):
        """Test adjust_stock view correctly increases stock (regression test for double update bug)."""
        product = ProductFactory(stock=20)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        self.client.force_login(admin)
        
        # Increase stock by 5 via the view
        response = self.client.post(
            reverse('adjust_stock', args=[product.pk]),
            {'adjustment_type': 'increase', 'quantity': 5, 'reason': 'Restock'}
        )
        
        self.assertEqual(response.status_code, 302)  # redirect
        product.refresh_from_db()
        
        # Should be 20 + 5 = 25 (not 30 due to double update)
        self.assertEqual(product.stock, 25)
        
        # Verify audit record was created with correct quantity
        adj = StockAdjustment.objects.get(product=product)
        self.assertEqual(adj.adjustment_type, 'increase')
        self.assertEqual(adj.quantity, 5)

    def test_adjust_stock_view_decrease(self):
        """Test adjust_stock view correctly decreases stock (regression test for double update bug)."""
        product = ProductFactory(stock=20)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        self.client.force_login(admin)
        
        # Decrease stock by 3 via the view
        response = self.client.post(
            reverse('adjust_stock', args=[product.pk]),
            {'adjustment_type': 'decrease', 'quantity': 3, 'reason': 'Damaged'}
        )
        
        self.assertEqual(response.status_code, 302)  # redirect
        product.refresh_from_db()
        
        # Should be 20 - 3 = 17 (not 14 due to double update)
        self.assertEqual(product.stock, 17)
        
        # Verify audit record was created with correct quantity
        adj = StockAdjustment.objects.get(product=product)
        self.assertEqual(adj.adjustment_type, 'decrease')
        self.assertEqual(adj.quantity, 3)

    def test_adjust_stock_view_decrease_not_below_zero(self):
        """Test adjust_stock view does not allow stock to go below zero."""
        product = ProductFactory(stock=5)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        self.client.force_login(admin)
        
        # Try to decrease by 10 (more than available)
        response = self.client.post(
            reverse('adjust_stock', args=[product.pk]),
            {'adjustment_type': 'decrease', 'quantity': 10, 'reason': 'Test'}
        )
        
        self.assertEqual(response.status_code, 302)
        product.refresh_from_db()
        
        # Should be 0 (not negative, not double-decreased)
        self.assertEqual(product.stock, 0)

    def test_adjust_stock_view_multiple_adjustments(self):
        """Test multiple sequential adjustments work correctly."""
        product = ProductFactory(stock=100)
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        
        self.client.force_login(admin)
        
        # Increase by 10
        self.client.post(
            reverse('adjust_stock', args=[product.pk]),
            {'adjustment_type': 'increase', 'quantity': 10, 'reason': 'Restock 1'}
        )
        product.refresh_from_db()
        self.assertEqual(product.stock, 110)
        
        # Decrease by 5
        self.client.post(
            reverse('adjust_stock', args=[product.pk]),
            {'adjustment_type': 'decrease', 'quantity': 5, 'reason': 'Sale'}
        )
        product.refresh_from_db()
        self.assertEqual(product.stock, 105)
        
        # Increase by 3
        self.client.post(
            reverse('adjust_stock', args=[product.pk]),
            {'adjustment_type': 'increase', 'quantity': 3, 'reason': 'Return'}
        )
        product.refresh_from_db()
        self.assertEqual(product.stock, 108)
        
        # Verify all audit records exist
        adjustments = StockAdjustment.objects.filter(product=product).order_by('created_at')
        self.assertEqual(adjustments.count(), 3)
        self.assertEqual(adjustments[0].adjustment_type, 'increase')
        self.assertEqual(adjustments[0].quantity, 10)
        self.assertEqual(adjustments[1].adjustment_type, 'decrease')
        self.assertEqual(adjustments[1].quantity, 5)
        self.assertEqual(adjustments[2].adjustment_type, 'increase')
        self.assertEqual(adjustments[2].quantity, 3)

    def test_adjust_stock_view_manager_access(self):
        """Test that store managers can only adjust stock for their store's products."""
        store1 = StoreFactory(code='STORE1')
        store2 = StoreFactory(code='STORE2')
        
        product1 = ProductFactory(store=store1, stock=20)
        product2 = ProductFactory(store=store2, stock=30)
        
        manager = UserFactory()
        StaffProfileFactory(user=manager, role='manager', store=store1)
        
        self.client.force_login(manager)
        
        # Manager can adjust product in their store
        response = self.client.post(
            reverse('adjust_stock', args=[product1.pk]),
            {'adjustment_type': 'increase', 'quantity': 5, 'reason': 'Test'}
        )
        self.assertEqual(response.status_code, 302)
        product1.refresh_from_db()
        self.assertEqual(product1.stock, 25)
        
        # Manager cannot adjust product in another store (404)
        response = self.client.post(
            reverse('adjust_stock', args=[product2.pk]),
            {'adjustment_type': 'increase', 'quantity': 5, 'reason': 'Test'}
        )
        self.assertEqual(response.status_code, 404)

    def test_admin_products_list_template_stock_form_action(self):
        """Test that admin products list template has correct stock form action URL.

        Regression test for bug where form action had /api/ prefix causing 404.
        """
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin')
        product = ProductFactory(stock=20)

        self.client.force_login(admin)

        response = self.client.get(reverse('admin_products_list'))
        self.assertEqual(response.status_code, 200)

        # Check the template contains the correct form action URL pattern
        # The JavaScript sets the form action dynamically, but we verify
        # the data-product-id attribute is present on the stock button
        content = response.content.decode()
        self.assertIn(f'data-product-id="{product.pk}"', content)
        self.assertIn('data-product-name=', content)
        self.assertIn('data-current-stock=', content)

        # Verify the view URL pattern is correct (no /api/ prefix)
        expected_url = reverse('adjust_stock', args=[product.pk])
        self.assertEqual(expected_url, f'/admin-dashboard/product/{product.pk}/adjust-stock/')
        self.assertNotIn('/api/', expected_url)


from ecommerce.tests.factories import SupplierFactory, ExpenseCategoryFactory
from datetime import date