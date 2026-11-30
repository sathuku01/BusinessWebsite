"""
Management command to clean up expired email verification and password reset tokens.

Run periodically via cron or scheduler:
    python manage.py cleanup_expired_tokens
"""
import logging
from django.core.management.base import BaseCommand
from django.utils import timezone
from ecommerce.models import EmailVerificationToken, PasswordResetToken

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Clean up expired email verification and password reset tokens"

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without actually deleting',
        )
        parser.add_argument(
            '--days',
            type=int,
            default=30,
            help='Delete tokens older than this many days (default: 30)',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        days = options['days']
        cutoff = timezone.now() - timezone.timedelta(days=days)

        # Clean up expired email verification tokens
        expired_verifications = EmailVerificationToken.objects.filter(
            expires_at__lt=cutoff
        )
        verifications_count = expired_verifications.count()

        if dry_run:
            self.stdout.write(
                f"[DRY RUN] Would delete {verifications_count} expired email verification tokens"
            )
        else:
            # Also deactivate associated users if they're still unverified
            for token in expired_verifications.select_related('user'):
                if not token.user.email_verified:
                    token.user.is_active = False
                    token.user.save(update_fields=['is_active'])
                    logger.info(f"Deactivated unverified user: {token.user.username}")

            deleted_count, _ = expired_verifications.delete()
            self.stdout.write(
                self.style.SUCCESS(f"Deleted {deleted_count} expired email verification tokens")
            )

        # Clean up expired password reset tokens
        expired_resets = PasswordResetToken.objects.filter(expires_at__lt=cutoff)
        resets_count = expired_resets.count()

        if dry_run:
            self.stdout.write(
                f"[DRY RUN] Would delete {resets_count} expired password reset tokens"
            )
        else:
            deleted_count, _ = expired_resets.delete()
            self.stdout.write(
                self.style.SUCCESS(f"Deleted {deleted_count} expired password reset tokens")
            )

        if dry_run:
            self.stdout.write(
                self.style.NOTICE(
                    f"DRY RUN: Would clean up {verifications_count} verification tokens "
                    f"and {resets_count} password reset tokens older than {days} days"
                )
            )
        else:
            logger.info(
                f"Cleaned up {verifications_count} email verification tokens "
                f"and {resets_count} password reset tokens"
            )