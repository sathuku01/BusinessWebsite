from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from .models import Customer, Product, Order, OrderItem, Payment, Debt

class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = '__all__'

class ProductSerializer(serializers.ModelSerializer):
    stock = serializers.IntegerField(min_value=0)

    class Meta:
        model = Product
        fields = [
            'id', 'name', 'description', 'price', 'stock', 'status',
            'parent', 'variant_attributes', 'category', 'brand', 'store',
        ]
        read_only_fields = ('status',)
        extra_kwargs = {
            'store': {'required': False},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance is not None:
            self.fields['stock'].read_only = True

        request = self.context.get('request')
        user = getattr(request, 'user', None)
        profile = getattr(user, 'staff_profile', None)
        if profile and profile.role == 'manager':
            self.fields['store'].read_only = True

    def validate(self, attrs):
        if 'status' in self.initial_data:
            raise serializers.ValidationError({
                'status': (
                    'Product status cannot be changed directly. Use the '
                    'activate/deactivate endpoints or the bulk-status endpoint.'
                )
            })

        request = self.context.get('request')
        user = getattr(request, 'user', None)
        profile = getattr(user, 'staff_profile', None)
        instance = self.instance or Product()

        if profile and profile.role == 'manager':
            manager_store = instance.store if self.instance else profile.store
            instance.store = manager_store

        for field_name, value in attrs.items():
            setattr(instance, field_name, value)

        if (
            instance.parent_id
            and instance.store_id
            and instance.parent.store_id != instance.store_id
        ):
            raise serializers.ValidationError({
                'parent': 'A variation must belong to your store and its parent store.'
            })

        try:
            instance.clean()
        except DjangoValidationError as exc:
            if hasattr(exc, 'message_dict'):
                raise serializers.ValidationError(exc.message_dict)
            raise serializers.ValidationError({'non_field_errors': exc.messages})

        return attrs


class BulkProductStatusSerializer(serializers.Serializer):
    product_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )
    status = serializers.ChoiceField(choices=Product.Status.choices)

class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = '__all__'

class PaymentSerializer(serializers.ModelSerializer):
    outstanding_balance = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = ['id', 'order', 'amount', 'payment_method', 'status', 'payment_date', 'notes', 'created_by', 'outstanding_balance']

    def get_outstanding_balance(self, obj):
        return obj.order.get_outstanding_balance()

class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    total_amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    total_paid = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    outstanding_balance = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Order
        fields = '__all__'

    def get_total_amount(self, obj):
        return obj.get_total_amount()

    def get_total_paid(self, obj):
        return obj.get_total_paid()

    def get_outstanding_balance(self, obj):
        return obj.get_outstanding_balance()

class DebtSerializer(serializers.ModelSerializer):
    order = OrderSerializer(read_only=True)
    customer = CustomerSerializer(read_only=True)
    class Meta:
        model = Debt
        fields = '__all__'