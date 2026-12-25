import os
import secrets
from pathlib import Path

from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

ON_VERCEL = bool(os.environ.get("VERCEL"))
BUILDING = bool(os.environ.get("CI"))  # Vercel sets this while it builds, not while it runs

DEBUG = os.environ.get("DJANGO_DEBUG") == "1"
# Nothing here is signed or logged in, so a key that changes with every restart does no harm.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or secrets.token_urlsafe(50)
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",")
if ON_VERCEL:
    ALLOWED_HOSTS.append(".vercel.app")  # only names of this project ever get here

INSTALLED_APPS = [
    "django.contrib.humanize",
    "django.contrib.staticfiles",
    "rest_framework",
    "planner",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
    "config.middleware.open_api",
]
if ON_VERCEL:  # its CDN serves the static files and compresses everything
    MIDDLEWARE.remove("whitenoise.middleware.WhiteNoiseMiddleware")
    MIDDLEWARE.remove("django.middleware.gzip.GZipMiddleware")

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
if ON_VERCEL and not BUILDING:
    # The build fills the database. After that the disk is read-only and the file never changes.
    DATABASES["default"] |= {
        "NAME": f"file:{(BASE_DIR / 'db.sqlite3').as_posix()}?mode=ro&immutable=1",
        "OPTIONS": {"uri": True},
    }

# Routes and address lookups are kept for a day, so the same trip never asks twice.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "TIMEOUT": 60 * 60 * 24,
        "OPTIONS": {"MAX_ENTRIES": 1000},
    }
}

STATIC_URL = "/static/"
WHITENOISE_USE_FINDERS = True  # so that nobody has to run collectstatic first
if ON_VERCEL:
    STATIC_ROOT = BASE_DIR / "staticfiles"
    # Names with a hash in them, so that browsers can keep the files for good. Vercel looks for
    # this exact class, and only then puts the list of names next to the code. Not a subclass.
    STORAGES = {
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"}
    }

REST_FRAMEWORK = {
    # The API is public and has no users.
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "planner.api.problems.as_problem_json",
    "URL_FORMAT_OVERRIDE": None,
    # For each caller. The limits that protect the free servers are in planner/clients.py.
    "DEFAULT_THROTTLE_RATES": {"trips": "60/min", "places": "300/min"},
    "NUM_PROXIES": 1 if ON_VERCEL else 0,  # whose word to take for the caller's address
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Fuel route API",
    "DESCRIPTION": "The cheapest places to buy fuel on a drive across the lower 48 states.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "OAS_VERSION": "3.1.0",  # the first that is plain JSON Schema, so tests can check answers
    # Keep the order of urls.py and the serializers, which have the trip and its start first.
    "SORT_OPERATIONS": False,
    "SORT_OPERATION_PARAMETERS": False,
}

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if ON_VERCEL else None
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"  # map tile servers want to see it
SECURE_CSP: dict[str, list[str]] = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, "https://unpkg.com"],
    "style-src": [CSP.SELF, "https://unpkg.com"],
    "style-src-attr": [CSP.UNSAFE_INLINE],  # the chart places things with style="left: 12%"
    "img-src": [CSP.SELF, "data:", "blob:"],
    "connect-src": [CSP.SELF, "https://tiles.openfreemap.org"],
    "worker-src": ["blob:"],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}

# Vercel's CDN keeps an answer for a day, and may send the old one for a week while it gets a new
# one. A new deployment starts over.
CDN_CACHE = "public, max-age=0, s-maxage=86400, stale-while-revalidate=604800"

USE_TZ = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"planner": {"handlers": ["console"], "level": "INFO"}},
}

# --- The truck and the trip -------------------------------------------------------------------

TANK_MILES = 500  # on a full tank
MILES_PER_GALLON = 10
RESERVE_MILES = 25  # never pull off with less than this
START_GALLONS = 25  # half a tank, and the same again at the finish
# Dollars an extra stop has to save before it is worth making. About 20 minutes of a driver's
# time: the median pay is $28.19 an hour, says the US Bureau of Labor Statistics for 2025.
STOP_COST = 10.0
MAX_DETOUR_MILES = 5  # how far off the route a station can be

# --- Services that are free and need no key ---------------------------------------------------

OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"
PHOTON_URL = "https://photon.komoot.io/api"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "fuel-route-api/1.0 (coding exercise)"
