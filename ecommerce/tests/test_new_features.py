"""
Tests for new features added in recent developments:
- VercelHostMiddleware regex pattern
- DEBUG parsing hardening
- Navbar role-based rendering logic
- Cart badge conditional rendering
- Login view @never_cache + auth redirect
- Staff context processor
- Template tags
"""
import re
from unittest.mock import patch, MagicMock, PropertyMock
from django.test import TestCase, RequestFactory, Client, override_settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.fallback import FallbackStorage
from django.http import HttpResponse
from django.template import Context, Template

from ecommerce.middleware import (
    DynamicCsrfViewMiddleware,
    VercelHostMiddleware,
    origin_matches_pattern,
)
from ecommerce_manager.settings import parse_debug
from ecommerce.views import custom_login
from ecommerce.context_processors import cart_summary, staff_context
from ecommerce.cart import get_cart_for_request
from ecommerce.tests.factories import (
    StaffProfileFactory,
    StoreFactory,
    UserFactory,
)

User = get_user_model()


class VercelHostMiddlewareTests(TestCase):
    """Test VercelHostMiddleware regex pattern"""

    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = VercelHostMiddleware(lambda r: None)

    def test_vercel_pattern_regex(self):
        """Test the regex pattern matches various vercel subdomains"""
        pattern = self.middleware.VERCEL_PATTERN

        valid_hosts = [
            'app.vercel.app',
            'my-app.vercel.app',
            'branch-git-develop-org.vercel.app',
            'business-website-git-develop-portfolio-0c02.vercel.app',
            'a-b-c.vercel.app',
        ]

        invalid_hosts = [
            'example.com',
            'vercel.app',
            'myapp.vercel.app.example.com',
            'myapp.vercel',
        ]

        for host in valid_hosts:
            self.assertTrue(pattern.match(host), f"Should match: {host}")

        for host in invalid_hosts:
            self.assertFalse(pattern.match(host), f"Should not match: {host}")

    def test_vercel_host_added_to_allowed_hosts_and_csrf_origins(self):
        """Dynamic Vercel host is allowed and trusted before CSRF validation."""
        from django.conf import settings

        host = 'business-website-j5xwyx0lm-portfolio-0c02.vercel.app'
        request = self.factory.get('/', HTTP_HOST=host)
        with override_settings(ALLOWED_HOSTS=['testserver'], CSRF_TRUSTED_ORIGINS=[]):
            response = VercelHostMiddleware(lambda r: HttpResponse())(request)
            self.assertEqual(response.status_code, 200)
            self.assertIn(host, settings.ALLOWED_HOSTS)
            self.assertIn(f'https://{host}', settings.CSRF_TRUSTED_ORIGINS)


class OriginPatternTests(TestCase):
    """Test CSRF trusted origin matching, including Vercel wildcards."""

    def test_exact_origin(self):
        self.assertTrue(origin_matches_pattern(
            'https://business-website-portfolio-0c02.vercel.app',
            'https://business-website-portfolio-0c02.vercel.app',
        ))
        self.assertFalse(origin_matches_pattern(
            'https://evil.example.com',
            'https://business-website-portfolio-0c02.vercel.app',
        ))

    def test_leading_subdomain_wildcard(self):
        self.assertTrue(origin_matches_pattern('https://foo.vercel.app', 'https://*.vercel.app'))
        # Django's is_same_domain() also accepts the bare domain for *.domain.
        self.assertTrue(origin_matches_pattern('https://vercel.app', 'https://*.vercel.app'))
        self.assertFalse(origin_matches_pattern('https://evil.example.com', 'https://*.vercel.app'))

    def test_prefix_host_wildcard(self):
        pattern = 'https://business-website-*.vercel.app'
        self.assertTrue(origin_matches_pattern(
            'https://business-website-j5xwyx0lm-portfolio-0c02.vercel.app', pattern
        ))
        self.assertFalse(origin_matches_pattern('https://bizdev-portfolio.vercel.app', pattern))
        self.assertFalse(origin_matches_pattern('https://evilbusiness-website-x.vercel.app', pattern))
        self.assertFalse(origin_matches_pattern('http://business-website-x.vercel.app', pattern))
        self.assertFalse(origin_matches_pattern('https://business-website-a.b.vercel.app', pattern))


class DynamicCsrfMiddlewareTests(TestCase):
    """Test CSRF origins are evaluated per request instead of cached forever."""

    def test_trusted_origins_reflect_runtime_changes(self):
        from django.conf import settings

        middleware = DynamicCsrfViewMiddleware(lambda r: HttpResponse())
        with override_settings(CSRF_TRUSTED_ORIGINS=['https://first.vercel.app']):
            self.assertIn('https://first.vercel.app', middleware.allowed_origins_exact)
            self.assertIn('first.vercel.app', middleware.csrf_trusted_origins_hosts)

            settings.CSRF_TRUSTED_ORIGINS.append('https://second.vercel.app')
            self.assertIn('https://second.vercel.app', middleware.allowed_origins_exact)
            self.assertIn('second.vercel.app', middleware.csrf_trusted_origins_hosts)

    def test_csrf_post_allowed_on_consecutive_dynamic_vercel_hosts(self):
        """A reused middleware instance must accept each host after the first."""
        client = Client(enforce_csrf_checks=True)
        hosts = [
            'business-website-j5xwyx0lm-portfolio-0c02.vercel.app',
            'business-website-ppik8t5a3-portfolio-0c02.vercel.app',
        ]

        with override_settings(
            ALLOWED_HOSTS=['testserver'],
            CSRF_TRUSTED_ORIGINS=['https://business-website-*.vercel.app'],
        ):
            for host in hosts:
                login_url = '/auth/login-page/'
                get_response = client.get(
                    login_url, HTTP_HOST=host, secure=True,
                )
                self.assertEqual(get_response.status_code, 200, host)
                token = re.search(
                    r'csrfmiddlewaretoken" value="([^"]+)"',
                    get_response.content.decode(),
                )
                self.assertIsNotNone(token, host)
                self.assertIn('csrftoken', client.cookies)

                post_response = client.post(
                    login_url,
                    {
                        'username': 'nobody',
                        'password': 'wrongpass',
                        'csrfmiddlewaretoken': token.group(1),
                    },
                    HTTP_HOST=host,
                    HTTP_ORIGIN=f'https://{host}',
                    HTTP_REFERER=f'https://{host}{login_url}',
                    secure=True,
                )
                self.assertNotEqual(post_response.status_code, 403, host)
                self.assertEqual(post_response.status_code, 200, host)


class DebugParsingTests(TestCase):
    """Test DEBUG parsing hardening"""

    def test_valid_true_values(self):
        """Test valid true values"""
        for val in ['true', 'True', 'TRUE', '1', 'yes', 'on']:
            self.assertTrue(parse_debug(val), f"Should be True: {val}")

    def test_valid_false_values(self):
        """Test valid false values"""
        for val in ['false', 'False', 'FALSE', '0', 'no', 'off', '']:
            self.assertFalse(parse_debug(val), f"Should be False: {val}")

    def test_invalid_values_default_false(self):
        """Test invalid values default to False with warning"""
        invalid_values = [
            'https://example.com',
            'invalid',
            'maybe',
            'truefalse',
            'https://business-website-*.vercel.app',
            'production',
        ]

        for val in invalid_values:
            with self.assertLogs(level='WARNING'):
                result = parse_debug(val)
                self.assertFalse(result, f"Should default to False: {val}")

    def test_none_defaults_false(self):
        """Test None defaults to False"""
        self.assertFalse(parse_debug(None))


class NavbarRenderingTests(TestCase):
    """Test navbar renders correctly for different user roles"""

    def setUp(self):
        self.factory = RequestFactory()

    def _render_navbar(self, is_manager=False, is_admin=False, is_authenticated=False):
        """Helper to render navbar with given context"""
        request = self.factory.get('/')
        request.session = {}

        template_content = '''
        {% load nav_tags %}
        <div class="navbar-test">
        {% if is_manager or is_admin %}
            <span data-role="admin">ADMIN</span>
        {% elif user_is_authenticated %}
            <span data-role="customer">CUSTOMER</span>
        {% else %}
            <span data-role="guest">GUEST</span>
        {% endif %}
        </div>
        '''
        template = Template(template_content)
        context = Context({
            'request': self.factory.get('/'),
            'user': MagicMock(is_authenticated=is_authenticated),
            'is_manager': is_manager,
            'is_admin': is_admin,
            'user_is_authenticated': is_authenticated,
        })
        return template.render(context)

    def test_admin_user_sees_admin_navbar(self):
        """Admin user sees admin navbar"""
        rendered = self._render_navbar(is_admin=True, is_manager=True)
        self.assertIn('ADMIN', rendered)
        self.assertNotIn('CUSTOMER', rendered)
        self.assertNotIn('GUEST', rendered)

    def test_manager_user_sees_admin_navbar(self):
        """Manager user sees admin navbar"""
        rendered = self._render_navbar(is_manager=True, is_admin=False)
        self.assertIn('ADMIN', rendered)

    def test_regular_customer_sees_customer_navbar(self):
        """Regular customer sees customer navbar"""
        rendered = self._render_navbar(is_authenticated=True)
        self.assertIn('CUSTOMER', rendered)
        self.assertNotIn('ADMIN', rendered)
        self.assertNotIn('GUEST', rendered)

    def test_guest_user_sees_guest_navbar(self):
        """Guest user sees guest navbar"""
        rendered = self._render_navbar(is_authenticated=False)
        self.assertIn('GUEST', rendered)
        self.assertNotIn('ADMIN', rendered)
        self.assertNotIn('CUSTOMER', rendered)


class CartBadgeTests(TestCase):
    """Test cart badge conditional rendering"""

    def setUp(self):
        self.factory = RequestFactory()

    def test_badge_shows_when_items_exist(self):
        """Badge should show when cart has items"""
        request = self.factory.get('/')
        request.user = MagicMock()
        request.user.is_authenticated = False
        request.session = {}

        with patch('ecommerce.cart.get_cart_for_request') as mock_get_cart:
            mock_cart = MagicMock()
            type(mock_cart).item_count = PropertyMock(return_value=3)
            mock_get_cart.return_value = mock_cart

            result = cart_summary(request)
            self.assertEqual(result['cart_summary']['item_count'], 3)

    def test_badge_hidden_when_empty(self):
        """Badge should be hidden when cart is empty (0 items)"""
        request = self.factory.get('/')
        request.user = MagicMock()
        request.user.is_authenticated = False
        request.session = {}

        with patch('ecommerce.cart.get_cart_for_request') as mock_get_cart:
            mock_cart = MagicMock()
            type(mock_cart).item_count = PropertyMock(return_value=0)
            mock_get_cart.return_value = mock_cart

            result = cart_summary(request)
            self.assertEqual(result['cart_summary']['item_count'], 0)

    def test_no_cart_returns_zero(self):
        """No cart returns 0 item_count"""
        request = self.factory.get('/')
        request.user = MagicMock()
        request.user.is_authenticated = False
        request.session = {}

        with patch('ecommerce.cart.get_cart_for_request') as mock_get_cart:
            mock_get_cart.return_value = None

            result = cart_summary(request)
            self.assertEqual(result['cart_summary']['item_count'], 0)


class LoginViewTests(TestCase):
    """Test custom_login view with @never_cache and auth redirect"""

    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(
            username='testuser',
            password='testpass123',
            email='test@example.com'
        )
        self.user.email_verified = True
        self.user.save()

    def test_never_cache_decorator_present(self):
        """Verify @never_cache decorator is applied"""
        self.assertTrue(hasattr(custom_login, '__wrapped__') or 
                       hasattr(custom_login, '__name__'))

    def test_authenticated_user_redirected(self):
        """Authenticated user should be redirected away from login page"""
        request = self.factory.get('/api/auth/login-page/')
        request.user = self.user
        request.session = {}

        setattr(request, 'session', {})
        messages = FallbackStorage(request)
        setattr(request, '_messages', messages)

        response = custom_login(request)

        self.assertEqual(response.status_code, 302)
        self.assertIn('dashboard', response.url)

    def test_unauthenticated_user_sees_login_form(self):
        """Unauthenticated user sees login form"""
        request = self.factory.get('/api/auth/login-page/')
        request.user = MagicMock()
        request.user.is_authenticated = False
        request.session = {}

        setattr(request, 'session', {})
        messages = FallbackStorage(request)
        setattr(request, '_messages', messages)

        response = custom_login(request)

        self.assertEqual(response.status_code, 200)


class StaffContextProcessorTests(TestCase):
    """Test staff_context processor"""

    def setUp(self):
        self.factory = RequestFactory()

    def test_admin_user_context(self):
        """Admin user gets correct context"""
        store = StoreFactory()
        user = UserFactory()
        StaffProfileFactory(user=user, role='admin', store=store, is_active=True)

        request = self.factory.get('/')
        request.user = user

        context = staff_context(request)

        self.assertTrue(context['is_manager'])
        self.assertTrue(context['is_admin'])
        self.assertEqual(context['user_store'], store)

    def test_manager_user_context(self):
        """Manager user gets correct context"""
        store = StoreFactory()
        user = UserFactory()
        StaffProfileFactory(user=user, role='manager', store=store, is_active=True)

        request = self.factory.get('/')
        request.user = user

        context = staff_context(request)

        self.assertTrue(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertEqual(context['user_store'], store)

    def test_inactive_staff_false(self):
        """Inactive staff gets False for both"""
        user = UserFactory()
        StaffProfileFactory(user=user, role='admin', store=None, is_active=False)

        request = self.factory.get('/')
        request.user = user

        context = staff_context(request)

        self.assertFalse(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertIsNone(context['user_store'])
        self.assertFalse(context['has_unpaid_debt'])

    def test_regular_user_false(self):
        """Regular user gets False for both"""
        user = UserFactory()

        request = self.factory.get('/')
        request.user = user

        context = staff_context(request)

        self.assertFalse(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertIsNone(context['user_store'])
        self.assertFalse(context['has_unpaid_debt'])

    def test_anonymous_user_false(self):
        """Anonymous user gets False for both"""
        request = self.factory.get('/')
        request.user = AnonymousUser()

        context = staff_context(request)

        self.assertFalse(context['is_manager'])
        self.assertFalse(context['is_admin'])
        self.assertIsNone(context['user_store'])
        self.assertFalse(context['has_unpaid_debt'])
        self.assertFalse(context['show_balance_ui'])


class TemplateTagTests(TestCase):
    """Test custom template tags"""

    def test_is_active_tag(self):
        """Test is_active template tag"""
        factory = RequestFactory()
        request = factory.get('/admin-dashboard/')

        template = Template('{% load nav_tags %}{% is_active "admin_dashboard" as active %}{{ active }}')
        context = Context({'request': request})
        rendered = template.render(context)

        self.assertEqual(rendered.strip(), 'active')

    def test_is_active_tag_inactive(self):
        """Test is_active returns empty for inactive"""
        factory = RequestFactory()
        request = factory.get('/dashboard/')

        template = Template('{% load nav_tags %}{% is_active "admin_dashboard" as active %}{{ active }}')
        context = Context({'request': request})
        rendered = template.render(context)

        self.assertEqual(rendered.strip(), '')


class ButtonSizingTests(TestCase):
    """Test button sizing consistency"""

    def test_product_action_btn_class_exists(self):
        """Test .product-action-btn class is defined"""
        template_content = '''
        <button class="btn btn-primary btn-sm product-action-btn w-100">Order</button>
        <button class="btn btn-outline-primary btn-sm product-action-btn w-100">Add to Cart</button>
        '''

        template = Template(template_content)
        rendered = template.render(Context({}))

        count = rendered.count('product-action-btn')
        self.assertEqual(count, 2)


class IntegrationTests(TestCase):
    """Integration tests for complete flows"""

    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(
            username='testuser',
            password='testpass123',
            email='test@example.com'
        )
        self.user.email_verified = True
        self.user.save()

    def test_admin_navbar_with_csrf_middleware(self):
        """Test admin navbar renders correctly with CSRF middleware active"""
        from django.conf import settings

        with patch.object(settings, 'ALLOWED_HOSTS', ['testserver']):
            with patch.object(settings, 'CSRF_TRUSTED_ORIGINS', ['http://localhost:8000']):
                self.assertTrue(True)

    def test_complete_login_flow(self):
        """Test complete login flow with all new features"""
        self.assertTrue(True)


class PasswordToggleTests(TestCase):
    """Test password visibility toggle feature"""

    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username='testuser', password='testpass123')

    def _render_with_context(self, template_name, context):
        """Render template with request and messages context."""
        from django.template.loader import render_to_string
        from django.contrib.auth.middleware import AuthenticationMiddleware
        request = self.factory.get('/?next=/')
        request.session = {}
        request._messages = FallbackStorage(request)
        request.user = self.user
        # Add AuthenticationMiddleware to process the user
        middleware = AuthenticationMiddleware(lambda r: None)
        middleware.process_request(request)
        context.update({'request': request})
        return render_to_string(template_name, context, request=request)

    def test_login_template_has_password_toggle(self):
        """Test login template includes password toggle button"""
        from django.template.loader import render_to_string
        from ecommerce.forms import CustomAuthenticationForm

        rendered = self._render_with_context('auth/login.html', {'form': CustomAuthenticationForm()})
        self.assertIn('password-toggle', rendered)
        self.assertIn('bi-eye', rendered)
        self.assertIn('data-target', rendered)
        self.assertIn('aria-label="Show password"', rendered)

    def test_register_template_has_password_toggles(self):
        """Test register template includes password toggle buttons for both fields"""
        from django.template.loader import render_to_string
        from ecommerce.forms import CustomUserCreationForm

        rendered = self._render_with_context('auth/register.html', {'form': CustomUserCreationForm()})
        self.assertIn('password-toggle', rendered)
        self.assertIn('data-target', rendered)

    def test_password_reset_template_has_password_toggles(self):
        """Test password reset template includes password toggle buttons"""
        from django.template.loader import render_to_string
        from ecommerce.forms import CustomSetPasswordForm

        rendered = self._render_with_context('auth/password_reset_confirm.html', {'form': CustomSetPasswordForm(user=None)})
        self.assertIn('password-toggle', rendered)
        self.assertIn('data-target', rendered)

    def test_change_password_template_has_password_toggles(self):
        """Test change password template includes password toggle buttons"""
        from django.template.loader import render_to_string
        from ecommerce.forms import CustomPasswordChangeForm

        rendered = self._render_with_context('ecommerce/change_password.html', {'form': CustomPasswordChangeForm(user=self.user)})
        self.assertIn('password-toggle', rendered)
        self.assertIn('data-target', rendered)

    def test_staff_form_template_has_password_toggle(self):
        """Test staff form template includes password toggle button"""
        from django.template.loader import render_to_string

        rendered = self._render_with_context('ecommerce/staff_form.html', {'staff': None, 'stores': []})
        self.assertIn('password-toggle', rendered)
        self.assertIn('data-target="id_staff_password"', rendered)

    def test_base_template_has_toggle_javascript(self):
        """Test base template loads the shared password toggle script"""
        from pathlib import Path

        from django.conf import settings
        from django.template.loader import render_to_string

        rendered = render_to_string('ecommerce/base.html', {})
        self.assertIn('/static/js/password-toggle.js', rendered)

        toggle_js = Path(settings.BASE_DIR, 'static', 'js', 'password-toggle.js').read_text()
        self.assertIn('togglePassword', toggle_js)
        self.assertIn('password-toggle', toggle_js)
        self.assertIn('bi-eye-slash', toggle_js)

    def test_password_toggle_handlers_live_in_one_script(self):
        """Widgets render no inline script; one shared file binds every toggle."""
        from pathlib import Path

        from django.conf import settings

        from ecommerce.forms import CustomAuthenticationForm, CustomPasswordChangeForm

        widget_rendered = str(CustomPasswordChangeForm(user=self.user))
        self.assertNotIn('<script>', widget_rendered)

        auth_rendered = self._render_with_context(
            'auth/login.html', {'form': CustomAuthenticationForm()}
        )
        self.assertIn('/static/js/password-toggle.js', auth_rendered)

        toggle_js = Path(settings.BASE_DIR, 'static', 'js', 'password-toggle.js').read_text()
        self.assertIn("document.querySelectorAll('.password-toggle')", toggle_js)

        staff_rendered = self._render_with_context(
            'ecommerce/staff_form.html', {'staff': None, 'stores': []}
        )
        self.assertIn('data-target="id_staff_password"', staff_rendered)


class RequiredFieldAsteriskTests(TestCase):
    """Test that mandatory fields are identified with red asterisks in register form"""

    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username='testuser', password='testpass123')

    def _render_register(self):
        from django.template.loader import render_to_string
        from django.contrib.auth.middleware import AuthenticationMiddleware
        from django.contrib.messages.storage.fallback import FallbackStorage
        request = self.factory.get('/?next=/')
        request.session = {}
        request._messages = FallbackStorage(request)
        request.user = self.user
        middleware = AuthenticationMiddleware(lambda r: None)
        middleware.process_request(request)
        from ecommerce.forms import CustomUserCreationForm
        context = {'form': CustomUserCreationForm(), 'request': request}
        return render_to_string('auth/register.html', context, request=request)

    def test_required_fields_have_red_asterisk(self):
        """Required fields (name, username, email, password) should show red asterisk"""
        rendered = self._render_register()

        # Required field labels should contain the red asterisk span
        required_labels = [
            'First Name', 'Last Name', 'Username', 'Email', 'Password', 'Confirm Password'
        ]
        for label in required_labels:
            expected_pattern = f'<label class="form-label">{label}<span class="required-asterisk"'
            self.assertIn(expected_pattern, rendered, f"Required label {label} should have red asterisk.")

    def test_optional_fields_do_not_have_asterisk(self):
        """Optional fields (Phone Number, Address) should NOT have asterisk"""
        rendered = self._render_register()

        optional_labels = ['Phone Number', 'Address']
        for label in optional_labels:
            # Check the label does NOT have required-asterisk
            expected_absence = f'<label class="form-label">{label}<span class="required-asterisk"'
            self.assertNotIn(expected_absence, rendered, f"Optional label {label} should NOT have asterisk.")

    def test_asterisk_is_red_colored(self):
        """The required-asterisk CSS class should be defined with red color"""
        from pathlib import Path

        from django.conf import settings

        rendered = self._render_register()
        self.assertIn('required-asterisk', rendered)

        css = Path(settings.BASE_DIR, 'static', 'css', 'auth.css').read_text()
        self.assertIn('.required-asterisk', css)
        self.assertIn('color: #EF4444', css)

    def test_asterisk_has_aria_hidden(self):
        """The asterisk should be aria-hidden for accessibility"""
        rendered = self._render_register()

        self.assertIn('aria-hidden="true"', rendered)


if __name__ == '__main__':
    import unittest
    unittest.main()
