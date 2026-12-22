"""Regression tests for the locked-in black/white/red redesign."""
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from ecommerce.tests.factories import CustomerFactory, ProductFactory, StoreFactory, UserFactory


def read_static(*parts):
    return Path(settings.BASE_DIR, 'static', *parts).read_text()


class ThemeFoundationTests(TestCase):
    def test_product_list_links_theme_and_fonts(self):
        response = self.client.get(reverse('product_list'))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('/static/css/theme.css', html)
        self.assertIn('Inter+Tight', html)
        self.assertIn('family=Inter', html)
        self.assertNotIn('Quicksand', html)
        self.assertNotIn('DM+Sans', html)

    def test_theme_tokens_use_locked_palette(self):
        css = read_static('css', 'theme.css')

        self.assertIn('--red: #B81D38', css)
        self.assertIn('--black: #000000', css)
        self.assertIn('--white: #ffffff', css)
        self.assertIn('--primary: #B81D38', css)
        self.assertIn('--radius: 4px', css)
        self.assertIn('font-size: 1.75rem', css)
        self.assertIn('Inter Tight', css)

    def test_non_semantic_colours_and_badges_use_locked_palette(self):
        css = read_static('css', 'theme.css')

        self.assertRegex(
            css, r'\.bg-info\s*\{[^}]*background-color:\s*var\(--black\)'
        )
        badge_rule = css.split('.badge {', 1)[1].split('}', 1)[0]
        self.assertIn('border-radius: var(--radius);', badge_rule)

    def test_cards_use_red_plates_with_white_headers(self):
        css = read_static('css', 'theme.css')

        card_rule = css.split('.card {', 1)[1].split('}', 1)[0]
        self.assertIn('background: var(--red)', card_rule)
        header_rule = css.split('.card-header {', 1)[1].split('}', 1)[0]
        self.assertIn('background: var(--white)', header_rule)
        self.assertIn('color: var(--black)', header_rule)
        body_rule = css.split('.card-body {', 1)[1].split('}', 1)[0]
        self.assertIn('background: var(--red)', body_rule)


class NavbarAndFooterTests(TestCase):
    def test_navbar_is_floating_white_box(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertIn('navbar navbar-expand-lg navbar-floating container', html)
        self.assertNotIn('rounded-pill shadow-sm bg-white', html)

    def test_storefront_has_site_footer_with_dynamic_brand_and_year(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertIn('class="site-footer"', html)
        self.assertRegex(html, r'&copy; \d{4} Revive Enterprises')
        # Footer uses the stripped mark, not the wordmark.
        footer = html.split('class="site-footer"', 1)[1]
        self.assertIn('independent-white.svg', footer)
        self.assertNotIn('brand-logo__text', footer.split('</footer>', 1)[0])

    def test_desktop_custom_cursor_markup_and_script(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertIn('class="cursor-dot"', html)
        self.assertIn('class="cursor-ring"', html)
        self.assertIn('/static/js/cursor.js', html)
        js = read_static('js', 'cursor.js')
        self.assertIn("matchMedia('(pointer: fine)')", js)
        self.assertIn("matchMedia('(prefers-reduced-motion: reduce)')", js)


class ProductListHeroTests(TestCase):
    def test_product_list_has_full_height_hero_with_animation_slot(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertIn('id="productHero"', html)
        self.assertIn('class="hero-animation"', html)
        self.assertIn('class="hero-animation__logo"', html)
        self.assertIn('min-height: 100vh', html)
        self.assertIn('prefers-reduced-motion: reduce', html)

    def test_hero_only_renders_on_product_list(self):
        store = StoreFactory()
        product = ProductFactory(store=store, stock=5)
        pages = [
            reverse('product_detail', args=[product.id]),
            reverse('cart_detail'),
            reverse('login'),
        ]
        for url in pages:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotContains(response, 'id="productHero"')

    def test_hero_logo_has_noscript_fallback_and_dimensions(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()
        hero = html.split('id="productHero"', 1)[1].split('</section>', 1)[0]

        self.assertIn('<noscript>', hero)
        self.assertIn('width="822"', hero)
        self.assertIn('height="339"', hero)

    def test_hero_hides_on_filtered_or_paginated_views(self):
        store = StoreFactory()
        for _ in range(13):
            ProductFactory(store=store, stock=5)

        for query in ('?q=soap', '?category=anything', '?page=2'):
            with self.subTest(query=query):
                response = self.client.get(reverse('product_list') + query)
                self.assertNotContains(response, 'id="productHero"')

        response = self.client.get(reverse('product_list'))
        self.assertContains(response, 'id="productHero"')

    def test_hero_plays_once_when_visible_from_center(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertIn('IntersectionObserver', html)
        self.assertIn('threshold: 0.5', html)
        self.assertIn('observer.disconnect()', html)
        self.assertIn("hero.classList.add('is-playing')", html)

    def test_hero_logo_fits_viewport_and_products_start_2rem_below(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertIn('max-height: calc(100svh - 4rem)', html)
        self.assertIn('object-fit: contain', html)
        self.assertIn('.products-header { margin-top: 0.5rem;', html)

    def test_product_card_stacks_price_above_actions(self):
        store = StoreFactory()
        ProductFactory(store=store, stock=5)
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertIn('class="d-flex flex-column gap-2 mt-2"', html)
        self.assertIn('class="product-price"', html)
        self.assertLess(
            html.index('class="product-price"'),
            html.index('class="d-flex flex-wrap gap-1 w-100"'),
        )

    def test_product_detail_back_button_aligns_with_cart_action(self):
        store = StoreFactory()
        product = ProductFactory(store=store, stock=5)
        response = self.client.get(reverse('product_detail', args=[product.id]))
        html = response.content.decode()

        self.assertIn('d-flex gap-2 align-items-end', html)
        self.assertIn('aria-label="Back"', html)

    def test_empty_cart_cta_is_not_stretched_full_width(self):
        response = self.client.get(reverse('cart_detail'))
        html = response.content.decode()

        self.assertIn('card card-body text-center py-5 px-4', html)
        self.assertIn(
            '<div><a href="%s" class="btn btn-primary">Browse Products</a></div>'
            % reverse('product_list'),
            html,
        )

    def test_storefront_and_auth_pages_reference_svg_favicon(self):
        for url in (reverse('product_list'), reverse('login')):
            with self.subTest(url=url):
                response = self.client.get(url)
                html = response.content.decode()
                self.assertIn('rel="icon"', html)
                self.assertIn('/static/img/favicon.svg', html)

    def test_product_list_header_keeps_count_and_filters(self):
        store = StoreFactory()
        product = ProductFactory(store=store, stock=5)
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()

        self.assertIn('<h1>Products</h1>', html)
        self.assertIn('<span id="productCount">1</span>', html)
        self.assertIn('name="q"', html)
        self.assertIn('name="category"', html)
        self.assertIn('name="brand"', html)
        self.assertIn('name="stock"', html)
        self.assertIn('name="min_price"', html)
        self.assertIn('name="max_price"', html)


class AuthPagesThemeTests(TestCase):
    def test_all_auth_pages_use_shared_locked_in_shell(self):
        pages = [
            reverse('login'),
            reverse('register'),
            reverse('password_reset_request'),
        ]
        for url in pages:
            with self.subTest(url=url):
                response = self.client.get(url)
                html = response.content.decode()
                self.assertEqual(response.status_code, 200)
                self.assertIn('/static/css/theme.css', html)
                self.assertIn('/static/css/auth.css', html)
                self.assertIn('/static/js/cursor.js', html)
                self.assertIn('class="auth-card', html)
                self.assertIn('class="site-footer"', html)
                self.assertIn('class="cursor-dot"', html)
                self.assertNotIn('Quicksand', html)
                self.assertNotIn('DM Sans', html)

    def test_register_page_keeps_required_asterisk_style(self):
        response = self.client.get(reverse('register'))
        html = response.content.decode()

        self.assertIn('.required-asterisk', html)
        self.assertIn('color: #EF4444', html)
        self.assertIn('class="required-asterisk"', html)

    def test_auth_css_uses_locked_in_palette_and_styles_toggle(self):
        css = read_static('css', 'auth.css')

        self.assertIn('border: 1px solid #000000', css)
        self.assertIn('border-radius: 4px', css)
        self.assertIn('color: #B81D38', css)
        self.assertIn('font-size: 1.6rem', css)

    def test_auth_card_uses_red_body_with_white_logo_header(self):
        css = read_static('css', 'auth.css')

        card_rule = css.split('.auth-card {', 1)[1].split('}', 1)[0]
        self.assertIn('background: #B81D38', card_rule)
        logo_rule = css.split('.auth-logo {', 1)[1].split('}', 1)[0]
        self.assertIn('background: #FFFFFF', logo_rule)
        self.assertIn('border-bottom: 1px solid #000000', logo_rule)

    def test_google_button_keeps_brand_colours(self):
        response = self.client.get(reverse('login'))
        html = response.content.decode()

        self.assertIn('#4285F4', html)
        self.assertIn('#34A853', html)
        self.assertIn('#FBBC05', html)
        self.assertIn('#EA4335', html)
        self.assertIn('Continue with Google', html)


class DjangoAdminThemeTests(TestCase):
    def test_admin_login_uses_locked_in_theme_assets_and_branding(self):
        response = self.client.get(reverse('admin:login'))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('/static/css/admin.css', html)
        self.assertIn('Inter+Tight', html)
        self.assertIn('id="site-name"', html)
        self.assertIn('class="brand-logo admin-brand-logo"', html)
        self.assertIn('brand-logo__text', html)
        self.assertIn('Admin', html)
        self.assertIn('class="admin-footer"', html)
        self.assertRegex(html, r'&copy; \d{4} Revive Enterprises')
        self.assertIn('admin-login__form', html)
        self.assertNotIn('admin/css/dark_mode.css', html)
        self.assertIn('rel="icon"', html)
        self.assertIn('/static/img/favicon.svg', html)

    def test_builtin_admin_index_keeps_structure_and_adds_theme(self):
        admin_user = UserFactory(is_superuser=True, is_staff=True)
        self.client.force_login(admin_user)
        response = self.client.get(reverse('admin:index'))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('/static/css/admin.css', html)
        self.assertIn('id="header"', html)
        self.assertIn('id="branding"', html)
        self.assertIn('id="site-name"', html)
        self.assertIn('class="admin-footer"', html)
        self.assertIn('class="module', html)

    @override_settings(BRAND_NAME='Acme Store')
    def test_admin_uses_configured_brand_name(self):
        response = self.client.get(reverse('admin:login'))
        html = response.content.decode()

        self.assertIn('Acme Store Admin', html)
        self.assertIn('aria-label="Acme Store"', html)

    def test_admin_css_matches_locked_in_theme(self):
        css = read_static('css', 'admin.css')

        self.assertIn('--primary: #B81D38', css)
        self.assertIn('--body-bg: #ffffff', css)
        self.assertIn('--body-fg: #000000', css)
        self.assertIn("'Inter Tight'", css)
        self.assertIn('border: 1px solid #000000', css)
        self.assertIn('border-radius: 4px', css)
        self.assertIn('.login #container', css)
        self.assertIn('#footer', css)

    def test_admin_module_captions_use_red_bars(self):
        css = read_static('css', 'admin.css')

        caption_rule = css.split(
            '.module h2, .module caption, .inline-group h2 {', 1
        )[1].split('}', 1)[0]
        self.assertIn('background: #B81D38', caption_rule)
        self.assertIn('color: #FFFFFF', caption_rule)
        h1_rule = css.split('#content h1 {', 1)[1].split('}', 1)[0]
        self.assertIn('background: #B81D38', h1_rule)


class LegacyUtilityCleanupTests(TestCase):
    def test_utilities_css_uses_locked_in_palette_and_radii(self):
        css = read_static('css', 'utilities.css')

        for old_value in ['#4F46E5', '#EEF2FF', '#F3F4F6', '#E5E7EB', 'Quicksand', 'border-radius: 8px']:
            self.assertNotIn(old_value, css)
        self.assertIn('border-radius: 4px', css)
        self.assertIn('.badge-category', css)
        self.assertIn('border: 1px solid #B81D38', css)

    def test_charts_use_red_series_with_black_axes(self):
        for name in ('reports.html', 'admin_dashboard.html'):
            with self.subTest(template=name):
                html = Path(settings.BASE_DIR, 'ecommerce', 'templates', 'ecommerce', name).read_text()
                self.assertIn("Chart.defaults.color = '#000000'", html)
                self.assertIn("'#B81D38'", html)
                self.assertNotIn('#0d6efd', html)
                self.assertNotIn('#E07A5F', html)

    def test_navbar_and_product_cards_drop_rounded_pill(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()
        self.assertNotIn('rounded-pill', html)

    def test_admin_dashboard_navigation_actions_use_theme_variants(self):
        html = Path(settings.BASE_DIR, 'ecommerce', 'templates', 'ecommerce', 'admin_dashboard.html').read_text()
        self.assertNotIn('btn-outline-info', html)
        self.assertNotIn('btn-outline-warning', html)
        self.assertNotIn('btn-outline-success', html)


class CustomCursorScopeTests(TestCase):
    def test_customer_pages_share_custom_cursor_and_staff_pages_skip_it(self):
        customer = CustomerFactory()
        self.client.force_login(customer.user)
        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, 'class="cursor-dot"')
        self.assertContains(dashboard, 'js/cursor.js')

        admin = UserFactory(is_superuser=True, is_staff=True)
        self.client.force_login(admin)
        admin_dashboard = self.client.get(reverse('admin_dashboard'))
        self.assertNotContains(admin_dashboard, 'class="cursor-dot"')
        self.assertNotContains(admin_dashboard, 'js/cursor.js')

    def test_storefront_and_auth_pages_keep_custom_cursor(self):
        for url in (reverse('product_list'), reverse('login')):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'class="cursor-dot"')
                self.assertContains(response, 'js/cursor.js')

    def test_cursor_has_a_local_opt_out(self):
        js = read_static('js', 'cursor.js')
        self.assertIn("localStorage.getItem('reviveCursor')", js)
        self.assertIn("localStorage.setItem('reviveCursor'", js)

        response = self.client.get(reverse('product_list'))
        self.assertContains(response, 'data-cursor-toggle')
