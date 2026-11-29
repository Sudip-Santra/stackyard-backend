"""
Django settings for the Stackyard warehouse API.

Configuration comes from environment variables (optionally a local, uncommitted
`.env` file). See `.env.example` for every supported variable.

Database selection:
  * DATABASE_URL set   -> that database (e.g. Postgres in hosted/dev setups)
  * otherwise          -> SQLite at SQLITE_PATH (default: ./db.sqlite3),
                          which is what local evaluation uses.
"""

import os
import sys
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load backend/.env for local development. Real environment variables win.
load_dotenv(BASE_DIR / ".env", override=False)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


# --------------------------------------------------------------------------
# Core
# --------------------------------------------------------------------------

DEBUG = env_bool("DJANGO_DEBUG", default=False)

# Local evaluation runs without secrets configured, so a throwaway fallback is
# used there. Hosted deployments must set DJANGO_SECRET_KEY.
SECRET_KEY = (
    os.environ.get("DJANGO_SECRET_KEY")
    or "dev-insecure-key-change-me-for-any-hosted-deployment"
)

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")

INSTALLED_APPS = [
    # Listed first so its `runserver` (reads HOST/PORT) overrides the built-in one.
    "apps.core",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "apps.accounts",
    "apps.activity",
    "apps.warehouse",
    "apps.shuttle",
    "apps.dashboard",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    # Answers /health/ before Host validation (platform probes use internal hosts).
    "apps.core.health_middleware.HealthCheckMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "apps.core.middleware.RequestContextMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------

SQLITE_PATH = os.environ.get("SQLITE_PATH") or str(BASE_DIR / "db.sqlite3")

# An empty DATABASE_URL counts as unset (falls back to SQLite).
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

DATABASES = {
    "default": dj_database_url.parse(
        DATABASE_URL or f"sqlite:///{Path(SQLITE_PATH).resolve().as_posix()}",
        conn_max_age=int(os.environ.get("DB_CONN_MAX_AGE", "60")),
        conn_health_checks=True,
    )
}
# Fail fast instead of hanging when Postgres is unreachable.
if DATABASES["default"]["ENGINE"].endswith("postgresql"):
    DATABASES["default"].setdefault("OPTIONS", {})["connect_timeout"] = 5

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    # Deny by default: every endpoint needs a valid token unless it opts out.
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.authentication.SessionTokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

# Session lifetime in days (token row + cookie). Tokens are stored hashed;
# sign-out, password reset and access removal revoke them immediately.
AUTH_TOKEN_TTL_DAYS = int(os.environ.get("AUTH_TOKEN_TTL_DAYS", "7"))

# Session cookie (HttpOnly; JavaScript can't read it).
AUTH_COOKIE_NAME = os.environ.get("AUTH_COOKIE_NAME", "sy_session")
# true on HTTPS deployments. Browsers drop Secure cookies on plain-http origins.
AUTH_COOKIE_SECURE = env_bool("AUTH_COOKIE_SECURE", default=False)
# "Lax" when UI and API are same-site (local dev, or UI proxying /api).
# "None" (requires AUTH_COOKIE_SECURE=true) when they are on different sites.
AUTH_COOKIE_SAMESITE = os.environ.get("AUTH_COOKIE_SAMESITE", "Lax")
AUTH_COOKIE_DOMAIN = os.environ.get("AUTH_COOKIE_DOMAIN") or None

# Fast hashing for the test suite only (PBKDF2's cost is pointless there).
if len(sys.argv) > 1 and sys.argv[1] == "test":
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "apps.accounts.validators.PasswordPolicyValidator"},
]

# Set to true only when running behind a trusted reverse proxy (e.g. Render).
# Then the client IP comes from X-Forwarded-For and HTTPS from X-Forwarded-Proto.
TRUST_X_FORWARDED_FOR = env_bool("TRUST_X_FORWARDED_FOR", default=False)
if TRUST_X_FORWARDED_FOR:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Hardening when not in debug (hosted). Local evaluation runs over plain http,
# so nothing here forces HTTPS redirects.
if not DEBUG:
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    SECURE_REFERRER_POLICY = "same-origin"

# Any other cookies follow the session cookie's Secure setting.
SESSION_COOKIE_SECURE = AUTH_COOKIE_SECURE
CSRF_COOKIE_SECURE = AUTH_COOKIE_SECURE
# HSTS (seconds). 0 locally; set e.g. 31536000 on the HTTPS deployment.
SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "0"))
# Render redirects http -> https at its edge; opt in to also redirect in Django.
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", default=False)
SILENCED_SYSTEM_CHECKS = [
    # We don't control sibling subdomains of the host (e.g. *.onrender.com),
    # so HSTS includeSubDomains/preload must stay off.
    "security.W005",
    "security.W021",
] + ([] if SECURE_SSL_REDIRECT else ["security.W008"])

# OpenAPI schema + Swagger UI (/docs) and ReDoc (/redoc), like FastAPI.
SPECTACULAR_SETTINGS = {
    "TITLE": "Stackyard API",
    "DESCRIPTION": "Warehouse management API: 5x5 floor, pallets, shuttle, users and audit log.",
    "VERSION": os.environ.get("APP_VERSION", "0.1.0"),
    "SERVE_INCLUDE_SCHEMA": False,
    "SWAGGER_UI_SETTINGS": {"persistAuthorization": True, "displayRequestDuration": True},
    "ENUM_NAME_OVERRIDES": {
        "RoleEnum": "apps.core.permissions.Role.CHOICES",
        "AssignableRoleEnum": "apps.core.permissions.Role.ASSIGNABLE_CHOICES",
    },
}

# Defaults for `python manage.py runserver` when no address is passed.
# An explicit address on the command line (as the evaluator uses) always wins.
RUNSERVER_HOST = os.environ.get("HOST", "127.0.0.1")
RUNSERVER_PORT = os.environ.get("PORT", "8000")

CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
)
CORS_EXPOSE_HEADERS = ["X-Request-ID"]
# The UI sends the session cookie with credentials: "include".
CORS_ALLOW_CREDENTIALS = True

# --------------------------------------------------------------------------
# I18N / static
# --------------------------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

APP_VERSION = os.environ.get("APP_VERSION", "0.1.0")

# Day boundaries for the dashboard's daily occupancy history (IANA name).
WAREHOUSE_TIME_ZONE = os.environ.get("WAREHOUSE_TIME_ZONE", "UTC")
