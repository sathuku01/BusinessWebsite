"""
Custom social auth pipeline for Google OAuth.
Creates user with email_verified=True since Google already verified the email.
Links to existing account if email matches.
"""
import logging
from django.contrib.auth import get_user_model

logger = logging.getLogger(__name__)
User = get_user_model()


def create_user(backend, details, response, *args, **kwargs):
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
    existing_user = User.objects.filter(email__iexact=email).first()
    if existing_user:
        logger.info(f"Google OAuth: Linking to existing user {existing_user.username}")
        return {'user': existing_user, 'is_new': False}

    # Generate unique username
    username = details.get('username') or email.split('@')[0]
    base_username = username
    counter = 1
    while User.objects.filter(username=username).exists():
        username = f"{base_username}{counter}"
        counter += 1

    # Create new user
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
    from ecommerce.models import Customer
    Customer.objects.create(user=user)

    logger.info(f"Google OAuth: Created new user {user.username}")
    return {'user': user, 'is_new': True}