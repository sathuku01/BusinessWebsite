"""Product publication, variation, and customer-visibility model tests."""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from ecommerce.models import Product
from ecommerce.tests.factories import ProductFactory, StoreFactory


class ProductStatusModelTests(TestCase):
    def test_new_product_defaults_to_active(self):
        product = ProductFactory()

        self.assertEqual(product.status, Product.Status.ACTIVE)
        self.assertTrue(product.is_customer_visible)

    def test_status_is_independent_of_stock(self):
        out_of_stock = ProductFactory(stock=0)
        inactive_in_stock = ProductFactory(
            stock=25,
            status=Product.Status.INACTIVE,
        )

        self.assertIn(out_of_stock, Product.objects.customer_visible())
        self.assertNotIn(inactive_in_stock, Product.objects.customer_visible())
        self.assertEqual(inactive_in_stock.stock, 25)

    def test_status_database_constraint_rejects_unknown_values(self):
        product = ProductFactory()

        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=product.pk).update(status='archived')


class ProductVariationModelTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.parent = ProductFactory(store=self.store, name='T-Shirt')

    def test_variation_inherits_parent_store_when_store_is_omitted(self):
        variation = ProductFactory.build(
            parent=self.parent,
            store=None,
            category=None,
            brand=None,
            name='T-Shirt',
            variant_attributes={'size': 'M', 'colour': 'Red'},
        )
        variation.save()

        self.assertEqual(variation.store, self.store)
        self.assertEqual(variation.variation_label, 'Size: M, Colour: Red')
        self.assertEqual(variation.display_name, 'T-Shirt (Size: M, Colour: Red)')

    def test_variation_must_share_parent_store(self):
        other_store = StoreFactory()

        with self.assertRaises(ValidationError) as context:
            ProductFactory(parent=self.parent, store=other_store)

        self.assertIn('parent', context.exception.message_dict)

    def test_nested_variations_are_rejected(self):
        variation = ProductFactory(parent=self.parent, store=self.store)

        with self.assertRaises(ValidationError) as context:
            ProductFactory(parent=variation, store=self.store)

        self.assertIn('parent', context.exception.message_dict)

    def test_product_cannot_be_its_own_parent(self):
        product = ProductFactory(store=self.store)
        product.parent = product

        with self.assertRaises(ValidationError) as context:
            product.save()

        self.assertIn('parent', context.exception.message_dict)

    def test_parent_cannot_be_converted_into_variation(self):
        ProductFactory(parent=self.parent, store=self.store)
        other_parent = ProductFactory(store=self.store)
        self.parent.parent = other_parent

        with self.assertRaises(ValidationError) as context:
            self.parent.save()

        self.assertIn('parent', context.exception.message_dict)

    def test_parent_store_cannot_change_away_from_variations(self):
        ProductFactory(parent=self.parent, store=self.store)
        self.parent.store = StoreFactory()

        with self.assertRaises(ValidationError) as context:
            self.parent.save()

        self.assertIn('store', context.exception.message_dict)

    def test_parent_with_variations_is_protected_from_deletion(self):
        ProductFactory(parent=self.parent, store=self.store)

        with self.assertRaises(ProtectedError):
            self.parent.delete()

    def test_variation_attributes_must_be_an_object_with_scalar_values(self):
        with self.assertRaises(ValidationError):
            ProductFactory(parent=self.parent, variant_attributes=['size', 'M'])

        with self.assertRaises(ValidationError):
            ProductFactory(parent=self.parent, variant_attributes={'size': ['M']})

    def test_attribute_keys_are_normalized_and_common_aliases_are_canonicalized(self):
        variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            variant_attributes={' Size ': 'M', 'Color': 'Red', 'Model Name': 'X'},
        )

        self.assertEqual(
            variation.variant_attributes,
            {'size': 'M', 'colour': 'Red', 'model_name': 'X'},
        )

    def test_duplicate_keys_after_normalization_are_rejected(self):
        invalid_attributes = [
            {'SIZE': 'M', ' size ': 'L'},
            {'Color': 'Red', 'colour': 'Blue'},
        ]

        for attributes in invalid_attributes:
            with self.subTest(attributes=attributes):
                with self.assertRaises(ValidationError):
                    ProductFactory(
                        parent=self.parent,
                        store=self.store,
                        variant_attributes=attributes,
                    )

    def test_customer_visibility_requires_active_product_and_parent(self):
        active_variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            status=Product.Status.ACTIVE,
        )
        inactive_variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            status=Product.Status.INACTIVE,
        )
        inactive_parent = ProductFactory(
            store=self.store,
            status=Product.Status.INACTIVE,
        )
        hidden_by_parent = ProductFactory(
            parent=inactive_parent,
            store=self.store,
            status=Product.Status.ACTIVE,
        )

        visible_ids = set(
            Product.objects.customer_visible().values_list('pk', flat=True)
        )

        self.assertIn(self.parent.pk, visible_ids)
        self.assertIn(active_variation.pk, visible_ids)
        self.assertNotIn(inactive_variation.pk, visible_ids)
        self.assertNotIn(inactive_parent.pk, visible_ids)
        self.assertNotIn(hidden_by_parent.pk, visible_ids)

    def test_catalog_products_include_roots_but_not_variations(self):
        variation = ProductFactory(parent=self.parent, store=self.store)

        catalog_ids = set(
            Product.objects.catalog_products().values_list('pk', flat=True)
        )

        self.assertIn(self.parent.pk, catalog_ids)
        self.assertNotIn(variation.pk, catalog_ids)

    def test_parent_status_changes_do_not_rewrite_variation_status(self):
        active_variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            status=Product.Status.ACTIVE,
        )
        inactive_variation = ProductFactory(
            parent=self.parent,
            store=self.store,
            status=Product.Status.INACTIVE,
        )

        self.parent.status = Product.Status.INACTIVE
        self.parent.save(update_fields=['status'])
        self.parent.status = Product.Status.ACTIVE
        self.parent.save(update_fields=['status'])
        active_variation.refresh_from_db()
        inactive_variation.refresh_from_db()

        self.assertEqual(active_variation.status, Product.Status.ACTIVE)
        self.assertEqual(inactive_variation.status, Product.Status.INACTIVE)
