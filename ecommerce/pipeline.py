"""
Custom social auth pipeline for Google OAuth.
Creates user with email_verified=True since Google already verified the email.
Links to existing account if email matches.
Blocks disposable/temporary email addresses.
"""
import logging
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from ecommerce.models import Customer
from ecommerce.validators import is_disposable_email, DISPOSABLE_EMAIL_ERROR_MESSAGE

logger = logging.getLogger(__name__)
User = get_user_model()


def create_user(
    backend,
    details: dict,
    response: dict,
    *args,
    **kwargs,
) -> dict | None:
    """
    Create or get user from Google OAuth data.

    Args:
        backend: The OAuth backend (GoogleOAuth2)
        details: Dict with 'email', 'username', 'first_name', 'last_name'
        response: Raw OAuth response from Google

    Returns:
        Dict with 'user' and 'is_new' keys, or None to continue pipeline
    """
    email = details.get('email')
    if not email:
        logger.warning("Google OAuth: No email in details")
        return

    email = email.lower().strip()

    # Block disposable/temporary email addresses
    if is_disposable_email(email):
        logger.warning(f"Google OAuth: Blocked disposable email - {email}")
        raise ValueError(DISPOSABLE_EMAIL_ERROR_MESSAGE)

    # Check if user already exists with this email
    # Let the standard pipeline handle association via `associate_user` step
    # We only customize the creation logic here
    existing_user = User.objects.filter(email__iexact=email).first()
    if existing_user:
        # Ensure email_verified is True for existing users signing in with Google
        # (Google already verified this email)
        if not existing_user.email_verified:
            existing_user.email_verified = True
            existing_user.save(update_fields=['email_verified'])
        logger.info(f"Google OAuth: Linking to existing user {existing_user.username}")
        # Return user to continue pipeline (user_details, load_extra_data will run)
        return {'user': existing_user, 'is_new': False}

    # Email not registered - don't create user, raise error to show message
    logger.warning(f"Google OAuth: Email not registered - {email}")
    raise ValueError("This email is not registered. Please register first.")