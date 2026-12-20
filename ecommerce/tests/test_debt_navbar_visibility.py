"""Tests for hiding the customer Debts link unless an unpaid debt exists."""
from decimal import Decimal

from django.contrib.auth.models import AnonymousUser
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from ecommerce.context_processors import staff_context
from ecommerce.models import Debt
from ecommerce.tests.factories import (
    CustomerFactory,
    OrderFactory,
    OrderItemFactory,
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

    def test_customer_without_debt_gets_empty_debts_page(self):
        response = self.client.get(reverse('debts_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['debts']), 0)

    def test_customer_with_paid_debt_does_not_see_debt_ui(self):
        create_debt_for_customer(self.customer, self.product, paid=True)

        response = self.client.get(reverse('product_list'))
        self.assertNotContains(response, reverse('debts_list'))

        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'My Debts')

        response = self.client.get(reverse('debts_list'))
        self.assertEqual(len(response.context['debts']), 0)

    def test_customer_with_unpaid_debt_sees_navbar_link(self):
        create_debt_for_customer(self.customer, self.product)
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('debts_list'))

    def test_customer_with_unpaid_debt_sees_dashboard_card(self):
        create_debt_for_customer(self.customer, self.product)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, 'My Debts')

    def test_customer_with_unpaid_debt_sees_debts_page(self):
        order, _debt = create_debt_for_customer(self.customer, self.product)
        response = self.client.get(reverse('debts_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['debts']), 1)
        self.assertEqual(response.context['debts'][0].order_id, order.id)
