from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm, PasswordChangeForm, SetPasswordForm
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from .models import Product, OrderItem, Payment, Customer, Consignment, ConsignmentItem, Expense, Supplier, Store
from .validators import validate_disposable_email, DISPOSABLE_EMAIL_ERROR_MESSAGE
from .widgets import PasswordToggleWidget

User = get_user_model()


class CustomUserCreationForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'you@example.com'})
    )
    first_name = forms.CharField(
        max_length=30, required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'John'})
    )
    last_name = forms.CharField(
        max_length=30, required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Doe'})
    )
    phone_number = forms.CharField(
        max_length=20, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+254 700 000 000', 'type': 'tel'})
    )
    address = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Your address'})
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget = forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Choose a username'})
        self.fields['password1'].widget = PasswordToggleWidget(attrs={'class': 'form-control', 'placeholder': 'Create a password'})
        self.fields['password2'].widget = PasswordToggleWidget(attrs={'class': 'form-control', 'placeholder': 'Repeat your password'})

    def clean_email(self):
        """Validate email is not from a disposable provider."""
        email = self.cleaned_data.get("email")
        if email:
            try:
                validate_disposable_email(email)
            except ValidationError:
                raise ValidationError(DISPOSABLE_EMAIL_ERROR_MESSAGE)
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        # Ensure password is hashed (UserCreationForm handles this in super().save()
        # but we call with commit=False so we need to ensure it's set)
        if commit:
            user.save()
            customer = user.customer
            customer.phone_number = self.cleaned_data.get("phone_number", "")
            customer.address = self.cleaned_data.get("address", "")
            customer.save()
        return user


class CustomAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter your username', 'autofocus': True})
    )
    password = forms.CharField(
        widget=PasswordToggleWidget(attrs={'class': 'form-control', 'placeholder': 'Enter your password'})
    )


class CustomPasswordChangeForm(PasswordChangeForm):
    """Password change form with visibility toggle widget."""
    old_password = forms.CharField(
        label="Old password",
        widget=PasswordToggleWidget(attrs={'class': 'form-control', 'placeholder': 'Current password'})
    )
    new_password1 = forms.CharField(
        label="New password",
        widget=PasswordToggleWidget(attrs={'class': 'form-control', 'placeholder': 'New password'})
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        widget=PasswordToggleWidget(attrs={'class': 'form-control', 'placeholder': 'Confirm new password'})
    )


class CustomSetPasswordForm(SetPasswordForm):
    """Set password form (for password reset) with visibility toggle widget."""
    new_password1 = forms.CharField(
        label="New password",
        widget=PasswordToggleWidget(attrs={'class': 'form-control', 'placeholder': 'New password'})
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        widget=PasswordToggleWidget(attrs={'class': 'form-control', 'placeholder': 'Confirm new password'})
    )


class ProductChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        image = obj.images.first()
        if image and image.image:
            return f'<img src="{image.image.url}" style="height:40px;width:auto;"> {obj.name}'
        return obj.name


class OrderForm(forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.customer_visible(),
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    quantity = forms.IntegerField(
        min_value=1,
        widget=forms.NumberInput(attrs={'class': 'form-control'})
    )


class OrderItemForm(forms.ModelForm):
    class Meta:
        model = OrderItem
        fields = ['product', 'quantity']


class PaymentForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ['order', 'amount', 'payment_method', 'notes']


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name", "description", "price", "stock", "category", "brand",
            "store", "parent", "variant_attributes",
        ]
        widgets = {
            "name": forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g Samsung Galaxy S22'}),
            "description": forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Describe the product'}),
            "price": forms.NumberInput(attrs={'class': 'form-control', 'placeholder': '0.00', 'step': '0.01', 'min': '0'}),
            "stock": forms.NumberInput(attrs={'class': 'form-control', 'placeholder': '0', 'min': '0'}),
            "category": forms.Select(attrs={'class': 'form-select'}),
            "brand": forms.Select(attrs={'class': 'form-select'}),
            "store": forms.Select(attrs={'class': 'form-select'}),
            "parent": forms.Select(attrs={'class': 'form-select'}),
            "variant_attributes": forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': '{"size": "M", "colour": "Red"}',
            }),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        parent_queryset = Product.objects.filter(parent__isnull=True).order_by('name')
        if self.instance and self.instance.pk:
            parent_queryset = parent_queryset.exclude(pk=self.instance.pk)

        # For managers, limit store and parent choices to their store.
        if user and hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            store = user.staff_profile.store
            self.fields['store'].queryset = Store.objects.filter(pk=store.pk)
            self.fields['store'].initial = store
            parent_queryset = parent_queryset.filter(store=store)
            # Use hidden input instead of disabled so value is submitted in POST
            self.fields['store'].widget = forms.HiddenInput()
            # Store is set in view for managers, not required in form
            self.fields['store'].required = False

        self.fields['parent'].queryset = parent_queryset
        self.fields['variant_attributes'].help_text = (
            'Optional JSON object for variations, for example '
            '{"size": "M", "colour": "Red"}.'
        )


class ConsignmentForm(forms.ModelForm):
    class Meta:
        model = Consignment
        fields = ['reference_number', 'supplier', 'date_received', 'freight_cost', 'customs_tax', 'other_expenses', 'store']
        widgets = {
            'reference_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g CON-2024-001'}),
            'supplier': forms.Select(attrs={'class': 'form-select'}),
            'date_received': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'freight_cost': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'customs_tax': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'other_expenses': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'store': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        # For managers, limit store choices to their store
        if user and hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            self.fields['store'].queryset = Store.objects.filter(pk=user.staff_profile.store.pk)
            self.fields['store'].initial = user.staff_profile.store
            self.fields['store'].widget.attrs['disabled'] = True


class ConsignmentItemForm(forms.ModelForm):
    class Meta:
        model = ConsignmentItem
        fields = ['product', 'quantity', 'units_per_box', 'cost_per_box', 'cost_per_unit']
        widgets = {
            'product': forms.Select(attrs={'class': 'form-select'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'}),
            'units_per_box': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'}),
            'cost_per_box': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'cost_per_unit': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
        }


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ['category', 'description', 'amount', 'date', 'store']
        widgets = {
            'category': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional description'}),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'store': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        # For managers, limit store choices to their store
        if user and hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            self.fields['store'].queryset = Store.objects.filter(pk=user.staff_profile.store.pk)
            self.fields['store'].initial = user.staff_profile.store
            self.fields['store'].widget.attrs['disabled'] = True


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ['name', 'contact_person', 'phone', 'email', 'address']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Supplier name'}),
            'contact_person': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contact person'}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+254 700 000 000'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'email@example.com'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Address'}),
        }