"""
Custom social auth pipeline for Google OAuth.
Creates user with email_verified=True since Google already verified the email.
Links to existing account if email matches.
"""
import logging
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from ecommerce.models import Customer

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

    # Generate unique username with race condition handling
    username = details.get('username') or email.split('@')[0]
    base_username = username
    counter = 1

    while True:
        try:
            with transaction.atomic():
                # Check and create atomically
                if User.objects.filter(username=username).exists():
                    raise IntegrityError("Username exists")

                user = User.objects.create_user(
                    username=username,
                    email=email,
                    first_name=details.get('first_name', ''),
                    last_name=details.get('last_name', ''),
                    email_verified=True,  # Google verified the email
                    is_active=True,
                )
                user.set_unusable_password()  # OAuth users don't have passwords
                user.save()

                # Create Customer profile
                Customer.objects.create(user=user)

                logger.info(f"Google OAuth: Created new user {user.username}")
                return {'user': user, 'is_new': True}

        except IntegrityError:
            # Username collision, try next
            counter += 1
            username = f"{base_username}{counter}"
            if counter > 100:
                logger.error(f"Google OAuth: Too many username collisions for base '{base_username}'")
                raise