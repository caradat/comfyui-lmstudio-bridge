# Core configuration constants for LM Studio Bridge

import os

# Default server settings
DEFAULT_HOST = "localhost"
DEFAULT_PORT = 1234

# API endpoints
LMSTUDIO_API_CHAT_ENDPOINT = "/api/v1/chat"
MODELS_ENDPOINT = "/api/v1/models"
MODELS_LOAD_ENDPOINT = "/api/v1/models/load"
MODELS_UNLOAD_ENDPOINT = "/api/v1/models/unload"

# Cache settings
CACHE_TTL_SECONDS = 60
CONNECT_TIMEOUT_SECONDS = 5
MODELS_RESPONSE_LIMIT_BYTES = 16 * 1024 * 1024
CHAT_RESPONSE_LIMIT_BYTES = 64 * 1024 * 1024
ERROR_RESPONSE_LIMIT_BYTES = 64 * 1024
SSE_LINE_LIMIT_CHARS = 1024 * 1024
SSE_EVENT_DATA_LIMIT_CHARS = 64 * 1024 * 1024

# Image processing defaults
DEFAULT_MAX_IMAGE_DIMENSION = 2048


def resolve_api_token(explicit_token="", *, use_env_fallback=True) -> str:
    """Return the explicit token, optionally using the server environment fallback."""
    if explicit_token and explicit_token is not False:
        token = str(explicit_token).strip()
        if token:
            return token
    if not use_env_fallback:
        return ""
    return os.environ.get("LMSTUDIO_API_TOKEN", "").strip()


def get_transport_scheme() -> str:
    """Return the configured HTTP transport scheme."""
    scheme = os.environ.get("LMSTUDIO_SCHEME", "http").strip().lower()
    if scheme not in ("http", "https"):
        raise ValueError("LMSTUDIO_SCHEME must be 'http' or 'https'")
    return scheme
