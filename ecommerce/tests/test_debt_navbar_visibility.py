"""Tests for hiding the customer Debts link unless an unpaid debt exists."""
from decimal import Decimal

from django.contrib.auth.models import AnonymousUser
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from ecommerce.context_processors import staff_context
from ecommerce.access import get_staff_flags
from ecommerce.models import Debt
from ecommerce.tests.factories import (
    CustomerFactory,
    OrderFactory,
    OrderItemFactory,
    PaymentFactory,
    ProductFactory,
    StaffProfileFactory,
    StoreFactory,
    UserFactory,
)


def create_debt_for_customer(customer, product, paid=False, balance=None):
    """Create an order (and its auto-created debt) for a customer."""
    order = OrderFactory(customer=customer, store=product.store)
    OrderItemFactory(order=order, product=product, quantity=1)
    debt = Debt.objects.get(order=order)
    if paid:
        debt.outstanding_balance = Decimal('0.00')
        debt.is_paid = True
    else:
        debt.outstanding_balance = (
            balance if balance is not None else product.price * 1
        )
        debt.is_paid = False
    debt.save()
    return order, debt


class GetStaffFlagsTests(TestCase):
    """Tests for superuser precedence in get_staff_flags."""

    def test_superuser_without_staff_profile_is_admin(self):
        user = UserFactory(is_superuser=True, is_staff=True)
        flags = get_staff_flags(user)
        self.assertTrue(flags['is_admin'])
        self.assertTrue(flags['is_manager'])
        self.assertIsNone(flags['user_store'])

    def test_superuser_with_active_manager_profile_is_admin(self):
        store = StoreFactory()
        user = UserFactory(is_superuser=True, is_staff=True)
        StaffProfileFactory(user=user, role='manager', store=store, is_active=True)
        flags = get_staff_flags(user)
        self.assertTrue(flags['is_admin'])
        self.assertTrue(flags['is_manager'])
        self.assertIsNone(flags['user_store'])

    def test_superuser_with_inactive_profile_is_admin(self):
        store = StoreFactory()
        user = UserFactory(is_superuser=True, is_staff=True)
        StaffProfileFactory(user=user, role='admin', store=store, is_active=False)
        flags = get_staff_flags(user)
        self.assertTrue(flags['is_admin'])
        self.assertTrue(flags['is_manager'])
        self.assertIsNone(flags['user_store'])


class HasUnpaidDebtContextProcessorTests(TestCase):
    """Tests for the has_unpaid_debt flag in staff_context."""

    def setUp(self):
        self.factory = RequestFactory()
        self.product = ProductFactory(price=Decimal('100.00'), stock=10)

    def _context_for(self, user):
        request = self.factory.get('/')
        request.user = user
        return staff_context(request)

    def test_anonymous_user_has_no_unpaid_debt(self):
        context = self._context_for(AnonymousUser())
        self.assertFalse(context['has_unpaid_debt'])

    def test_customer_without_debt(self):
        customer = CustomerFactory()
        context = self._context_for(customer.user)
        self.assertFalse(context['has_unpaid_debt'])

    def test_customer_with_unpaid_debt(self):
        customer = CustomerFactory()
        create_debt_for_customer(customer, self.product)
        context = self._context_for(customer.user)
        self.assertTrue(context['has_unpaid_debt'])

    def test_customer_with_paid_debt(self):
        customer = CustomerFactory()
        create_debt_for_customer(customer, self.product, paid=True)
        context = self._context_for(customer.user)
        self.assertFalse(context['has_unpaid_debt'])

    def test_customer_with_zero_balance_unpaid_debt(self):
        customer = CustomerFactory()
        create_debt_for_customer(customer, self.product, balance=Decimal('0.00'))
        context = self._context_for(customer.user)
        self.assertFalse(context['has_unpaid_debt'])

    def test_manager_never_flagged_as_debtor(self):
        manager = UserFactory()
        StaffProfileFactory(
            user=manager, role='manager', store=StoreFactory(), is_active=True
        )
        create_debt_for_customer(manager.customer, self.product)
        context = self._context_for(manager)
        self.assertFalse(context['has_unpaid_debt'])

    def test_admin_never_flagged_as_debtor(self):
        admin = UserFactory()
        StaffProfileFactory(user=admin, role='admin', store=None, is_active=True)
        context = self._context_for(admin)
        self.assertFalse(context['has_unpaid_debt'])
        self.assertTrue(context['show_balance_ui'])

    def test_show_balance_ui_matches_visibility(self):
        anonymous_context = self._context_for(AnonymousUser())
        self.assertFalse(anonymous_context['show_balance_ui'])

        customer = CustomerFactory()
        self.assertFalse(self._context_for(customer.user)['show_balance_ui'])

        create_debt_for_customer(customer, self.product)
        self.assertTrue(self._context_for(customer.user)['show_balance_ui'])

        manager = UserFactory()
        StaffProfileFactory(
            user=manager, role='manager', store=StoreFactory(), is_active=True
        )
        self.assertTrue(self._context_for(manager)['show_balance_ui'])


class CustomerDebtVisibilityTests(TestCase):
    """Integration tests for navbar, dashboard and debts page visibility."""

    def setUp(self):
        self.client = Client()
        self.product = ProductFactory(price=Decimal('100.00'), stock=10)
        self.customer = CustomerFactory()
        self.client.force_login(self.customer.user)

    def test_customer_without_debt_does_not_see_navbar_link(self):
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse('debts_list'))

    def test_customer_without_debt_does_not_see_dashboard_card(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'My Debts')

    def test_customer_without_debt_is_redirected_from_debts_page(self):
        response = self.client.get(reverse('debts_list'))
        self.assertRedirects(response, reverse('dashboard'))

    def test_customer_with_paid_debt_does_not_see_debt_ui(self):
        create_debt_for_customer(self.customer, self.product, paid=True)

        response = self.client.get(reverse('product_list'))
        self.assertNotContains(response, reverse('debts_list'))

        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'My Debts')

        response = self.client.get(reverse('debts_list'))
        self.assertRedirects(response, reverse('dashboard'))

    def test_customer_with_unpaid_debt_sees_navbar_link(self):
        create_debt_for_customer(self.customer, self.product)
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('debts_list'))

    def test_customer_with_unpaid_debt_sees_dashboard_card(self):
        create_debt_for_customer(self.customer, self.product)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, 'My Debts')

    def test_customer_without_debt_does_not_see_balance_ui(self):
        order = OrderFactory(customer=self.customer, store=self.product.store)

        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'Outstanding Balance')
        self.assertNotContains(response, '<th>Balance</th>')

        response = self.client.get(reverse('orders_list'))
        self.assertNotContains(response, 'Outstanding')
        self.assertNotContains(response, '>Balance</th>')
        self.assertNotContains(response, 'bi-check-circle-fill me-1"></i>Paid')

        response = self.client.get(reverse('order_detail', args=[order.id]))
        self.assertNotContains(response, '<strong>Balance:</strong>')

    def test_customer_with_paid_debt_does_not_see_balance_ui(self):
        order, _debt = create_debt_for_customer(
            self.customer, self.product, paid=True
        )

        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'Outstanding Balance')
        self.assertNotContains(response, '<th>Balance</th>')
        self.assertNotContains(
            response, 'color:#10B981;font-weight:600;">Paid</span>'
        )

        response = self.client.get(reverse('orders_list'))
        self.assertNotContains(response, 'Outstanding')
        self.assertNotContains(response, '>Balance</th>')
        self.assertNotContains(response, 'bi-check-circle-fill me-1"></i>Paid')

        response = self.client.get(reverse('order_detail', args=[order.id]))
        self.assertNotContains(response, '<strong>Balance:</strong>')

    def test_customer_with_unpaid_debt_sees_balance_ui(self):
        order, _debt = create_debt_for_customer(self.customer, self.product)

        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, 'Outstanding Balance')
        self.assertContains(response, '<th>Balance</th>')
        self.assertContains(response, 'KSh 100.00')

        response = self.client.get(reverse('orders_list'))
        self.assertContains(response, 'Outstanding')
        self.assertContains(response, '>Balance</th>')
        self.assertContains(response, 'KSh 100.00')

        response = self.client.get(reverse('order_detail', args=[order.id]))
        self.assertContains(response, '<strong>Balance:</strong>')
        self.assertContains(response, 'KSh 100')

    def test_dashboard_outstanding_matches_debt_for_pending_payments(self):
        order = OrderFactory(customer=self.customer, store=self.product.store)
        OrderItemFactory(order=order, product=self.product, quantity=2)
        PaymentFactory(order=order, amount=Decimal('50.00'), status='pending')

        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))
        self.assertEqual(order.get_outstanding_balance(), Decimal('150.00'))

        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['outstanding'], Decimal('200.00'))
        content = response.content.decode()
        self.assertNotIn('150', content)
        self.assertIn('KSh 200.00', content)

        response = self.client.get(reverse('orders_list'))
        content = response.content.decode()
        self.assertNotIn('150', content)
        self.assertIn('KSh 200.00', content)

        response = self.client.get(reverse('order_detail', args=[order.id]))
        content = response.content.decode()
        self.assertNotIn('150', content)
        self.assertRegex(
            content,
            r'<strong>Balance:</strong>.*?KSh 200\b',
        )

    def test_customer_with_mixed_paid_and_unpaid_debts(self):
        paid_order, _ = create_debt_for_customer(
            self.customer, self.product, paid=True
        )
        unpaid_order, _ = create_debt_for_customer(
            self.customer, self.product, balance=Decimal('50.00')
        )

        response = self.client.get(reverse('product_list'))
        self.assertContains(response, reverse('debts_list'))

        response = self.client.get(reverse('debts_list'))
        self.assertEqual(response.status_code, 200)
        order_ids = {debt.order_id for debt in response.context['debts']}
        self.assertEqual(order_ids, {paid_order.id, unpaid_order.id})

    def test_zero_balance_unpaid_debt_keeps_debt_ui_hidden(self):
        order, _debt = create_debt_for_customer(
            self.customer, self.product, balance=Decimal('0.00')
        )

        response = self.client.get(reverse('product_list'))
        self.assertNotContains(response, reverse('debts_list'))

        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'My Debts')
        self.assertNotContains(response, 'Outstanding Balance')
        self.assertNotContains(response, '<th>Balance</th>')

        response = self.client.get(reverse('orders_list'))
        self.assertNotContains(response, 'Outstanding')
        self.assertNotContains(response, '>Balance</th>')

        response = self.client.get(reverse('order_detail', args=[order.id]))
        self.assertNotContains(response, '<strong>Balance:</strong>')

        response = self.client.get(reverse('debts_list'))
        self.assertRedirects(response, reverse('dashboard'))

    def test_user_without_customer_profile_is_redirected_from_debts_page(self):
        user = UserFactory()
        user.customer.delete()
        self.client.force_login(user)

        response = self.client.get(reverse('debts_list'))
        self.assertRedirects(
            response, reverse('dashboard'), fetch_redirect_response=False
        )

    def test_user_without_customer_profile_can_open_orders_list(self):
        user = UserFactory()
        user.customer.delete()
        self.client.force_login(user)

        response = self.client.get(reverse('orders_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['orders']), [])
        self.assertEqual(response.context['total_orders'], 0)
        self.assertEqual(response.context['outstanding_total'], 0)

    def test_orders_list_outstanding_does_not_double_count(self):
        second_product = ProductFactory(
            price=Decimal('50.00'), stock=10, store=self.product.store
        )
        order = OrderFactory(customer=self.customer, store=self.product.store)
        OrderItemFactory(order=order, product=self.product, quantity=2)
        OrderItemFactory(order=order, product=second_product, quantity=1)
        PaymentFactory(order=order, amount=Decimal('50.00'), status='completed')
        PaymentFactory(order=order, amount=Decimal('30.00'), status='pending')

        self.assertEqual(order.get_total_amount(), Decimal('250.00'))
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, Decimal('200.00'))

        response = self.client.get(reverse('orders_list'))
        self.assertEqual(response.context['outstanding_total'], Decimal('200.00'))
        self.assertContains(response, 'KSh 200.00')
        self.assertNotContains(response, 'KSh 400.00')

    def test_customer_with_unpaid_debt_sees_debts_page(self):
        order, _debt = create_debt_for_customer(self.customer, self.product)
        response = self.client.get(reverse('debts_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['debts']), 1)
        self.assertEqual(response.context['debts'][0].order_id, order.id)


class StaffDebtVisibilityTests(TestCase):
    """Manager/admin debt access stays unchanged."""

    def setUp(self):
        self.client = Client()
        self.product = ProductFactory(price=Decimal('100.00'), stock=10)
        self.store = self.product.store
        self.other_product = ProductFactory(
            price=Decimal('50.00'), stock=10, store=StoreFactory()
        )

    def test_manager_sees_debts_link_and_only_own_store_debts(self):
        manager = UserFactory()
        StaffProfileFactory(
            user=manager, role='manager', store=self.store, is_active=True
        )
        # Manager has a personal unpaid debt, but staff access still applies.
        create_debt_for_customer(manager.customer, self.product)
        own_order, _ = create_debt_for_customer(CustomerFactory(), self.product)
        other_order, _ = create_debt_for_customer(
            CustomerFactory(), self.other_product
        )

        self.client.force_login(manager)
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, reverse('debts_list'))

        response = self.client.get(reverse('debts_list'))
        self.assertEqual(response.status_code, 200)
        order_ids = {debt.order_id for debt in response.context['debts']}
        self.assertIn(own_order.id, order_ids)
        self.assertNotIn(other_order.id, order_ids)

    def test_admin_sees_debts_link_and_all_store_debts(self):
        admin = UserFactory(is_staff=True, is_superuser=True)
        StaffProfileFactory(user=admin, role='admin', store=None, is_active=True)
        own_order, _ = create_debt_for_customer(CustomerFactory(), self.product)
        other_order, _ = create_debt_for_customer(
            CustomerFactory(), self.other_product
        )

        self.client.force_login(admin)
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, reverse('debts_list'))

        response = self.client.get(reverse('debts_list'))
        self.assertEqual(response.status_code, 200)
        order_ids = {debt.order_id for debt in response.context['debts']}
        self.assertIn(own_order.id, order_ids)
        self.assertIn(other_order.id, order_ids)

    def test_manager_without_personal_debt_sees_link_and_store_debts(self):
        manager = UserFactory()
        StaffProfileFactory(
            user=manager, role='manager', store=self.store, is_active=True
        )
        own_order, _ = create_debt_for_customer(CustomerFactory(), self.product)
        other_order, _ = create_debt_for_customer(
            CustomerFactory(), self.other_product
        )

        self.client.force_login(manager)
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, reverse('debts_list'))

        response = self.client.get(reverse('debts_list'))
        self.assertEqual(response.status_code, 200)
        order_ids = {debt.order_id for debt in response.context['debts']}
        self.assertIn(own_order.id, order_ids)
        self.assertNotIn(other_order.id, order_ids)

    def test_admin_with_personal_unpaid_debt_sees_all_store_debts(self):
        admin = UserFactory(is_staff=True, is_superuser=True)
        StaffProfileFactory(user=admin, role='admin', store=None, is_active=True)
        personal_order, _ = create_debt_for_customer(
            admin.customer, self.product
        )
        own_order, _ = create_debt_for_customer(CustomerFactory(), self.product)
        other_order, _ = create_debt_for_customer(
            CustomerFactory(), self.other_product
        )

        self.client.force_login(admin)
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, reverse('debts_list'))

        response = self.client.get(reverse('debts_list'))
        self.assertEqual(response.status_code, 200)
        order_ids = {debt.order_id for debt in response.context['debts']}
        self.assertIn(personal_order.id, order_ids)
        self.assertIn(own_order.id, order_ids)
        self.assertIn(other_order.id, order_ids)

    def test_inactive_staff_cannot_bypass_customer_debt_gate(self):
        manager = UserFactory()
        StaffProfileFactory(
            user=manager, role='manager', store=self.store, is_active=False
        )
        create_debt_for_customer(CustomerFactory(), self.product)

        self.client.force_login(manager)
        response = self.client.get(reverse('product_list'))
        self.assertNotContains(response, reverse('debts_list'))

        response = self.client.get(reverse('debts_list'))
        self.assertRedirects(
            response, reverse('dashboard'), fetch_redirect_response=False
        )
