import json
import logging
from functools import wraps
from django.db.models import Sum, Count, Q, DecimalField, ProtectedError, F
from datetime import date
from dateutil.relativedelta import relativedelta
from rest_framework import viewsets, status as drf_status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.contrib.auth import get_user_model
from django.db import transaction, IntegrityError
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.conf import settings
from decimal import Decimal

from .models import Customer, Product, Order, OrderItem, Payment, Debt, ProductImage, StockAdjustment, Category, Brand, Supplier, Consignment, ConsignmentItem, Expense, Store, StaffProfile, CartItem
from .forms import OrderForm, PaymentForm, ProductForm, CustomUserCreationForm, CustomAuthenticationForm, ConsignmentForm, ConsignmentItemForm, ExpenseForm, SupplierForm
from .cart import (
    UNAVAILABLE_PRODUCT_MESSAGE,
    add_item_to_cart,
    clear_cart,
    create_order_from_cart,
    get_cart_for_request,
    get_or_create_user_cart,
    merge_guest_cart_into_user_cart,
    remove_cart_item,
    set_cart_item_quantity,
    validate_cart_stock,
)

from .serializers import (
    CustomerSerializer, ProductSerializer, BulkProductStatusSerializer,
    OrderSerializer, OrderItemSerializer, PaymentSerializer, DebtSerializer
)
from .services import bulk_change_product_status, change_product_status
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import login, authenticate, logout
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect, Http404, HttpResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.cache import never_cache
from django.contrib import messages
from django.core.exceptions import ValidationError

from .decorators import manager_required, admin_required, store_manager_required
from .permissions import IsManagerOrAdmin, IsAdmin, IsStoreManager

# -------------------
# Helpers
# -------------------
def checkout_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if request.user.is_authenticated:
            return view_func(request, *args, **kwargs)
        # Store intended checkout URL to return after successful login/registration
        request.session['checkout_next'] = request.get_full_path()
        messages.warning(request, 'Please log in or create an account to complete checkout. Your cart will be saved.')
        return redirect_to_login(request.get_full_path(), login_url='login')
    return wrapped


def get_safe_redirect_url(request, fallback='dashboard'):
    redirect_to = (
        request.POST.get('next')
        or request.GET.get('next')
        or request.session.pop('checkout_next', None)
    )
    if redirect_to and url_has_allowed_host_and_scheme(
        url=redirect_to,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect_to
    return fallback


def rate_limit(key_prefix: str, max_requests: int = 10, window: int = 300):
    """
    Simple rate limiter using Django cache.
    :param key_prefix: Prefix for cache key (e.g., 'login', 'register')
    :param max_requests: Maximum requests allowed in window
    :param window: Time window in seconds (default 5 minutes)
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if request.method != 'POST':
                return view_func(request, *args, **kwargs)
            
            # Use IP address as identifier (handle X-Forwarded-For for proxies)
            xff = request.META.get('HTTP_X_FORWARDED_FOR')
            if xff:
                ip = xff.split(',')[0].strip()
            else:
                ip = request.META.get('REMOTE_ADDR', 'unknown')
            cache_key = f"ratelimit:{key_prefix}:{ip}"
            
            current = cache.get(cache_key, 0)
            if current >= max_requests:
                return HttpResponse(
                    "Too many requests. Please try again later.",
                    status=429
                )
            
            cache.set(cache_key, current + 1, window)
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator


def health_check(request) -> JsonResponse:
    """
    Health check endpoint for load balancers / orchestration.
    Returns 200 if database is accessible, 503 otherwise.
    """
    import logging
    from django.db import connection
    from django.http import JsonResponse
    
    logger = logging.getLogger(__name__)
    
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"status": "healthy", "database": "connected"})
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return JsonResponse(
            {"status": "unhealthy", "database": "disconnected"},
            status=503
        )


# -------------------
# DRF ViewSets
# -------------------
class CustomerViewSet(viewsets.ModelViewSet):
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin'):
            return Customer.objects.all()
        return Customer.objects.filter(user=user)


class ProductViewSet(viewsets.ModelViewSet):
    serializer_class = ProductSerializer
    permission_classes = [IsManagerOrAdmin]

    def _store_scoped_queryset(self):
        queryset = Product.objects.select_related(
            'store', 'category', 'brand', 'parent'
        )
        user = self.request.user
        if hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            return queryset.filter(store=user.staff_profile.store)
        return queryset

    def get_queryset(self):
        queryset = self._store_scoped_queryset()
        status_filter = self.request.query_params.get('status', 'all')
        if status_filter not in {'all', *Product.Status.values}:
            raise DRFValidationError({
                'status': 'Use all, active, or inactive.'
            })
        if status_filter != 'all':
            queryset = queryset.filter(status=status_filter)
        return queryset

    def destroy(self, request, *args, **kwargs):
        product = self.get_object()
        if product.variations.exists():
            return Response(
                {
                    'detail': (
                        'This product has variations and cannot be deleted. '
                        'Deactivate it instead to hide it and all its variations.'
                    )
                },
                status=drf_status.HTTP_409_CONFLICT,
            )
        return super().destroy(request, *args, **kwargs)

    def perform_create(self, serializer):
        user = self.request.user
        if hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            serializer.save(store=user.staff_profile.store)
        else:
            serializer.save()

    def perform_update(self, serializer):
        user = self.request.user
        if hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            serializer.save(store=user.staff_profile.store)
        else:
            serializer.save()

    def _change_status(self, request, target_status):
        result = change_product_status(
            product=self.get_object(),
            target_status=target_status,
            actor=request.user,
            source='api',
        )
        return Response({
            'changed': result.changed,
            'product': self.get_serializer(result.product).data,
        })

    @action(detail=True, methods=['post'])
    def activate(self, request, pk=None):
        return self._change_status(request, Product.Status.ACTIVE)

    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        return self._change_status(request, Product.Status.INACTIVE)

    @action(detail=False, methods=['post'], url_path='bulk-status')
    def bulk_status(self, request):
        serializer = BulkProductStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = bulk_change_product_status(
                product_ids=serializer.validated_data['product_ids'],
                target_status=serializer.validated_data['status'],
                actor=request.user,
                queryset=self._store_scoped_queryset(),
                source='api',
            )
        except ValidationError as exc:
            raise DRFValidationError({'detail': exc.messages})
        updated_products = [
            self.get_serializer(change.product).data
            for change in result.results
            if change.changed
        ]
        response_data = {
            'operation_id': str(result.operation_id),
            'status': result.target_status,
            'updated_count': result.updated_count,
            'unchanged_count': result.unchanged_count,
            'updated_products': updated_products,
            'errors': result.errors,
        }
        if result.errors and result.results:
            response_status = drf_status.HTTP_207_MULTI_STATUS
        elif result.errors:
            response_status = drf_status.HTTP_400_BAD_REQUEST
        else:
            response_status = drf_status.HTTP_200_OK
        return Response(response_data, status=response_status)


class OrderViewSet(viewsets.ModelViewSet):
    serializer_class = OrderSerializer
    permission_classes = [IsManagerOrAdmin]

    def get_queryset(self):
        qs = Order.objects.select_related('store', 'customer__user')
        user = self.request.user
        if hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            return qs.filter(store=user.staff_profile.store)
        return qs


class OrderItemViewSet(viewsets.ModelViewSet):
    serializer_class = OrderItemSerializer
    permission_classes = [IsManagerOrAdmin]

    def get_queryset(self):
        qs = OrderItem.objects.select_related('order', 'product__store', 'product__category', 'product__brand')
        user = self.request.user
        if hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            return qs.filter(order__store=user.staff_profile.store)
        return qs


class PaymentViewSet(viewsets.ModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsManagerOrAdmin]

    def get_queryset(self):
        qs = Payment.objects.select_related('order__store', 'order__customer__user', 'created_by')
        user = self.request.user
        if hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            return qs.filter(order__store=user.staff_profile.store)
        return qs


class DebtViewSet(viewsets.ModelViewSet):
    serializer_class = DebtSerializer
    permission_classes = [IsManagerOrAdmin]

    def get_queryset(self):
        qs = Debt.objects.select_related('order__store', 'customer__user')
        user = self.request.user
        if hasattr(user, 'staff_profile') and user.staff_profile.role == 'manager':
            return qs.filter(order__store=user.staff_profile.store)
        return qs

csp_logger = logging.getLogger("csp.violations")

CSP_REPORT_MAX_BYTES = 8192


# Browsers POST violation reports cross-origin with no CSRF token, so this endpoint
# cannot be protected; it only logs and never reflects the report back.
@csrf_exempt
@require_POST
def csp_report_view(request):
    # Strict Content-Type validation
    content_type = request.META.get('CONTENT_TYPE', '')
    if not content_type.startswith(('application/csp-report', 'application/reports+json')):
        return HttpResponse(status=415)
    
    # Size validation
    if int(request.META.get("CONTENT_LENGTH") or 0) > CSP_REPORT_MAX_BYTES:
        return HttpResponse(status=413)
    
    try:
        report = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    
    csp_report = report.get("csp-report", report)
    
    # Validate required fields (document-uri is optional per CSP spec)
    if not all(k in csp_report for k in ("violated-directive", "blocked-uri")):
        return HttpResponse(status=400)
    
    blocked_uri = csp_report.get("blocked-uri", "?")
    violated_directive = csp_report.get("violated-directive", "?")
    document_uri = csp_report.get("document-uri", "?")
    source_file = csp_report.get("source-file", "?")
    
    # Structured log (JSON for ELK/Sentry)
    csp_logger.warning(
        "CSP violation: %s blocked by %s",
        blocked_uri, violated_directive,
        extra={
            "blocked_uri": blocked_uri,
            "violated_directive": violated_directive,
            "document_uri": document_uri,
            "source_file": source_file,
        }
    )
    
    # Aggregated alert (counter, not email) - avoids spam
    critical_directives = {'script-src', 'object-src', 'frame-ancestors', 'base-uri'}
    if any(d in violated_directive for d in critical_directives):
        try:
            from django.core.cache import cache
            # Use add then incr to ensure TTL is set on first increment
            cache.add("csp_critical_violations_1h", 0, 3600)  # 1 hour TTL
            cache.incr("csp_critical_violations_1h")
        except Exception:
            pass
    
    return HttpResponse(status=204)


@rate_limit('register', max_requests=5, window=300)
def register_view(request):
    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    user = form.save()
                    # Create email verification token
                    import secrets
                    from django.utils import timezone
                    from datetime import timedelta
                    from .models import EmailVerificationToken
                    
                    token = secrets.token_urlsafe(32)
                    expires_at = timezone.now() + timedelta(hours=24)
                    EmailVerificationToken.objects.create(
                        user=user,
                        token=token,
                        expires_at=expires_at
                    )
                    
                    # Send verification email (if email backend configured)
                    from django.core.mail import send_mail
                    from django.conf import settings
                    verification_url = request.build_absolute_uri(
                        reverse('verify_email', kwargs={'token': token})
                    )
                    try:
                        send_mail(
                            'Verify your BizStore account',
                            f'Click the link to verify your email: {verification_url}\n\nThis link expires in 24 hours.',
                            settings.DEFAULT_FROM_EMAIL if hasattr(settings, 'DEFAULT_FROM_EMAIL') else None,
                            [user.email],
                            fail_silently=True,
                        )
                    except Exception:
                        pass  # Fail silently if email not configured
                    
                    login(
                        request,
                        user,
                        backend='django.contrib.auth.backends.ModelBackend',
                    )
                    messages.success(
                        request,
                        "Account created successfully! You're signed in. "
                        'Please check your email to verify your account.'
                    )
                    return redirect(get_safe_redirect_url(request, 'dashboard'))
            except IntegrityError:
                form.add_error(None, "A user with these details already exists.")
            except Exception as e:
                form.add_error(None, f"Registration failed: {str(e)}")
        else:
            form.add_error(None, "Please correct the errors below.")
    else:
        form = CustomUserCreationForm()

    return render(request, 'auth/register.html', {'form': form, 'next': request.GET.get('next', '')})


def verify_email(request, token: str):
    """Verify user's email address using token."""
    from .models import EmailVerificationToken
    from django.utils import timezone
    
    try:
        verification = EmailVerificationToken.objects.select_related('user').get(token=token)
    except EmailVerificationToken.DoesNotExist:
        messages.error(request, 'Invalid verification link.')
        return redirect('login')
    
    if not verification.is_valid():
        messages.error(request, 'Verification link has expired. You can register again.')
        # Deactivate user instead of deleting to allow re-registration
        user = verification.user
        verification.delete()
        user.is_active = False
        user.save(update_fields=['is_active'])
        return redirect('register')
    
    # Mark user as verified
    user = verification.user
    user.email_verified = True
    user.save(update_fields=['email_verified'])
    
    # Delete the token
    verification.delete()
    
    messages.success(request, 'Email verified successfully! You can now log in.')
    return redirect('login')


@rate_limit('login', max_requests=10, window=300)
def login_view(request):
    if request.method == 'POST':
        form = CustomAuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            if not user.email_verified:
                messages.error(request, 'Please verify your email address before logging in. Check your inbox for the verification link.')
                return redirect('login')
            login(request, user)
            merge_guest_cart_into_user_cart(request, user)
            messages.success(request, 'You have been logged in successfully.')
            return redirect(get_safe_redirect_url(request, 'dashboard'))
        else:
            messages.error(request, 'Invalid username or password.')
    else:
        form = CustomAuthenticationForm()
    return render(request, 'auth/login.html', {'form': form, 'next': request.GET.get('next', '')})


def password_reset_request(request) -> HttpResponse:
    """Request a password reset email."""
    from .models import PasswordResetToken
    from django.utils import timezone
    from datetime import timedelta
    from django.core.mail import send_mail
    from django.conf import settings
    from django.contrib.auth import get_user_model
    import secrets
    
    User = get_user_model()
    
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        if not email:
            messages.error(request, 'Please enter your email address.')
        else:
            try:
                user = User.objects.get(email=email)
                
                # Create password reset token
                token = secrets.token_urlsafe(32)
                expires_at = timezone.now() + timedelta(hours=1)
                PasswordResetToken.objects.update_or_create(
                    user=user,
                    defaults={'token': token, 'expires_at': expires_at}
                )
                
                # Send reset email
                reset_url = request.build_absolute_uri(
                    reverse('password_reset_confirm', kwargs={'token': token})
                )
                try:
                    send_mail(
                        'Reset your BizStore password',
                        f'Click the link to reset your password: {reset_url}\n\nThis link expires in 1 hour.\n\nIf you did not request this, please ignore this email.',
                        settings.DEFAULT_FROM_EMAIL if hasattr(settings, 'DEFAULT_FROM_EMAIL') else None,
                        [user.email],
                        fail_silently=True,
                    )
                except Exception:
                    pass  # Fail silently if email not configured
                
                messages.success(request, 'If the email exists, a password reset link has been sent.')
            except User.DoesNotExist:
                # Don't reveal if email exists
                messages.success(request, 'If the email exists, a password reset link has been sent.')
            return redirect('login')
    
    return render(request, 'auth/password_reset.html')


def password_reset_confirm(request, token: str) -> HttpResponse:
    """Confirm password reset with token."""
    from .models import PasswordResetToken
    from django.utils import timezone
    
    try:
        reset_token = PasswordResetToken.objects.select_related('user').get(token=token)
    except PasswordResetToken.DoesNotExist:
        messages.error(request, 'Invalid or expired password reset link.')
        return redirect('password_reset_request')
    
    if not reset_token.is_valid():
        messages.error(request, 'Password reset link has expired.')
        reset_token.delete()
        return redirect('password_reset_request')
    
    if request.method == 'POST':
        from ecommerce.forms import CustomSetPasswordForm
        form = CustomSetPasswordForm(reset_token.user, request.POST)
        if form.is_valid():
            form.save()
            reset_token.delete()
            messages.success(request, 'Password has been reset. You can now log in.')
            return redirect('login')
    else:
        from ecommerce.forms import CustomSetPasswordForm
        form = CustomSetPasswordForm(reset_token.user)
    
    return render(request, 'auth/password_reset_confirm.html', {'form': form, 'token': token})


@require_POST
@login_required
def logout_view(request):
    logout(request)
    return HttpResponseRedirect(reverse('login'))

@login_required
def dashboard_view(request):
    try:
        customer = Customer.objects.get(user=request.user)
        orders = Order.objects.filter(customer=customer).order_by('-order_date')

        total_orders = orders.count()
        total_spent = sum(o.get_total_amount() for o in orders)
        outstanding = sum(o.get_outstanding_balance() for o in orders)
        pending_orders = orders.filter(status='pending').count()
        recent_orders = orders[:5]

    except Customer.DoesNotExist:
        total_orders = 0
        total_spent = 0
        outstanding = 0
        pending_orders = 0
        recent_orders = []

    return render(request, 'ecommerce/dashboard.html', {
        'total_orders': total_orders,
        'total_spent': total_spent,
        'outstanding': outstanding,
        'pending_orders': pending_orders,
        'recent_orders': recent_orders,
    })


@login_required
def orders_list_view(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    is_manager = hasattr(user, 'staff_profile') and user.staff_profile.role in ['manager', 'admin']
    
    from django.db.models import Sum, F, DecimalField
    from django.db.models.functions import Coalesce
    
    if is_admin:
        orders = Order.objects.select_related('customer__user').order_by('-order_date')
        customers = Customer.objects.select_related('user').all()
    elif is_manager:
        store = user.staff_profile.store
        orders = Order.objects.filter(store=store).select_related('customer__user').order_by('-order_date')
        customers = Customer.objects.select_related('user').all()
    else:
        try:
            customer = Customer.objects.get(user=user)
            orders = Order.objects.filter(customer=customer).order_by('-order_date')
        except Customer.DoesNotExist:
            orders = []
        customers = None
    
    total_orders = orders.count()
    pending_orders = orders.filter(status='pending').count()
    delivered_orders = orders.filter(status='delivered').count()
    
    # Calculate outstanding_total using database aggregate instead of Python loop
    # outstanding = total_amount - total_paid (only completed payments)
    outstanding_total = orders.aggregate(
        total=Coalesce(
            Sum(
                F('items__price') * F('items__quantity'),
                output_field=DecimalField(max_digits=18, decimal_places=2)
            ) - Sum(
                'payments__amount',
                filter=Q(payments__status='completed'),
                output_field=DecimalField(max_digits=18, decimal_places=2)
            ),
            0,
            output_field=DecimalField(max_digits=18, decimal_places=2)
        )
    )['total'] or 0

    context = {
        'orders': orders,
        'total_orders': total_orders,
        'pending_orders': pending_orders,
        'delivered_orders': delivered_orders,
        'outstanding_total': outstanding_total,
        'is_admin': is_admin,
        'is_manager': is_manager,
    }
    if customers:
        context['customers'] = customers

    return render(request, 'ecommerce/orders_list.html', context)


@login_required
def order_detail_view(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    is_manager = hasattr(user, 'staff_profile') and user.staff_profile.role in ['manager', 'admin']
    
    if is_admin:
        order = get_object_or_404(Order, pk=pk)
    elif is_manager:
        store = user.staff_profile.store
        order = get_object_or_404(Order, pk=pk, store=store)
    else:
        try:
            customer = Customer.objects.get(user=user)
        except Customer.DoesNotExist:
            messages.error(request, 'Customer profile not found.')
            return redirect('dashboard')
        order = get_object_or_404(Order, pk=pk, customer=customer)
    
    return render(request, 'ecommerce/order_detail.html', {'order': order, 'is_admin': is_admin, 'is_manager': is_manager})


@login_required
def debts_list_view(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    is_manager = hasattr(user, 'staff_profile') and user.staff_profile.role in ['manager', 'admin']
    
    # Annotate amount_paid to avoid N+1 queries
    from django.db.models import Sum
    
    if is_admin:
        debts = Debt.objects.select_related('customer__user', 'order').annotate(
            amount_paid=Sum('order__payments__amount')
        ).order_by('-outstanding_balance')
    elif is_manager:
        store = user.staff_profile.store
        debts = Debt.objects.filter(order__store=store).select_related('customer__user', 'order').annotate(
            amount_paid=Sum('order__payments__amount')
        ).order_by('-outstanding_balance')
    else:
        try:
            customer = Customer.objects.get(user=user)
            has_unpaid_debt = Debt.objects.filter(
                customer=customer,
                is_paid=False,
                outstanding_balance__gt=0,
            ).exists()
            if has_unpaid_debt:
                debts = Debt.objects.filter(customer=customer).select_related('order').annotate(
                    amount_paid=Sum('order__payments__amount')
                )
            else:
                debts = Debt.objects.none()
        except Customer.DoesNotExist:
            debts = Debt.objects.none()

    total_outstanding = sum(d.outstanding_balance for d in debts if not d.is_paid)
    paid_count = debts.filter(is_paid=True).count()

    return render(request, 'ecommerce/debts_list.html', {
        'debts': debts,
        'total_outstanding': total_outstanding,
        'paid_count': paid_count,
        'is_admin': is_admin,
        'is_manager': is_manager,
    })


@login_required
def profile_view(request):
    if request.method == 'POST':
        try:
            customer = request.user.customer
            if 'profile_picture' in request.FILES:
                customer.profile_picture = request.FILES['profile_picture']
                customer.save()
                messages.success(request, 'Profile picture updated.')
        except Customer.DoesNotExist:
            messages.error(request, 'Customer profile not found.')
        return redirect('profile_page')
    return render(request, 'ecommerce/profile.html', {'user': request.user})

@login_required
def change_password_view(request):
    from django.contrib.auth import update_session_auth_hash
    from ecommerce.forms import CustomPasswordChangeForm
    from django.contrib import messages
    if request.method == 'POST':
        form = CustomPasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'Password changed successfully.')
            return redirect('profile_page')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = CustomPasswordChangeForm(request.user)
    # Widget already has form-control class, but ensure it's set
    for field in form.fields.values():
        field.widget.attrs.setdefault('class', 'form-control')
    # Pass next parameter for redirect after success
    next_url = request.GET.get('next', 'profile_page')
    return render(request, 'ecommerce/change_password.html', {'form': form, 'next': next_url})

@require_POST
@rate_limit('add_to_cart', max_requests=30, window=60)
def add_to_cart_view(request, product_id):
    # Only allow POST method (decorator handles 405 with Allow header)
    if request.method != 'POST':
        return HttpResponse(
            "Method not allowed",
            status=405,
            headers={'Allow': 'POST'}
        )

    # Validate quantity first
    quantity_str = request.POST.get('quantity', '1')
    try:
        # Reject float values that would truncate
        if '.' in quantity_str or ',' in quantity_str:
            return HttpResponseBadRequest("Invalid quantity. Must be an integer.")
        quantity = int(quantity_str)
    except (TypeError, ValueError):
        return HttpResponseBadRequest("Invalid quantity. Must be a positive integer.")

    if quantity <= 0:
        return HttpResponseBadRequest("Quantity must be greater than zero.")

    with transaction.atomic():
        # Lock only customer-visible products; inactive products and children of
        # inactive parents must not be added through direct endpoint requests.
        product = get_object_or_404(
            Product.objects.select_for_update(),
            pk=product_id,
        )
        if product.parent_id:
            product.parent = get_object_or_404(
                Product.objects.select_for_update(),
                pk=product.parent_id,
            )
        if not product.is_customer_visible:
            raise Http404

        if not product.parent_id and product.variations.exists():
            return HttpResponseBadRequest(
                'Please select a product variation before adding it to your cart.'
            )

        if product.stock <= 0:
            return HttpResponseBadRequest(f"{product.name} is out of stock.")

        # Check stock availability inside transaction
        if quantity > product.stock:
            user = request.user
            is_staff = (
                user.is_authenticated
                and hasattr(user, 'staff_profile')
                and user.staff_profile.is_active
                and user.staff_profile.role in ('manager', 'admin')
            )
            if is_staff:
                return HttpResponseBadRequest(f"Insufficient stock. Only {product.stock} available.")
            return HttpResponseBadRequest("Insufficient stock.")

        cart = get_cart_for_request(request)
        try:
            add_item_to_cart(cart, product, quantity)
        except ValidationError as e:
            return HttpResponseBadRequest(str(e))

    # Check for AJAX request (outside transaction)
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        cart = get_cart_for_request(request)
        response = JsonResponse({
            'success': True,
            'message': f"{product.name} added to cart.",
            'cart_count': cart.item_count
        })
        # Prevent caching for user-specific cart data
        response['Vary'] = 'Cookie'
        return response

    messages.success(request, f"{product.name} added to cart.")
    response = redirect('cart_detail')
    response['Vary'] = 'Cookie'
    return response



def cart_detail_view(request):
    cart = get_cart_for_request(request)
    invalid_items = validate_cart_stock(cart) if cart else []
    unavailable_item_ids = {
        entry['item'].pk
        for entry in invalid_items
        if entry['reason'] == 'unavailable'
    }
    return render(request, 'ecommerce/cart.html', {
        'cart': cart,
        'invalid_items': invalid_items,
        'unavailable_item_ids': unavailable_item_ids,
    })


@require_POST
def update_cart_item_view(request, pk):
    cart = get_cart_for_request(request)
    cart_item = get_object_or_404(CartItem, pk=pk, cart=cart)
    try:
        set_cart_item_quantity(cart_item, request.POST.get('quantity', 1))
        messages.success(request, 'Cart updated.')
    except (TypeError, ValueError, ValidationError) as exc:
        messages.error(request, str(exc))
    return redirect('cart_detail')


@require_POST
def remove_cart_item_view(request, pk):
    cart = get_cart_for_request(request)
    cart_item = get_object_or_404(CartItem, pk=pk, cart=cart)
    remove_cart_item(cart_item)
    messages.success(request, 'Item removed from cart.')
    return redirect('cart_detail')


@require_POST
def clear_cart_view(request):
    cart = get_cart_for_request(request)
    clear_cart(cart)
    messages.success(request, 'Cart cleared.')
    return redirect('cart_detail')


@checkout_required
def checkout_view(request):
    cart = get_or_create_user_cart(request.user)
    if not cart.items.exists():
        messages.warning(request, 'Your cart is empty.')
        return redirect('cart_detail')

    invalid_items = validate_cart_stock(cart)
    if invalid_items:
        if any(entry['reason'] == 'unavailable' for entry in invalid_items):
            messages.error(request, UNAVAILABLE_PRODUCT_MESSAGE)
        else:
            messages.error(request, 'Some cart items exceed available stock. Please update your cart before checkout.')
        return redirect('cart_detail')

    if request.method == 'POST':
        try:
            order = create_order_from_cart(cart, request.user.customer)
        except Customer.DoesNotExist:
            messages.error(request, 'Customer profile not found. Please update your profile before checkout.')
            return redirect('profile_page')
        except ValidationError as exc:
            messages.error(request, str(exc))
            return redirect('cart_detail')

        messages.success(request, f"Order #{order.id} placed successfully.")
        return redirect('orders_list')

    return render(request, 'ecommerce/checkout.html', {'cart': cart, 'invalid_items': invalid_items})
# -------------------
# API Profile Endpoint
# -------------------
User = get_user_model()


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        data = {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "date_of_birth": getattr(user, "date_of_birth", None),
            "profile_photo": getattr(user, "profile_photo", None),
        }
        return Response(data)


@manager_required
def admin_dashboard(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    
    low_stock_threshold = getattr(settings, 'LOW_STOCK_THRESHOLD', 5)

    from django.db.models import DecimalField

    if is_admin:
        total_revenue = Payment.objects.aggregate(
            total=Sum('amount', output_field=DecimalField(max_digits=18, decimal_places=2))
        )['total'] or 0
        total_orders = Order.objects.count()
        pending_orders = Order.objects.filter(status='pending').count()
        outstanding_debt = Debt.objects.filter(is_paid=False).aggregate(
            total=Sum('outstanding_balance', output_field=DecimalField(max_digits=18, decimal_places=2))
        )['total'] or 0
        unpaid_debt_count = Debt.objects.filter(is_paid=False).count()
        total_products = Product.objects.count()
        low_stock_products = Product.objects.filter(stock__lte=low_stock_threshold).order_by('stock')[:10]
        recent_payments = Payment.objects.select_related('order__customer__user').order_by('-payment_date')[:8]
        top_debtors = Debt.objects.filter(is_paid=False).select_related('customer__user').order_by('-outstanding_balance')[:5]
        order_status_breakdown = list(Order.objects.values('status').annotate(count=Count('status')))
    else:
        store = user.staff_profile.store
        total_revenue = Payment.objects.filter(order__store=store).aggregate(
            total=Sum('amount', output_field=DecimalField(max_digits=18, decimal_places=2))
        )['total'] or 0
        total_orders = Order.objects.filter(store=store).count()
        pending_orders = Order.objects.filter(store=store, status='pending').count()
        outstanding_debt = Debt.objects.filter(is_paid=False, order__store=store).aggregate(
            total=Sum('outstanding_balance', output_field=DecimalField(max_digits=18, decimal_places=2))
        )['total'] or 0
        unpaid_debt_count = Debt.objects.filter(is_paid=False, order__store=store).count()
        total_products = Product.objects.filter(store=store).count()
        low_stock_products = Product.objects.filter(store=store, stock__lte=low_stock_threshold).order_by('stock')[:10]
        recent_payments = Payment.objects.filter(order__store=store).select_related('order__customer__user').order_by('-payment_date')[:8]
        top_debtors = Debt.objects.filter(is_paid=False, order__store=store).select_related('customer__user').order_by('-outstanding_balance')[:5]
        order_status_breakdown = list(Order.objects.filter(store=store).values('status').annotate(count=Count('status')))

    today = date.today()
    # Get revenue trend in a single query using TruncMonth
    from django.db.models.functions import TruncMonth
    
    if is_admin:
        payments_qs = Payment.objects.all()
    else:
        store = request.user.staff_profile.store
        payments_qs = Payment.objects.filter(order__store=store)
    
    # Get 6 months of data in one query
    six_months_ago = today - relativedelta(months=6)
    revenue_data = payments_qs.filter(
        payment_date__gte=six_months_ago
    ).annotate(
        month=TruncMonth('payment_date')
    ).values('month').annotate(
        total=Sum('amount'),
        count=Count('id')
    ).order_by('month')
    
    # Build complete 6-month trend (fill missing months with zeros)
    revenue_trend = []
    revenue_dict = {item['month']: item for item in revenue_data}
    
    for i in range(5, -1, -1):
        month_date = today - relativedelta(months=i)
        month_start = month_date.replace(day=1)
        data = revenue_dict.get(month_start)
        revenue_trend.append({
            'month': month_date.strftime('%b %Y'),
            'total': float(data['total']) if data and data['total'] else 0,
            'count': data['count'] if data else 0,
        })

    status_choices = [
        ('pending', 'Pending'),
        ('shipped', 'Shipped'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
    ]

    revenue_trend_json = json.dumps([{'month': d['month'], 'total': float(d['total']), 'count': d['count']} for d in revenue_trend])

    return render(request, 'ecommerce/admin_dashboard.html', {
        'total_revenue': total_revenue,
        'total_orders': total_orders,
        'pending_orders': pending_orders,
        'outstanding_debt': outstanding_debt,
        'unpaid_debt_count': unpaid_debt_count,
        'total_products': total_products,
        'low_stock_products': low_stock_products,
        'revenue_trend': revenue_trend,
        'recent_payments': recent_payments,
        'top_debtors': top_debtors,
        'order_status_breakdown': order_status_breakdown,
        'status_choices': status_choices,
        'revenue_trend_json': revenue_trend_json,
        'is_admin': is_admin,
    })


@manager_required
def reports_view(request):
    from datetime import datetime
    today = date.today()
    first_of_month = today.replace(day=1)
    
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    date_from_str = request.GET.get('date_from')
    date_to_str = request.GET.get('date_to')
    
    try:
        date_from = datetime.strptime(date_from_str, '%Y-%m-%d').date() if date_from_str else first_of_month
    except (ValueError, TypeError):
        date_from = first_of_month
    
    try:
        date_to = datetime.strptime(date_to_str, '%Y-%m-%d').date() if date_to_str else today
    except (ValueError, TypeError):
        date_to = today

    payments_qs = Payment.objects.all()
    orders_qs = Order.objects.all()
    
    if store:
        payments_qs = payments_qs.filter(order__store=store)
        orders_qs = orders_qs.filter(store=store)

    payments_in_range = payments_qs.filter(
        payment_date__date__gte=date_from,
        payment_date__date__lte=date_to
    )
    total_collected = payments_in_range.aggregate(
        total=Sum('amount', output_field=DecimalField(max_digits=18, decimal_places=2))
    )['total'] or 0
    payment_count = payments_in_range.count()
    avg_payment = (total_collected / payment_count) if payment_count > 0 else 0
    
    orders_in_range = orders_qs.filter(
        order_date__date__gte=date_from,
        order_date__date__lte=date_to
    )
    total_orders_period = orders_in_range.count()
    
    orders_by_status = list(orders_in_range.values('status').annotate(count=Count('status')))
    
    monthly_orders = []
    current_date = date_from.replace(day=1)
    end_date = date_to.replace(day=1)
    while current_date <= end_date:
        if is_admin:
            count = Order.objects.filter(
                order_date__year=current_date.year,
                order_date__month=current_date.month
            ).count()
        else:
            count = Order.objects.filter(
                order_date__year=current_date.year,
                order_date__month=current_date.month,
                store=store
            ).count()
        monthly_orders.append({
            'month': current_date.strftime('%b %Y'),
            'count': count,
        })
        month = current_date.month + 1
        year = current_date.year + (month - 1) // 12
        month = ((month - 1) % 12) + 1
        current_date = current_date.replace(year=year, month=month)
    
    monthly_orders_json = json.dumps([{'month': d['month'], 'count': d['count']} for d in monthly_orders])
    
    return render(request, 'ecommerce/reports.html', {
        'date_from': date_from,
        'date_to': date_to,
        'total_collected': total_collected,
        'payment_count': payment_count,
        'avg_payment': avg_payment,
        'total_orders_period': total_orders_period,
        'orders_by_status': orders_by_status,
        'monthly_orders': monthly_orders,
        'monthly_orders_json': monthly_orders_json,
        'is_admin': is_admin,
    })


@manager_required
def payment_list_view(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    payments_qs = Payment.objects.all()
    if store:
        payments_qs = payments_qs.filter(order__store=store)
    
    payments = payments_qs.order_by('-payment_date').select_related(
        'order', 'order__customer', 'order__customer__user'
    )

    total_collected = payments_qs.aggregate(
        total=Sum('amount', output_field=DecimalField(max_digits=18, decimal_places=2))
    )['total'] or 0
    today = date.today()
    payments_this_month = payments_qs.filter(
        payment_date__year=today.year,
        payment_date__month=today.month,
    ).aggregate(
        total=Sum('amount', output_field=DecimalField(max_digits=18, decimal_places=2))
    )['total'] or 0
    method_counts_raw = payments_qs.values('payment_method').annotate(count=Count('id'))
    method_counts = {item['payment_method']: item['count'] for item in method_counts_raw}
    most_used_method = max(method_counts, key=method_counts.get) if method_counts else 'N/A'

    mpesa_count = payments.filter(payment_method='mpesa').count()
    cash_count = payments.filter(payment_method='cash').count()

    return render(request, 'ecommerce/payment_list.html', {
        'payments': payments,
        'total_collected': total_collected,
        'payments_this_month': payments_this_month,
        'method_counts': method_counts,
        'most_used_method': most_used_method,
        'mpesa_count': mpesa_count,
        'cash_count': cash_count,
        'is_admin': is_admin,
    })


@never_cache
@rate_limit('login', max_requests=10, window=300)
def custom_login(request):
    # Redirect already authenticated users away from login page
    if request.user.is_authenticated:
        return redirect(get_safe_redirect_url(request, 'dashboard'))

    if request.method == "POST":
        form = CustomAuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            merge_guest_cart_into_user_cart(request, user)
            messages.success(request, 'You have been logged in successfully.')
            if user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.is_active and user.staff_profile.role in ['manager', 'admin']):
                return redirect(get_safe_redirect_url(request, 'admin_dashboard'))
            return redirect(get_safe_redirect_url(request, 'dashboard'))
        else:
            messages.error(request, 'Invalid username or password.')
    else:
        form = CustomAuthenticationForm()
    return render(request, "auth/login.html", {"form": form, "next": request.GET.get('next', '')})


from social_django.utils import psa
from social_core.exceptions import AuthException
from django.contrib import messages
from django.shortcuts import redirect, reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods


@never_cache
@csrf_exempt
@psa('social:complete')
def custom_complete(request, backend, *args, **kwargs):
    """Custom OAuth complete view that handles unregistered emails."""
    from social_core.actions import do_complete
    from social_core.exceptions import AuthException
    
    try:
        return do_complete(
            request.backend,
            _do_login,
            user=request.user,
            redirect_name='next',
            request=request,
            *args,
            **kwargs,
        )
    except ValueError as e:
        # Handle unregistered email error from pipeline
        messages.error(request, str(e))
        return redirect('login')


def _do_login(backend, user, social_user):
    """Login user after successful OAuth authentication."""
    from django.contrib.auth import login
    user.backend = f"{backend.__module__}.{backend.__class__.__name__}"
    login(backend.strategy.request, user)


@manager_required
@require_POST
def update_order_status(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    
    if is_admin:
        order = get_object_or_404(Order, pk=pk)
    else:
        store = user.staff_profile.store
        order = get_object_or_404(Order, pk=pk, store=store)
    
    if request.method == 'POST':
        new_status = request.POST.get("status")
        order.status = new_status
        if new_status == 'delivered':
            order.shipped_date = timezone.now()
        order.save()
        
        # Update debt when order is delivered
        if new_status == 'delivered':
            try:
                debt = Debt.objects.get(order=order)
                debt.calculate_outstanding_balance()
            except Debt.DoesNotExist:
                pass
        
        messages.success(request, f"Order #{order.id} status updated to {new_status}.")
    return redirect("admin_dashboard")


@manager_required
def mark_payment_paid(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    
    if is_admin:
        order = get_object_or_404(Order, pk=pk)
    else:
        store = user.staff_profile.store
        order = get_object_or_404(Order, pk=pk, store=store)
    
    if request.method == 'POST':
        # Create a payment record marking the order as fully paid
        amount = order.get_outstanding_balance()
        Payment.objects.create(
            order=order,
            amount=amount,
            payment_method='cash',
            status='completed'
        )
        
        # Update debt
        try:
            debt = Debt.objects.get(order=order)
            debt.calculate_outstanding_balance()
        except Debt.DoesNotExist:
            pass
        
        messages.success(request, f"Order #{order.id} marked as paid.")
    return redirect("admin_dashboard")


@manager_required
def update_payment(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        payment = get_object_or_404(Payment, id=pk)
        orders = Order.objects.all().order_by('-order_date')
    else:
        payment = get_object_or_404(Payment, id=pk, order__store=store)
        orders = Order.objects.filter(store=store).order_by('-order_date')
    
    unpaid_orders = [o for o in orders if o.get_outstanding_balance() > 0]

    if request.method == 'POST':
        amount = request.POST.get('amount')
        payment_method = request.POST.get('payment_method')
        payment_date = request.POST.get('payment_date')

        if amount and payment_method:
            payment.amount = amount
            payment.payment_method = payment_method
            if payment_date:
                payment.payment_date = payment_date
            payment.save()
            # Update debt
            try:
                debt = Debt.objects.get(order=payment.order)
                debt.calculate_outstanding_balance()
            except Debt.DoesNotExist:
                pass
            messages.success(request, "Payment updated successfully.")
            return redirect('payment_list')

    return render(request, 'ecommerce/payment_form.html', {
        'order': payment.order,
        'orders': unpaid_orders,
        'payment': payment,
        'is_admin': is_admin,
    })


@admin_required
def delete_payment(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        payment = get_object_or_404(Payment, pk=pk)
    else:
        payment = get_object_or_404(Payment, pk=pk, order__store=store)
    
    if request.method == "POST":
        payment_id = payment.id
        payment.delete()
        messages.success(request, f"Payment #{payment_id} deleted successfully.")
        return redirect("payment_list")
    
    return render(request, "ecommerce/confirm_delete.html", {
        "payment": payment,
        "order": payment.order,
    })


@manager_required
def add_payment_standalone(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        orders = Order.objects.all().order_by('-order_date')
    else:
        orders = Order.objects.filter(store=store).order_by('-order_date')
    
    unpaid_orders = [o for o in orders if o.get_outstanding_balance() > 0]

    if request.method == 'POST':
        order_id = request.POST.get('order')
        amount = request.POST.get('amount')
        payment_method = request.POST.get('payment_method')
        payment_date = request.POST.get('payment_date')

        if is_admin:
            order = get_object_or_404(Order, id=order_id)
        else:
            order = get_object_or_404(Order, id=order_id, store=store)
            
        Payment.objects.create(
            order=order,
            amount=Decimal(amount),
            payment_method=payment_method,
            payment_date=payment_date or timezone.now(),
            status='completed'
        )
        try:
            debt = Debt.objects.get(order=order)
            debt.calculate_outstanding_balance()
        except Debt.DoesNotExist:
            pass
        messages.success(
            request,
            f"Payment of KSh {amount} recorded successfully."
        )
        return redirect('payment_list')
    else:
        messages.error(request, "Please fill all required fields.")

    return render(request, 'ecommerce/payment_form.html', {
        'order': None,
        'orders': unpaid_orders,
        'payment': None,
        'is_admin': is_admin,
    })


@manager_required
def add_payment(request, order_id=None):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        order = get_object_or_404(Order, id=order_id)
        orders = Order.objects.all().order_by('-order_date')
    else:
        order = get_object_or_404(Order, id=order_id, store=store)
        orders = Order.objects.filter(store=store).order_by('-order_date')
    # Only show orders with outstanding balance
    unpaid_orders = [o for o in orders if o.get_outstanding_balance() > 0]

    if request.method == 'POST':
        amount = request.POST.get('amount')
        payment_method = request.POST.get('payment_method')
        payment_date = request.POST.get('payment_date')

        if amount and payment_method:
            Payment.objects.create(
                order=order,
                amount=amount,
                payment_method=payment_method,
                payment_date=payment_date or timezone.now(),
                status='completed'
            )
            # Update debt
            try:
                debt = Debt.objects.get(order=order)
                debt.calculate_outstanding_balance()
            except Debt.DoesNotExist:
                pass
            messages.success(request, f"Payment of KSh {amount} recorded successfully.")
            return redirect('admin_dashboard')

    return render(request, 'ecommerce/payment_form.html', {
        'order': order,
        'orders': unpaid_orders,
        'payment': None,
        'is_admin': is_admin,
    })


@manager_required
def add_product(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if request.method == "POST":
        form = ProductForm(request.POST, user=user)
        if form.is_valid():
            product = form.save(commit=False)
            if not is_admin:
                product.store = store
            product.save()
            # Validate and save images
            images = request.FILES.getlist('images')
            allowed_types = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']
            max_size = 5 * 1024 * 1024  # 5MB
            for image in images:
                if image.content_type not in allowed_types:
                    messages.error(request, f"Invalid file type: {image.name}. Allowed: JPEG, PNG, WebP, GIF.")
                    product.delete()
                    return redirect("add_product")
                if image.size > max_size:
                    messages.error(request, f"File too large: {image.name}. Maximum size is 5MB.")
                    product.delete()
                    return redirect("add_product")
                ProductImage.objects.create(product=product, image=image)
            messages.success(request, f"Product '{product.name}' added successfully.")
            return redirect("admin_products_list")
    else:
        form = ProductForm(user=user)

    return render(request, "ecommerce/product_form.html", {"form": form, "is_admin": is_admin})


@manager_required
def update_product(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        product = get_object_or_404(Product, pk=pk)
    else:
        product = get_object_or_404(Product, pk=pk, store=store)
    
    if request.method == "POST":
        form = ProductForm(request.POST, instance=product, user=user)
        if form.is_valid():
            form.save()
            # Validate and save images
            images = request.FILES.getlist('images')
            allowed_types = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']
            max_size = 5 * 1024 * 1024  # 5MB
            for image in images:
                if image.content_type not in allowed_types:
                    messages.error(request, f"Invalid file type: {image.name}. Allowed: JPEG, PNG, WebP, GIF.")
                    return redirect("update_product", pk=pk)
                if image.size > max_size:
                    messages.error(request, f"File too large: {image.name}. Maximum size is 5MB.")
                    return redirect("update_product", pk=pk)
                ProductImage.objects.create(product=product, image=image)
            delete_ids = request.POST.getlist('delete_images')
            if delete_ids:
                ProductImage.objects.filter(id__in=delete_ids, product=product).delete()
            messages.success(request, f"Product '{product.name}' updated successfully.")
            return redirect("admin_products_list")
    else:
        form = ProductForm(instance=product, user=user)

    return render(request, "ecommerce/product_form.html", {"form": form, "product": product, "is_admin": is_admin})


@manager_required
def delete_product(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        product = get_object_or_404(Product, pk=pk)
    else:
        product = get_object_or_404(Product, pk=pk, store=store)
    
    if request.method == "POST":
        try:
            product.delete()
        except ProtectedError:
            messages.error(
                request,
                'This product has variations and cannot be deleted. '
                'Deactivate it instead to hide it and all its variations.'
            )
            return redirect('admin_products_list')
        messages.success(request, f"Product '{product.name}' deleted successfully.")
        return redirect("admin_products_list")
    return render(request, "ecommerce/confirm_delete.html", {
        "product": product,
        "object_name": product.name,
        "cancel_url": '/admin-dashboard/products/'
    })


@manager_required
@require_POST
def adjust_stock(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        product = get_object_or_404(Product, pk=pk)
    else:
        product = get_object_or_404(Product, pk=pk, store=store)
    
    adjustment_type = request.POST.get('adjustment_type')
    quantity = int(request.POST.get('quantity', 0))
    reason = request.POST.get('reason', '')

    if adjustment_type not in ('increase', 'decrease'):
        messages.error(request, 'Invalid adjustment type.')
        return redirect('admin_products_list')

    if quantity <= 0:
        messages.error(request, 'Quantity must be greater than zero.')
        return redirect('admin_products_list')

    # StockAdjustment.save() handles the stock update atomically using F() expressions
    # to prevent race conditions. Do NOT manually update product.stock here.
    StockAdjustment.objects.create(
        product=product, adjusted_by=request.user,
        adjustment_type=adjustment_type, quantity=quantity, reason=reason
    )
    messages.success(request, f"Stock for '{product.name}' {adjustment_type}d by {quantity}.")
    return redirect('admin_products_list')


@manager_required
def admin_update_order(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        order = get_object_or_404(Order, pk=pk)
    else:
        order = get_object_or_404(Order, pk=pk, store=store)
    
    if request.method == "POST":
        status = request.POST.get("status")
        # Validate that status is one of the allowed choices
        valid_statuses = [choice[0] for choice in Order._meta.get_field('status').choices]
        if status in valid_statuses:
            order.status = status
            order.save()
            messages.success(request, f"Order #{order.pk} status updated to {status}.")
            return redirect('orders_list')
        else:
            messages.error(request, "Invalid status selected.")
            return redirect('admin_update_order', pk=pk)
    
    # GET request
    status_choices = Order._meta.get_field('status').choices
    return render(request, 'ecommerce/admin_order_edit.html', {
        'order': order,
        'status_choices': status_choices,
        'is_admin': is_admin,
    })


@manager_required
def admin_delete_order(request, pk):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        order = get_object_or_404(Order, pk=pk)
    else:
        order = get_object_or_404(Order, pk=pk, store=store)
    
    if request.method == "POST":
        order.delete()
        messages.success(request, f"Order #{order.pk} deleted.")
        return redirect('orders_list')
    
    # GET request
    return render(request, 'ecommerce/confirm_delete.html', {
        'object': order,
        'object_name': f'Order #{order.pk}',
        'cancel_url': '/orders/list'
    })


def product_list(request):
    category_slug = request.GET.get('category')
    brand_slug = request.GET.get('brand')
    search_query = request.GET.get('q', '').strip()
    stock_filter = request.GET.get('stock', 'all')
    min_price = request.GET.get('min_price')
    max_price = request.GET.get('max_price')
    page = request.GET.get('page', 1)

    visible_products = Product.objects.catalog_products().select_related(
        'category', 'brand', 'parent'
    )
    products = visible_products.prefetch_related('images')

    if category_slug:
        products = products.filter(category__slug=category_slug)

    if brand_slug:
        products = products.filter(brand__slug=brand_slug)

    if search_query:
        products = products.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(category__name__icontains=search_query)
            | Q(brand__name__icontains=search_query)
        )

    if stock_filter == 'instock':
        products = products.filter(stock__gt=0)
    elif stock_filter == 'outofstock':
        products = products.filter(stock=0)

    if min_price not in (None, ''):
        products = products.filter(price__gte=min_price)

    if max_price not in (None, ''):
        products = products.filter(price__lte=max_price)

    products = products.order_by('name')

    # Pagination
    from django.core.paginator import Paginator
    paginator = Paginator(products, 12)  # 12 products per page
    page_obj = paginator.get_page(page)

    categories = Category.objects.filter(products__in=visible_products).distinct()
    brands = Brand.objects.filter(products__in=visible_products).distinct()

    return render(request, "ecommerce/product_list.html", {
        "products": page_obj.object_list,
        "page_obj": page_obj,
        "categories": categories,
        "brands": brands,
        "selected_category": category_slug or '',
        "selected_brand": brand_slug or '',
        "search_query": search_query,
        "selected_stock": stock_filter,
        "min_price": min_price or '',
        "max_price": max_price or '',
    })


def product_detail(request, pk):
    product = get_object_or_404(
        Product.objects.customer_visible().select_related(
            'category', 'brand', 'parent'
        ).prefetch_related('images'),
        pk=pk,
    )
    variations = product.variations.customer_visible().order_by('name', 'id')
    return render(request, 'ecommerce/product_detail.html', {
        'product': product,
        'variations': variations,
        'has_variations': product.variations.exists(),
    })


def _staff_product_queryset(user):
    queryset = Product.objects.select_related(
        'store', 'category', 'brand', 'parent'
    )
    is_admin = user.is_superuser or (
        hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin'
    )
    if not is_admin:
        queryset = queryset.filter(store=user.staff_profile.store)
    return queryset


@manager_required
@require_POST
def update_product_status(request, pk):
    product = get_object_or_404(_staff_product_queryset(request.user), pk=pk)
    target_status = request.POST.get('status')

    if target_status not in Product.Status.values:
        messages.error(request, 'Unable to update product status. Please try again.')
        return redirect(get_safe_redirect_url(request, fallback='admin_products_list'))

    result = change_product_status(
        product=product,
        target_status=target_status,
        actor=request.user,
        source='dashboard',
    )
    if result.changed:
        action = 'activated' if target_status == Product.Status.ACTIVE else 'deactivated'
        messages.success(request, f"Product '{product.display_name}' successfully {action}.")
    else:
        messages.info(
            request,
            f"Product '{product.display_name}' is already {target_status}."
        )
    return redirect(get_safe_redirect_url(request, fallback='admin_products_list'))


@manager_required
@require_POST
def bulk_update_product_status(request):
    target_status = request.POST.get('status')
    redirect_url = get_safe_redirect_url(request, fallback='admin_products_list')
    if target_status not in Product.Status.values:
        messages.error(request, 'Unable to update product status. Please try again.')
        return redirect(redirect_url)

    raw_product_ids = request.POST.getlist('product_ids')
    if not raw_product_ids:
        messages.error(request, 'Select at least one product before choosing a bulk action.')
        return redirect(redirect_url)

    try:
        product_ids = [int(product_id) for product_id in raw_product_ids]
    except (TypeError, ValueError):
        messages.error(request, 'Unable to update product status. Please try again.')
        return redirect(redirect_url)

    try:
        result = bulk_change_product_status(
            product_ids=product_ids,
            target_status=target_status,
            actor=request.user,
            queryset=_staff_product_queryset(request.user),
            source='dashboard',
        )
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return redirect(redirect_url)
    action_past_tense = 'activated' if target_status == Product.Status.ACTIVE else 'deactivated'
    if result.updated_count:
        noun = 'product' if result.updated_count == 1 else 'products'
        messages.success(
            request,
            f'{result.updated_count} {noun} successfully {action_past_tense}.'
        )
    if result.unchanged_count:
        noun = 'product' if result.unchanged_count == 1 else 'products'
        messages.info(
            request,
            f'{result.unchanged_count} selected {noun} already had the requested status.'
        )
    if result.errors:
        failed_products = ', '.join(
            error['product_name'] or f"ID {error['product_id']}"
            for error in result.errors[:10]
        )
        noun = 'product' if len(result.errors) == 1 else 'products'
        messages.error(
            request,
            f"{len(result.errors)} {noun} could not be updated: {failed_products}."
        )
    return redirect(redirect_url)


@manager_required
def product_status_history(request, pk):
    product = get_object_or_404(_staff_product_queryset(request.user), pk=pk)
    history = product.status_history.select_related('changed_by').all()
    return render(request, 'ecommerce/product_status_history.html', {
        'product': product,
        'history': history,
        'is_admin': request.user.is_superuser or request.user.staff_profile.is_admin,
    })


@manager_required
def admin_products_list(request):
    user = request.user
    is_admin = user.is_superuser or (
        hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin'
    )
    base_products = _staff_product_queryset(user)
    products = base_products.prefetch_related('images')

    search_query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', 'all')
    category_slug = request.GET.get('category', '').strip()
    stock_filter = request.GET.get('stock', 'all')

    if status_filter not in {'all', *Product.Status.values}:
        status_filter = 'all'
    if stock_filter not in {'all', 'instock', 'outofstock'}:
        stock_filter = 'all'

    if search_query:
        products = products.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(category__name__icontains=search_query)
            | Q(brand__name__icontains=search_query)
            | Q(parent__name__icontains=search_query)
        )
    if category_slug:
        products = products.filter(category__slug=category_slug)
    if status_filter != 'all':
        products = products.filter(status=status_filter)
    if stock_filter == 'instock':
        products = products.filter(stock__gt=0)
    elif stock_filter == 'outofstock':
        products = products.filter(stock=0)

    products = products.order_by('name', 'id')
    in_stock_count = products.filter(stock__gt=0).count()
    out_of_stock_count = products.filter(stock=0).count()
    total_value = products.aggregate(
        total=Sum(
            F('price') * F('stock'),
            output_field=DecimalField(max_digits=18, decimal_places=2),
        )
    )['total'] or Decimal('0.00')

    from django.core.paginator import Paginator
    paginator = Paginator(products, 12)
    page_obj = paginator.get_page(request.GET.get('page', 1))
    categories = Category.objects.filter(products__in=base_products).distinct()

    return render(request, 'ecommerce/admin_products_list.html', {
        'products': page_obj.object_list,
        'page_obj': page_obj,
        'filtered_count': paginator.count,
        'categories': categories,
        'search_query': search_query,
        'selected_status': status_filter,
        'selected_category': category_slug,
        'selected_stock': stock_filter,
        'in_stock_count': in_stock_count,
        'out_of_stock_count': out_of_stock_count,
        'total_value': total_value,
        'is_admin': is_admin,
    })


# -------------------
# Consignment Views
# -------------------
@manager_required
def consignment_list(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        consignments = Consignment.objects.all().prefetch_related('items__product')
        suppliers = Supplier.objects.all()
    else:
        consignments = Consignment.objects.filter(store=store).prefetch_related('items__product')
        suppliers = Supplier.objects.all()  # Suppliers are global
    
    return render(request, 'ecommerce/consignments.html', {'consignments': consignments, 'suppliers': suppliers, 'is_admin': is_admin})


@manager_required
def add_consignment(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if request.method == 'POST':
        form = ConsignmentForm(request.POST, user=user)
        if form.is_valid():
            consignment = form.save(commit=False)
            if not is_admin:
                consignment.store = store
            consignment.save()
            messages.success(request, f"Consignment {consignment.reference_number} created.")
            return redirect('consignment_list')
    else:
        form = ConsignmentForm(user=user)
    
    return render(request, 'ecommerce/consignment_form.html', {'form': form, 'is_admin': is_admin})


@manager_required
def add_supplier(request):
    if request.method == 'POST':
        form = SupplierForm(request.POST)
        if form.is_valid():
            supplier = form.save()
            messages.success(request, f"Supplier {supplier.name} added.")
            return redirect('consignment_list')
    else:
        form = SupplierForm()
    
    return render(request, 'ecommerce/supplier_form.html', {'form': form})


@manager_required
def add_expense(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if request.method == 'POST':
        form = ExpenseForm(request.POST, user=user)
        if form.is_valid():
            expense = form.save(commit=False)
            expense.recorded_by = request.user
            if not is_admin:
                expense.store = store
            expense.save()
            messages.success(request, f"Expense recorded: {expense.get_category_display()}")
            return redirect('expense_list')
    else:
        form = ExpenseForm(user=user)
    
    return render(request, 'ecommerce/expense_form.html', {'form': form, 'is_admin': is_admin})


@manager_required
def expense_list(request):
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    if is_admin:
        expenses = Expense.objects.all()
    else:
        expenses = Expense.objects.filter(store=store)
    
    return render(request, 'ecommerce/expenses.html', {'expenses': expenses, 'is_admin': is_admin})


# -------------------
# Financial Reports
# -------------------
@manager_required
def financial_report(request):
    from datetime import datetime, timedelta
    from django.db.models import Sum, Count, F, DecimalField
    from django.db.models.functions import Coalesce
    
    user = request.user
    is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
    store = None if is_admin else user.staff_profile.store
    
    # Get date range from request or default to today
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    product_status = request.GET.get('product_status', 'all')
    if product_status not in {'all', *Product.Status.values}:
        product_status = 'all'
    
    today = date.today()
    if start_date and end_date:
        start = datetime.strptime(start_date, '%Y-%m-%d').date()
        end = datetime.strptime(end_date, '%Y-%m-%d').date()
    else:
        start = today
        end = today
    
    # Filter by store for managers
    consignments_qs = Consignment.objects.all()
    orders_qs = Order.objects.all()
    expenses_qs = Expense.objects.all()
    products_qs = Product.objects.all()
    
    if store:
        consignments_qs = consignments_qs.filter(store=store)
        orders_qs = orders_qs.filter(store=store)
        expenses_qs = expenses_qs.filter(store=store)
        products_qs = products_qs.filter(store=store)

    # Current publication filters apply only to current inventory, never to
    # historical orders, consignments, payments, or profitability metrics.
    all_products_qs = products_qs
    if product_status != 'all':
        products_qs = products_qs.filter(status=product_status)
    
    # Calculate metrics using database aggregates (avoid O(N) Python loops)
    consignments = consignments_qs.filter(date_received__range=[start, end])
    
    # Stock received from consignments (use database aggregate)
    stock_received = consignments.aggregate(total=Sum('items__quantity'))['total'] or 0
    
    # Total purchases from consignments (compute in Python since total_cost is a property)
    # Use a fresh queryset with prefetch to avoid issues
    consignments_with_items = consignments.prefetch_related('items')
    total_purchases = sum(
        item.total_cost 
        for consignment in consignments_with_items
        for item in consignment.items.all()
    )
    
    # Sales in period - use OrderItem aggregation
    order_items = OrderItem.objects.filter(order__in=orders_qs.filter(order_date__date__range=[start, end]))
    sales_aggregates = order_items.aggregate(
        total_sales=Sum(F('price') * F('quantity'), output_field=DecimalField(max_digits=18, decimal_places=2)),
        stock_sold=Sum('quantity'),
    )
    total_sales = sales_aggregates['total_sales'] or 0
    stock_sold = sales_aggregates['stock_sold'] or 0
    
    # Expenses in period
    expenses = expenses_qs.filter(date__range=[start, end])
    total_expenses = expenses.aggregate(
        total=Sum('amount', output_field=DecimalField(max_digits=18, decimal_places=2))
    )['total'] or 0
    
    # Preserve the all-product valuation while also exposing the explicitly
    # filtered valuation for the selected publication status.
    stock_value_agg = all_products_qs.aggregate(
        total=Sum(F('price') * F('stock'), output_field=DecimalField(max_digits=18, decimal_places=2))
    )
    current_stock_value = stock_value_agg['total'] or 0
    filtered_stock_value_agg = products_qs.aggregate(
        total=Sum(F('price') * F('stock'), output_field=DecimalField(max_digits=18, decimal_places=2))
    )
    filtered_stock_value = filtered_stock_value_agg['total'] or 0
    
    # COGS: Calculate weighted average cost from period consignments only
    # Compute total units and cost from consignments in the period
    total_units_received = stock_received
    total_cost_all = total_purchases
    avg_unit_cost = (total_cost_all / total_units_received) if total_units_received > 0 else 0
    cogs = stock_sold * avg_unit_cost
    
    gross_profit = total_sales - cogs
    net_profit = gross_profit - total_expenses
    
    # Low stock alerts - use configurable threshold
    low_stock_threshold = getattr(settings, 'LOW_STOCK_THRESHOLD', 5)
    low_stock_products = products_qs.filter(stock__lte=low_stock_threshold, stock__gt=0)
    
    context = {
        'start_date': start,
        'end_date': end,
        'product_status': product_status,
        'current_stock_value': current_stock_value,
        'filtered_stock_value': filtered_stock_value,
        'stock_received': stock_received,
        'stock_sold': stock_sold,
        'total_purchases': total_purchases,
        'total_sales': total_sales,
        'cogs': cogs,
        'gross_profit': gross_profit,
        'total_expenses': total_expenses,
        'net_profit': net_profit,
        'low_stock_products': low_stock_products,
        'is_admin': is_admin,
    }
    
    return render(request, 'ecommerce/financial_report.html', context)


# -------------------
# Staff Management Views (Admin Only)
# -------------------
@admin_required
def staff_list(request):
    """List all staff (managers + admins)."""
    staff = StaffProfile.objects.select_related('user', 'store').all()
    return render(request, 'ecommerce/staff_list.html', {'staff': staff, 'is_admin': True})


@admin_required
def staff_create(request):
    """Create new manager or admin."""
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        password = request.POST.get('password')
        role = request.POST.get('role')
        store_id = request.POST.get('store')
        
        if username and email and password and role:
            user = User.objects.create_user(
                username=username,
                email=email,
                first_name=first_name,
                last_name=last_name,
                password=password
            )
            store = None
            if role == 'manager':
                if store_id:
                    store = get_object_or_404(Store, pk=store_id)
                else:
                    messages.error(request, 'Store is required for managers.')
                    user.delete()
                    return redirect('staff_create')
            StaffProfile.objects.create(user=user, role=role, store=store)
            messages.success(request, f"Staff {username} created successfully.")
            return redirect('staff_list')
        else:
            messages.error(request, "Please fill all required fields.")
    
    stores = Store.objects.filter(is_active=True)
    return render(request, 'ecommerce/staff_form.html', {'stores': stores, 'is_admin': True})


@admin_required
def staff_edit(request, pk):
    """Edit staff role, store, active status."""
    staff = get_object_or_404(StaffProfile, pk=pk)
    
    if request.method == 'POST':
        role = request.POST.get('role')
        store_id = request.POST.get('store')
        is_active = request.POST.get('is_active') == 'on'
        
        staff.role = role
        staff.is_active = is_active
        
        if role == 'manager':
            if store_id:
                staff.store = get_object_or_404(Store, pk=store_id)
            else:
                messages.error(request, 'Store is required for managers.')
                return redirect('staff_edit', pk=pk)
        else:
            staff.store = None
        
        staff.save()
        messages.success(request, f"Staff {staff.user.username} updated successfully.")
        return redirect('staff_list')
    
    stores = Store.objects.filter(is_active=True)
    return render(request, 'ecommerce/staff_form.html', {'staff': staff, 'stores': stores, 'is_admin': True})


@admin_required
def staff_delete(request, pk):
    """Delete staff (not admin)."""
    staff = get_object_or_404(StaffProfile, pk=pk)
    
    if staff.role == 'admin':
        messages.error(request, 'Cannot delete admin users.')
        return redirect('staff_list')
    
    if request.method == "POST":
        username = staff.user.username
        staff.user.delete()
        messages.success(request, f"Staff {username} deleted successfully.")
        return redirect("staff_list")
    
    return render(request, "ecommerce/confirm_delete.html", {
        "object": staff,
        "object_name": f"Staff: {staff.user.username}",
        "cancel_url": '/admin-dashboard/staff/'
    })