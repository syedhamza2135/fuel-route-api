import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-key-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.humanize",
    "django.contrib.staticfiles",
    "rest_framework",
    "planner",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
]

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
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Routes and geocoding results are kept for a day, so asking for the same trip twice
# never calls the outside APIs twice.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "TIMEOUT": 60 * 60 * 24,
        "OPTIONS": {"MAX_ENTRIES": 1000},
    }
}

REST_FRAMEWORK = {
    # The API is public and has no users.
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "planner.errors.same_shape",
}

# OpenStreetMap's tile servers want to see which site is asking.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

STATIC_URL = "static/"
USE_TZ = True

# --- Trip planner -----------------------------------------------------------------

TANK_MILES = 500  # range on a full tank
MILES_PER_GALLON = 10
RESERVE_MILES = 50  # fuel in the tank at the start, and again at the finish
LEAST_TO_STOP_MILES = 10  # fuel left when pulling off, to reach the pump
LEAST_TO_BUY_MILES = 50  # nobody stops for half a gallon
STOP_COST = 5.0  # dollars a stop has to save before it is worth making
CORRIDOR_MILES = (5, 10)  # how far off the route to look, widened only if needed

FUEL_PRICES_CSV = BASE_DIR / "data" / "fuel-prices.csv"
US_PLACES_CSV = BASE_DIR / "data" / "us_places.csv"

# Free, no key. The second server is only asked if the first one does not answer.
OSRM_SERVERS = os.environ.get(
    "OSRM_SERVERS",
    "https://router.project-osrm.org,https://routing.openstreetmap.de/routed-car",
).split(",")
NOMINATIM_URL = os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org")
HTTP_TIMEOUT = 15  # seconds
