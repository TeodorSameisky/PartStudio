"""All deployment settings come from environment variables. See .env.example."""

from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from config import env

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = env.flag("DEBUG")
SECRET_KEY = env.text("SECRET_KEY")

# The public address, e.g. https://partstudio.example.com
BASE_URL = env.text("BASE_URL").rstrip("/")
_base = urlsplit(BASE_URL)
if not _base.hostname or _base.scheme not in ("http", "https"):
    raise ImproperlyConfigured("BASE_URL must look like https://partstudio.example.com")
HTTPS = _base.scheme == "https"
if not HTTPS and not DEBUG:
    raise ImproperlyConfigured("BASE_URL must use https unless DEBUG is on.")

ALLOWED_HOSTS = [_base.hostname]
CSRF_TRUSTED_ORIGINS = [f"{_base.scheme}://{_base.netloc}"]

INSTALLED_APPS = [
    "audit",
    "accounts",
    "files",
    "parts",
    "sources",
    "prices",
    "products",
    "reviews",
    "costs",
    "connections",
    "oauth2_provider",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.openid_connect",
]

MIDDLEWARE = [
    # First, so that container health checks need neither HTTPS nor a host name.
    "config.health.HealthMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every page needs a signed-in user unless it opts out.
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "builtins": ["accounts.templatetags.people"],
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.context.sign_in",
                "reviews.context.reviews",
                "connections.context.mcp",
            ],
        },
    },
]

DATABASES = {
    "default": dj_database_url.parse(
        env.text("DATABASE_URL"), conn_max_age=60, conn_health_checks=True
    )
}
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("DATABASE_URL must point to PostgreSQL.")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# In the database, so sign-in rate limits hold across all server processes.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

# --- Security -------------------------------------------------------------

# The reverse proxy (Traefik in Coolify) ends HTTPS and sets this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = HTTPS
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30 if HTTPS else 0
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS
SESSION_COOKIE_AGE = 60 * 60 * 12
X_FRAME_OPTIONS = "DENY"

# --- Sign-in --------------------------------------------------------------

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["allauth.account.auth_backends.AuthenticationBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 14},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "home"
ACCOUNT_LOGOUT_REDIRECT_URL = "account_login"

ACCOUNT_ADAPTER = "accounts.adapters.AccountAdapter"
SOCIALACCOUNT_ADAPTER = "accounts.adapters.SocialAccountAdapter"
ACCOUNT_LOGIN_METHODS = {"username"}
ACCOUNT_SIGNUP_FIELDS = ["username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_SESSION_REMEMBER = False
# Two people may carry the same address. Accounts are never matched by email.
ACCOUNT_UNIQUE_EMAIL = False
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False
SOCIALACCOUNT_STORE_TOKENS = False
# Proxies in front of the application, needed for per-address rate limits.
ALLAUTH_TRUSTED_PROXY_COUNT = int(env.text("TRUSTED_PROXY_COUNT", "0"))

OIDC_ENABLED = bool(env.text("OIDC_ISSUER_URL", ""))
OIDC_GROUPS_CLAIM = env.text("OIDC_GROUPS_CLAIM", "groups")
if OIDC_ENABLED:
    # Part of the stored identity and of the callback address. Use a new ID
    # when changing to another provider.
    OIDC_PROVIDER_ID = env.text("OIDC_PROVIDER_ID", "authentik")
    OIDC_PROVIDER_NAME = env.text("OIDC_PROVIDER_NAME", "Authentik")
    _issuer = env.text("OIDC_ISSUER_URL").rstrip("/")
    if not _issuer.startswith("https://") and not DEBUG:
        raise ImproperlyConfigured("OIDC_ISSUER_URL must use https.")
    SOCIALACCOUNT_PROVIDERS = {
        "openid_connect": {
            "OAUTH_PKCE_ENABLED": True,
            "APPS": [
                {
                    "provider_id": OIDC_PROVIDER_ID,
                    "name": OIDC_PROVIDER_NAME,
                    "client_id": env.text("OIDC_CLIENT_ID"),
                    "secret": env.text("OIDC_CLIENT_SECRET"),
                    "settings": {"server_url": _issuer},
                }
            ],
        }
    }

# --- AI clients (MCP) -----------------------------------------------------

# Users can then connect an AI client to read data they may see themselves.
MCP_ENABLED = env.flag("MCP_ENABLED")
MCP_URL = f"{BASE_URL}/mcp"
MCP_SCOPE = "partstudio"
# A client pauses if its user has not signed in to PartStudio for this many days. Only a
# sign-in shows that the provider still accepts the user, and brings the current groups.
MCP_SIGN_IN_DAYS = env.number("MCP_SIGN_IN_DAYS", 7)
OAUTH2_PROVIDER_APPLICATION_MODEL = "oauth2_provider.Application"  # migrations need it
OAUTH2_PROVIDER = {
    "OAUTH2_VALIDATOR_CLASS": "connections.access.Validator",
    "SCOPES": {MCP_SCOPE: "Read PartStudio data within the chosen privileges"},
    "DEFAULT_SCOPES": [MCP_SCOPE],
    "OIDC_ISS_ENDPOINT": BASE_URL,
    "ACCESS_TOKEN_EXPIRE_SECONDS": 60 * 60,
    "REFRESH_TOKEN_EXPIRE_SECONDS": 60 * 60 * 24 * 30,
    "REFRESH_TOKEN_REUSE_PROTECTION": True,
    "OAUTH2_RESPONSE_TYPES_SUPPORTED": ["code"],
    "OAUTH2_GRANT_TYPES_SUPPORTED": ["authorization_code", "refresh_token"],
    "OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED": [
        "none",
        "client_secret_basic",
        "client_secret_post",
    ],
    # Clients introduce themselves by the address of a public description, or by registering.
    "CIMD_ENABLED": True,
    "DCR_ENABLED": True,
    "DCR_REGISTRATION_PERMISSION_CLASSES": ["connections.oauth.LimitedRegistration"],
    "ALLOW_LOCALHOST_LOOPBACK": True,  # apps on the user's computer use any free port
    # The strict rules of RFC 9700, which become the default in the next major version.
    "COMPLIANT_BCP_RFC9700_IMPLICIT_GRANT": True,
    "COMPLIANT_BCP_RFC9700_PASSWORD_GRANT": True,
    "COMPLIANT_BCP_RFC9700_PKCE_METHOD": True,
    "COMPLIANT_BCP_RFC9700_PKCE_REQUIRED": True,
    "COMPLIANT_BCP_RFC9700_ACCESS_TOKEN_TRANSPORT": True,
    "COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": True,
    "COMPLIANT_BCP_RFC9700_TOKEN_STORAGE": True,
    "COMPLIANT_BCP_RFC9700_REFRESH_TOKEN": True,
    "COMPLIANT_BCP_RFC9700_REDIRECT_URI_MATCHING": True,
}

# Plain http is only accepted for apps on the user's computer: connections.oauth checks it.
SILENCED_SYSTEM_CHECKS = ["oauth2_provider.W008"]

# --- Approval -------------------------------------------------------------

# Lets people approve their own work. Only for very small teams.
ALLOW_SELF_APPROVAL = env.flag("ALLOW_SELF_APPROVAL")

# --- Costs ----------------------------------------------------------------

# BOM costs are shown in this currency.
COST_CURRENCY = env.text("COST_CURRENCY", "EUR")

# The public Frankfurter service or your own copy of it. "off" never asks for rates.
EXCHANGE_RATES_URL = env.text("EXCHANGE_RATES_URL", "https://api.frankfurter.dev")
if EXCHANGE_RATES_URL == "off":
    EXCHANGE_RATES_URL = ""

# --- Distributor prices ---------------------------------------------------

# Two letters: the country whose shops and prices are asked for.
PRICE_COUNTRY = env.text("PRICE_COUNTRY", "DE").upper()

# A provider can be used once its keys are set.
DIGIKEY_CLIENT_ID = env.text("DIGIKEY_CLIENT_ID", "")
DIGIKEY_CLIENT_SECRET = env.text("DIGIKEY_CLIENT_SECRET", "")
MOUSER_API_KEY = env.text("MOUSER_API_KEY", "")
FARNELL_API_KEY = env.text("FARNELL_API_KEY", "")
NEXAR_CLIENT_ID = env.text("NEXAR_CLIENT_ID", "")
NEXAR_CLIENT_SECRET = env.text("NEXAR_CLIENT_SECRET", "")

# --- Files ----------------------------------------------------------------

STORAGE_BACKEND = env.text("STORAGE_BACKEND", "s3")
if STORAGE_BACKEND == "s3":
    _blobs = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "endpoint_url": env.text("S3_ENDPOINT_URL"),
            "bucket_name": env.text("S3_BUCKET"),
            "access_key": env.text("S3_ACCESS_KEY"),
            "secret_key": env.text("S3_SECRET_KEY"),
            "region_name": env.text("S3_REGION", "us-east-1"),
            "addressing_style": "path",
            "signature_version": "s3v4",
            "file_overwrite": True,
            # Larger downloads wait in a temporary file. The default keeps all of it in memory.
            "max_memory_size": 2 * 1024 * 1024,
        },
    }
elif STORAGE_BACKEND == "azure":
    _blobs = {
        "BACKEND": "storages.backends.azure_storage.AzureStorage",
        "OPTIONS": {
            "connection_string": env.text("AZURE_CONNECTION_STRING"),
            "azure_container": env.text("AZURE_CONTAINER"),
            "overwrite_files": True,
        },
    }
elif STORAGE_BACKEND == "folder" and DEBUG:
    _blobs = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": BASE_DIR / ".data" / "blobs", "allow_overwrite": True},
    }
else:
    raise ImproperlyConfigured("STORAGE_BACKEND must be s3 or azure (or folder with DEBUG).")

STORAGES = {
    "blobs": _blobs,
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if DEBUG
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

LANGUAGE_CODE = "en"
TIME_ZONE = env.text("TIME_ZONE", "UTC")  # for shown times; the database keeps UTC
USE_TZ = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"line": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "line"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    # The Azure library otherwise logs every request.
    "loggers": {"azure": {"level": "WARNING"}},
}
