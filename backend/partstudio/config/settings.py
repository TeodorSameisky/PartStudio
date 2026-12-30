"""Django settings. Everything that differs between installations comes from config.env."""

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from partstudio.config.env import load
from partstudio.config.logs import logging_settings

env = load()

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent

DEBUG = env.debug
SECRET_KEY = env.text("secret_key")
BASE_URL = env.base_url
COMMIT = env.source_commit  # that runs here, or empty if nobody says so
HTTPS = env.https
ALLOWED_HOSTS = [env.host]
CSRF_TRUSTED_ORIGINS = ["{0.scheme}://{0.netloc}".format(urlsplit(BASE_URL))]

INSTALLED_APPS = [
    # Platform
    "partstudio.platform.audit",
    "partstudio.platform.files",
    "partstudio.platform.identity",
    "partstudio.platform.reviews",
    "partstudio.platform.connections",
    "partstudio.platform.jobs",
    # Domain
    "partstudio.domain.manufacturers",
    "partstudio.domain.parts",
    "partstudio.domain.cad",
    "partstudio.domain.products",
    "partstudio.domain.pricing",
    # Ways in
    "partstudio.interfaces.web",
    "partstudio.interfaces.api",
    "partstudio.interfaces.first_version",
    "partstudio.interfaces.example",
    # Third party
    "oauth2_provider",
    "procrastinate.contrib.django",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.openid_connect",
    "allauth.mfa",
]

MIDDLEWARE = [
    # First, so that container health checks need neither HTTPS nor a host name.
    "partstudio.interfaces.web.health.HealthMiddleware",
    "partstudio.interfaces.web.middleware.RequestLogMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "partstudio.interfaces.web.middleware.ContentSecurityPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every page needs a signed-in user unless it opts out. The API answers for itself.
    "partstudio.interfaces.web.middleware.SignInRequiredMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]

ROOT_URLCONF = "partstudio.config.urls"
WSGI_APPLICATION = "partstudio.config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "partstudio.interfaces.web.context.sign_in",
            ],
        },
    },
]

DATABASES = {
    "default": dj_database_url.parse(
        env.text("database_url"),
        # The server for development makes a new thread for every connection of a browser. If
        # their connections to the database stayed open, it would soon refuse new ones.
        conn_max_age=0 if DEBUG else 60,
        conn_health_checks=True,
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
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365 if HTTPS else 0
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_SECURE = HTTPS
SESSION_COOKIE_AGE = 60 * 60 * 12
CSRF_COOKIE_SECURE = HTTPS
X_FRAME_OPTIONS = "DENY"
# Files wait in a temporary file, never in memory. The limits per kind of file are in the rules.
FILE_UPLOAD_HANDLERS = ["django.core.files.uploadhandler.TemporaryFileUploadHandler"]
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = 500  # a library with a 3D model for each footprint

# --- Sign-in --------------------------------------------------------------

AUTH_USER_MODEL = "identity.User"
AUTHENTICATION_BACKENDS = ["allauth.account.auth_backends.AuthenticationBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 14},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "/"
ACCOUNT_LOGOUT_REDIRECT_URL = "account_login"

ACCOUNT_ADAPTER = "partstudio.platform.identity.sign_in.AccountAdapter"
SOCIALACCOUNT_ADAPTER = "partstudio.platform.identity.sign_in.SocialAccountAdapter"
ACCOUNT_LOGIN_METHODS = {"username"}
ACCOUNT_SIGNUP_FIELDS = ["username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_SESSION_REMEMBER = False
# Two people may carry the same address. Accounts are never matched by email.
ACCOUNT_UNIQUE_EMAIL = False
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False
SOCIALACCOUNT_STORE_TOKENS = False
# The password of the emergency administrator can be protected with security keys. Together they
# are two factors, so the key does not have to ask for a PIN as well.
MFA_ADAPTER = "partstudio.platform.identity.security_keys.Adapter"
MFA_FORMS = {"authenticate_webauthn": "partstudio.platform.identity.security_keys.SignInForm"}
MFA_SUPPORTED_TYPES = ["webauthn"]
MFA_WEBAUTHN_USER_VERIFICATION = "discouraged"
# Proxies in front of the application, needed for rate limits per address.
ALLAUTH_TRUSTED_PROXY_COUNT = env.trusted_proxy_count

OIDC_ENABLED = bool(env.oidc_issuer_url)
OIDC_PROVIDER_ID = env.oidc_provider_id
OIDC_PROVIDER_NAME = env.oidc_provider_name
OIDC_GROUPS_CLAIM = env.oidc_groups_claim
SOCIALACCOUNT_PROVIDERS: dict[str, Any] = {}
if OIDC_ENABLED:
    SOCIALACCOUNT_PROVIDERS["openid_connect"] = {
        "OAUTH_PKCE_ENABLED": True,
        "APPS": [
            {
                "provider_id": OIDC_PROVIDER_ID,
                "name": OIDC_PROVIDER_NAME,
                "client_id": env.oidc_client_id,
                "secret": env.text("oidc_client_secret"),
                "settings": {"server_url": env.oidc_issuer_url},
            }
        ],
    }

# --- Programs that sign in ------------------------------------------------

# Users can then connect an AI client to read data they may see themselves.
MCP_ENABLED = env.mcp_enabled
MCP_URL = f"{BASE_URL}/mcp"
MCP_SCOPE = "partstudio"
# A client pauses if its user has not signed in to PartStudio for this many days. Only a
# sign-in shows that the provider still accepts the user, and brings the current groups.
MCP_SIGN_IN_DAYS = env.mcp_sign_in_days
# KiCad signs in too, for the page of PartStudio that its panel “Remote Symbols” shows.
KICAD_CLIENT = "kicad"
KICAD_URL = f"{BASE_URL}/kicad"
KICAD_SCOPE = "library"
OAUTH2_PROVIDER_APPLICATION_MODEL = "oauth2_provider.Application"  # migrations need it
OAUTH2_PROVIDER = {
    "OAUTH2_VALIDATOR_CLASS": "partstudio.platform.connections.tokens.Validator",
    "SCOPES": {
        MCP_SCOPE: "Use PartStudio within the chosen privileges",
        KICAD_SCOPE: "Read the library",
    },
    "SCOPES_BACKEND_CLASS": "partstudio.platform.connections.tokens.Scopes",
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
    # AI clients introduce themselves by the address of a public description, or by registering.
    "CIMD_ENABLED": MCP_ENABLED,
    "DCR_ENABLED": MCP_ENABLED,
    "DCR_REGISTRATION_PERMISSION_CLASSES": ["partstudio.interfaces.web.oauth.LimitedRegistration"],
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
# Plain http is only accepted for apps on the user's computer: interfaces.web.oauth checks it.
SILENCED_SYSTEM_CHECKS = ["oauth2_provider.W008"]

# --- Approval -------------------------------------------------------------

# Lets people approve their own work. Only for very small teams.
ALLOW_SELF_APPROVAL = env.allow_self_approval

# --- KiCad ----------------------------------------------------------------

# The oldest version that is still in use. Files of a newer one are refused.
KICAD_VERSION = env.kicad_version
# KiCad gets no more data if its user has not signed in to PartStudio for this many days.
KICAD_SIGN_IN_DAYS = env.kicad_sign_in_days
# Rules of the KiCad Library Convention that nobody has to follow here.
KLC_EXCEPT = frozenset(env.klc_except.split())
# The approved library is copied into this repository. Empty: no copy.
KICAD_GIT_URL = env.kicad_git_url
KICAD_GIT_BRANCH = env.kicad_git_branch
KICAD_GIT_USER = env.kicad_git_user
KICAD_GIT_TOKEN = env.kicad_git_token.get_secret_value()

# --- Costs and distributor prices ------------------------------------------

COST_CURRENCY = env.cost_currency
EXCHANGE_RATES_URL = env.exchange_rates_url  # empty: never ask for rates
PRICE_COUNTRY = env.price_country.upper()
# A provider can be used once its keys are set.
DIGIKEY_CLIENT_ID = env.digikey_client_id
DIGIKEY_CLIENT_SECRET = env.text("digikey_client_secret")
MOUSER_API_KEY = env.text("mouser_api_key")
FARNELL_API_KEY = env.text("farnell_api_key")
NEXAR_CLIENT_ID = env.nexar_client_id
NEXAR_CLIENT_SECRET = env.text("nexar_client_secret")

# --- Files ----------------------------------------------------------------

BLOBS: dict[str, dict[str, Any]] = {
    "s3": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "endpoint_url": env.s3_endpoint_url,
            "bucket_name": env.s3_bucket,
            "access_key": env.s3_access_key,
            "secret_key": env.text("s3_secret_key"),
            "region_name": env.s3_region,
            "addressing_style": "path",
            "signature_version": "s3v4",
            "file_overwrite": True,
            # Larger downloads wait in a temporary file instead of in memory.
            "max_memory_size": 2 * 1024 * 1024,
        },
    },
    "azure": {
        "BACKEND": "storages.backends.azure_storage.AzureStorage",
        "OPTIONS": {
            "connection_string": env.text("azure_connection_string"),
            "azure_container": env.azure_container,
            "overwrite_files": True,
        },
    },
    "folder": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": env.storage_folder or PROJECT_DIR / ".data" / "blobs",
            "allow_overwrite": True,
        },
    },
}
STORAGES = {
    "blobs": BLOBS[env.storage_backend],
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if DEBUG
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

# The built app. Vite already puts a checksum into the names of its files.
FRONTEND_DIR = PROJECT_DIR / "frontend" / "dist"
STATIC_URL = "static/"
STATIC_ROOT = BACKEND_DIR / "staticfiles"
STATICFILES_DIRS = [("app", FRONTEND_DIR)] if FRONTEND_DIR.is_dir() else []
# Files with a checksum in their name never change, so browsers keep them for good.
WHITENOISE_IMMUTABLE_FILE_TEST = r"^/static/app/assets/|\.[0-9a-f]{12}\."

# --- Jobs -----------------------------------------------------------------

# How the last run of each job went is kept in JobResult, so the queue can forget it.
PROCRASTINATE_WORKER_DEFAULTS = {"delete_jobs": "always"}

# --- Other ----------------------------------------------------------------

LANGUAGE_CODE = "en"
TIME_ZONE = env.time_zone  # for shown times; the database keeps UTC
USE_TZ = True

LOGGING = logging_settings(env.log_format, env.log_level)
