"""
Custom middleware to allow all vercel.app hosts in ALLOWED_HOSTS validation.
This is needed because Vercel generates unique deployment URLs that can't be predicted.
"""
import re
from django.http import HttpResponseBadRequest


class VercelHostMiddleware:
    """
    Middleware to allow all vercel.app hosts in ALLOWED_HOSTS validation.
    
    Django's ALLOWED_HOSTS doesn't support prefix wildcards like 'app-*.vercel.app'.
    This middleware checks if the host is a vercel.app subdomain and allows it
    before Django's CommonMiddleware validates the host.
    """
    
    VERCEL_PATTERN = re.compile(r'^[\w-]+\.vercel\.app$')
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        # Allow vercel.app hosts before Django's host validation
        host = request.get_host()
        if self.VERCEL_PATTERN.match(host):
            # Add to ALLOWED_HOSTS dynamically for this request
            from django.conf import settings
            if host not in settings.ALLOWED_HOSTS:
                settings.ALLOWED_HOSTS.append(host)
        
        response = self.get_response(request)
        return response