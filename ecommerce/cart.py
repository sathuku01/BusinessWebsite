from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Cart, CartItem, Order, OrderItem, Product


CART_SESSION_KEY = 'bizstore_guest_cart'
UNAVAILABLE_PRODUCT_MESSAGE = (
    'This product is currently unavailable. It may have been removed from the '
    'store. Please remove it from your cart before proceeding.'
)
MIXED_STORE_CART_MESSAGE = (
    'Your cart contains products from different stores. Please check out with '
    'products from one store at a time.'
)


def get_guest_cart_from_session(request):
    session_key = request.session.get(CART_SESSION_KEY)
    if not session_key:
        return None
    return (
        Cart.objects
        .filter(session_key=session_key, user__isnull=True)
        .order_by('-updated_at')
        .first()
    )


def get_or_create_user_cart(user):
    cart, _ = Cart.objects.get_or_create(user=user)
    return cart


def get_cart_for_request(request, create=True):
    if request.user.is_authenticated:
        if create:
            return get_or_create_user_cart(request.user)
        return Cart.objects.filter(user=request.user).first()

    session_key = request.session.get(CART_SESSION_KEY)
    if not session_key:
        if not create:
            return None
        request.session.create()
        session_key = request.session.session_key
        request.session[CART_SESSION_KEY] = session_key

    cart = Cart.objects.filter(session_key=session_key, user__isnull=True).order_by('-updated_at').first()
    if not cart and create:
        cart = Cart.objects.create(session_key=session_key)

    return cart


def add_item_to_cart(cart, product, quantity=1):
    quantity = int(quantity)
    if quantity <= 0:
        raise ValidationError('Quantity must be greater than zero.')
    if not product.is_customer_visible:
        raise ValidationError(UNAVAILABLE_PRODUCT_MESSAGE)
    if not product.parent_id and product.variations.exists():
        raise ValidationError(
            'Please select a product variation before adding it to your cart.'
        )

    with transaction.atomic():
        locked_cart = Cart.objects.select_for_update().get(pk=cart.pk)
        if locked_cart.items.exclude(product__store_id=product.store_id).exists():
            raise ValidationError(MIXED_STORE_CART_MESSAGE)

        # Lock the cart item row for update to prevent race conditions
        item, created = CartItem.objects.select_for_update().get_or_create(
            cart=locked_cart,
            product=product,
            defaults={'quantity': quantity},
        )
        if not created:
            item.quantity += quantity
            item.save(update_fields=['quantity', 'updated_at'])
    return item


def set_cart_item_quantity(cart_item, quantity):
    quantity = int(quantity)
    if quantity <= 0:
        cart_item.delete()
        return None
    if not cart_item.product.is_customer_visible:
        raise ValidationError(UNAVAILABLE_PRODUCT_MESSAGE)
    if quantity > cart_item.product.stock:
        raise ValidationError(
            f'Only {cart_item.product.stock} items left in stock.'
        )
    cart_item.quantity = quantity
    cart_item.save(update_fields=['quantity', 'updated_at'])
    return cart_item


def remove_cart_item(cart_item):
    cart_item.delete()


def clear_cart(cart):
    cart.items.all().delete()


def validate_cart_stock(cart):
    """Return publication and stock errors without modifying the customer's cart."""
    invalid_items = []
    for item in cart.items.select_related('product__parent'):
        if not item.product.is_customer_visible:
            invalid_items.append({
                'item': item,
                'product': item.product,
                'requested': item.quantity,
                'available': item.product.stock,
                'reason': 'unavailable',
                'message': UNAVAILABLE_PRODUCT_MESSAGE,
            })
        elif item.quantity > item.product.stock:
            invalid_items.append({
                'item': item,
                'product': item.product,
                'requested': item.quantity,
                'available': item.product.stock,
                'reason': 'stock',
                'message': 'Requested quantity exceeds available stock.',
            })
    return invalid_items


def create_order_from_cart(cart, customer):
    if not cart.items.exists():
        raise ValidationError('Cart is empty.')

    with transaction.atomic():
        # Lock ordering convention: Product rows first (in primary-key order),
        # then cart rows. Add-to-cart follows the same Product -> Cart -> CartItem
        # order. Never combine FOR UPDATE with the nullable parent outer join;
        # PostgreSQL rejects locks on the nullable side of an outer join.
        cart_product_ids = set(cart.items.values_list('product_id', flat=True))
        if not cart_product_ids:
            raise ValidationError('Cart is empty.')

        product_ids = set(cart_product_ids)
        parent_ids = Product.objects.filter(pk__in=product_ids).values_list(
            'parent_id', flat=True
        )
        product_ids.update(parent_id for parent_id in parent_ids if parent_id)
        locked_products = (
            Product.objects.select_for_update()
            .filter(pk__in=product_ids)
            .order_by('pk')
            .in_bulk()
        )

        cart_items = list(cart.items.select_for_update().order_by('id'))
        if not cart_items:
            raise ValidationError('Cart is empty.')
        if {item.product_id for item in cart_items} != cart_product_ids:
            raise ValidationError(
                'Your cart changed while checkout was being prepared. '
                'Please review it and try again.'
            )
        for cart_item in cart_items:
            locked_product = locked_products[cart_item.product_id]
            if locked_product.parent_id:
                if locked_product.parent_id not in locked_products:
                    raise ValidationError(
                        'Your cart changed while checkout was being prepared. '
                        'Please review it and try again.'
                    )
                locked_product.parent = locked_products[locked_product.parent_id]
            cart_item.product = locked_product

        store_ids = {item.product.store_id for item in cart_items}
        if len(store_ids) != 1:
            raise ValidationError(MIXED_STORE_CART_MESSAGE)
        store_id = next(iter(store_ids))

        unavailable_items = [
            item for item in cart_items
            if not item.product.is_customer_visible
        ]
        if unavailable_items:
            raise ValidationError(UNAVAILABLE_PRODUCT_MESSAGE)

        invalid_items = []
        for cart_item in cart_items:
            if cart_item.quantity > cart_item.product.stock:
                invalid_items.append({
                    'item': cart_item,
                    'product': cart_item.product,
                    'requested': cart_item.quantity,
                    'available': cart_item.product.stock,
                })

        if invalid_items:
            raise ValidationError('Cart contains items that exceed available stock.')

        order = Order.objects.create(customer=customer, store_id=store_id, status='pending')
        for cart_item in cart_items:
            OrderItem.objects.create(
                order=order,
                product=cart_item.product,
                quantity=cart_item.quantity,
                price=cart_item.product.price,
            )
        clear_cart(cart)

    return order


def merge_guest_cart_into_user_cart(request, user):
    if not request or not request.session:
        return None

    guest_cart = get_guest_cart_from_session(request)
    if not guest_cart or not guest_cart.items.exists():
        return get_or_create_user_cart(user)

    user_cart = get_or_create_user_cart(user)
    import logging
    logger = logging.getLogger(__name__)
    
    with transaction.atomic():
        for guest_item in guest_cart.items.select_related('product'):
            # Skip if product was deleted (shouldn't happen due to CASCADE, but safety check)
            if not guest_item.product:
                logger.warning(f"Skipping cart item with missing product during merge for user {user.username}")
                continue
                
            user_item, created = CartItem.objects.get_or_create(
                cart=user_cart,
                product=guest_item.product,
                defaults={'quantity': guest_item.quantity},
            )
            if not created:
                user_item.quantity += guest_item.quantity
                user_item.save(update_fields=['quantity', 'updated_at'])

        guest_cart.items.all().delete()
        guest_cart.delete()

    request.session.pop(CART_SESSION_KEY, None)
    return user_cart


def get_cart_summary(request):
    cart = get_cart_for_request(request, create=False)
    if not cart:
        return {
            'cart': None,
            'item_count': 0,
            'total': 0,
        }

    return {
        'cart': cart,
        'item_count': cart.item_count,
        'total': cart.total,
    }
