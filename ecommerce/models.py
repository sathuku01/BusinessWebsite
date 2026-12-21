import logging

from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.text import slugify
from django.contrib.auth.models import AbstractUser
from cloudinary.models import CloudinaryField

logger = logging.getLogger(__name__)


def destroy_cloudinary_asset(value):
    """Best-effort deletion of the Cloudinary asset behind a CloudinaryField value."""
    if not value:
        return
    public_id = getattr(value, "public_id", None)
    if not public_id:
        return
    try:
        from cloudinary.uploader import destroy
        destroy(
            public_id,
            type=getattr(value, "type", None) or "upload",
            resource_type=getattr(value, "resource_type", None) or "image",
        )
    except Exception:
        logger.warning("Could not delete Cloudinary asset %r", public_id, exc_info=True)


class User(AbstractUser):
    email = models.EmailField(unique=True)
    email_verified = models.BooleanField(
        default=False,
        help_text="Set to True when email is verified (via link or Google OAuth)"
    )

    class Meta:
        swappable = 'AUTH_USER_MODEL'
        constraints = [
            models.UniqueConstraint(
                models.functions.Lower('email'),
                name='unique_user_email_ci'
            ),
        ]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.username


class EmailVerificationToken(models.Model):
    """Token for email verification after registration."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='email_verification_token'
    )
    token = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(fields=['token']),
        ]

    def is_valid(self):
        from django.utils import timezone
        return timezone.now() < self.expires_at

    def __str__(self):
        return f"Email verification for {self.user.username}"


class PasswordResetToken(models.Model):
    """Token for password reset requests."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='password_reset_token'
    )
    token = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(fields=['token']),
        ]

    def is_valid(self):
        from django.utils import timezone
        return timezone.now() < self.expires_at

    def __str__(self):
        return f"Password reset for {self.user.username}"


class Store(models.Model):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class StaffProfile(models.Model):
    ROLE_CHOICES = [
        ('manager', 'Store Manager'),
        ('admin', 'Admin'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='staff_profile'
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    store = models.ForeignKey(
        Store,
        on_delete=models.PROTECT,
        related_name='staff',
        null=True,
        blank=True
    )
    hire_date = models.DateField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['user__username']

    def __str__(self):
        return f"{self.user.username} - {self.get_role_display()}"

    @property
    def is_manager(self):
        return self.role == 'manager'

    @property
    def is_admin(self):
        return self.role == 'admin'

    def clean(self):
        if self.role == 'manager' and not self.store_id:
            from django.core.exceptions import ValidationError
            raise ValidationError("Managers must be assigned to a store.")

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True, blank=True)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)
            self.slug = base_slug
            # Ensure uniqueness by appending counter if needed
            counter = 1
            while Category.objects.filter(slug=self.slug).exclude(pk=self.pk).exists():
                self.slug = f"{base_slug}-{counter}"
                counter += 1
        super().save(*args, **kwargs)


class Brand(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True, blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)
            self.slug = base_slug
            # Ensure uniqueness by appending counter if needed
            counter = 1
            while Brand.objects.filter(slug=self.slug).exclude(pk=self.pk).exists():
                self.slug = f"{base_slug}-{counter}"
                counter += 1
        super().save(*args, **kwargs)


class Customer(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    phone_number = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    profile_picture = CloudinaryField(
        "profile picture", folder="profile_pics", null=True, blank=True
    )

    def __str__(self):
        return self.user.username


class ProductQuerySet(models.QuerySet):
    """Product query helpers with explicit customer and staff visibility rules."""

    def customer_visible(self):
        """Return active products whose parent, when present, is also active."""
        return self.filter(status=Product.Status.ACTIVE).filter(
            models.Q(parent__isnull=True)
            | models.Q(parent__status=Product.Status.ACTIVE)
        )

    def catalog_products(self):
        """Return root products for storefront listings, never individual variants."""
        return self.customer_visible().filter(parent__isnull=True)


class Product(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        INACTIVE = 'inactive', 'Inactive'

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=14, decimal_places=2)
    stock = models.PositiveIntegerField()
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
        help_text='Publication status; independent of stock availability.',
    )
    parent = models.ForeignKey(
        'self',
        on_delete=models.PROTECT,
        related_name='variations',
        null=True,
        blank=True,
        help_text='Parent product when this record is a variation.',
    )
    variant_attributes = models.JSONField(
        default=dict,
        blank=True,
        help_text='Variation attributes, for example {"size": "M", "colour": "Red"}.',
    )
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name='products')
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name='products')
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name='products')

    objects = ProductQuerySet.as_manager()

    class Meta:
        indexes = [
            models.Index(fields=['store', 'category']),        # admin_products_list filter
            models.Index(fields=['store', 'stock']),           # low stock queries
            models.Index(fields=['store', '-id']),             # recent products
            models.Index(fields=['status'], name='product_status_idx'),
            models.Index(fields=['store', 'status'], name='product_store_status_idx'),
            models.Index(fields=['parent', 'status'], name='product_parent_status_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=['active', 'inactive']),
                name='product_status_valid',
            ),
            models.CheckConstraint(
                condition=~models.Q(parent=models.F('pk')),
                name='product_parent_not_self',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}

        normalized_attributes = {}
        normalized_sources = {}
        if not isinstance(self.variant_attributes, dict):
            errors['variant_attributes'] = 'Variation attributes must be a JSON object.'
        else:
            aliases = {'color': 'colour'}
            for key, value in self.variant_attributes.items():
                if not isinstance(key, str) or not key.strip():
                    errors['variant_attributes'] = 'Variation attribute names must be non-empty strings.'
                    break
                if not isinstance(value, (str, int, float, bool)) or not str(value).strip():
                    errors['variant_attributes'] = 'Variation attribute values must be non-empty scalar values.'
                    break

                normalized_key = key.strip().lower().replace(' ', '_')
                normalized_key = aliases.get(normalized_key, normalized_key)
                if normalized_key in normalized_attributes:
                    errors['variant_attributes'] = (
                        f'Duplicate attribute key "{key}" conflicts with '
                        f'"{normalized_sources[normalized_key]}" after normalization.'
                    )
                    break
                normalized_attributes[normalized_key] = value
                normalized_sources[normalized_key] = key

        if self.parent_id:
            if self.pk and self.parent_id == self.pk:
                errors['parent'] = 'A product cannot be its own parent.'
            else:
                parent = self.parent
                if parent.parent_id:
                    errors['parent'] = 'Variations cannot contain nested variations.'
                elif self.store_id and parent.store_id != self.store_id:
                    errors['parent'] = 'A variation must belong to the same store as its parent.'
                elif self.pk and self.variations.exists():
                    errors['parent'] = 'A parent product cannot be converted into a variation.'

        if self.pk and not self.parent_id:
            if self.variations.exclude(store_id=self.store_id).exists():
                errors['store'] = 'Move or remove variations before changing the parent product store.'

        if errors:
            raise ValidationError(errors)
        if isinstance(self.variant_attributes, dict):
            self.variant_attributes = normalized_attributes

    def save(self, *args, **kwargs):
        if not self.store_id and self.parent_id:
            self.store_id = self.parent.store_id
        elif not self.store_id:
            # Assign default store if none provided
            default_store, _ = Store.objects.get_or_create(
                code='DEFAULT',
                defaults={'name': 'Default Store', 'address': 'Auto-assigned'}
            )
            self.store = default_store
        self.clean()
        super().save(*args, **kwargs)

    @property
    def is_customer_visible(self):
        return self.status == self.Status.ACTIVE and (
            not self.parent_id or self.parent.status == self.Status.ACTIVE
        )

    @property
    def is_variable(self):
        return not self.parent_id and self.variations.exists()

    @property
    def variation_label(self):
        if not self.parent_id or not self.variant_attributes:
            return ''
        return ', '.join(
            f'{key.replace("_", " ").title()}: {value}'
            for key, value in self.variant_attributes.items()
        )

    @property
    def display_name(self):
        if self.variation_label:
            return f'{self.name} ({self.variation_label})'
        return self.name

    def __str__(self):
        return self.display_name


class ProductStatusAudit(models.Model):
    """Append-only history of product publication changes."""

    class Action(models.TextChoices):
        ACTIVATED = 'activated', 'Product activated'
        DEACTIVATED = 'deactivated', 'Product deactivated'
        BULK_ACTIVATED = 'bulk_activated', 'Bulk activation'
        BULK_DEACTIVATED = 'bulk_deactivated', 'Bulk deactivation'

    class Source(models.TextChoices):
        DASHBOARD = 'dashboard', 'Dashboard'
        API = 'api', 'Management API'
        DJANGO_ADMIN = 'django_admin', 'Django admin'

    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        related_name='status_history',
        null=True,
        blank=True,
    )
    product_id_snapshot = models.PositiveBigIntegerField()
    product_name = models.CharField(max_length=100)
    previous_status = models.CharField(max_length=10, choices=Product.Status.choices)
    new_status = models.CharField(max_length=10, choices=Product.Status.choices)
    action = models.CharField(max_length=20, choices=Action.choices)
    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        default=Source.DASHBOARD,
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='product_status_changes',
        null=True,
        blank=True,
    )
    user_id_snapshot = models.PositiveBigIntegerField()
    user_name = models.CharField(max_length=150)
    user_role = models.CharField(max_length=20, choices=StaffProfile.ROLE_CHOICES)
    bulk_operation_id = models.UUIDField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['product', '-created_at'], name='product_status_history_idx'),
            models.Index(fields=['bulk_operation_id', 'created_at'], name='product_status_bulk_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(previous_status__in=['active', 'inactive']),
                name='product_audit_previous_status_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(new_status__in=['active', 'inactive']),
                name='product_audit_new_status_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(action__in=[
                    'activated', 'deactivated', 'bulk_activated', 'bulk_deactivated'
                ]),
                name='product_audit_action_valid',
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('Product status audit records cannot be edited.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Product status audit records cannot be deleted.')

    def __str__(self):
        return (
            f'{self.product_name}: {self.previous_status} to {self.new_status} '
            f'by {self.user_name}'
        )


class Cart(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='cart',
    )
    session_key = models.CharField(max_length=40, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def item_count(self):
        return sum(item.quantity for item in self.items.all())

    @property
    def subtotal(self):
        return sum(item.subtotal for item in self.items.select_related('product'))

    @property
    def total(self):
        return self.subtotal

    def __str__(self):
        if self.user:
            return f"Cart for {self.user.username}"
        return f"Guest cart {self.session_key or self.pk}"


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='cart_items')
    quantity = models.PositiveIntegerField(default=1)
    added_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['cart', 'product'],
                name='unique_cart_product'
            ),
        ]

    @property
    def subtotal(self):
        return self.product.price * self.quantity

    def __str__(self):
        return f"{self.quantity} x {self.product.name}"


class ProductImage(models.Model):
    product = models.ForeignKey(Product, related_name="images", on_delete=models.CASCADE)
    image = CloudinaryField(
        "image",
        null=True,
        blank=True,
        transformation={'quality': 'auto', 'fetch_format': 'auto'}
    )

    def __str__(self):
        return f"Image for {self.product.name}"

    # Remote asset cleanup is handled by the post_delete signal in signals.py,
    # which fires for both instance.delete() and queryset deletes.


class Order(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name='orders')
    order_date = models.DateTimeField(auto_now_add=True)
    shipped_date = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=50, choices=[
        ('pending', 'Pending'),
        ('shipped', 'Shipped'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled')], default='pending')

    class Meta:
        indexes = [
            models.Index(fields=['store', '-order_date']),     # orders_list, reports, dashboard
            models.Index(fields=['customer', '-order_date']),  # customer dashboard
            models.Index(fields=['store', 'status']),          # status breakdown
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=['pending', 'shipped', 'delivered', 'cancelled']),
                name='order_status_valid'
            ),
        ]

    def save(self, *args, **kwargs):
        # Try to infer store from order items if not explicitly set
        if not self.store_id:
            if self.pk:
                first_item = self.items.select_related('product__store').first()
                if first_item and first_item.product.store:
                    self.store = first_item.product.store
            if not self.store_id:
                # Fallback to default store
                default_store, _ = Store.objects.get_or_create(
                    code='DEFAULT',
                    defaults={'name': 'Default Store', 'address': 'Auto-assigned'}
                )
                self.store = default_store
        elif self.store_id and self.store.code == 'DEFAULT' and self.pk:
            # If store was set to DEFAULT but we now have items, try to infer
            first_item = self.items.select_related('product__store').first()
            if first_item and first_item.product.store:
                self.store = first_item.product.store
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Order {self.id} by {self.customer.user.username}"

    def get_total_amount(self):
        """Calculate total order amount from items - uses aggregate for efficiency"""
        from django.db.models import Sum, F, DecimalField
        result = self.items.aggregate(
            total=Sum(F('price') * F('quantity'), output_field=DecimalField(max_digits=18, decimal_places=2))
        )
        return result['total'] or 0

    def get_total_paid(self):
        """Calculate total completed + pending payments - uses aggregate"""
        from django.db.models import Sum
        result = self.payments.filter(status__in=['completed', 'pending']).aggregate(
            total=Sum('amount')
        )
        return result['total'] or 0

    def get_outstanding_balance(self):
        """Calculate outstanding balance (total - paid)"""
        balance = self.get_total_amount() - self.get_total_paid()
        return max(balance, 0)

    def get_debt_outstanding_balance(self):
        """Return outstanding balance from the order's Debt record.

        ``Debt`` only counts completed payments, so this keeps per-order
        balance displays consistent with the dashboard and debts page.
        """
        debt = self.debt_set.first()
        if debt is not None:
            return debt.outstanding_balance

        from django.db.models import Sum
        total_paid = self.payments.filter(status='completed').aggregate(
            total=Sum('amount')
        )['total'] or 0
        return max(self.get_total_amount() - total_paid, 0)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()
    price = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['order', 'product'],
                name='unique_order_product'
            ),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.product.name} in Order {self.order.id}"

    @property
    def total(self):
        return self.price * self.quantity

    def clean(self):
        #  Prevent ordering more than available stock
        if self.pk:
            # If updating, include old quantity back before validation
            old_quantity = OrderItem.objects.get(pk=self.pk).quantity
            available_stock = self.product.stock + old_quantity
        else:
            available_stock = self.product.stock

        if self.quantity > available_stock:
            raise ValidationError("Insufficient stock.")

    def save(self, *args, **kwargs):
        # Run validation and stock update atomically with row locking
        from django.db import transaction
        from django.db.models import F

        with transaction.atomic():
            # Lock the product row for update
            product = Product.objects.select_for_update().get(pk=self.product.pk)

            # Determine if this is a new object (before save)
            is_new = self.pk is None

            # Run validation
            if not is_new:
                # If updating, restore old quantity before checking
                old_quantity = OrderItem.objects.get(pk=self.pk).quantity
                available_stock = product.stock + old_quantity
            else:
                available_stock = product.stock

            if self.quantity > available_stock:
                raise ValidationError("Insufficient stock.")

            super().save(*args, **kwargs)

            # Subtract new quantity safely using F() expression to avoid race conditions
            if not is_new:
                # If updating, restore old quantity before subtracting
                old_quantity = OrderItem.objects.get(pk=self.pk).quantity
                Product.objects.filter(pk=product.pk).update(stock=F('stock') + old_quantity)

            Product.objects.filter(pk=product.pk).update(stock=F('stock') - self.quantity)
            # Refresh product instance if needed later
            product.refresh_from_db()

    def delete(self, *args, **kwargs):
        # Restore stock when item is removed atomically
        from django.db import transaction
        from django.db.models import F

        with transaction.atomic():
            Product.objects.filter(pk=self.product.pk).update(stock=F('stock') + self.quantity)
            super().delete(*args, **kwargs)


class Payment(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='payments')
    payment_date = models.DateTimeField(auto_now_add=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_method = models.CharField(
        max_length=50,
        choices=[('cash','Cash'), ('mpesa', 'M-pesa'), ('bank', 'Bank Transfer')],
        default='cash'
    )
    status = models.CharField(
        max_length=50,
        choices=[('pending', 'Pending'), ('completed', 'Completed')],
        default='pending'
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='payments_created')

    class Meta:
        indexes = [
            models.Index(fields=['order', '-payment_date']),   # payment_list
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=['pending', 'completed']),
                name='payment_status_valid'
            ),
            models.CheckConstraint(
                condition=models.Q(payment_method__in=['cash', 'mpesa', 'bank']),
                name='payment_method_valid'
            ),
        ]

    def clean(self):
        # Exclude current payment when editing - use aggregate for efficiency
        from django.db.models import Sum
        total_paid_excluding_current = self.order.payments.exclude(pk=self.pk).aggregate(
            total=Sum('amount')
        )['total'] or 0
        new_total_paid = total_paid_excluding_current + self.amount

        if new_total_paid > self.order.get_total_amount():
            raise ValidationError(
                f"Payment exceeds order total ({self.order.get_total_amount()}). "
                f"Max allowed is {self.order.get_total_amount() - total_paid_excluding_current}."
            )

    def save(self, *args, **kwargs):
        self.clean()  # run validation before saving
        
        # If status is explicitly set to 'completed', respect it
        # Only auto-calculate status if it's not explicitly set to 'completed'
        if self.status != 'completed':
            from django.db.models import Sum
            total_paid = self.order.payments.aggregate(total=Sum('amount'))['total'] or 0
            # Include this payment if it's new (not yet in DB)
            if not self.pk:
                total_paid += self.amount
            
            # Determine if order is fully paid
            order_fully_paid = total_paid >= self.order.get_total_amount()
            
            if order_fully_paid:
                self.status = 'completed'
                # Also update all other pending payments for this order to completed
                # Use select_for_update to ensure visibility in same transaction
                from django.db.models import F
                self.order.payments.filter(status='pending').update(status='completed')
            else:
                self.status = 'pending'
        
        super().save(*args, **kwargs)
        
        # After save, if order is now fully paid, recalculate debt for all payments
        # This ensures debt is recalculated even if bulk update didn't trigger signals
        if self.status == 'completed':
            from django.db.models import Sum
            total_paid = self.order.payments.aggregate(total=Sum('amount'))['total'] or 0
            if total_paid >= self.order.get_total_amount():
                # Trigger debt recalculation
                from .signals import update_debt_after_payment
                update_debt_after_payment(Payment, self, created=False)

    def __str__(self):
        return f"{self.amount} via {self.payment_method} for Order {self.order.id}"


class DebtQuerySet(models.QuerySet):
    """Query helpers for customer debt visibility."""

    def unpaid_for(self, user):
        """Return unpaid debts with a positive balance for the given user."""
        if not getattr(user, 'is_authenticated', False):
            return self.none()
        return self.filter(
            customer__user=user,
            is_paid=False,
            outstanding_balance__gt=0,
        )


class Debt(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='debts')
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    outstanding_balance = models.DecimalField(max_digits=14, decimal_places=2)
    paid_at = models.DateField(null=True, blank=True)
    is_paid = models.BooleanField(default=False)

    objects = DebtQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['order', 'customer'],
                name='unique_debt_per_order_customer'
            ),
            models.CheckConstraint(
                condition=models.Q(outstanding_balance__gte=0),
                name='debt_balance_nonnegative'
            ),
        ]
        indexes = [
            models.Index(fields=['customer', 'is_paid']),      # debts_list filter
            models.Index(fields=['order', 'is_paid']),         # debt lookup
            # NO index on ['customer', 'order'] — UniqueConstraint creates it
            models.Index(fields=['is_paid', '-outstanding_balance']), # top_debtors (global)
        ]

    def calculate_outstanding_balance(self):
        # Sum of payments (only completed ones should reduce debt)
        total_paid = sum(
            payment.amount for payment in self.order.payments.filter(status='completed')
        )

        # Total order amount = sum of items
        total_order_amount = sum(
            item.price * item.quantity for item in self.order.items.all()
        )

        # Clamp balance at zero
        balance = total_order_amount - total_paid
        outstanding_balance = max(balance, 0)

        # Determine paid status and date
        if outstanding_balance == 0:
            is_paid = True
            from django.utils import timezone
            paid_at = timezone.now().date() if not self.paid_at else self.paid_at
        else:
            is_paid = False
            paid_at = None

        # Use QuerySet.update() to avoid triggering post_save signals recursively
        # self.save() would trigger signals -> calculate_outstanding_balance() -> infinite loop
        Debt.objects.filter(pk=self.pk).update(
            outstanding_balance=outstanding_balance,
            is_paid=is_paid,
            paid_at=paid_at
        )
        # Refresh instance to reflect updated values
        self.refresh_from_db()

    def __str__(self):
        return f"Debt of {self.outstanding_balance} for {self.customer.user.username}"


class StockAdjustment(models.Model):
    ADJUSTMENT_TYPES = [('increase', 'Increase'), ('decrease', 'Decrease')]
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='stock_adjustments')
    adjusted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    adjustment_type = models.CharField(max_length=10, choices=ADJUSTMENT_TYPES)
    quantity = models.PositiveIntegerField()
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['product', '-created_at']),   # audit trail
        ]

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)
        
        if is_new:
            from django.db.models import F
            if self.adjustment_type == 'increase':
                Product.objects.filter(pk=self.product.pk).update(stock=F('stock') + self.quantity)
            else:
                # Prevent stock from going below zero
                Product.objects.filter(pk=self.product.pk).update(
                    stock=models.Case(
                        models.When(stock__gte=self.quantity, then=F('stock') - self.quantity),
                        default=0,
                        output_field=models.PositiveIntegerField()
                    )
                )

    def __str__(self):
        return f"{self.adjustment_type} {self.quantity} for {self.product.name}"


class Supplier(models.Model):
    name = models.CharField(max_length=100)
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)

    def __str__(self):
        return self.name


class Consignment(models.Model):
    reference_number = models.CharField(max_length=100, unique=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name='consignments', null=True, blank=True)
    date_received = models.DateField()
    freight_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    customs_tax = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    other_expenses = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ['-date_received']
        indexes = [
            models.Index(fields=['store', '-date_received']),  # consignment_list
        ]

    def __str__(self):
        return f"Consignment {self.reference_number}"

    def get_total_cost(self):
        return sum(item.total_cost for item in self.items.all())

    def get_total_quantity(self):
        return sum(item.quantity for item in self.items.all())


class ConsignmentItem(models.Model):
    consignment = models.ForeignKey(Consignment, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()
    units_per_box = models.PositiveIntegerField(default=1)
    cost_per_box = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cost_per_unit = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.quantity} x {self.product.name}"

    @property
    def total_cost(self):
        if self.units_per_box > 0:
            boxes = self.quantity // self.units_per_box
            remaining_units = self.quantity % self.units_per_box
            return boxes * self.cost_per_box + remaining_units * self.cost_per_unit
        return self.quantity * self.cost_per_unit


class ExpenseCategory(models.Model):
    """Extensible expense categories - replaces hardcoded EXPENSE_CATEGORIES."""
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = "Expense categories"

    def __str__(self):
        return self.name


class Expense(models.Model):
    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name='expenses',
        help_text="Expense category (manageable via admin)"
    )
    description = models.CharField(max_length=200, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    date = models.DateField()
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name='expenses', null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        ordering = ['-date']
        indexes = [
            models.Index(fields=['store', '-date']),           # expense_list, reports
            models.Index(fields=['store', 'category']),        # category breakdown
        ]

    def __str__(self):
        return f"{self.category.name}: KSh {self.amount}"