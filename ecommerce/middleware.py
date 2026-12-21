"""
Custom middleware for Vercel deployments.

Vercel serves the same project from unpredictable deployment hostnames
(``business-website-<hash>-portfolio-0c02.vercel.app``) and several aliases.
This module:

* allows dynamic ``*.vercel.app`` hosts in ``ALLOWED_HOSTS``
* adds the current Vercel host to ``CSRF_TRUSTED_ORIGINS`` before CSRF checks
* provides :class:`DynamicCsrfViewMiddleware`, which evaluates
  ``CSRF_TRUSTED_ORIGINS`` on every request (instead of Django's per-process
  cached properties) and understands prefix wildcards such as
  ``https://business-website-*.vercel.app``.
"""
import re
from collections import defaultdict
from urllib.parse import urlsplit

from django.conf import settings
from django.middleware.csrf import CsrfViewMiddleware, RejectRequest
from django.utils.http import is_same_domain

# Matches any subdomain ending with .vercel.app (including multi-level hosts).
VERCEL_HOST_PATTERN = re.compile(r'^[\w-]+(\.[\w-]+)*\.vercel\.app$')


def _parse_origin(value):
    """Return a parsed origin (scheme + netloc) or ``None`` when invalid."""
    if not value:
        return None
    value = value.strip()
    if not value:
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if not parsed.scheme or not parsed.netloc:
        return None
    return parsed


def origin_matches_pattern(origin, pattern):
    """
    Check whether an origin matches a ``CSRF_TRUSTED_ORIGINS`` entry.

    Supports:
    * exact origins (``https://example.com``)
    * Django's leading subdomain wildcard (``https://*.example.com``)
    * prefix/suffix host wildcards used for Vercel previews, e.g.
      ``https://business-website-*.vercel.app`` where ``*`` matches a single
      host label segment (no dots).
    """
    parsed_origin = _parse_origin(origin)
    parsed_pattern = _parse_origin(pattern)
    if not parsed_origin or not parsed_pattern:
        return False
    if parsed_origin.scheme.lower() != parsed_pattern.scheme.lower():
        return False

    origin_host = parsed_origin.netloc.lower()
    pattern_host = parsed_pattern.netloc.lower()
    if '*' not in pattern_host:
        return origin_host == pattern_host

    # Standard Django wildcard: *.example.com
    if pattern_host.startswith('*.'):
        return is_same_domain(origin_host, pattern_host[1:])

    # General host glob, e.g. business-website-*.vercel.app
    regex = '^' + re.escape(pattern_host).replace(r'\*', r'[^.]+') + '$'
    return re.match(regex, origin_host) is not None


class VercelHostMiddleware:
    """
    Allow Vercel-generated hostnames and keep CSRF_TRUSTED_ORIGINS in sync.

    Runs before ``CsrfViewMiddleware`` so the current Vercel host is trusted
    when CSRF validation runs.
    """

    VERCEL_PATTERN = VERCEL_HOST_PATTERN

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _allow_host(host):
        host = (host or '').strip().lower().split(':')[0]
        if not host:
            return
        if host not in settings.ALLOWED_HOSTS:
            settings.ALLOWED_HOSTS.append(host)
        origin = f'https://{host}'
        if origin not in settings.CSRF_TRUSTED_ORIGINS:
            settings.CSRF_TRUSTED_ORIGINS.append(origin)

    def _allow_vercel_host(self, host):
        """Add Vercel host to ALLOWED_HOSTS and CSRF_TRUSTED_ORIGINS."""
        self._allow_host(host)

    @staticmethod
    def _raw_host(request):
        """Extract the host without triggering ALLOWED_HOSTS validation."""
        host = ''
        if settings.USE_X_FORWARDED_HOST:
            host = request.META.get('HTTP_X_FORWARDED_HOST', '')
        if not host:
            host = request.META.get('HTTP_HOST') or request.META.get('SERVER_NAME') or ''
        return host.split(',')[0].strip().split(':')[0].lower()

    def process_request(self, request):
        host = self._raw_host(request)
        if self.VERCEL_PATTERN.match(host):
            self._allow_vercel_host(host)

    def __call__(self, request):
        # Runs before the wrapped middleware (including CsrfViewMiddleware).
        self.process_request(request)
        return self.get_response(request)


class DynamicCsrfViewMiddleware(CsrfViewMiddleware):
    """
    ``CsrfViewMiddleware`` that reads ``CSRF_TRUSTED_ORIGINS`` per request.

    Django caches ``allowed_origins_exact``, ``allowed_origin_subdomains`` and
    ``csrf_trusted_origins_hosts`` with ``cached_property`` on the middleware
    instance. Middleware instances live for the whole process, so origins added
    dynamically by :class:`VercelHostMiddleware` (or changed per host) were
    ignored after the first request handled by that process. These regular
    properties avoid that stale cache and also add prefix-wildcard support.
    """

    @property
    def csrf_trusted_origins_hosts(self):
        hosts = []
        for origin in settings.CSRF_TRUSTED_ORIGINS:
            parsed = _parse_origin(origin)
            if parsed is not None:
                hosts.append(parsed.netloc.lstrip('*'))
        return hosts

    @property
    def allowed_origins_exact(self):
        return {
            origin.strip()
            for origin in settings.CSRF_TRUSTED_ORIGINS
            if origin and '*' not in origin
        }

    @property
    def allowed_origin_subdomains(self):
        subdomains = defaultdict(list)
        for origin in settings.CSRF_TRUSTED_ORIGINS:
            parsed = _parse_origin(origin)
            if parsed is not None and '*' in parsed.netloc:
                subdomains[parsed.scheme].append(parsed.netloc.lstrip('*'))
        return subdomains

    def _origin_verified(self, request):
        if super()._origin_verified(request):
            return True
        request_origin = request.META.get('HTTP_ORIGIN')
        return any(
            origin_matches_pattern(request_origin, origin)
            for origin in settings.CSRF_TRUSTED_ORIGINS
            if origin and '*' in origin
        )

    def _check_referer(self, request):
        try:
            return super()._check_referer(request)
        except RejectRequest:
            referer = request.META.get('HTTP_REFERER')
            parsed_referer = _parse_origin(referer)
            if parsed_referer and parsed_referer.scheme == 'https':
                origin = f'{parsed_referer.scheme}://{parsed_referer.netloc}'
                if any(
                    origin_matches_pattern(origin, pattern)
                    for pattern in settings.CSRF_TRUSTED_ORIGINS
                    if pattern and '*' in pattern
                ):
                    return
            raise
