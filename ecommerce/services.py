"""Transactional business services shared by dashboards and management APIs."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .models import Product, ProductStatusAudit


logger = logging.getLogger(__name__)
MAX_BULK_PRODUCTS_PER_REQUEST = 50


@dataclass(frozen=True)
class StatusChangeResult:
    product: Product
    changed: bool
    audit: ProductStatusAudit | None


@dataclass
class BulkStatusChangeResult:
    operation_id: uuid.UUID
    target_status: str
    results: list[StatusChangeResult] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)

    @property
    def updated_count(self):
        return sum(result.changed for result in self.results)

    @property
    def unchanged_count(self):
        return sum(not result.changed for result in self.results)

    @property
    def updated_products(self):
        return [result.product for result in self.results if result.changed]


def _actor_role(actor):
    if not actor or not actor.is_authenticated:
        raise PermissionDenied('Authentication is required to change product status.')

    profile = getattr(actor, 'staff_profile', None)
    if profile:
        if not profile.is_active:
            raise PermissionDenied('An active staff profile is required.')
        role = profile.role
    elif actor.is_superuser:
        role = 'admin'
    else:
        raise PermissionDenied('Manager or Admin role required.')

    if role not in {'manager', 'admin'}:
        raise PermissionDenied('Manager or Admin role required.')
    return role


def _validate_target_status(target_status):
    if target_status not in Product.Status.values:
        raise ValidationError('Status must be either active or inactive.')
    return target_status


def change_product_status(
    *,
    product: Product,
    target_status: str,
    actor,
    bulk_operation_id=None,
    source=ProductStatusAudit.Source.DASHBOARD,
):
    """Change only publication status and append its audit record atomically."""
    target_status = _validate_target_status(target_status)
    if source not in ProductStatusAudit.Source.values:
        raise ValidationError('Invalid product status change source.')
    actor_role = _actor_role(actor)

    with transaction.atomic():
        locked_product = Product.objects.select_for_update().get(pk=product.pk)
        previous_status = locked_product.status

        if previous_status == target_status:
            return StatusChangeResult(
                product=locked_product,
                changed=False,
                audit=None,
            )

        locked_product.status = target_status
        locked_product.save(update_fields=['status'])

        if target_status == Product.Status.ACTIVE:
            action = (
                ProductStatusAudit.Action.BULK_ACTIVATED
                if bulk_operation_id
                else ProductStatusAudit.Action.ACTIVATED
            )
        else:
            action = (
                ProductStatusAudit.Action.BULK_DEACTIVATED
                if bulk_operation_id
                else ProductStatusAudit.Action.DEACTIVATED
            )

        audit = ProductStatusAudit.objects.create(
            product=locked_product,
            product_id_snapshot=locked_product.pk,
            product_name=locked_product.name,
            previous_status=previous_status,
            new_status=target_status,
            action=action,
            source=source,
            changed_by=actor,
            user_id_snapshot=actor.pk,
            user_name=actor.username,
            user_role=actor_role,
            bulk_operation_id=bulk_operation_id,
        )

    return StatusChangeResult(
        product=locked_product,
        changed=True,
        audit=audit,
    )


def bulk_change_product_status(
    *,
    product_ids,
    target_status: str,
    actor,
    queryset=None,
    source=ProductStatusAudit.Source.DASHBOARD,
):
    """Process each scoped product independently and report partial failures."""
    target_status = _validate_target_status(target_status)
    _actor_role(actor)
    operation_id = uuid.uuid4()
    result = BulkStatusChangeResult(
        operation_id=operation_id,
        target_status=target_status,
    )
    unique_ids = list(dict.fromkeys(product_ids))
    if len(unique_ids) > MAX_BULK_PRODUCTS_PER_REQUEST:
        raise ValidationError(
            f'Cannot update more than {MAX_BULK_PRODUCTS_PER_REQUEST} products '
            'in one request. Narrow the selection and try again.'
        )
    scoped_queryset = queryset if queryset is not None else Product.objects.all()
    products_by_id = {
        product.pk: product
        for product in scoped_queryset.filter(pk__in=unique_ids)
    }

    for product_id in unique_ids:
        product = products_by_id.get(product_id)
        if product is None:
            result.errors.append({
                'product_id': product_id,
                'product_name': '',
                'error': 'Product not found or not permitted.',
            })
            continue

        try:
            change_result = change_product_status(
                product=product,
                target_status=target_status,
                actor=actor,
                bulk_operation_id=operation_id,
                source=source,
            )
            result.results.append(change_result)
        except ValidationError as exc:
            result.errors.append({
                'product_id': product_id,
                'product_name': product.name,
                'error': '; '.join(exc.messages),
            })
        except Exception:
            logger.exception(
                'Could not change product %s to %s during bulk operation %s',
                product_id,
                target_status,
                operation_id,
            )
            result.errors.append({
                'product_id': product_id,
                'product_name': product.name,
                'error': 'Unable to update this product. Please try again.',
            })

    return result
