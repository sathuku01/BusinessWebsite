"""Regression tests for the Revive Enterprises branding component and copy."""
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ecommerce.models import PasswordResetToken
from ecommerce.tests.factories import UserFactory


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class BrandLogoRenderingTests(TestCase):
    def assertBrandedLogo(self, response):
        html = response.content.decode()
        self.assertContains(response, 'aria-label="Revive Enterprises"')
        self.assertContains(response, 'class="brand-logo__text">Revive Enterprises</span>')
        self.assertContains(response, '/static/img/independent-white.svg')
        self.assertRegex(
            html,
            r'<a href="%s"[^>]*aria-label="Revive Enterprises"' % reverse('product_list'),
        )
        self.assertNotIn('BizStore', html)

    def test_storefront_navbar_uses_linked_brand_logo(self):
        response = self.client.get(reverse('product_list'))

        self.assertEqual(response.status_code, 200)
        self.assertBrandedLogo(response)
        self.assertContains(response, 'Products — Revive Enterprises')

    def test_auth_pages_use_linked_brand_logo(self):
        user = UserFactory()
        PasswordResetToken.objects.create(
            user=user,
            token='valid-reset-token',
            expires_at=timezone.now() + timedelta(hours=1),
        )

        pages = [
            (reverse('login'), 'Sign In — Revive Enterprises'),
            (reverse('register'), 'Create Account — Revive Enterprises'),
            (reverse('password_reset_request'), 'Reset Password — Revive Enterprises'),
            (
                reverse('password_reset_confirm', kwargs={'token': 'valid-reset-token'}),
                'Reset Password — Revive Enterprises',
            ),
        ]

        for url, expected_title in pages:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertBrandedLogo(response)
                self.assertContains(response, expected_title)

    def test_navbar_wordmark_keeps_original_brand_font_and_size(self):
        from pathlib import Path
        from django.conf import settings

        response = self.client.get(reverse('product_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="brand-logo__text">Revive Enterprises</span>')
        theme_css = Path(settings.BASE_DIR / 'static' / 'css' / 'theme.css').read_text()
        self.assertIn("--font-heading: 'Inter Tight'", theme_css)
        self.assertIn('.navbar-floating .brand-logo__text', theme_css)
        self.assertIn('font-size: 1.75rem;', theme_css)
        self.assertNotIn('Quicksand', response.content.decode())

    def test_auth_wordmark_font_size(self):
        from pathlib import Path
        from django.conf import settings

        auth_css = Path(settings.BASE_DIR / 'static' / 'css' / 'auth.css').read_text()
        self.assertIn('.auth-logo .brand-logo__text', auth_css)
        self.assertIn('font-size: 1.6rem;', auth_css)
        self.assertIn("'Inter Tight'", auth_css)

        pages = [
            reverse('login'),
            reverse('register'),
            reverse('password_reset_request'),
        ]

        for url in pages:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, '/static/css/auth.css')
                self.assertNotContains(response, 'Quicksand')
                self.assertNotContains(response, 'DM Sans')

    def test_logo_and_wordmark_are_a_single_link(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertRegex(
            html,
            r'<a href="%s"[^>]*>\s*<img[^>]*independent-white\.svg[^>]*>\s*'
            r'<span class="brand-logo__text">Revive Enterprises</span>\s*</a>'
            % reverse('product_list'),
        )

    def test_footer_brand_link_points_to_product_list(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()
        footer = html.split('class="site-footer"', 1)[1].split('</footer>', 1)[0]

        self.assertIn('href="%s"' % reverse('product_list'), footer)
        self.assertNotIn('brand-logo__text', footer)

    @override_settings(BRAND_NAME='Acme Store')
    def test_brand_name_comes_from_settings(self):
        response = self.client.get(reverse('product_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Products — Acme Store')
        self.assertContains(response, 'aria-label="Acme Store"')
        self.assertContains(response, 'class="brand-logo__text">Acme Store</span>')

        login_response = self.client.get(reverse('login'))
        self.assertContains(login_response, '<title>Sign In — Acme Store</title>')

    @override_settings(BRAND_HERO_LOGO='img/alternate-logo.jpeg')
    def test_hero_logo_comes_from_settings(self):
        response = self.client.get(reverse('product_list'))

        self.assertContains(response, '/static/img/alternate-logo.jpeg')
        self.assertNotContains(response, 'revive-logo.jpeg')

    @override_settings(BRAND_NAME='Acme Store', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_email_subjects_use_configured_brand_name(self):
        user = UserFactory(email='dynamicbrand@example.com')
        self.client.post(reverse('password_reset_request'), {'email': user.email})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, 'Reset your Acme Store password')

    def test_branding_emails_use_revive_enterprises(self):
        register_response = self.client.post(
            reverse('register'),
            {
                'username': 'brandtester',
                'first_name': 'Brand',
                'last_name': 'Tester',
                'email': 'brandtester@example.com',
                'password1': 'StrongPass123!',
                'password2': 'StrongPass123!',
            },
        )
        self.assertEqual(register_response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].subject,
            'Verify your Revive Enterprises account',
        )

        user = UserFactory(email='resetbrand@example.com')
        mail.outbox.clear()
        reset_response = self.client.post(
            reverse('password_reset_request'),
            {'email': user.email},
        )
        self.assertEqual(reset_response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].subject,
            'Reset your Revive Enterprises password',
        )
