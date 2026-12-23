"""Regression tests for the locked-in black/white/red redesign."""
import re
from pathlib import Path

from bs4 import BeautifulSoup
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from ecommerce.tests.factories import CustomerFactory, ProductFactory, StoreFactory, UserFactory


def read_static(*parts):
    return Path(settings.BASE_DIR, 'static', *parts).read_text()


def css_rule(css, selector):
    """Return the first declaration block for selector, whitespace-insensitive."""
    normalized = ' '.join(css.split())
    pattern = re.escape(' '.join(selector.split())) + r'\s*\{\s*([^}]*)\}'
    match = re.search(pattern, normalized)
    return match.group(1).strip() if match else ''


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

    def test_csp_blocks_inline_scripts_and_styles(self):
        directives = settings.CONTENT_SECURITY_POLICY['DIRECTIVES']

        self.assertNotIn("'unsafe-inline'", directives['script-src'])
        self.assertNotIn("'unsafe-inline'", directives['style-src'])
        self.assertNotIn('style-src-attr', directives)

    def test_templates_contain_no_inline_styles(self):
        for directory in ('ecommerce/templates', 'templates'):
            for path in Path(settings.BASE_DIR, directory).rglob('*.html'):
                with self.subTest(template=str(path)):
                    self.assertNotIn('style="', path.read_text())

    def test_non_semantic_colours_and_badges_use_locked_palette(self):
        css = read_static('css', 'theme.css')

        self.assertIn('background-color: var(--black)', css_rule(css, '.bg-info'))
        self.assertIn('border-radius: var(--radius)', css_rule(css, '.badge'))

    def test_cards_use_red_plates_with_white_headers(self):
        css = read_static('css', 'theme.css')

        self.assertIn('background: var(--red)', css_rule(css, '.card'))
        header_rule = css_rule(css, '.card-header')
        self.assertIn('background: var(--white)', header_rule)
        self.assertIn('color: var(--black)', header_rule)
        self.assertIn('background: var(--red)', css_rule(css, '.card-body'))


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
        css = read_static('css', 'theme.css')

        self.assertIn('id="productHero"', html)
        self.assertIn('class="hero-animation"', html)
        self.assertIn('class="hero-animation__logo"', html)
        self.assertIn('min-height: 100vh', css)
        self.assertIn('prefers-reduced-motion: reduce', css)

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

    def test_hero_logo_has_scripting_fallback_and_dimensions(self):
        response = self.client.get(reverse('product_list'))
        html = response.content.decode()
        hero = html.split('id="productHero"', 1)[1].split('</section>', 1)[0]
        css = read_static('css', 'theme.css')

        self.assertIn('@media (scripting: none)', css)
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
        js = read_static('js', 'product-list.js')

        self.assertIn('IntersectionObserver', js)
        self.assertIn('threshold: 0.5', js)
        self.assertIn('observer.disconnect()', js)
        self.assertIn("hero.classList.add('is-playing')", js)

    def test_hero_logo_fits_viewport_and_products_start_2rem_below(self):
        css = read_static('css', 'theme.css')

        self.assertRegex(css, r'max-height:\s*calc\(100svh - 4rem\)')
        self.assertRegex(css, r'object-fit:\s*contain')
        self.assertRegex(css, r'\.products-header\s*\{[^}]*margin-top:\s*0\.5rem')

    def test_product_card_stacks_price_above_actions(self):
        store = StoreFactory()
        ProductFactory(store=store, stock=5)
        response = self.client.get(reverse('product_list'))
        soup = BeautifulSoup(response.content, 'html.parser')

        price = soup.select_one('.product-price')
        self.assertIsNotNone(price)
        row = price.parent
        self.assertIn('flex-column', row.get('class', []))
        self.assertIsNotNone(row.select_one('.d-flex.gap-1.w-100'))
        self.assertIsNotNone(row.select_one('.product-action-btn'))

    def test_product_detail_back_button_aligns_with_cart_action(self):
        store = StoreFactory()
        product = ProductFactory(store=store, stock=5)
        response = self.client.get(reverse('product_detail', args=[product.id]))
        soup = BeautifulSoup(response.content, 'html.parser')

        back = soup.select_one('a[aria-label="Back"]')
        self.assertIsNotNone(back)
        self.assertIn('align-items-end', back.parent.get('class', []))

    def test_empty_cart_cta_is_not_stretched_full_width(self):
        response = self.client.get(reverse('cart_detail'))
        soup = BeautifulSoup(response.content, 'html.parser')

        cta = soup.find(
            'a', class_='btn',
            string=lambda text: text and 'Browse Products' in text,
        )
        self.assertIsNotNone(cta)
        self.assertEqual(cta.parent.name, 'div')
        self.assertIn('card-body', cta.find_parent(class_='card').get('class', []))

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
        css = read_static('css', 'auth.css')

        self.assertIn('.required-asterisk', css)
        self.assertIn('color: #EF4444', css)
        self.assertIn('class="required-asterisk"', html)

    def test_auth_css_uses_locked_in_palette_and_styles_toggle(self):
        css = read_static('css', 'auth.css')

        self.assertIn('border: 1px solid #000000', css)
        self.assertIn('border-radius: 4px', css)
        self.assertIn('color: #B81D38', css)
        self.assertIn('font-size: 1.6rem', css)

    def test_auth_card_uses_red_body_with_white_logo_header(self):
        css = read_static('css', 'auth.css')

        self.assertIn('background: #B81D38', css_rule(css, '.auth-card'))
        logo_rule = css_rule(css, '.auth-logo')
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
        brand_link = BeautifulSoup(html, 'html.parser').select_one('a.brand-logo')
        self.assertIsNotNone(brand_link)
        self.assertIn('admin-brand-logo', brand_link.get('class', []))
        self.assertIn('brand-logo__text', html)
        self.assertIn('Admin', html)
        self.assertIn('class="admin-footer"', html)
        self.assertRegex(html, r'&copy; \d{4} Revive Enterprises')
        self.assertIn('id="login-form"', html)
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

        caption_rule = css_rule(css, '.module h2, .module caption, .inline-group h2')
        self.assertIn('background: #B81D38', caption_rule)
        self.assertIn('color: #FFFFFF', caption_rule)
        self.assertIn('background: #B81D38', css_rule(css, '#content h1'))


class LegacyUtilityCleanupTests(TestCase):
    def test_utilities_css_uses_locked_in_palette_and_radii(self):
        css = read_static('css', 'utilities.css')

        for old_value in ['#4F46E5', '#EEF2FF', '#F3F4F6', '#E5E7EB', 'Quicksand', 'border-radius: 8px']:
            self.assertNotIn(old_value, css)
        self.assertIn('border-radius: 4px', css)
        self.assertIn('.badge-category', css)
        self.assertIn('border: 1px solid #B81D38', css)

    def test_charts_use_red_series_with_black_axes(self):
        for name in ('reports.js', 'admin-dashboard.js'):
            with self.subTest(script=name):
                js = read_static('js', name)
                self.assertIn("Chart.defaults.color = '#000000'", js)
                self.assertIn("'#B81D38'", js)
                self.assertNotIn('#0d6efd', js)
                self.assertNotIn('#E07A5F', js)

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
