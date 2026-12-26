"""The settings for tests, mypy and import-linter. They need nothing but PostgreSQL."""

import os
from pathlib import Path

os.environ.update(
    BASE_URL="http://testserver",
    DEBUG="true",
    SECRET_KEY="only-for-tests-only-for-tests-only-for-tests",
    STORAGE_BACKEND="folder",
    LOG_FORMAT="text",
    OIDC_ISSUER_URL="",
    MCP_ENABLED="true",
    EXCHANGE_RATES_URL="off",
    DIGIKEY_CLIENT_ID="",
    DIGIKEY_CLIENT_SECRET="",
    MOUSER_API_KEY="",
    FARNELL_API_KEY="",
    NEXAR_CLIENT_ID="",
    NEXAR_CLIENT_SECRET="",
)
os.environ.setdefault("DATABASE_URL", "postgres://postgres:test@127.0.0.1:55432/postgres")

from partstudio.config.settings import *  # noqa: F403

# Never the files of the development server. Every test also gets a folder of its own.
STORAGES["blobs"]["OPTIONS"]["location"] = "does-not-exist"  # noqa: F405
# The same whether the app was built or not. A test that opens its pages brings its own.
FRONTEND_DIR = Path("does-not-exist")
STATICFILES_DIRS = []
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
