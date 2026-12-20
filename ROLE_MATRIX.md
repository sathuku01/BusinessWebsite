# Role Matrix — Three-Tier Access Control

## Overview

| Role | Description | Store Scoped |
|------|-------------|--------------|
| **Customer** | Storefront shopper | N/A (own data only) |
| **Store Manager** | Day-to-day store operations | ✅ Yes (assigned store only) |
| **Admin** | System administration | ❌ No (all stores) |

---

## Permission Matrix

| Feature / Action | Customer | Store Manager | Admin |
|------------------|----------|---------------|-------|
| **Authentication** |
| Register/Login | ✅ | ✅ | ✅ |
| Password Change | ✅ | ✅ | ✅ |
| Profile Update | ✅ | ✅ | ✅ |
| **Products** |
| View Products (storefront) | ✅ (active products/variations only) | ✅ (active products/variations only) | ✅ (active products/variations only) |
| View Products (admin list) | ❌ | ✅ | ✅ |
| Create Product | ❌ | ✅ (auto-assigned to store) | ✅ (any store) |
| Edit Product (active or inactive) | ❌ | ✅ (own store only) | ✅ (any store) |
| Activate / Deactivate Product | ❌ | ✅ (own store only) | ✅ (any store) |
| Bulk Activate / Deactivate | ❌ | ✅ (own store only) | ✅ (any store) |
| Filter Products by Status | ❌ | ✅ (own store only) | ✅ (any store) |
| Manage Product Variations | ❌ | ✅ (own store and parent only) | ✅ (any store) |
| View Product Status History | ❌ | ✅ (own store only, read-only) | ✅ (any store, read-only) |
| Delete Product | ❌ | ✅ (own store only; parents with variations protected) | ✅ (any store; parents with variations protected) |
| Stock Adjustments | ❌ | ✅ (own store only, including inactive products) | ✅ (any store, including inactive products) |
| **Orders** |
| Place Order (checkout) | ✅ | ❌ | ❌ |
| View Own Orders | ✅ | ❌ | ❌ |
| View All Orders (store) | ❌ | ✅ | ❌ |
| View All Orders (all stores) | ❌ | ❌ | ✅ |
| Update Order Status | ❌ | ✅ (own store) | ✅ |
| Delete Order | ❌ | ✅ (own store) | ✅ |
| Mark Order Paid | ❌ | ✅ (own store) | ✅ |
| **Payments** |
| View Own Payments | ✅ | ❌ | ❌ |
| Record Payment | ❌ | ✅ (own store orders) | ✅ |
| Edit Payment | ❌ | ✅ (own store) | ✅ |
| Delete Payment | ❌ | ❌ | ✅ |
| **Debts** |
| View Own Debts | ✅ (only when an unpaid balance exists) | ❌ | ❌ |
| View All Debts (store) | ❌ | ✅ | ❌ |
| View All Debts (all stores) | ❌ | ❌ | ✅ |
| Manage Debts | ❌ | ✅ (own store) | ✅ |
| **Consignments** |
| View Consignments | ❌ | ✅ (own store) | ✅ |
| Create Consignment | ❌ | ✅ (auto-assigned to store) | ✅ |
| Manage Suppliers | ❌ | ✅ | ✅ |
| **Expenses** |
| View Expenses | ❌ | ✅ (own store) | ✅ |
| Create Expense | ❌ | ✅ (auto-assigned to store) | ✅ |
| **Reports** |
| View Financial Report | ❌ | ✅ Read-only (own store) | ✅ Read/Export |
| View Sales/Payment Reports | ❌ | ✅ (own store) | ✅ |
| **Staff Management** |
| View Staff List | ❌ | ❌ | ✅ |
| Create Manager | ❌ | ❌ | ✅ |
| Create Admin | ❌ | ❌ | ✅ |
| Edit Staff (role, store, active) | ❌ | ❌ | ✅ |
| Delete Manager | ❌ | ❌ | ✅ |
| Delete Admin | ❌ | ❌ | ❌ |
| **System** |
| Django Admin (`/admin/`) | ❌ | ❌ | ✅ (is_staff) |
| System Settings | ❌ | ❌ | ✅ |

---

## UI Navigation (Navbar Tabs)

| Tab | Customer | Manager | Admin |
|-----|----------|---------|-------|
| Dashboard | ❌ | ✅ | ✅ |
| Products | ✅ (storefront) | ✅ (admin) | ✅ (admin) |
| Orders | ✅ (my orders) | ✅ (all store) | ✅ (all) |
| Payments | ❌ | ✅ | ✅ |
| Debts | ✅ (my debts) | ✅ (all store) | ✅ (all) |
| Consignments | ❌ | ✅ | ✅ |
| Expenses | ❌ | ✅ | ✅ |
| Reports | ❌ | ✅ | ✅ |
| Financial Report | ❌ | ✅ | ✅ |
| Staff | ❌ | ❌ | ✅ |

---

## API Endpoints (DRF)

| Endpoint | Customer | Manager | Admin |
|----------|----------|---------|-------|
| `/api/products/` (list/create) | ❌ | ✅ (store-scoped) | ✅ |
| `/api/products/{id}/` | ❌ | ✅ (store-scoped, all statuses) | ✅ (all statuses) |
| `/api/products/?status={active,inactive}` | ❌ | ✅ (store-scoped) | ✅ |
| `/api/products/{id}/activate/` / `deactivate/` | ❌ | ✅ (own store only) | ✅ |
| `/api/products/bulk-status/` | ❌ | ✅ (own store only) | ✅ |
| `/api/orders/` | ❌ | ✅ (store-scoped) | ✅ |
| `/api/orders/{id}/` | ❌ | ✅ (store-scoped) | ✅ |
| `/api/payments/` | ❌ | ✅ (store-scoped) | ✅ |
| `/api/debts/` | ❌ | ✅ (store-scoped) | ✅ |
| `/api/customers/` | ✅ (own only) | ❌ | ✅ |

Product status is read-only through ordinary product API create/update requests. Dedicated actions use the shared audited status service. New products default to active; managers cannot assign products or variation parents to another store. Customers have no public product-management API access.

---

## Implementation Details

### Decorators (`ecommerce/decorators.py`)
```python
@manager_required   # role in ['manager', 'admin']
@admin_required     # role == 'admin'
```

### DRF Permissions (`ecommerce/permissions.py`)
```python
IsManagerOrAdmin    # has_permission: manager or admin
IsAdmin             # has_permission: admin only
IsStoreManager      # has_object_permission: store match
```

### Context Processor (`ecommerce/context_processors.py`)
```python
staff_context(request) → {
    'is_manager': bool,
    'is_admin': bool,
    'user_store': Store or None
}
```

### View Filtering Pattern
```python
# In every manager view:
is_admin = user.is_superuser or (hasattr(user, 'staff_profile') and user.staff_profile.role == 'admin')
store = None if is_admin else user.staff_profile.store

if is_admin:
    qs = Model.objects.all()
else:
    qs = Model.objects.filter(store=store)
```

---

## Testing Coverage

All role permutations tested in `ecommerce/tests.py`:
- ✅ Admin accesses everything
- ✅ Manager accesses store-scoped data only
- ✅ Customer accesses own data only
- ✅ Anonymous redirected to login
- ✅ Manager cannot access staff management
- ✅ Admin can manage staff
- ✅ Store scoping enforced on orders, products, payments, debts