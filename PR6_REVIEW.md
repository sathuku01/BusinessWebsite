# PR #6 Review: Google OAuth Sign-in/Register with Email Verification

**Reviewer:** AI Code Reviewer (maintaining project)
**Date:** 2026-11-30
**Branch:** `feat/Add-google-auth`
**Base:** `main`

---

## Executive Summary

This PR introduces **Google OAuth authentication** and **improves email verification** (though the 6-digit code feature described in the PR body is **not implemented** - the branch still uses the 24-hour token-based approach). The PR also includes numerous unrelated improvements (rate limiting, health checks, password reset, query optimizations, model constraints, form enhancements).

**Overall: Good foundation for OAuth, but significant gap between PR description and implementation. Several issues need addressing before merge.**

---

## 🔴 Critical Issues

### 1. PR Description ≠ Implementation (Major Discrepancy)

The PR body claims:
> "replacing the 24-hour link-based verification with a 6-digit code sent via email (15-minute expiry). **No user account is created in the database until the verification code is successfully entered.**"

**Reality:** The code still uses the 24-hour token-based verification (`EmailVerificationToken` model, `verify_email` view). The 6-digit cache-based flow with `verify_code` view and template **does not exist** in this branch.

**Impact:** Misleading for reviewers and future maintainers. Either:
- Update PR description to match implementation, OR
- Implement the described 6-digit code flow

### 2. Duplicate `social_django.urls` Include

**Files:** `ecommerce_manager/urls.py` (line 27) AND `ecommerce/urls.py` (line 40)

```python
# ecommerce_manager/urls.py
path('auth/', include('social_django.urls', namespace='social')),  # Google OAuth

# ecommerce/urls.py
path('auth/', include('social_django.urls', namespace='social')),
```

**Problem:** Both are mounted at `/auth/` → route conflicts, unpredictable behavior.

**Fix:** Remove one. Since `ecommerce_manager/urls.py` is the root URLconf and already includes `ecommerce.urls` under `/api/`, keep it in `ecommerce_manager/urls.py` and remove from `ecommerce/urls.py`.

### 3. `social_core` Version Pinning Missing

**File:** `requirements.txt`
```
social-auth-app-django==5.4.1
```

Missing `social-auth-core` pin. The PR body mentions v4.9.1 but it's not in requirements. This will cause dependency resolution issues in production.

**Fix:** Add `social-auth-core==4.9.1` to requirements.txt

---

## 🟡 High Priority Issues

### 4. Pipeline: Missing `user_details` Step for Existing Users

**File:** `ecommerce/pipeline.py`

When linking to an existing user (line 33-36), the pipeline returns early without running `social_core.pipeline.user.user_details`. This means:
- Google profile data (name, picture) won't be synced on subsequent logins
- `load_extra_data` step is skipped for existing users

**Fix:** Move the existing-user check to after `social_user` step, or ensure `user_details` runs. Better: let the standard pipeline handle association, then customize only the creation logic.

### 5. Pipeline: Race Condition in Username Generation

**File:** `ecommerce/pipeline.py`, lines 38-44

```python
username = details.get('username') or email.split('@')[0]
base_username = username
counter = 1
while User.objects.filter(username=username).exists():
    username = f"{base_username}{counter}"
    counter += 1
```

Between the `.exists()` check and `.create_user()`, another request could create the same username (especially with common names like "john").

**Fix:** Use `get_or_create` with a unique constraint, or catch `IntegrityError` and retry.

### 6. Pipeline: Import Inside Function

**File:** `ecommerce/pipeline.py`, line 59

```python
from ecommerce.models import Customer  # Inside function
```

**Issue:** Runtime import hides circular dependency issues and slows cold starts. Move to module level.

### 7. Rate Limiter Uses Only IP Address

**File:** `ecommerce/views.py`, `rate_limit` decorator (line 87)

```python
ip = request.META.get('REMOTE_ADDR', 'unknown')
```

**Problems:**
- Behind Vercel/load balancer, all requests may appear from same IP (X-Forwarded-For not handled)
- No user-based rate limiting for authenticated endpoints
- `REMOTE_ADDR` can be spoofed

**Fix:** Use `request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()` with proper proxy config, or use `django-ratelimit` which handles this.

### 8. CSP `frame-src` Allows Google Accounts

**File:** `ecommerce_manager/settings.py`, line 153

```python
"frame-src": ["'self'", "https://accounts.google.com"],
```

**Risk:** Google's OAuth flow uses redirects, not iframes. `frame-src` is for `<iframe>`, `<frame>`, `<embed>`. This directive is unnecessary and widens attack surface.

**Fix:** Remove `frame-src` unless you're actually embedding Google in an iframe (unlikely for OAuth).

### 9. `verify_email` View: Token Deleted on Expiry But User Not Cleaned Up

**File:** `ecommerce/views.py`, lines 333-336

```python
if not verification.is_valid():
    messages.error(request, 'Verification link has expired.')
    verification.delete()
    return redirect('register')
```

**Issue:** The unverified user account remains in DB with `email_verified=False`, `is_active=True` (default). This leaves orphaned unverified accounts.

**Fix:** Also delete the user when token expires, or add a management command to clean up unverified users older than N days.

### 10. Password Reset: Token Not Deleted on Expiry

**File:** `ecommerce/views.py`, lines 417-420

```python
if not reset_token.is_valid():
    messages.error(request, 'Password reset link has expired.')
    reset_token.delete()
    return redirect('password_reset_request')
```

This one correctly deletes the token. Good.

---

## 🟢 Medium Priority Issues

### 11. Google OAuth: No `state` Parameter Validation Mentioned

The `social-auth-app-django` library handles `state` by default, but verify `SOCIAL_AUTH_REDIRECT_IS_HTTPS = True` in production to ensure secure state handling.

### 12. Settings: `SOCIAL_AUTH_RAISE_EXCEPTIONS = DEBUG`

**File:** `ecommerce_manager/settings.py`, line 207

```python
SOCIAL_AUTH_RAISE_EXCEPTIONS = DEBUG
```

In production (DEBUG=False), OAuth errors will be silently swallowed. Better to log them explicitly or use a custom error handler.

### 13. Templates: Inline SVG for Google Button

**Files:** `login.html`, `register.html`

Inline SVG (800+ chars) duplicated in two templates. Violates DRY.

**Fix:** Create a template partial `auth/_google_button.html` and `{% include %}` it.

### 14. `.env.example`: Missing Required Variables

The new variables are added but empty:
```
GOOGLE_OAUTH2_CLIENT_ID=
GOOGLE_OAUTH2_CLIENT_SECRET=
```

**Risk:** Deploy will fail silently (empty string passed to social-auth). Better to add a comment: `# REQUIRED: Get from Google Cloud Console`

### 15. Migrations: `email_verified` Default False But OAuth Sets True

**File:** `ecommerce/migrations/0007...`

```python
migrations.AddField(
    model_name="user",
    name="email_verified",
    field=models.BooleanField(default=False),
),
```

The pipeline sets `email_verified=True` for OAuth users. This is correct behavior but worth documenting in the model field help_text.

### 16. `Customer` Creation in Pipeline: No `select_related` / Race Condition

**File:** `ecommerce/pipeline.py`, line 60

```python
Customer.objects.create(user=user)
```

If `Customer` model has required fields beyond `user`, this will fail. Also, no transaction wrapping the user+customer creation (though Django's `create_user` + this is in same pipeline step).

---

## 🔵 Low Priority / Suggestions

### 17. Health Check: No Auth, Returns DB Error Details

**File:** `ecommerce/views.py`, `health_check` view

```python
return JsonResponse(
    {"status": "unhealthy", "database": "disconnected", "error": str(e)},
    status=503
)
```

Exposes internal error details. In production, return generic message and log details server-side.

### 18. CSP Report: Critical Violation Counter in Cache

```python
cache.incr("csp_critical_violations_1h")
```

No TTL set on the counter key. Will persist forever. Add timeout: `cache.set(key, 1, 3600)` on first incr, or use `cache.add` + `cache.incr`.

### 19. `password_reset_request`: Duplicate Import Block

**File:** `ecommerce/views.py`, lines 381-392

```python
import secrets
from django.utils import timezone
from datetime import timedelta
from .models import PasswordResetToken
```

These imports appear twice in the function (lines 370-378 and 381-388). Clean up.

### 20. `add_to_cart_view`: Race Condition on Stock Check

The view uses `select_for_update()` which is good, but the stock check and cart add are in separate transactions (cart add in `add_item_to_cart` which may have its own transaction). Ensure atomicity across both operations.

### 21. Type Hints Missing

New functions (`rate_limit`, `health_check`, `verify_email`, `password_reset_*`, pipeline) lack type hints. Project should adopt type hints for new code.

---

## ✅ Positive Observations

| Aspect | Comment |
|--------|---------|
| **OAuth Pipeline Design** | Clean separation: links existing accounts by email, creates new users with `email_verified=True` |
| **CSP Updates** | Properly adds Google OAuth domains to `connect-src` |
| **Rate Limiting** | Good start with cache-based approach on auth endpoints |
| **Query Optimizations** | Many views now use `select_related`, `annotate`, aggregates instead of Python loops |
| **Model Constraints** | Added `CheckConstraint`, `UniqueConstraint`, indexes - excellent for data integrity |
| **Form Enhancements** | Manager store filtering, hidden/disabled fields for multi-store support |
| **Security Headers** | SECRET_KEY rotation support, cookie SameSite, HSTS config |
| **Logging** | Structured JSON logging for CSP violations, SQL query logging |

---

## 📋 Required Changes Before Merge

### Must Fix (Blocking)
1. [ ] Remove duplicate `social_django.urls` include
2. [ ] Add `social-auth-core==4.9.1` to requirements.txt
3. [ ] Fix pipeline race condition in username generation
4. [ ] Move `Customer` import to module level in pipeline
5. [ ] Update PR description to match actual implementation (remove 6-digit code claims)
6. [ ] Handle unverified user cleanup on token expiry

### Should Fix
7. [ ] Fix pipeline to run `user_details` for existing users
8. [ ] Improve rate limiter to handle X-Forwarded-For
9. [ ] Remove unnecessary `frame-src` CSP directive
10. [ ] Extract Google button SVG to template partial
11. [ ] Add comments to `.env.example` for required OAuth vars
12. [ ] Fix duplicate imports in `password_reset_request`

### Nice to Have
13. [ ] Add type hints to new functions
14. [ ] Health check: don't expose error details
15. [ ] CSP counter: add TTL
16. [ ] Document `email_verified` behavior in model
17. [ ] Consider `django-ratelimit` package instead of custom decorator

---

## 🎯 Recommendation

**Conditional Approve** - The Google OAuth foundation is solid and the unrelated improvements are valuable. However, the **PR description must be corrected** (it describes features not in this branch) and the **critical issues (1-6) must be fixed** before merge.

Suggested path:
1. Author updates PR description to reflect actual changes
2. Fix critical issues 1-6
3. Re-review
4. Merge

The 6-digit code verification should be a separate PR with proper implementation.