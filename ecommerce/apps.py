from django.apps import AppConfig

class EcommerceConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'ecommerce'

    def ready(self):
        import ecommerce.signals
        # Configure Cloudinary here (after env is loaded) to avoid import-time side effects
        import cloudinary
        cloudinary.config(secure=True)