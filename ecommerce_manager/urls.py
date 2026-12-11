"""
URL configuration for ecommerce_manager project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect
from django.urls import reverse
from django.conf import settings
from django.conf.urls.static import static

from ecommerce.views import custom_complete

urlpatterns = [
    path('admin/', admin.site.urls),
    # API endpoints under /api/
    path('api/', include('ecommerce.api_urls')),
    # Template endpoints at root
    path('', include('ecommerce.urls')),
    # Custom OAuth complete view to handle unregistered emails
    path('auth/complete/<str:backend>/', custom_complete, name='social_complete'),
    path('auth/', include('social_django.urls', namespace='social')),  # Google OAuth
    path('', lambda request: redirect(reverse('product_list'))),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)



