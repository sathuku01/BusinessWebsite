# Business Website - Test Suite Deep Dive Analysis

## Executive Summary

The project currently has **50 passing tests** organized into 9 test classes, covering core e-commerce functionality. However, the test suite has significant gaps in coverage across models, API endpoints, forms, signals, admin actions, and edge cases. This report provides a detailed analysis and a roadmap for building a robust, comprehensive test suite.

---

## Current Test Coverage Analysis

### Existing Test Classes (50 tests)

| Test Class | Tests | Coverage Area |
|------------|-------|---------------|
| `EcommerceFeatureTests` | 12 | Cart operations, product access, rate limiting, AJAX |
| `ThreeTierRoleTests` | 13 | Role-based access, store scoping, CRUD permissions |
| `CsrfProtectionTests` | 5 | CSRF token validation on auth forms |
| `CspReportTests` | 4 | Content Security Policy violation reporting |
| `CloudinaryUrlTests` | 1 | HTTPS URL generation |
| `DebtCalculationTests` | 4 | Debt creation, payment updates, balance calculations |
| `StockDeductionTests` | 2 | OrderItem stock validation |
| `PaymentValidationTests` | 4 | Payment amount validation logic |
| `StoreScopingTests` | 3 | Manager store isolation |
| `FinancialReportTests` | 1 | COGS calculation using period consignments |

### Test Execution Notes
- **All 50 tests pass** (with some template rendering warnings)
- Tests use Django's `TestCase` with database transactions
- Some tests use `override_settings` for cache isolation
- Rate limit tests use `LocMemCache` backend

---

## Critical Missing Test Areas

### 1. Model Validation & Constraints (HIGH PRIORITY)
**Missing tests for:**
- `User` model: email uniqueness (case-insensitive), email normalization in `save()`
- `StaffProfile`: `clean()` validation (manager requires store), `save()` behavior
- `Category`/`Brand`: slug generation, uniqueness handling
- `Product`: store auto-assignment in `save()`, price/stock constraints
- `Order`: store inference from items, status check constraint
- `OrderItem`: `clean()` stock validation (partial coverage), atomic stock updates in `save()`/`delete()`
- `Payment`: `clean()` validation (amount ≤ order total), status auto-determination in `save()`
- `Debt`: `calculate_outstanding_balance()` edge cases, `update()` vs `save()` signal loop prevention
- `StockAdjustment`: No tests at all
- `Consignment`/`ConsignmentItem`: `get_total_cost()`, `get_total_quantity()`, cost per unit/box calculations
- `Expense`/`ExpenseCategory`: No tests
- `Supplier`: No tests
- `ProductImage`: Cloudinary cleanup signal
- `EmailVerificationToken`/`PasswordResetToken`: `is_valid()` expiry logic

### 2. DRF API ViewSet Tests (HIGH PRIORITY)
**Zero tests for 6 ViewSets:**
- `CustomerViewSet` - queryset filtering by role
- `ProductViewSet` - store scoping, permissions
- `OrderViewSet` - store scoping, permissions
- `OrderItemViewSet` - store scoping
- `PaymentViewSet` - store scoping
- `DebtViewSet` - store scoping

**Missing permission class tests:**
- `IsManagerOrAdmin`
- `IsAdmin`
- `IsStoreManager` (object-level)

### 3. Form Tests (HIGH PRIORITY)
**Zero tests for 9 forms:**
- `CustomUserCreationForm` - email verification token creation, customer profile creation
- `CustomAuthenticationForm` - email_verified check
- `ProductForm` - manager store restriction, hidden store field
- `ConsignmentForm` - manager store restriction
- `ConsignmentItemForm` - cost calculations
- `ExpenseForm` - manager store restriction
- `SupplierForm` - basic validation
- `OrderForm`/`OrderItemForm` - basic validation
- `PaymentForm` - validation

### 4. Signal Tests (HIGH PRIORITY)
**Zero tests for 7 signal handlers:**
- `set_price_from_product` (OrderItem pre_save)
- `update_debt_after_payment` (Payment post_save)
- `create_debt_for_order` (Order post_save)
- `update_debt_after_orderitem` (OrderItem post_save)
- `create_customer` (User post_save)
- `merge_guest_cart_on_login` (user_logged_in)
- `delete_product_image_file` (ProductImage post_delete)

### 5. Cart Utility Tests (HIGH PRIORITY)
**Zero direct tests for `cart.py` functions:**
- `get_guest_cart_from_session`
- `get_or_create_user_cart`
- `get_cart_for_request` (authenticated vs guest)
- `add_item_to_cart` (race condition handling with `select_for_update`)
- `set_cart_item_quantity` (zero/negative → delete)
- `remove_cart_item`
- `clear_cart`
- `validate_cart_stock`
- `create_order_from_cart` (atomic stock locking, debt creation)
- `merge_guest_cart_into_user_cart` (quantity merging, cleanup)
- `get_cart_summary`

### 6. Decorator & Permission Tests (MEDIUM PRIORITY)
**Zero tests for:**
- `@manager_required` - redirects, role checks, is_active check
- `@admin_required` - redirects, role checks
- `@store_manager_required` - store matching logic
- `checkout_required` - session storage, redirect logic

### 7. Context Processor Tests (MEDIUM PRIORITY)
**Zero tests for:**
- `cart_summary` - authenticated vs guest cart
- `staff_context` - role flags, store assignment

### 8. View Tests - Major Gaps (HIGH PRIORITY)
**Missing entire view categories:**
- **Auth views**: `register_view`, `login_view`, `logout_view`, `verify_email`, `password_reset_request`, `password_reset_confirm`, `custom_login`
- **Customer views**: `dashboard_view`, `profile_view`, `change_password_view`
- **Cart/Checkout**: `cart_detail_view`, `update_cart_item_view`, `remove_cart_item_view`, `clear_cart_view`, `checkout_view` (POST flow)
- **Admin dashboard**: `admin_dashboard` (revenue trend, metrics)
- **Reports**: `reports_view` (date filtering, aggregations)
- **Payments**: `payment_list_view`, `update_payment`, `delete_payment`, `add_payment`, `add_payment_standalone`, `mark_payment_paid`
- **Products**: `admin_products_list`, `update_product` (image handling), `delete_product`, `adjust_stock`
- **Orders**: `admin_update_order`, `admin_delete_order`, `update_order_status`
- **Consignments**: `consignment_list`, `add_consignment`, `add_supplier`
- **Expenses**: `expense_list`, `add_expense`
- **Financial**: `financial_report` (COGS, profit calculations)
- **Staff**: `staff_list`, `staff_create`, `staff_edit`, `staff_delete`
- **Public**: `product_list` (filtering, search, pagination), `product_detail`
- **CSP/Health**: `csp_report_view`, `health_check`
- **DRF**: `ProfileView` API endpoint

### 9. Management Command Tests (MEDIUM PRIORITY)
**Zero tests for:**
- `seed_data` command - data creation, idempotency, `--no-input` flag

### 10. Integration/End-to-End Tests (MEDIUM PRIORITY)
**Missing critical user flows:**
- Guest → Add to cart → Login → Cart merge → Checkout → Order → Payment → Debt resolution
- Manager → Create product → Create order → Update status → Mark paid → Verify debt
- Admin → Create staff → Assign store → Verify scoping
- Consignment → Receive stock → Sell products → Financial report COGS accuracy
- Expense tracking → Financial report net profit

### 11. Edge Cases & Error Handling (MEDIUM PRIORITY)
- Race conditions in cart/order creation (partial coverage in `add_to_cart_view`)
- Concurrent payment creation exceeding order total
- Deleted product in cart during merge
- Expired email/password reset tokens
- Invalid CSP report payloads (partial coverage)
- Rate limit boundary conditions
- CSRF token rotation edge cases (partial coverage)
- Naive datetime handling in payment_date (warning in tests)

### 12. Template Tag Tests (LOW PRIORITY)
- `nav_tags.py` - No tests

---

## Recommended Test Suite Architecture

### Directory Structure
```
ecommerce/
├── tests/
│   ├── __init__.py
│   ├── conftest.py              # pytest fixtures (if using pytest)
│   ├── factories.py             # Factory Boy model factories
│   ├── test_models.py           # Model validation, constraints, methods
│   ├── test_views_auth.py       # Authentication views
│   ├── test_views_customer.py   # Customer-facing views
│   ├── test_views_admin.py      # Admin/manager views
│   ├── test_views_api.py        # DRF ViewSet tests
│   ├── test_forms.py            # Form validation tests
│   ├── test_signals.py          # Signal handler tests
│   ├── test_cart.py             # Cart utility function tests
│   ├── test_decorators.py       # Decorator/permission tests
│   ├── test_context_processors.py
│   ├── test_management_commands.py
│   ├── test_integration.py      # End-to-end flow tests
│   ├── test_edge_cases.py       # Race conditions, boundary tests
│   └── test_templatetags.py     # Template tag tests
```

### Test Design Principles

1. **Use Factory Boy** for test data creation (cleaner than manual object creation)
2. **Separate unit vs integration tests** - unit tests mock dependencies, integration tests use real DB
3. **Test behavior, not implementation** - focus on inputs/outputs
4. **Use parametrized tests** for similar scenarios (e.g., role permissions)
5. **Cover happy path + error cases** for each feature
6. **Test permissions at multiple levels** - decorator, DRF permission, queryset filtering
7. **Use `TransactionTestCase`** for tests requiring explicit transaction control
8. **Isolate rate limit/cache tests** with `override_settings`

---

## Implementation Priority Roadmap

### Phase 1: Foundation (Week 1-2) - HIGH IMPACT
| Task | Est. Tests | Effort |
|------|------------|--------|
| Model validation tests | ~30 | Medium |
| Cart utility tests | ~15 | Medium |
| Signal tests | ~12 | Medium |
| Form tests | ~20 | Medium |

### Phase 2: View Coverage (Week 2-3) - HIGH IMPACT
| Task | Est. Tests | Effort |
|------|------------|--------|
| Auth view tests | ~15 | Medium |
| Customer view tests | ~10 | Low |
| Cart/Checkout view tests | ~12 | Medium |
| Admin dashboard tests | ~8 | Medium |

### Phase 3: API & Permissions (Week 3) - HIGH IMPACT
| Task | Est. Tests | Effort |
|------|------------|--------|
| DRF ViewSet tests | ~18 | Medium |
| Permission class tests | ~10 | Low |
| Decorator tests | ~8 | Low |

### Phase 4: Business Logic (Week 3-4) - MEDIUM IMPACT
| Task | Est. Tests | Effort |
|------|------------|--------|
| Financial report tests | ~8 | Medium |
| Consignment/Expense tests | ~10 | Medium |
| Staff management tests | ~8 | Low |
| Payment/Order admin tests | ~12 | Medium |

### Phase 5: Integration & Edge Cases (Week 4) - MEDIUM IMPACT
| Task | Est. Tests | Effort |
|------|------------|--------|
| Integration flow tests | ~10 | High |
| Edge case/race condition tests | ~8 | High |
| Management command tests | ~4 | Low |

### Phase 6: Polish (Week 4-5) - LOW IMPACT
| Task | Est. Tests | Effort |
|------|------------|--------|
| Template tag tests | ~3 | Low |
| CSP/Health endpoint tests | ~4 | Low |
| Context processor tests | ~4 | Low |

**Total estimated new tests: ~250+** (5x current coverage)

---

## Sample Test Patterns

### Model Test Example
```python
# tests/test_models.py
class ProductModelTests(TestCase):
    def test_store_auto_assigned_on_save(self):
        product = Product.objects.create(name='Test', price=10, stock=5)
        self.assertIsNotNone(product.store)
        self.assertEqual(product.store.code, 'DEFAULT')
    
    def test_store_not_overridden_if_provided(self):
        store = Store.objects.create(name='Custom', code='CUSTOM')
        product = Product.objects.create(name='Test', price=10, stock=5, store=store)
        self.assertEqual(product.store, store)
    
    def test_slug_generation_category(self):
        cat = Category.objects.create(name='Test Category')
        self.assertEqual(cat.slug, 'test-category')
    
    def test_slug_uniqueness_category(self):
        Category.objects.create(name='Test')
        cat2 = Category.objects.create(name='Test')
        self.assertEqual(cat2.slug, 'test-1')
```

### View Test Example (Parametrized)
```python
# tests/test_views_admin.py
class AdminDashboardAccessTests(TestCase):
    @parameterized.expand([
        ('admin', True),
        ('manager', True),
        ('customer', False),
        (None, False),  # anonymous
    ])
    def test_dashboard_access(self, username, should_access):
        if username:
            user = User.objects.create_user(username=username)
            if username in ['admin', 'manager']:
                store = Store.objects.create(name='S', code='S')
                StaffProfile.objects.create(user=user, role=username, store=store)
            self.client.force_login(user)
        
        response = self.client.get(reverse('admin_dashboard'))
        if should_access:
            self.assertEqual(response.status_code, 200)
        else:
            self.assertEqual(response.status_code, 302)
```

### DRF Permission Test Example
```python
# tests/test_views_api.py
class ProductViewSetPermissionTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin', 'a@b.com', 'p')
        StaffProfile.objects.create(user=self.admin, role='admin')
        self.manager = User.objects.create_user('mgr', 'm@b.com', 'p')
        self.store = Store.objects.create(name='S', code='S')
        StaffProfile.objects.create(user=self.manager, role='manager', store=self.store)
        self.customer = User.objects.create_user('cust', 'c@b.com', 'p')
    
    def test_manager_only_sees_own_store_products(self):
        other_store = Store.objects.create(name='O', code='O')
        Product.objects.create(name='Mine', price=10, stock=5, store=self.store)
        Product.objects.create(name='Theirs', price=10, stock=5, store=other_store)
        
        self.client.force_authenticate(self.manager)
        response = self.client.get('/api/products/')
        
        self.assertEqual(len(response.data['results']), 1)
        self.assertEqual(response.data['results'][0]['name'], 'Mine')
```

### Signal Test Example
```python
# tests/test_signals.py
class SignalTests(TestCase):
    def test_create_customer_signal(self):
        user = User.objects.create_user('newuser', 'new@test.com', 'pass')
        self.assertTrue(Customer.objects.filter(user=user).exists())
    
    def test_create_debt_on_order(self):
        customer = Customer.objects.get(user=self.user)
        order = Order.objects.create(customer=customer, store=self.store, status='pending')
        OrderItem.objects.create(order=order, product=self.product, quantity=2, price=100)
        
        debt = Debt.objects.get(order=order)
        self.assertEqual(debt.outstanding_balance, 200)
        self.assertFalse(debt.is_paid)
    
    def test_update_debt_on_payment(self):
        # ... setup order with debt
        Payment.objects.create(order=order, amount=100, payment_method='cash', status='completed')
        debt.refresh_from_db()
        self.assertEqual(debt.outstanding_balance, 100)
```

### Cart Race Condition Test
```python
# tests/test_cart.py
class CartRaceConditionTests(TransactionTestCase):
    def test_concurrent_add_to_cart_atomic(self):
        """Test that concurrent cart additions don't lose items."""
        cart = Cart.objects.create()
        product = Product.objects.create(name='Test', price=10, stock=100)
        
        def add_item(qty):
            with transaction.atomic():
                item, _ = CartItem.objects.select_for_update().get_or_create(
                    cart=cart, product=product, defaults={'quantity': qty}
                )
                if not _:
                    item.quantity += qty
                    item.save()
        
        # Simulate concurrent requests
        threads = [threading.Thread(target=add_item, args=(1,)) for _ in range(10)]
        for t in threads: t.start()
        for t in threads: t.join()
        
        cart.refresh_from_db()
        self.assertEqual(cart.items.first().quantity, 10)
```

---

## Required Dependencies

Add to `requirements.txt`:
```
factory-boy==3.3.0
pytest-django==4.8.0
pytest-cov==4.1.0
parameterized==0.9.0
```

---

## CI/CD Integration

```yaml
# .github/workflows/test.yml
name: Tests
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:15
        env:
          POSTGRES_PASSWORD: postgres
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install -r requirements.txt
      - run: DJANGO_SECRET_KEY=test DATABASE_URL=postgres://postgres:postgres@localhost/postgres python manage.py test --parallel
      - run: coverage run --source=ecommerce manage.py test
      - run: coverage report --fail-under=80
```

---

## Coverage Targets

| Component | Current | Target |
|-----------|---------|--------|
| Models | ~20% | 95% |
| Views (FBV) | ~30% | 90% |
| DRF ViewSets | 0% | 90% |
| Forms | 0% | 85% |
| Signals | 0% | 90% |
| Cart utils | 0% | 95% |
| Decorators/Permissions | 0% | 90% |
| Management Commands | 0% | 80% |
| **Overall** | **~15%** | **85%+** |

---

## Quick Wins (Can Implement Immediately)

1. **Add `factory_boy` factories** for all models - reduces test setup boilerplate
2. **Move tests to `tests/` package** - better organization, discoverability
3. **Add parametrized role tests** - covers 3 roles × N views with minimal code
4. **Test all `clean()` methods** - catches validation bugs early
5. **Test signal handlers in isolation** - verifies side effects
6. **Add `setUpTestData`** for class-level fixtures - faster test runs

---

## Conclusion

The current 50 tests provide a **good foundation** for role-based access and cart functionality, but **miss ~80% of the codebase**. A systematic approach adding ~250 tests across the phases above will achieve 85%+ coverage and catch regressions in:

- **Financial accuracy** (debts, payments, COGS, reports)
- **Multi-store isolation** (critical for SaaS)
- **Race conditions** (cart, stock, payments)
- **API contracts** (DRF endpoints)
- **Signal side effects** (automatic debt/customer creation)
- **Edge cases** (expired tokens, deleted products, concurrent requests)

**Recommendation**: Start with Phase 1 (models, cart, signals, forms) as these are the foundation everything else builds on. They're also the fastest to write and highest ROI for bug prevention.