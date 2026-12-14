"""Settings of the live process: the normal ones (the same .env), with only the live app's internal API as URLs and no
middleware. Nothing here is for browsers: no sessions, CSRF or logins; the
views check the internal token themselves.

Used by the live ASGI app, which python manage.py run_live and the "live"
service in Docker Compose start.
"""

from .settings import *  # noqa: F401,F403

ROOT_URLCONF = "live.urls"
MIDDLEWARE = []
