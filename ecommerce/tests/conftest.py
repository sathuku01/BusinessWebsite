"""
pytest configuration and shared fixtures.
"""
import pytest
from decimal import Decimal
from django.test import Client
from django.urls import reverse

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    CustomerFactory, ProductFactory, OrderFactory,
    OrderItemFactory, PaymentFactory,
    create_user_with_role, setup_three_tier_users,
)


@pytest.fixture
def client():
    """Django test client."""
    return Client()


@pytest.fixture
def admin_user():
    return create_user_with_role('admin')


@pytest.fixture
def manager_user():
    store = StoreFactory()
    return create_user_with_role('manager', store=store)


@pytest.fixture
def customer_user():
    return create_user_with_role('customer')


@pytest.fixture
def store():
    return StoreFactory()


@pytest.fixture
def product(store):
    return ProductFactory(store=store, price=Decimal('100.00'), stock=10)


@pytest.fixture
def customer():
    return CustomerFactory()


@pytest.fixture
def order(customer, store):
    return OrderFactory(customer=customer, store=store)


@pytest.fixture
def authenticated_client(client, admin_user):
    """Client authenticated as admin."""
    client.force_login(admin_user)
    return client


@pytest.fixture
def manager_client(client, manager_user):
    """Client authenticated as manager."""
    client.force_login(manager_user)
    return client


@pytest.fixture
def customer_client(client, customer_user):
    """Client authenticated as customer."""
    client.force_login(customer_user)
    return client


@pytest.fixture
def three_tier_setup():
    """Setup with admin, manager, and customer users."""
    return setup_three_tier_users()


@pytest.fixture
def product_with_stock(store):
    return ProductFactory(store=store, stock=100)


@pytest.fixture
def order_with_items(order, product):
    OrderItemFactory(order=order, product=product, quantity=2, price=product.price)
    return order


@pytest.fixture
def paid_order(order_with_items):
    PaymentFactory(order=order_with_items, amount=order_with_items.get_total_amount(), status='completed')
    return order_with_items


# Parametrized fixtures for role-based testing
@pytest.fixture(params=['admin', 'manager', 'customer', None])
def user_by_role(request):
    """Parametrized fixture for different user roles."""
    if request.param is None:
        return None
    if request.param == 'admin':
        return create_user_with_role('admin')
    elif request.param == 'manager':
        return create_user_with_role('manager')
    elif request.param == 'customer':
        return create_user_with_role('customer')


@pytest.fixture
def api_client():
    """DRF API client."""
    from rest_framework.test import APIClient
    return APIClient()


@pytest.fixture
def api_admin_client(api_client, admin_user):
    api_client.force_authenticate(admin_user)
    return api_client


@pytest.fixture
def api_manager_client(api_client, manager_user):
    api_client.force_authenticate(manager_user)
    return api_client


# Markers for test categorization
def pytest_configure(config):
    config.addinivalue_line("markers", "unit: Unit tests")
    config.addinivalue_line("markers", "integration: Integration tests")
    config.addinivalue_line("markers", "api: API/DRF tests")
    config.addinivalue_line("markers", "slow: Slow tests")
    config.addinivalue_line("markers", "race: Race condition tests")