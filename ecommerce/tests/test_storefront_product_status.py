"""Customer-facing product and variation publication tests."""
from django.test import TestCase
from django.urls import reverse

from ecommerce.models import Cart, Product
from ecommerce.tests.factories import (
    BrandFactory,
    CategoryFactory,
    ProductFactory,
    StoreFactory,
)


class StorefrontProductVisibilityTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.category = CategoryFactory(name='Phones')
        self.brand = BrandFactory(name='Acme')
        self.active = ProductFactory(
            store=self.store,
            name='Visible Phone',
            category=self.category,
            brand=self.brand,
            price='100.00',
            stock=5,
        )
        self.inactive = ProductFactory(
            store=self.store,
            name='Hidden Phone',
            category=self.category,
            brand=self.brand,
            price='100.00',
            stock=20,
            status=Product.Status.INACTIVE,
        )
        self.parent = ProductFactory(
            store=self.store,
            name='Variable Shirt',
            stock=0,
        )
        self.active_variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            name=self.parent.name,
            variant_attributes={'size': 'M', 'colour': 'Red'},
            stock=4,
        )
        self.inactive_variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            name=self.parent.name,
            variant_attributes={'size': 'L', 'colour': 'Blue'},
            stock=8,
            status=Product.Status.INACTIVE,
        )

    def visible_products(self, response):
        return set(response.context['products'].values_list('pk', flat=True))

    def test_catalog_contains_active_roots_but_not_inactive_products_or_variations(self):
        response = self.client.get(reverse('product_list'))

        self.assertEqual(response.status_code, 200)
        product_ids = self.visible_products(response)
        self.assertIn(self.active.pk, product_ids)
        self.assertIn(self.parent.pk, product_ids)
        self.assertNotIn(self.inactive.pk, product_ids)
        self.assertNotIn(self.active_variation.pk, product_ids)
        self.assertNotIn(self.inactive_variation.pk, product_ids)
        self.assertContains(response, 'Select options')

    def test_inactive_products_never_enter_search_category_brand_or_price_results(self):
        queries = [
            {'q': 'Phone'},
            {'q': 'Hidden'},
            {'category': self.category.slug},
            {'brand': self.brand.slug},
            {'min_price': '50', 'max_price': '150'},
            {'stock': 'instock'},
        ]

        for query in queries:
            with self.subTest(query=query):
                response = self.client.get(reverse('product_list'), query)
                self.assertNotIn(self.inactive.pk, self.visible_products(response))

        response = self.client.get(reverse('product_list'), {'q': 'Visible'})
        self.assertEqual(self.visible_products(response), {self.active.pk})

    def test_inactive_only_category_and_brand_are_not_offered_as_facets(self):
        hidden_category = CategoryFactory(name='Hidden category')
        hidden_brand = BrandFactory(name='Hidden brand')
        ProductFactory(
            category=hidden_category,
            brand=hidden_brand,
            status=Product.Status.INACTIVE,
        )

        response = self.client.get(reverse('product_list'))

        self.assertNotIn(hidden_category, response.context['categories'])
        self.assertNotIn(hidden_brand, response.context['brands'])

    def test_active_out_of_stock_product_remains_visible(self):
        product = ProductFactory(name='Active but sold out', stock=0)

        response = self.client.get(reverse('product_list'), {'q': 'sold out'})

        self.assertIn(product.pk, self.visible_products(response))

    def test_pagination_never_leaks_inactive_products(self):
        for index in range(13):
            ProductFactory(name=f'Page product {index}', store=self.store)

        for page in (1, 2, 99):
            with self.subTest(page=page):
                response = self.client.get(reverse('product_list'), {'page': page})
                self.assertNotIn(self.inactive.pk, self.visible_products(response))
                self.assertLessEqual(len(response.context['products']), 12)

    def test_inactive_direct_product_url_returns_404(self):
        active_response = self.client.get(
            reverse('product_detail', args=[self.active.pk])
        )
        inactive_response = self.client.get(
            reverse('product_detail', args=[self.inactive.pk])
        )

        self.assertEqual(active_response.status_code, 200)
        self.assertEqual(inactive_response.status_code, 404)

    def test_parent_detail_only_exposes_active_variations(self):
        response = self.client.get(
            reverse('product_detail', args=[self.parent.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.context['variations'].values_list('pk', flat=True)),
            {self.active_variation.pk},
        )
        self.assertContains(response, 'Size: M, Colour: Red')
        self.assertNotContains(response, 'Size: L, Colour: Blue')
        self.assertContains(
            response,
            reverse('add_to_cart', args=[self.active_variation.pk]),
        )
        self.assertNotContains(
            response,
            reverse('add_to_cart', args=[self.inactive_variation.pk]),
        )

    def test_variation_urls_require_active_variation_and_parent(self):
        self.assertEqual(
            self.client.get(
                reverse('product_detail', args=[self.active_variation.pk])
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse('product_detail', args=[self.inactive_variation.pk])
            ).status_code,
            404,
        )

        self.parent.status = Product.Status.INACTIVE
        self.parent.save(update_fields=['status'])

        self.assertEqual(
            self.client.get(
                reverse('product_detail', args=[self.active_variation.pk])
            ).status_code,
            404,
        )


class StorefrontAddToCartStatusTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.product = ProductFactory(store=self.store, stock=5)
        self.parent = ProductFactory(store=self.store, stock=10)
        self.variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            variant_attributes={'model': 'Standard'},
            stock=5,
        )

    def test_inactive_and_unknown_products_return_404_without_creating_cart_items(self):
        self.product.status = Product.Status.INACTIVE
        self.product.save(update_fields=['status'])

        for product_id in (self.product.pk, 999999):
            with self.subTest(product_id=product_id):
                response = self.client.post(
                    reverse('add_to_cart', args=[product_id]),
                    {'quantity': 1},
                )
                self.assertEqual(response.status_code, 404)
                self.assertFalse(Cart.objects.filter(items__isnull=False).exists())

    def test_api_mounted_add_to_cart_also_rejects_inactive_products(self):
        self.product.status = Product.Status.INACTIVE
        self.product.save(update_fields=['status'])

        response = self.client.post(
            f'/api/cart/add/{self.product.pk}/',
            {'quantity': 1},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Cart.objects.filter(items__isnull=False).exists())

    def test_active_variation_can_be_added_but_parent_requires_selection(self):
        parent_response = self.client.post(
            reverse('add_to_cart', args=[self.parent.pk]),
            {'quantity': 1},
        )
        self.assertEqual(parent_response.status_code, 400)
        self.assertContains(
            parent_response,
            'select a product variation',
            status_code=400,
        )

        variation_response = self.client.post(
            reverse('add_to_cart', args=[self.variation.pk]),
            {'quantity': 2},
        )
        self.assertEqual(variation_response.status_code, 302)
        cart = Cart.objects.get(session_key=self.client.session['bizstore_guest_cart'])
        self.assertEqual(cart.items.get().product, self.variation)
        self.assertEqual(cart.items.get().quantity, 2)

    def test_inactive_parent_prevents_direct_variation_addition(self):
        self.parent.status = Product.Status.INACTIVE
        self.parent.save(update_fields=['status'])

        response = self.client.post(
            reverse('add_to_cart', args=[self.variation.pk]),
            {'quantity': 1},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Cart.objects.filter(items__isnull=False).exists())
