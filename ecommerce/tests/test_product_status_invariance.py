"""Inventory, order-history, image, and reporting invariance for product status."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from ecommerce.models import Debt, Product, ProductImage, StockAdjustment
from ecommerce.services import change_product_status
from ecommerce.tests.factories import (
    ConsignmentFactory,
    ConsignmentItemFactory,
    CustomerFactory,
    OrderFactory,
    OrderItemFactory,
    PaymentFactory,
    ProductFactory,
    ProductImageFactory,
    StockAdjustmentFactory,
    StoreFactory,
    create_user_with_role,
)


class ProductStatusInventoryTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.admin = create_user_with_role('admin')
        self.product = ProductFactory(
            store=self.store,
            stock=20,
            status=Product.Status.INACTIVE,
        )

    def test_inactive_product_continues_stock_adjustments_and_reactivation_preserves_stock(self):
        StockAdjustmentFactory(
            product=self.product,
            adjusted_by=self.admin,
            adjustment_type='increase',
            quantity=5,
            reason='Restock inactive product',
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 25)

        StockAdjustmentFactory(
            product=self.product,
            adjusted_by=self.admin,
            adjustment_type='decrease',
            quantity=3,
            reason='Inventory correction',
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 22)
        self.assertEqual(self.product.status, Product.Status.INACTIVE)

        change_product_status(
            product=self.product,
            target_status=Product.Status.ACTIVE,
            actor=self.admin,
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 22)
        self.assertEqual(self.product.status, Product.Status.ACTIVE)
        self.assertEqual(
            StockAdjustment.objects.filter(product=self.product).count(),
            2,
        )

    def test_consignment_information_and_existing_stock_semantics_survive_inactivity(self):
        consignment = ConsignmentFactory(store=self.store)

        item = ConsignmentItemFactory(
            consignment=consignment,
            product=self.product,
            quantity=4,
            units_per_box=0,
            cost_per_unit=Decimal('5.00'),
        )

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 20)
        self.assertEqual(item.total_cost, Decimal('20.00'))
        self.assertEqual(consignment.get_total_quantity(), 4)
        self.assertEqual(consignment.get_total_cost(), Decimal('20.00'))
        self.assertEqual(self.product.status, Product.Status.INACTIVE)

    def test_status_transitions_preserve_images_without_remote_deletion(self):
        image = ProductImageFactory(product=self.product)

        with patch('ecommerce.signals.destroy_cloudinary_asset') as destroy:
            change_product_status(
                product=self.product,
                target_status=Product.Status.ACTIVE,
                actor=self.admin,
            )
            change_product_status(
                product=self.product,
                target_status=Product.Status.INACTIVE,
                actor=self.admin,
            )

        self.assertTrue(ProductImage.objects.filter(pk=image.pk).exists())
        destroy.assert_not_called()


class ProductStatusOrderHistoryTests(TestCase):
    def test_all_order_states_and_historical_prices_survive_deactivation(self):
        store = StoreFactory()
        admin = create_user_with_role('admin')
        customer = CustomerFactory()
        product = ProductFactory(store=store, price='75.00', stock=100)
        orders = [
            OrderFactory(customer=customer, store=store, status=status)
            for status in ('pending', 'shipped', 'delivered', 'cancelled')
        ]
        for order in orders:
            OrderItemFactory(
                order=order,
                product=product,
                quantity=2,
                price=product.price,
            )
        snapshots = {
            order.pk: (
                order.status,
                order.items.get().pk,
                order.items.get().price,
                order.items.get().quantity,
                order.get_total_amount(),
                Debt.objects.get(order=order).pk,
            )
            for order in orders
        }

        change_product_status(
            product=product,
            target_status=Product.Status.INACTIVE,
            actor=admin,
        )

        self.client.force_login(customer.user)
        for order in orders:
            order.refresh_from_db()
            item = order.items.get()
            debt = Debt.objects.get(order=order)
            with self.subTest(order=order.pk, status=order.status):
                self.assertEqual(
                    (
                        order.status,
                        item.pk,
                        item.price,
                        item.quantity,
                        order.get_total_amount(),
                        debt.pk,
                    ),
                    snapshots[order.pk],
                )
                response = self.client.get(reverse('order_detail', args=[order.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, product.name)


class ProductStatusReportingTests(TestCase):
    def setUp(self):
        self.store = StoreFactory()
        self.manager = create_user_with_role('manager', store=self.store)
        self.admin = create_user_with_role('admin')
        self.customer = CustomerFactory()
        self.product = ProductFactory(
            store=self.store,
            name='Historically Sold Product',
            price='100.00',
            stock=3,
        )
        self.consignment = ConsignmentFactory(
            store=self.store,
            date_received=date.today(),
        )
        ConsignmentItemFactory(
            consignment=self.consignment,
            product=self.product,
            quantity=10,
            units_per_box=0,
            cost_per_unit=Decimal('60.00'),
        )
        self.order = OrderFactory(
            customer=self.customer,
            store=self.store,
            status='delivered',
        )
        OrderItemFactory(
            order=self.order,
            product=self.product,
            quantity=1,
            price=self.product.price,
        )
        PaymentFactory(
            order=self.order,
            amount=self.order.get_total_amount(),
            status='completed',
        )
        self.client.force_login(self.manager)
        self.params = {
            'start_date': date.today().isoformat(),
            'end_date': date.today().isoformat(),
        }

    def financial_report(self, **overrides):
        params = {**self.params, **overrides}
        response = self.client.get(reverse('financial_report'), params)
        self.assertEqual(response.status_code, 200)
        return response

    def test_current_status_filter_does_not_change_historical_financial_results(self):
        before = self.financial_report().context
        historical_fields = (
            'stock_received', 'stock_sold', 'total_purchases', 'total_sales',
            'cogs', 'gross_profit', 'total_expenses', 'net_profit',
        )
        expected = {field: before[field] for field in historical_fields}

        change_product_status(
            product=self.product,
            target_status=Product.Status.INACTIVE,
            actor=self.admin,
        )

        all_products = self.financial_report(product_status='all')
        active = self.financial_report(product_status='active')
        inactive = self.financial_report(product_status='inactive')

        for response in (all_products, active, inactive):
            for field in historical_fields:
                with self.subTest(field=field, status=response.context['product_status']):
                    self.assertEqual(response.context[field], expected[field])

        for response in (all_products, active, inactive):
            self.assertEqual(response.context['current_stock_value'], Decimal('200'))
        self.assertEqual(all_products.context['filtered_stock_value'], Decimal('200'))
        self.assertEqual(active.context['filtered_stock_value'], 0)
        self.assertEqual(inactive.context['filtered_stock_value'], Decimal('200'))
        self.assertFalse(active.context['low_stock_products'].exists())
        self.assertIn(self.product, inactive.context['low_stock_products'])
        self.assertContains(inactive, 'Filtered Current Stock Value')
        self.assertContains(inactive, 'All-product current stock value')
        self.assertContains(inactive, 'All Current Statuses')
        self.assertContains(inactive, 'Inactive Products')

    def test_general_order_and_payment_reports_are_status_independent(self):
        def report_context():
            response = self.client.get(
                reverse('reports'),
                {
                    'date_from': date.today().isoformat(),
                    'date_to': date.today().isoformat(),
                },
            )
            self.assertEqual(response.status_code, 200)
            return response.context

        before = report_context()
        change_product_status(
            product=self.product,
            target_status=Product.Status.INACTIVE,
            actor=self.admin,
        )
        after = report_context()

        for field in (
            'total_collected', 'payment_count', 'avg_payment',
            'total_orders_period', 'orders_by_status', 'monthly_orders',
        ):
            self.assertEqual(after[field], before[field])
