"""
Tests for disposable email validation utilities.
"""
from django.test import TestCase
from django.core.exceptions import ValidationError
from rest_framework import serializers

from ecommerce.validators import (
    normalize_email,
    is_disposable_email,
    validate_disposable_email,
    DisposableEmailValidator,
    validate_disposable_email_drf,
    DISPOSABLE_EMAIL_ERROR_MESSAGE,
)


class NormalizeEmailTests(TestCase):
    """Tests for email normalization."""

    def test_lowercase_conversion(self):
        self.assertEqual(normalize_email("USER@EXAMPLE.COM"), "user@example.com")

    def test_whitespace_stripping(self):
        self.assertEqual(normalize_email("  user@example.com  "), "user@example.com")

    def test_combined_normalization(self):
        self.assertEqual(normalize_email("  USER@EXAMPLE.COM  "), "user@example.com")

    def test_already_normalized(self):
        self.assertEqual(normalize_email("user@example.com"), "user@example.com")


class IsDisposableEmailTests(TestCase):
    """Tests for disposable email detection."""

    # Legitimate emails - should be allowed
    def test_gmail_allowed(self):
        self.assertFalse(is_disposable_email("user@gmail.com"))

    def test_outlook_allowed(self):
        self.assertFalse(is_disposable_email("user@outlook.com"))

    def test_yahoo_allowed(self):
        self.assertFalse(is_disposable_email("user@yahoo.com"))

    def test_company_domain_allowed(self):
        self.assertFalse(is_disposable_email("name@company.org"))

    def test_edu_domain_allowed(self):
        self.assertFalse(is_disposable_email("student@university.edu"))

    def test_gov_domain_allowed(self):
        self.assertFalse(is_disposable_email("employee@agency.gov"))

    # Known disposable emails - should be rejected
    def test_mailinator_rejected(self):
        self.assertTrue(is_disposable_email("test@mailinator.com"))

    def test_10minutemail_rejected(self):
        self.assertTrue(is_disposable_email("temp@10minutemail.com"))

    def test_guerrillamail_rejected(self):
        self.assertTrue(is_disposable_email("user@guerrillamail.com"))

    def test_yopmail_rejected(self):
        self.assertTrue(is_disposable_email("test@yopmail.com"))

    def test_trashmail_rejected(self):
        self.assertTrue(is_disposable_email("test@trashmail.com"))

    def test_getnada_rejected(self):
        self.assertTrue(is_disposable_email("test@getnada.com"))

    def test_maildrop_rejected(self):
        self.assertTrue(is_disposable_email("test@maildrop.cc"))

    def test_throwawaymail_rejected(self):
        self.assertTrue(is_disposable_email("user@throwawaymail.com"))

    def test_fakemail_rejected(self):
        self.assertTrue(is_disposable_email("test@fakemail.com"))

    # Uppercase/whitespace variations - should be rejected
    def test_uppercase_disposable_rejected(self):
        self.assertTrue(is_disposable_email("USER@MAILINATOR.COM"))

    def test_whitespace_disposable_rejected(self):
        self.assertTrue(is_disposable_email("  test@mailinator.com  "))

    def test_mixed_case_whitespace_rejected(self):
        self.assertTrue(is_disposable_email("  UsEr@MaIlInAtOr.CoM  "))

    # Subdomain variations - should be rejected
    def test_subdomain_mailinator_rejected(self):
        self.assertTrue(is_disposable_email("user@sub.mailinator.com"))

    def test_deep_subdomain_rejected(self):
        self.assertTrue(is_disposable_email("user@a.b.c.mailinator.com"))

    def test_subdomain_10minutemail_rejected(self):
        self.assertTrue(is_disposable_email("test@sub.10minutemail.com"))

    # Malformed strings - should be handled cleanly (not raise exceptions)
    def test_no_at_sign(self):
        # No @ sign - not disposable (let EmailField handle format validation)
        self.assertFalse(is_disposable_email("notanemail"))

    def test_empty_string(self):
        self.assertFalse(is_disposable_email(""))

    def test_only_at_sign(self):
        self.assertFalse(is_disposable_email("@"))

    def test_multiple_at_signs(self):
        self.assertFalse(is_disposable_email("user@domain@extra.com"))

    def test_none_input_handled(self):
        # Should not raise, just return False for empty/None-like input
        try:
            result = is_disposable_email(None)
            self.assertFalse(result)
        except TypeError:
            # If None causes TypeError, that's also acceptable - let EmailField handle it
            pass
        except Exception:
            self.fail("is_disposable_email raised unexpected exception on None")

    def test_strict_mode_flag(self):
        """Test that strict parameter is accepted (behavior depends on python-disposable)."""
        # Just verify the parameter is accepted without error
        result = is_disposable_email("test@mailinator.com", strict=True)
        self.assertTrue(result)
        result = is_disposable_email("test@gmail.com", strict=True)
        self.assertFalse(result)


class ValidateDisposableEmailTests(TestCase):
    """Tests for Django validator function."""

    def test_valid_email_returns_normalized(self):
        result = validate_disposable_email("  USER@EXAMPLE.COM  ")
        self.assertEqual(result, "user@example.com")

    def test_disposable_raises_validation_error(self):
        with self.assertRaises(ValidationError) as cm:
            validate_disposable_email("test@mailinator.com")
        self.assertEqual(str(cm.exception), f"['{DISPOSABLE_EMAIL_ERROR_MESSAGE}']")

    def test_disposable_uppercase_raises(self):
        with self.assertRaises(ValidationError):
            validate_disposable_email("USER@MAILINATOR.COM")

    def test_disposable_subdomain_raises(self):
        with self.assertRaises(ValidationError):
            validate_disposable_email("user@sub.mailinator.com")

    def test_malformed_email_not_checked(self):
        # Malformed emails pass through (let EmailField validate format)
        result = validate_disposable_email("notanemail")
        self.assertEqual(result, "notanemail")

    def test_strict_mode_accepted(self):
        # Verify strict parameter works
        result = validate_disposable_email("user@gmail.com", strict=True)
        self.assertEqual(result, "user@gmail.com")


class DisposableEmailValidatorDRFTests(TestCase):
    """Tests for DRF validator class."""

    def setUp(self):
        self.validator = DisposableEmailValidator()

    def test_valid_email_passes(self):
        # Should not raise
        self.validator("user@example.com")

    def test_disposable_raises_validation_error(self):
        with self.assertRaises(serializers.ValidationError) as cm:
            self.validator("test@mailinator.com")
        self.assertEqual(str(cm.exception.detail[0]), DISPOSABLE_EMAIL_ERROR_MESSAGE)

    def test_custom_message(self):
        custom_msg = "Custom error message"
        validator = DisposableEmailValidator(message=custom_msg)
        with self.assertRaises(serializers.ValidationError) as cm:
            validator("test@mailinator.com")
        self.assertEqual(str(cm.exception.detail[0]), custom_msg)

    def test_strict_mode(self):
        validator = DisposableEmailValidator(strict=True)
        # Should not raise for valid email
        validator("user@gmail.com")
        # Should raise for disposable
        with self.assertRaises(serializers.ValidationError):
            validator("test@mailinator.com")

    def test_equality(self):
        v1 = DisposableEmailValidator(strict=False)
        v2 = DisposableEmailValidator(strict=False)
        v3 = DisposableEmailValidator(strict=True)
        self.assertEqual(v1, v2)
        self.assertNotEqual(v1, v3)


class ValidateDisposableEmailDRFTests(TestCase):
    """Tests for DRF function validator."""

    def test_valid_email_returns_normalized(self):
        result = validate_disposable_email_drf("  USER@EXAMPLE.COM  ")
        self.assertEqual(result, "user@example.com")

    def test_disposable_raises_validation_error(self):
        with self.assertRaises(serializers.ValidationError) as cm:
            validate_disposable_email_drf("test@mailinator.com")
        self.assertEqual(str(cm.exception.detail[0]), DISPOSABLE_EMAIL_ERROR_MESSAGE)

    def test_strict_mode(self):
        result = validate_disposable_email_drf("user@gmail.com", strict=True)
        self.assertEqual(result, "user@gmail.com")

        with self.assertRaises(serializers.ValidationError):
            validate_disposable_email_drf("test@mailinator.com", strict=True)


class FormIntegrationTests(TestCase):
    """Integration tests for form validation."""

    def setUp(self):
        from ecommerce.forms import CustomUserCreationForm
        self.form_class = CustomUserCreationForm

    def test_legitimate_email_accepted(self):
        form = self.form_class(data={
            'username': 'testuser',
            'first_name': 'Test',
            'last_name': 'User',
            'email': 'user@gmail.com',
            'password1': 'testpass123',
            'password2': 'testpass123',
        })
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

    def test_disposable_email_rejected(self):
        form = self.form_class(data={
            'username': 'testuser',
            'first_name': 'Test',
            'last_name': 'User',
            'email': 'test@mailinator.com',
            'password1': 'testpass123',
            'password2': 'testpass123',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)
        self.assertEqual(str(form.errors['email'][0]), DISPOSABLE_EMAIL_ERROR_MESSAGE)

    def test_disposable_uppercase_rejected(self):
        form = self.form_class(data={
            'username': 'testuser',
            'first_name': 'Test',
            'last_name': 'User',
            'email': 'USER@MAILINATOR.COM',
            'password1': 'testpass123',
            'password2': 'testpass123',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)

    def test_disposable_subdomain_rejected(self):
        form = self.form_class(data={
            'username': 'testuser',
            'first_name': 'Test',
            'last_name': 'User',
            'email': 'user@sub.mailinator.com',
            'password1': 'testpass123',
            'password2': 'testpass123',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)

    def test_disposable_with_whitespace_rejected(self):
        form = self.form_class(data={
            'username': 'testuser',
            'first_name': 'Test',
            'last_name': 'User',
            'email': '  test@mailinator.com  ',
            'password1': 'testpass123',
            'password2': 'testpass123',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)

    def test_password_is_hashed_on_save_commit_true(self):
        """Test that password is properly hashed when saving with commit=True (Issue #16)."""
        from django.contrib.auth import authenticate
        form = self.form_class(data={
            'username': 'hashuser',
            'first_name': 'Hash',
            'last_name': 'User',
            'email': 'hashuser@example.com',
            'password1': 'Str0ng-Pass!234',
            'password2': 'Str0ng-Pass!234',
        })
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")
        user = form.save(commit=True)
        # Check password is hashed (not plain text)
        self.assertTrue(user.password.startswith('pbkdf2_sha256$'))
        self.assertNotEqual(user.password, 'Str0ng-Pass!234')
        # Verify user can authenticate with the password
        auth_user = authenticate(username='hashuser', password='Str0ng-Pass!234')
        self.assertIsNotNone(auth_user)
        self.assertEqual(auth_user.pk, user.pk)

    def test_password_is_hashed_on_save_commit_false(self):
        """Test that password is properly hashed when saving with commit=False (Issue #16)."""
        from django.contrib.auth import authenticate
        form = self.form_class(data={
            'username': 'hashuser2',
            'first_name': 'Hash',
            'last_name': 'User',
            'email': 'hashuser2@example.com',
            'password1': 'Str0ng-Pass!234',
            'password2': 'Str0ng-Pass!234',
        })
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")
        user = form.save(commit=False)
        # Check password is hashed even before manual save
        self.assertTrue(user.password.startswith('pbkdf2_sha256$'))
        self.assertNotEqual(user.password, 'Str0ng-Pass!234')
        # Manually save the user
        user.save()
        # Verify user can authenticate with the password
        auth_user = authenticate(username='hashuser2', password='Str0ng-Pass!234')
        self.assertIsNotNone(auth_user)
        self.assertEqual(auth_user.pk, user.pk)