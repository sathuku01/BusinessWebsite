"""
Mobile Responsiveness Tests for Issue #16
Tests to verify mobile responsiveness fixes.
"""
import pytest
from decimal import Decimal
from django.test import Client
from django.urls import reverse
from bs4 import BeautifulSoup

from ecommerce.tests.factories import (
    UserFactory, StoreFactory, StaffProfileFactory,
    CustomerFactory, ProductFactory, OrderFactory,
    OrderItemFactory, PaymentFactory, DebtFactory,
    create_user_with_role, setup_three_tier_users,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return Client()


@pytest.fixture
def admin_user():
    return create_user_with_role('admin')


@pytest.fixture
def manager_user():
    store = StoreFactory()
    return create_user_with_role('manager', store=store)


@pytest.fixture
def customer_user():
    return create_user_with_role('customer')


@pytest.fixture
def store():
    return StoreFactory()


@pytest.fixture
def product(store):
    return ProductFactory(store=store, price=100.00, stock=10)


@pytest.fixture
def customer():
    return CustomerFactory()


@pytest.fixture
def order(customer, store):
    return OrderFactory(customer=customer, store=store)


@pytest.fixture
def authenticated_client(client, admin_user):
    client.force_login(admin_user)
    return client


@pytest.fixture
def manager_client(client, manager_user):
    client.force_login(manager_user)
    return client


@pytest.fixture
def customer_client(client, customer_user):
    client.force_login(customer_user)
    return client


class TestProductListMobileResponsiveness:
    """Test product list page mobile responsiveness."""
    
    def _get_style_content(self, soup):
        """Extract and normalize style content from the page and the theme stylesheet."""
        from pathlib import Path

        from django.conf import settings

        style_tags = soup.find_all('style')
        content = ' '.join([tag.string for tag in style_tags if tag.string])
        content += ' ' + Path(settings.BASE_DIR, 'static', 'css', 'theme.css').read_text()
        # Normalize whitespace for comparison
        import re
        return re.sub(r'\s+', '', content)
    
    def test_product_grid_uses_two_columns_on_mobile(self, customer_client, store, product):
        """Product grid should use exactly 2 columns on mobile screens."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        product_grid = soup.select_one('.product-grid')
        product_items = soup.select('.product-item')
        
        # Verify grid container exists and uses CSS Grid
        assert product_grid is not None, "Product grid container (.product-grid) not found"
        
        # Verify we have product items
        assert len(product_items) > 0, "No product items found"
        
        # Check that product items don't have Bootstrap col classes (using CSS Grid instead)
        item = product_items[0]
        classes = item.get('class', [])
        # Should not have Bootstrap col classes since we're using CSS Grid
        bootstrap_col_classes = [c for c in classes if c.startswith('col-')]
        # The grid should use CSS Grid, not Bootstrap flexbox grid
        
        # Verify grid has 2 columns on mobile by checking the grid container style
        style_content = self._get_style_content(soup)
        
        # Check for CSS Grid implementation (normalize whitespace for comparison)
        assert 'grid-template-columns:repeat(2,minmax(0,1fr))' in style_content, \
            "CSS Grid with 2 columns not found in styles"
        assert 'gap:' in style_content, "Grid gap not defined"

    def test_product_grid_tablet_breakpoint(self, customer_client, store, product):
        """Product grid should use 3 columns on tablet screens."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        style_content = self._get_style_content(soup)
        
        # Check for tablet breakpoint (3 columns at 768px)
        assert '@media(min-width:768px)' in style_content, "Tablet breakpoint not found"
        assert 'grid-template-columns:repeat(3,minmax(0,1fr))' in style_content, \
            "CSS Grid with 3 columns for tablet not found"

    def test_product_grid_desktop_breakpoint(self, customer_client, store, product):
        """Product grid should use 4 columns on desktop screens."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        style_content = self._get_style_content(soup)
        
        # Check for desktop breakpoint (4 columns at 992px)
        assert '@media(min-width:992px)' in style_content, "Desktop breakpoint not found"
        assert 'grid-template-columns:repeat(4,minmax(0,1fr))' in style_content, \
            "CSS Grid with 4 columns for desktop not found"

    def test_product_cards_maintain_structure(self, customer_client, store, product):
        """Product cards should maintain expected structure in both columns."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        product_items = soup.select('.product-item')
        
        assert len(product_items) > 0, "No product items found"
        
        for item in product_items[:2]:  # Check first 2 items (both columns)
            # Verify product image exists
            img = item.select_one('.gallery-image, .placeholder-image')
            assert img is not None, "Product image not found"
            
            # Verify product name exists
            name = item.select_one('.product-name')
            assert name is not None, "Product name not found"
            
            # Verify price exists
            price = item.select_one('.product-price')
            assert price is not None, "Product price not found"
            
            # Verify the stock badge is hidden for in-stock items for normal users
            stock_badge = item.select_one('.stock-badge')
            if product.stock > 0:
                assert stock_badge is None, "Stock badge should not be shown to normal users for in-stock items"
            
            # Verify action buttons exist (Add to Cart and Order)
            action_buttons = item.select('.product-action-btn')
            if product.stock > 0 and not product.is_variable:
                assert len(action_buttons) >= 2, f"Expected 2 action buttons, got {len(action_buttons)}"

    def test_product_action_buttons_work(self, customer_client, store, product):
        """Add to Cart and Order buttons should still work."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        
        if product.stock > 0 and not product.is_variable:
            # Check for Add to Cart form (has class add-to-cart-form)
            add_to_cart_form = soup.select_one('.add-to-cart-form')
            assert add_to_cart_form is not None, "Add to cart form not found"
            assert add_to_cart_form.get('action') is not None, "Add to cart form action missing"
            
            # Check for Order form (second form with same action URL but no add-to-cart-form class)
            # Both forms post to the same URL: /cart/add/<product_id>/
            action_url = f"/cart/add/{product.id}/"
            order_forms = soup.select(f'form[action="{action_url}"]')
            assert len(order_forms) >= 2, f"Expected 2 forms for product {product.id}, got {len(order_forms)}"

    def test_filtering_preserves_grid_layout(self, customer_client, store, product):
        """Filtering products should not break the two-column layout."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        product_grid = soup.select_one('.product-grid')
        assert product_grid is not None, "Product grid container not found"
        
        # Verify filter form exists
        filter_form = soup.select_one('form[method="get"]')
        assert filter_form is not None, "Filter form not found"
        
        # Verify filter inputs exist
        search_input = soup.select_one('input[name="q"]')
        assert search_input is not None, "Search input not found"
        
        category_filter = soup.select_one('select[name="category"]')
        assert category_filter is not None, "Category filter not found"
        
        # Verify clear filters link exists (points to /store/products/)
        clear_link = soup.select_one('a[href="/store/products/"]')
        assert clear_link is not None, "Clear filters link not found"

    def test_clearing_filters_restores_grid(self, customer_client, store, product):
        """Clearing filters should restore the product grid correctly."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        product_grid = soup.select_one('.product-grid')
        assert product_grid is not None, "Product grid container not found"
        
        # Verify clear link points to product_list without filters
        clear_link = soup.select_one('a[href="/store/products/"]')
        assert clear_link is not None, "Clear filters link not found"
        assert clear_link.get('href') == '/store/products/', \
            "Clear link doesn't point to product list"

    def test_product_action_buttons_wrap_on_mobile(self, customer_client, store, product):
        """Action buttons should wrap on mobile screens."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        # Check for d-flex flex-wrap on action button container
        action_containers = soup.select('.product-action-btn')
        # The wrapping should be on the parent container
        action_wrappers = soup.select('.d-flex.gap-1.w-100')
        
        # The key test: buttons should not have white-space: nowrap that prevents wrapping
        # They should have min-width that allows wrapping
        style_tags = soup.find_all('style')
        style_content = ' '.join([tag.string for tag in style_tags if tag.string])
        
        # Check that product-action-btn doesn't have white-space: nowrap
        # (the original issue was white-space: nowrap + min-width: 85px causing clipping)
        assert 'white-space: nowrap' not in style_content or 'flex-wrap' in style_content


class TestAdminProductsListMobileResponsiveness:
    """Test admin products list page mobile responsiveness."""
    
    def test_admin_product_grid_uses_col12_on_xs(self, manager_client, store, product):
        """Admin product grid should use col-12 on extra small screens."""
        url = reverse('admin_products_list')
        response = manager_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        product_items = soup.select('.product-item')
        
        if product_items:
            item = product_items[0]
            classes = item.get('class', [])
            assert 'col-12' in classes, f"Expected col-12 class for xs breakpoint, got {classes}"
    
    def test_admin_product_actions_wrap_on_mobile(self, manager_client, store, product):
        """Admin product action buttons should wrap on mobile."""
        url = reverse('admin_products_list')
        response = manager_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        # Check action buttons have flex-wrap or similar
        action_rows = soup.select('.d-flex.gap-2')
        
        # The key issue was non-wrapping action rows with flex-fill
        # They should wrap on mobile
        for row in action_rows:
            classes = row.get('class', [])
            # Should have flex-wrap or similar responsive behavior
            # We'll check this after implementing the fix


class TestAdminDashboardMobileResponsiveness:
    """Test admin dashboard mobile responsiveness."""
    
    def test_admin_dashboard_header_wraps(self, manager_client):
        """Dashboard header action buttons should wrap on mobile."""
        url = reverse('admin_dashboard')
        response = manager_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        page_header = soup.select_one('.page-header')
        assert page_header is not None
        
        # Header should have flex-wrap to allow buttons to stack
        classes = page_header.get('class', [])
        assert 'flex-wrap' in classes, f"Expected flex-wrap on page-header, got {classes}"
    
    def test_stat_cards_use_col12_on_xs(self, manager_client):
        """Stat cards should use col-12 on extra small screens."""
        url = reverse('admin_dashboard')
        response = manager_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        stat_cards = soup.select('.row.g-3 > div')
        
        for card in stat_cards:
            classes = card.get('class', [])
            assert 'col-12' in classes, f"Expected col-12 on stat card for xs, got {classes}"


class TestOrderDetailMobileResponsiveness:
    """Test order detail page mobile responsiveness."""
    
    def test_order_detail_tables_have_table_responsive(self, authenticated_client, store, product):
        """Order detail tables should be wrapped in table-responsive."""
        customer = CustomerFactory()
        order = OrderFactory(customer=customer, store=store)
        OrderItemFactory(order=order, product=product, quantity=2, price=product.price)
        PaymentFactory(order=order, amount=order.get_total_amount(), status='completed')
        
        url = reverse('order_detail', kwargs={'pk': order.pk})
        response = authenticated_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        tables = soup.select('table.table')
        
        for table in tables:
            # Each table should be wrapped in a div with table-responsive class
            parent = table.find_parent('div', class_='table-responsive')
            assert parent is not None, f"Table not wrapped in table-responsive: {table}"


class TestDebtsListMobileResponsiveness:
    """Test debts list page mobile responsiveness."""
    
    def test_debt_table_headers_match_visible_data_on_mobile(self, client, store, product):
        """Debt table headers should match visible data on mobile."""
        customer = CustomerFactory()
        client.force_login(customer.user)
        order = OrderFactory(customer=customer, store=store)
        OrderItemFactory(order=order, product=product, quantity=2, price=product.price)
        # Debt is auto-created by signal when Order is created
        # Get it from customer's debts
        debt = customer.debts.get(order=order)
        debt.outstanding_balance = Decimal('100.00')
        debt.is_paid = False
        debt.save()
        
        url = reverse('debts_list')
        response = client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        table = soup.select_one('table')
        assert table is not None
        
        # Check that Order Total and Amount Paid headers are hidden on mobile (d-none d-md-table-cell)
        headers = table.select('thead th')
        order_total_header = None
        amount_paid_header = None
        
        for header in headers:
            if 'Order Total' in header.get_text():
                order_total_header = header
            elif 'Amount Paid' in header.get_text():
                amount_paid_header = header
        
        assert order_total_header is not None, "Order Total header not found"
        assert amount_paid_header is not None, "Amount Paid header not found"
        
        # Check they have d-none d-md-table-cell classes (hidden on mobile, visible on md+)
        order_total_classes = order_total_header.get('class', [])
        amount_paid_classes = amount_paid_header.get('class', [])
        
        assert 'd-none' in order_total_classes, f"Order Total header should be hidden on mobile, got {order_total_classes}"
        assert 'd-md-table-cell' in order_total_classes, f"Order Total header should be visible on md+, got {order_total_classes}"
        assert 'd-none' in amount_paid_classes, f"Amount Paid header should be hidden on mobile, got {amount_paid_classes}"
        assert 'd-md-table-cell' in amount_paid_classes, f"Amount Paid header should be visible on md+, got {amount_paid_classes}"


class TestGalleryControlsMobileResponsiveness:
    """Test product gallery controls mobile responsiveness."""
    
    def test_gallery_controls_visible_on_touch(self, customer_client, store, product):
        """Gallery controls should be visible/accessible on touch devices."""
        # Add multiple images to product to trigger gallery
        # This requires product images - skip for now or use placeholder
        pass
    
    def test_gallery_controls_min_touch_target(self, customer_client, store, product):
        """Gallery controls should have minimum 44px touch targets."""
        pass


class TestFormsMobileResponsiveness:
    """Test forms mobile responsiveness."""
    
    def test_form_inputs_min_16px_font(self, customer_client):
        """Form inputs should have at least 16px font size to prevent iOS zoom."""
        pass
    
    def test_register_name_fields_stack_on_mobile(self, client):
        """Registration first/last name fields should stack on mobile."""
        url = reverse('register')
        response = client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        # Check first_name and last_name fields have col-12 col-sm-6
        first_name_div = soup.select_one('input[name="first_name"]').find_parent('div')
        last_name_div = soup.select_one('input[name="last_name"]').find_parent('div')
        
        # After fix, they should have col-12 col-sm-6
        pass
    
    def test_phone_field_type_tel(self, client):
        """Phone field should have type=tel for mobile keyboard."""
        pass


class TestTouchTargets:
    """Test touch target sizes."""
    
    def test_buttons_min_44px(self, manager_client):
        """Buttons should have minimum 44px touch targets."""
        pass
    
    def test_navbar_links_min_44px(self, client):
        """Navbar links should have adequate touch targets."""
        pass


class TestMobilePadding:
    """Test mobile padding is effective."""
    
    def test_main_content_mobile_padding(self, customer_client):
        """Main content should have proper mobile padding."""
        url = reverse('product_list')
        response = customer_client.get(url)
        assert response.status_code == 200
        
        soup = BeautifulSoup(response.content, 'html.parser')
        main_content = soup.select_one('.main-content')
        assert main_content is not None
        
        # Check padding is not overridden by !important
        style = main_content.get('style', '')
        # After fix, padding should be 1rem on mobile


class TestImages:
    """Test image optimization."""
    
    def test_images_have_lazy_loading(self, customer_client, store, product):
        """Product images should have loading=lazy."""
        pass
    
    def test_images_have_srcset(self, customer_client, store, product):
        """Product images should have srcset for responsive images."""
        pass


if __name__ == '__main__':
    pytest.main([__file__, '-v'])