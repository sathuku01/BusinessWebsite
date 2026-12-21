"""Regression tests for product-listing card metadata visibility."""
from django.test import TestCase
from django.urls import reverse

from ecommerce.tests.factories import (
    BrandFactory,
    CategoryFactory,
    ProductFactory,
    StoreFactory,
)


class ProductListingTagVisibilityTests(TestCase):
    def test_category_and_brand_hidden_on_cards_but_kept_for_filtering(self):
        store = StoreFactory()
        category = CategoryFactory(name='Phones')
        brand = BrandFactory(name='Acme')
        ProductFactory(store=store, category=category, brand=brand)

        response = self.client.get(reverse('product_list'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'background:#EEF2FF')
        self.assertNotContains(response, 'background:#FEF3C7')
        self.assertContains(response, f'data-category="{category.slug}"')
        self.assertContains(response, f'data-brand="{brand.slug}"')
        self.assertContains(response, f'<option value="{category.slug}"')
        self.assertContains(response, f'<option value="{brand.slug}"')
