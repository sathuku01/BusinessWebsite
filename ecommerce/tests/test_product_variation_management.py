"""Staff CRUD integration for product variations and inactive products."""
import json

from django.test import TestCase
from django.urls import reverse

from ecommerce.forms import ProductForm
from ecommerce.models import Product, ProductImage
from ecommerce.tests.factories import (
    ProductFactory,
    ProductImageFactory,
    StoreFactory,
    create_user_with_role,
)


class ProductVariationManagementTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.other_store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.parent = ProductFactory(store=self.store, name='Parent Product')
        self.other_parent = ProductFactory(store=self.other_store)
        self.client.force_login(self.manager)

    def product_data(self, **overrides):
        data = {
            'name': 'Managed Product',
            'description': 'Managed description',
            'price': '49.99',
            'stock': '8',
            'category': '',
            'brand': '',
            'parent': '',
            'variant_attributes': '{}',
        }
        data.update(overrides)
        return data

    def test_status_is_not_writable_through_ordinary_product_form(self):
        form = ProductForm(user=self.manager)

        self.assertNotIn('status', form.fields)

    def test_manager_parent_choices_are_limited_to_own_root_products(self):
        variation = ProductFactory(parent=self.parent, store=self.store)

        response = self.client.get(reverse('add_product'))
        parent_queryset = response.context['form'].fields['parent'].queryset

        self.assertIn(self.parent, parent_queryset)
        self.assertNotIn(self.other_parent, parent_queryset)
        self.assertNotIn(variation, parent_queryset)

    def test_manager_can_create_active_variation(self):
        response = self.client.post(
            reverse('add_product'),
            self.product_data(
                name=self.parent.name,
                parent=str(self.parent.pk),
                variant_attributes=json.dumps({'size': 'M', 'colour': 'Red'}),
            ),
        )

        self.assertEqual(response.status_code, 302)
        variation = Product.objects.get(parent=self.parent)
        self.assertEqual(variation.store, self.store)
        self.assertEqual(variation.status, Product.Status.ACTIVE)
        self.assertEqual(
            variation.variant_attributes,
            {'size': 'M', 'colour': 'Red'},
        )

    def test_manager_cannot_create_variation_for_another_store(self):
        response = self.client.post(
            reverse('add_product'),
            self.product_data(
                parent=str(self.other_parent.pk),
                variant_attributes=json.dumps({'size': 'M'}),
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertFalse(Product.objects.filter(name='Managed Product').exists())

    def test_new_standalone_product_defaults_to_active(self):
        response = self.client.post(
            reverse('add_product'),
            self.product_data(name='New standalone'),
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            Product.objects.get(name='New standalone').status,
            Product.Status.ACTIVE,
        )

    def test_inactive_variation_remains_editable_without_status_change(self):
        variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            name=self.parent.name,
            stock=8,
            status=Product.Status.INACTIVE,
        )

        response = self.client.post(
            reverse('update_product', args=[variation.pk]),
            self.product_data(
                name='Edited inactive variation',
                parent=str(self.parent.pk),
                variant_attributes=json.dumps({'size': 'L'}),
            ),
        )

        self.assertEqual(response.status_code, 302)
        variation.refresh_from_db()
        self.assertEqual(variation.name, 'Edited inactive variation')
        self.assertEqual(variation.variant_attributes, {'size': 'L'})
        self.assertEqual(variation.status, Product.Status.INACTIVE)
        self.assertEqual(variation.stock, 8)

    def test_parent_with_variations_cannot_be_hard_deleted(self):
        variation = ProductFactory(parent=self.parent, store=self.store)

        response = self.client.post(
            reverse('delete_product', args=[self.parent.pk]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(Product.objects.filter(pk=self.parent.pk).exists())
        self.assertTrue(Product.objects.filter(pk=variation.pk).exists())
        self.assertContains(response, 'cannot be deleted')
        self.assertContains(response, 'Deactivate it instead')

    def test_manager_cannot_edit_another_stores_variation(self):
        other_variation = ProductFactory(
            parent=self.other_parent,
            store=self.other_store,
        )

        response = self.client.get(
            reverse('update_product', args=[other_variation.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_image_deletion_is_scoped_to_product_being_edited(self):
        other_image = ProductImageFactory(product=self.other_parent)
        original_name = self.parent.name

        response = self.client.post(
            reverse('update_product', args=[self.parent.pk]),
            self.product_data(
                name=original_name,
                delete_images=[str(other_image.pk)],
            ),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(ProductImage.objects.filter(pk=other_image.pk).exists())
