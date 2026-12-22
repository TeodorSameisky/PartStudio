import os

os.environ.update(
    BASE_URL="http://testserver",
    DEBUG="true",
    SECRET_KEY="only-for-tests-only-for-tests-only-for-tests",
    STORAGE_BACKEND="folder",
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
os.environ.setdefault("DATABASE_URL", "postgres://postgres:test@localhost:55432/postgres")

from config.settings import *  # noqa: E402, F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
