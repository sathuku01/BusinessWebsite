"""
Tests for the social auth pipeline with disposable email blocking.
"""
from unittest.mock import patch, MagicMock
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model

User = get_user_model()


class PipelineTests(TestCase):
    """Tests for the custom social auth pipeline."""

    def setUp(self):
        self.backend = MagicMock()
        self.details = {
            'email': 'test@gmail.com',
            'username': 'testuser',
            'first_name': 'Test',
            'last_name': 'User',
        }
        self.response = {}

    @patch('ecommerce.pipeline.logger')
    def test_create_user_disposable_email_blocked(self, mock_logger):
        """Test that disposable emails are blocked."""
        from ecommerce.pipeline import create_user
        from ecommerce.validators import DISPOSABLE_EMAIL_ERROR_MESSAGE

        self.details['email'] = 'test@mailinator.com'
        
        with self.assertRaises(ValueError) as cm:
            create_user(self.backend, self.details, self.response)
        
        self.assertEqual(str(cm.exception), DISPOSABLE_EMAIL_ERROR_MESSAGE)
        mock_logger.warning.assert_called_once()
        self.assertIn('Blocked disposable email', mock_logger.warning.call_args[0][0])

    @patch('ecommerce.pipeline.logger')
    def test_create_user_disposable_email_uppercase_blocked(self, mock_logger):
        """Test that uppercase disposable emails are blocked."""
        from ecommerce.pipeline import create_user
        from ecommerce.validators import DISPOSABLE_EMAIL_ERROR_MESSAGE

        self.details['email'] = 'USER@MAILINATOR.COM'
        
        with self.assertRaises(ValueError) as cm:
            create_user(self.backend, self.details, self.response)
        
        self.assertEqual(str(cm.exception), DISPOSABLE_EMAIL_ERROR_MESSAGE)

    @patch('ecommerce.pipeline.logger')
    def test_create_user_disposable_subdomain_blocked(self, mock_logger):
        """Test that subdomain disposable emails are blocked."""
        from ecommerce.pipeline import create_user
        from ecommerce.validators import DISPOSABLE_EMAIL_ERROR_MESSAGE

        self.details['email'] = 'user@sub.mailinator.com'
        
        with self.assertRaises(ValueError) as cm:
            create_user(self.backend, self.details, self.response)
        
        self.assertEqual(str(cm.exception), DISPOSABLE_EMAIL_ERROR_MESSAGE)

    @patch('ecommerce.pipeline.logger')
    def test_create_user_no_email_returns_none(self, mock_logger):
        """Test that missing email returns None (lets pipeline handle it)."""
        from ecommerce.pipeline import create_user

        self.details['email'] = None
        
        result = create_user(self.backend, self.details, self.response)
        
        self.assertIsNone(result)
        mock_logger.warning.assert_called_once_with("Google OAuth: No email in details")

    @patch('ecommerce.pipeline.logger')
    def test_create_user_existing_user_returns_user(self, mock_logger):
        """Test that existing user is returned and email_verified is set."""
        from ecommerce.pipeline import create_user

        # Create existing user
        existing_user = User.objects.create_user(
            username='existing',
            email='test@gmail.com',
            password='testpass123',
            email_verified=False
        )
        
        result = create_user(self.backend, self.details, self.response)
        
        self.assertIsNotNone(result)
        self.assertEqual(result['is_new'], False)
        self.assertEqual(result['user'], existing_user)
        # Refresh and check email_verified was set to True
        existing_user.refresh_from_db()
        self.assertTrue(existing_user.email_verified)

    @patch('ecommerce.pipeline.logger')
    def test_create_user_existing_user_already_verified(self, mock_logger):
        """Test that already verified existing user works correctly."""
        from ecommerce.pipeline import create_user

        # Create existing user with email_verified=True
        existing_user = User.objects.create_user(
            username='existing',
            email='test@gmail.com',
            password='testpass123',
            email_verified=True
        )
        
        result = create_user(self.backend, self.details, self.response)
        
        self.assertIsNotNone(result)
        self.assertEqual(result['is_new'], False)
        self.assertEqual(result['user'], existing_user)
        mock_logger.info.assert_called_once()
        self.assertIn('Linking to existing user', mock_logger.info.call_args[0][0])

    @patch('ecommerce.pipeline.logger')
    def test_create_user_unregistered_email_raises_error(self, mock_logger):
        """Test that unregistered email raises error (intentional behavior)."""
        from ecommerce.pipeline import create_user

        self.details['email'] = 'unregistered@example.com'
        
        with self.assertRaises(ValueError) as cm:
            create_user(self.backend, self.details, self.response)
        
        self.assertEqual(str(cm.exception), "This email is not registered. Please register first.")
        mock_logger.warning.assert_called_once()
        self.assertIn('Email not registered', mock_logger.warning.call_args[0][0])


class PipelineIntegrationTests(TestCase):
    """Integration tests for pipeline with different disposable domains."""

    def setUp(self):
        self.backend = MagicMock()
        self.response = {}

    @patch('ecommerce.pipeline.logger')
    def test_various_disposable_domains_blocked(self, mock_logger):
        """Test that various known disposable domains are blocked."""
        from ecommerce.pipeline import create_user
        from ecommerce.validators import DISPOSABLE_EMAIL_ERROR_MESSAGE

        disposable_domains = [
            'mailinator.com',
            '10minutemail.com',
            'guerrillamail.com',
            'yopmail.com',
            'trashmail.com',
            'getnada.com',
            'maildrop.cc',
            'throwawaymail.com',
            'fakemail.com',
        ]

        for domain in disposable_domains:
            with self.subTest(domain=domain):
                self.details = {
                    'email': f'test@{domain}',
                    'username': 'testuser',
                    'first_name': 'Test',
                    'last_name': 'User',
                }
                
                with self.assertRaises(ValueError) as cm:
                    create_user(self.backend, self.details, self.response)
                
                self.assertEqual(str(cm.exception), DISPOSABLE_EMAIL_ERROR_MESSAGE)

    @patch('ecommerce.pipeline.logger')
    def test_legitimate_domains_allowed_for_existing_users(self, mock_logger):
        """Test that legitimate domains work for existing users (pipeline doesn't create new users)."""
        from ecommerce.pipeline import create_user

        legitimate_domains = [
            'gmail.com',
            'outlook.com',
            'yahoo.com',
            'company.org',
            'university.edu',
            'agency.gov',
            'business.co.uk',
        ]

        for domain in legitimate_domains:
            with self.subTest(domain=domain):
                # Create an existing user for each domain
                email = f'test@{domain}'
                existing_user = User.objects.create_user(
                    username=f'testuser_{domain.replace(".", "_")}',
                    email=email,
                    password='testpass123',
                    email_verified=False
                )
                
                self.details = {
                    'email': email,
                    'username': 'testuser',
                    'first_name': 'Test',
                    'last_name': 'User',
                }
                
                result = create_user(self.backend, self.details, self.response)
                
                self.assertIsNotNone(result)
                self.assertEqual(result['is_new'], False)
                self.assertEqual(result['user'], existing_user)
                existing_user.refresh_from_db()
                self.assertTrue(existing_user.email_verified)