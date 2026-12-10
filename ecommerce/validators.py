"""
Email validation utilities for blocking disposable/temporary email addresses.

Uses the offline `python-disposable` package for local lookup without
external API calls or network requests.
"""
from django.core.exceptions import ValidationError
from rest_framework import serializers

try:
    from disposable_email import is_disposable
except ImportError:
    # Fallback if package not installed - allow all emails but log warning
    import logging
    logger = logging.getLogger(__name__)
    logger.warning("python-disposable not installed; disposable email check disabled")

    def is_disposable(email: str, strict: bool = False) -> bool:
        """Fallback that allows all emails when package unavailable."""
        return False


DISPOSABLE_EMAIL_ERROR_MESSAGE = (
    "Temporary or disposable email addresses are not permitted. "
    "Please use a permanent email address."
)


def normalize_email(email: str) -> str:
    """
    Normalize email by stripping whitespace and lowercasing.

    Args:
        email: Raw email string

    Returns:
        Normalized email string
    """
    return email.strip().lower()


def is_disposable_email(email: str, strict: bool = False) -> bool:
    """
    Check if an email address is from a disposable/temporary email provider.

    Args:
        email: Email address to check
        strict: If True, also flag greylisted/anonymous providers

    Returns:
        True if the email is disposable, False otherwise
    """
    if not email or '@' not in email:
        # Malformed email - let Django's EmailField handle format validation
        return False

    normalized = normalize_email(email)

    # Check the full email domain first
    if is_disposable(normalized, strict=strict):
        return True

    # Also check parent domain parts to catch subdomains of disposable domains
    # e.g., user@sub.mailinator.com -> check mailinator.com
    try:
        domain = normalized.split('@', 1)[1]
        domain_parts = domain.split('.')
        # Check each parent domain (e.g., for 'sub.mailinator.com', check 'mailinator.com')
        for i in range(1, len(domain_parts)):
            parent_domain = '.'.join(domain_parts[i:])
            test_email = f"test@{parent_domain}"
            if is_disposable(test_email, strict=strict):
                return True
    except (IndexError, ValueError):
        # Malformed domain - let EmailField handle it
        pass

    return False


def validate_disposable_email(email: str, strict: bool = False) -> str:
    """
    Django validator function for disposable email checking.

    Can be used directly in model/form field validators.

    Args:
        email: Email address to validate
        strict: If True, also flag greylisted/anonymous providers

    Returns:
        The normalized email if valid

    Raises:
        ValidationError: If email is from a disposable provider
    """
    normalized = normalize_email(email)

    if is_disposable_email(normalized, strict=strict):
        raise ValidationError(DISPOSABLE_EMAIL_ERROR_MESSAGE)

    return normalized


class DisposableEmailValidator:
    """
    DRF serializer validator class for disposable email checking.

    Usage:
        class MySerializer(serializers.Serializer):
            email = serializers.EmailField(validators=[DisposableEmailValidator()])

    Or with strict mode:
        email = serializers.EmailField(validators=[DisposableEmailValidator(strict=True)])
    """

    def __init__(self, strict: bool = False, message: str | None = None):
        self.strict = strict
        self.message = message or DISPOSABLE_EMAIL_ERROR_MESSAGE

    def __call__(self, value: str):
        normalized = normalize_email(value)
        if is_disposable_email(normalized, strict=self.strict):
            raise serializers.ValidationError(self.message)

    def __eq__(self, other):
        return (
            isinstance(other, DisposableEmailValidator)
            and self.strict == other.strict
            and self.message == other.message
        )


def validate_disposable_email_drf(value: str, strict: bool = False) -> str:
    """
    DRF field validator function for disposable email checking.

    Can be used with @field_validator in Pydantic-style or as a
    callable validator in DRF serializer fields.

    Args:
        value: Email address to validate
        strict: If True, also flag greylisted/anonymous providers

    Returns:
        The normalized email if valid

    Raises:
        serializers.ValidationError: If email is from a disposable provider
    """
    normalized = normalize_email(value)
    if is_disposable_email(normalized, strict=strict):
        raise serializers.ValidationError(DISPOSABLE_EMAIL_ERROR_MESSAGE)
    return normalized