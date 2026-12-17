from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils.html import format_html
from .models import (
    Customer, Product, ProductStatusAudit, ProductImage, Order, OrderItem,
    Payment, Debt, Category, Brand, Supplier, Consignment, ConsignmentItem,
    Expense, Cart, CartItem,
)
from .services import bulk_change_product_status

# --- Category & Brand ---
@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)
    prepopulated_fields = {'slug': ('name',)}

@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ('name',)
    prepopulated_fields = {'slug': ('name',)}

# --- Supplier ---
@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'contact_person', 'phone')
    search_fields = ('name', 'contact_person')

# --- Consignment ---
class ConsignmentItemInline(admin.TabularInline):
    model = ConsignmentItem
    extra = 1
    autocomplete_fields = ['product']

@admin.register(Consignment)
class ConsignmentAdmin(admin.ModelAdmin):
    list_display = ('reference_number', 'supplier', 'date_received', 'get_total_quantity', 'get_total_cost')
    list_filter = ('date_received', 'supplier')
    search_fields = ('reference_number',)
    inlines = [ConsignmentItemInline]
    date_hierarchy = 'date_received'

# --- Expense ---
@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ('category', 'description', 'amount', 'date', 'recorded_by')
    list_filter = ('category', 'date')
    search_fields = ('description',)

# --- Customer ---
@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('user', 'phone_number', 'address')
    search_fields = ('user__username',)

# --- Cart ---
@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'session_key', 'item_count', 'total', 'created_at', 'updated_at')
    list_filter = ('created_at',)
    search_fields = ('user__username', 'session_key')
    readonly_fields = ('item_count', 'total')


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'cart', 'product', 'quantity', 'subtotal', 'updated_at')
    list_filter = ('product__category',)
    search_fields = ('product__name',)
    autocomplete_fields = ['product']


# --- Product Images Inline ---
class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    readonly_fields = ("image_preview",)

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="height:80px;width:auto;" />', obj.image.url)
        return "No image"
    image_preview.short_description = "Preview"

# --- Product ---
@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "id", "name", "parent", "category", "brand", "price", "stock", "status",
    )
    search_fields = ("name", "category__name", "brand__name")
    list_filter = ("status", "store", "category", "brand", "price")
    inlines = [ProductImageInline]
    readonly_fields = ("stock", "status")
    actions = ("activate_products", "deactivate_products")

    def image_preview(self, obj):
        # Show first image preview if exists
        first_image = obj.images.first()
        if first_image and first_image.image:
            return format_html('<img src="{}" style="max-height:200px;" />', first_image.image.url)
        return "No image uploaded"
    image_preview.short_description = "Current Image"

    def _change_status(self, request, queryset, target_status):
        try:
            result = bulk_change_product_status(
                product_ids=list(queryset.values_list('pk', flat=True)),
                target_status=target_status,
                actor=request.user,
                queryset=Product.objects.all(),
                source='django_admin',
            )
        except ValidationError as exc:
            self.message_user(
                request,
                ' '.join(exc.messages),
                level=messages.ERROR,
            )
            return
        self.message_user(
            request,
            f'{result.updated_count} products updated; '
            f'{result.unchanged_count} already had the requested status.',
            level=messages.SUCCESS,
        )
        if result.errors:
            self.message_user(
                request,
                f'{len(result.errors)} products could not be updated.',
                level=messages.WARNING,
            )

    @admin.action(description='Activate selected products')
    def activate_products(self, request, queryset):
        self._change_status(request, queryset, Product.Status.ACTIVE)

    @admin.action(description='Deactivate selected products')
    def deactivate_products(self, request, queryset):
        self._change_status(request, queryset, Product.Status.INACTIVE)

    def has_delete_permission(self, request, obj=None):
        if obj and obj.variations.exists():
            return False
        return super().has_delete_permission(request, obj)

    def delete_model(self, request, obj):
        if obj.variations.exists():
            self.message_user(
                request,
                'Parents with variations cannot be deleted; deactivate them instead.',
                level=messages.WARNING,
            )
            return
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        protected_ids = queryset.filter(
            variations__isnull=False
        ).distinct().values_list('pk', flat=True)
        protected_count = protected_ids.count()
        if protected_count:
            self.message_user(
                request,
                f'{protected_count} parents with variations were not deleted; '
                'deactivate them instead.',
                level=messages.WARNING,
            )
        super().delete_queryset(
            request,
            queryset.exclude(pk__in=protected_ids),
        )


@admin.register(ProductStatusAudit)
class ProductStatusAuditAdmin(admin.ModelAdmin):
    list_display = (
        'product_name', 'previous_status', 'new_status', 'action',
        'user_name', 'user_role', 'source', 'bulk_operation_id', 'created_at',
    )
    list_filter = ('action', 'new_status', 'user_role', 'source', 'created_at')
    search_fields = ('product_name', 'product_id_snapshot', 'user_name')
    readonly_fields = (
        'product', 'product_id_snapshot', 'product_name', 'previous_status',
        'new_status', 'action', 'source', 'changed_by', 'user_id_snapshot',
        'user_name', 'user_role', 'bulk_operation_id', 'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_view_permission(self, request, obj=None):
        return (
            request.user.is_active
            and request.user.is_staff
            and (
                request.user.is_superuser
                or request.user.has_perm('ecommerce.view_productstatusaudit')
            )
        )

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

# --- Inline definitions ---
class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0

class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0

# --- Order ---
@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'customer', 'order_date', 'status',
        'get_total_amount', 'get_total_paid', 'get_outstanding_balance'
    )
    list_filter = ('status', 'order_date')
    search_fields = ('customer__user__username',)
    inlines = [OrderItemInline, PaymentInline]

# --- Debt ---
@admin.register(Debt)
class DebtAdmin(admin.ModelAdmin):
    list_display = ('customer', 'order', 'outstanding_balance', 'is_paid', 'paid_at')
    list_filter = ('is_paid',)
    search_fields = ('customer__user__username',)