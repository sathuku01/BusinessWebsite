"""
Factory Boy factories for all ecommerce models.
Provides clean, reusable test data creation.
"""
import factory
from factory.django import DjangoModelFactory
from factory import Sequence, SubFactory, LazyAttribute, post_generation
from factory import fuzzy
import random
from decimal import Decimal
from django.utils import timezone
from datetime import timedelta

from django.contrib.auth import get_user_model
from ecommerce.models import (
    User, Store, StaffProfile, Category, Brand, Customer,
    Product, ProductImage, Cart, CartItem,
    Order, OrderItem, Payment, Debt, StockAdjustment,
    Supplier, Consignment, ConsignmentItem,
    ExpenseCategory, Expense,
    EmailVerificationToken, PasswordResetToken,
)

User = get_user_model()


class UserFactory(DjangoModelFactory):
    class Meta:
        model = User
        django_get_or_create = ('username',)

    username = Sequence(lambda n: f'user{n}')
    email = LazyAttribute(lambda obj: f'{obj.username}@example.com')
    first_name = Sequence(lambda n: f'First{n}')
    last_name = Sequence(lambda n: f'Last{n}')
    is_staff = False
    is_superuser = False
    email_verified = True

    @post_generation
    def password(self, create, extracted, **kwargs):
        if not create:
            return
        if extracted:
            self.set_password(extracted)
        else:
            self.set_password('testpass123')
        self.save()


class AdminUserFactory(UserFactory):
    username = Sequence(lambda n: f'admin{n}')
    is_staff = True
    is_superuser = True


class StoreFactory(DjangoModelFactory):
    class Meta:
        model = Store
        django_get_or_create = ('code',)

    name = Sequence(lambda n: f'Store {n}')
    code = Sequence(lambda n: f'STORE{n:03d}')
    address = '123 Test St'
    phone = '0700000000'
    email = 'store@example.com'
    is_active = True


class StaffProfileFactory(DjangoModelFactory):
    class Meta:
        model = StaffProfile

    user = SubFactory(UserFactory)
    role = 'manager'
    store = SubFactory(StoreFactory)
    is_active = True


class AdminStaffProfileFactory(StaffProfileFactory):
    role = 'admin'
    store = None  # Admins don't need a store


class ManagerStaffProfileFactory(StaffProfileFactory):
    role = 'manager'
    store = SubFactory(StoreFactory)


class CategoryFactory(DjangoModelFactory):
    class Meta:
        model = Category
        django_get_or_create = ('name',)

    name = Sequence(lambda n: f'Category {n}')


class BrandFactory(DjangoModelFactory):
    class Meta:
        model = Brand
        django_get_or_create = ('name',)

    name = Sequence(lambda n: f'Brand {n}')


class CustomerFactory(DjangoModelFactory):
    class Meta:
        model = Customer

    user = SubFactory(UserFactory)
    phone_number = Sequence(lambda n: f'07{n:08d}')
    address = 'Customer Address'

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        """Handle the post_save signal that creates Customer automatically."""
        user = kwargs.get('user')
        if user and hasattr(user, 'customer'):
            # User already has a customer from signal, return it
            customer = user.customer
            for key, value in kwargs.items():
                if key != 'user':
                    setattr(customer, key, value)
            customer.save()
            return customer
        return super()._create(model_class, *args, **kwargs)


class ProductFactory(DjangoModelFactory):
    class Meta:
        model = Product

    name = Sequence(lambda n: f'Product {n}')
    description = 'Test product description'
    price = Decimal('100.00')
    stock = 10
    status = Product.Status.ACTIVE
    parent = None
    variant_attributes = factory.Dict({})
    category = SubFactory(CategoryFactory)
    brand = SubFactory(BrandFactory)
    store = SubFactory(StoreFactory)


class ProductImageFactory(DjangoModelFactory):
    class Meta:
        model = ProductImage

    product = SubFactory(ProductFactory)
    # image = CloudinaryField - skip in tests


class CartFactory(DjangoModelFactory):
    class Meta:
        model = Cart

    user = None
    session_key = Sequence(lambda n: f'session{n:032d}')


class UserCartFactory(CartFactory):
    user = SubFactory(UserFactory)
    session_key = ''


class CartItemFactory(DjangoModelFactory):
    class Meta:
        model = CartItem

    cart = SubFactory(CartFactory)
    product = SubFactory(ProductFactory)
    quantity = 1


class OrderFactory(DjangoModelFactory):
    class Meta:
        model = Order

    customer = SubFactory(CustomerFactory)
    store = SubFactory(StoreFactory)
    status = 'pending'


class OrderItemFactory(DjangoModelFactory):
    class Meta:
        model = OrderItem

    order = SubFactory(OrderFactory)
    product = SubFactory(ProductFactory)
    quantity = 1
    price = Decimal('100.00')


class PaymentFactory(DjangoModelFactory):
    class Meta:
        model = Payment

    # order must be explicitly provided to ensure it has items
    amount = Decimal('100.00')
    payment_method = 'cash'
    # status is determined by model save() based on order total
    created_by = SubFactory(UserFactory)


class DebtFactory(DjangoModelFactory):
    class Meta:
        model = Debt

    customer = SubFactory(CustomerFactory)
    order = SubFactory(OrderFactory)
    outstanding_balance = Decimal('100.00')
    is_paid = False
    paid_at = None


class StockAdjustmentFactory(DjangoModelFactory):
    class Meta:
        model = StockAdjustment

    product = SubFactory(ProductFactory)
    adjusted_by = SubFactory(UserFactory)
    adjustment_type = 'increase'
    quantity = 10
    reason = 'Test adjustment'


class SupplierFactory(DjangoModelFactory):
    class Meta:
        model = Supplier

    name = Sequence(lambda n: f'Supplier {n}')
    contact_person = 'Contact Person'
    phone = '0700000000'
    email = 'supplier@example.com'
    address = 'Supplier Address'


class ConsignmentFactory(DjangoModelFactory):
    class Meta:
        model = Consignment

    reference_number = Sequence(lambda n: f'CON-{n:04d}')
    supplier = SubFactory(SupplierFactory)
    store = SubFactory(StoreFactory)
    date_received = fuzzy.FuzzyDate(
        fuzzy.datetime.date.today() - fuzzy.datetime.timedelta(days=30),
        fuzzy.datetime.date.today()
    )
    freight_cost = Decimal('0.00')
    customs_tax = Decimal('0.00')
    other_expenses = Decimal('0.00')


class ConsignmentItemFactory(DjangoModelFactory):
    class Meta:
        model = ConsignmentItem

    consignment = SubFactory(ConsignmentFactory)
    product = SubFactory(ProductFactory)
    quantity = 10
    units_per_box = 1
    cost_per_box = Decimal('100.00')
    cost_per_unit = Decimal('100.00')


class ExpenseCategoryFactory(DjangoModelFactory):
    class Meta:
        model = ExpenseCategory
        django_get_or_create = ('code',)

    code = Sequence(lambda n: f'CAT{n:03d}')
    name = Sequence(lambda n: f'Expense Category {n}')
    is_active = True


class ExpenseFactory(DjangoModelFactory):
    class Meta:
        model = Expense

    category = SubFactory(ExpenseCategoryFactory)
    description = 'Test expense'
    amount = Decimal('500.00')
    date = fuzzy.FuzzyDate(
        fuzzy.datetime.date.today() - fuzzy.datetime.timedelta(days=30),
        fuzzy.datetime.date.today()
    )
    store = SubFactory(StoreFactory)
    recorded_by = SubFactory(UserFactory)


class EmailVerificationTokenFactory(DjangoModelFactory):
    class Meta:
        model = EmailVerificationToken

    user = SubFactory(UserFactory)
    token = Sequence(lambda n: f'token{n:032d}')
    expires_at = LazyAttribute(lambda _: timezone.now() + timedelta(hours=24))


class PasswordResetTokenFactory(DjangoModelFactory):
    class Meta:
        model = PasswordResetToken

    user = SubFactory(UserFactory)
    token = Sequence(lambda n: f'reset{n:032d}')
    expires_at = LazyAttribute(lambda _: timezone.now() + timedelta(hours=1))


# --- Helper functions for complex test scenarios ---

def create_full_order(customer=None, store=None, items_data=None, status='pending'):
    """
    Create an order with items, payments, and debt.
    
    Args:
        customer: Customer instance or None to create new
        store: Store instance or None to create new
        items_data: List of dicts with product, quantity, price
        status: Order status
    
    Returns:
        Order instance
    """
    if customer is None:
        customer = CustomerFactory()
    if store is None:
        store = StoreFactory()
    
    order = OrderFactory(customer=customer, store=store, status=status)
    
    if items_data is None:
        product = ProductFactory(store=store)
        items_data = [{'product': product, 'quantity': 2, 'price': product.price}]
    
    for item_data in items_data:
        OrderItemFactory(order=order, **item_data)
    
    return order


def create_paid_order(customer=None, store=None, amount=None):
    """Create an order with a completed payment."""
    order = create_full_order(customer=customer, store=store)
    if amount is None:
        amount = order.get_total_amount()
    PaymentFactory(order=order, amount=amount, status='completed')
    return order


def create_user_with_role(role, store=None):
    """Create a user with staff profile for given role."""
    user = UserFactory()
    if role == 'admin':
        StaffProfileFactory(user=user, role='admin', store=None)
        user.is_staff = True
        user.is_superuser = True
        user.save()
    elif role == 'manager':
        if store is None:
            store = StoreFactory()
        StaffProfileFactory(user=user, role='manager', store=store)
    else:
        CustomerFactory(user=user)
    return user


def setup_three_tier_users():
    """Create admin, manager, and customer users for permission testing."""
    store = StoreFactory()
    
    admin = create_user_with_role('admin')
    manager = create_user_with_role('manager', store=store)
    customer = create_user_with_role('customer')
    
    return {
        'admin': admin,
        'manager': manager,
        'customer': customer,
        'store': store,
    }