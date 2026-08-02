"""Thread-local HTTP session and cache management for LM Studio API.

ARCHITECTURE: TRANSPORT LAYER
=============================
This module is the Single Source of Truth for all HTTP communication with
LM Studio. It owns two levels of caching:

1. Thread-local cache (fetch_models_list):
   - Stores raw JSON responses from GET /api/v0/models
   - Scoped to individual threads (threading.local)
   - TTL: 60 seconds
   - Purpose: Prevent redundant network calls within a single execution cycle

2. Module-level cache (_model_loaded_cache):
   - Stores parsed "is model loaded?" status
   - Shared across ALL threads (global dict)
   - TTL: 60 seconds (synchronized with thread-local cache)
   - Purpose: Prevent race conditions between concurrent requests

WHY TWO CACHES?
---------------
- Thread-local cache protects against duplicate HTTP requests within one
  ComfyUI workflow execution (multiple nodes calling fetch_models_list).
- Module-level cache provides a unified view of model loaded status across
  all threads, eliminating the race condition where different threads see
  different snapshots of the LM Studio state.

RESPONSIBILITY BOUNDARY:
------------------------
This module does NOT:
- Decide which model to use (that's models.py)
- Handle model loading/unloading logic (that's models.py)
- Know about model types (LLM vs embedding) (that's models.py)

This module DOES:
- Make HTTP requests to LM Studio
- Cache raw API responses
- Provide is_model_loaded() as the single source of truth
- Invalidate caches when explicitly requested
"""

import threading
import time
import copy
import requests

from .config import MODELS_ENDPOINT, LMSTUDIO_API_CHAT_ENDPOINT


# ============================================================================
# Thread-local storage for per-thread HTTP sessions and raw response caches
# ============================================================================
_thread_local = threading.local()


# ============================================================================
# Module-level cache for model loaded status
# ============================================================================
# This is shared across ALL threads/requests to prevent the race condition
# where client.py's thread-local cache and models.py's previous cache had
# different snapshots of the LM Studio state.
#
# Structure:
#   Keys:   (host: str, port: int, model_key: str)
#   Values: (is_loaded: bool, timestamp: float)
#
# This cache is the SINGLE SOURCE OF TRUTH for "is this model loaded?"
# questions throughout the entire application.
_model_loaded_cache: dict[tuple[str, int, str], tuple[bool, float]] = {}
_MODEL_LOADED_CACHE_TTL = 60  # seconds — matches fetch_models_list TTL


def get_session() -> requests.Session:
    """Return a thread-local requests.Session, creating it if necessary.

    Each thread gets its own session to enable connection pooling within
    that thread while avoiding cross-thread connection state issues.
    """
    if not hasattr(_thread_local, "session"):
        _thread_local.session = requests.Session()
    return _thread_local.session


def get_cache() -> dict:
    """Return a thread-local cache dictionary for API responses, creating it if necessary.

    Structure:
        {
            "models": {cache_key: [model_dict, ...], ...},
            "last_fetch_time": {cache_key: float_timestamp, ...}
        }
    """
    if not hasattr(_thread_local, "cache"):
        _thread_local.cache = {
            "models": {},
            "last_fetch_time": {},
        }
    return _thread_local.cache


def invalidate_cache(host: str, port: int, api_token: str) -> None:
    """Explicitly invalidate BOTH caches for a given host/port/token combination.

    This must be called after any state-changing operation (e.g., loading or
    unloading a model) to ensure subsequent reads see fresh data.

    Clears:
    1. Thread-local models list cache (raw JSON snapshots)
    2. Module-level loaded status cache (parsed boolean flags)

    Args:
        host: The server host.
        port: The server port.
        api_token: The API token for authentication.
    """
    # 1. Clear thread-local models list cache
    cache = get_cache()
    cache_key = f"{host}:{port}:{api_token}"
    if cache_key in cache["models"]:
        del cache["models"][cache_key]
    if cache_key in cache["last_fetch_time"]:
        del cache["last_fetch_time"][cache_key]

    # 2. Clear module-level loaded status cache for all models on this host/port
    keys_to_delete = [
        key for key in _model_loaded_cache
        if key[0] == host and key[1] == port
    ]
    for key in keys_to_delete:
        del _model_loaded_cache[key]


def is_model_loaded(
        host: str,
        port: int,
        model_key: str,
        api_token: str,
        debug: bool = False,
) -> bool:
    """Check if a specific model is currently loaded in LM Studio.

    This is the SINGLE SOURCE OF TRUTH for model loaded status across the
    entire application. All other code (including models.py) should call
    this function instead of implementing its own caching logic.

    Flow:
    1. Check module-level cache (no HTTP request if fresh)
    2. If cache miss/expired, fetch fresh models list via fetch_models_list()
    3. Parse the response to check loaded_instances
    4. Store result in module-level cache
    5. Return the boolean status

    Args:
        host: The server host.
        port: The server port.
        model_key: The model identifier to check.
        api_token: The API token for authentication.
        debug: Whether to print debug messages.

    Returns:
        True if the model is loaded (appears in loaded_instances), False otherwise.
    """
    cache_key = (host, port, model_key)
    current_time = time.time()

    # 1. Check module-level cache first (no HTTP request)
    if cache_key in _model_loaded_cache:
        is_loaded, cached_time = _model_loaded_cache[cache_key]
        if current_time - cached_time < _MODEL_LOADED_CACHE_TTL:
            if debug:
                print(f"[LM Studio Bridge] Model '{model_key}' loaded check cached: {is_loaded}")
            return is_loaded

    # 2. Fetch fresh models list (uses thread-local cache internally)
    models_list, error = fetch_models_list(host, port, api_token, debug)
    if error:
        if debug:
            print(f"[LM Studio Bridge] Error checking model '{model_key}' loaded status: {error}")
        _model_loaded_cache[cache_key] = (False, current_time)
        return False

    # 3. Check loaded_instances for the specific model
    is_loaded = False
    for model in models_list:
        if isinstance(model, dict) and model.get("key") == model_key:
            loaded_instances = model.get("loaded_instances")
            if loaded_instances and len(loaded_instances) > 0:
                is_loaded = True
            break

    # 4. Store in module-level cache for future queries
    _model_loaded_cache[cache_key] = (is_loaded, current_time)
    if debug:
        print(f"[LM Studio Bridge] Model '{model_key}' loaded check: {is_loaded}")
    return is_loaded


def fetch_models_list(
        host: str,
        port: int,
        api_token: str,
        debug: bool = False,
) -> tuple[list, str | None]:
    """Fetch the list of available models from the LM Studio server with caching.

    Uses a thread-local cache with 60-second TTL to prevent duplicate HTTP
    requests within a single execution cycle.

    This function returns the RAW JSON response from LM Studio. It does NOT
    interpret the data — that is the responsibility of the business logic
    layer (models.py).

    Args:
        host: The server host.
        port: The server port.
        api_token: The API token for authentication.
        debug: Whether to print debug messages.

    Returns:
        A tuple containing the list of models and an error message (or None on success).
    """
    cache_key = f"{host}:{port}:{api_token}"
    cache = get_cache()

    # Check cache validity (60s TTL)
    current_time = time.time()
    if (
            cache_key in cache["models"]
            and cache_key in cache["last_fetch_time"]
            and current_time - cache["last_fetch_time"][cache_key] < 60
    ):
        if debug:
            print(f"[LM Studio Bridge] Using cached models list for {cache_key}")
        return cache["models"][cache_key], None

    # Perform the HTTP request
    base_url = f"http://{host}:{port}"
    url = base_url + MODELS_ENDPOINT
    headers = {}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"

    try:
        if debug:
            print(f"[LM Studio Bridge] Fetching models list from {url}")
        resp = get_session().get(url, headers=headers, timeout=(5, 5))
        resp.raise_for_status()
        data = resp.json()
        models = data.get("models", [])

        # Cache the successful response
        cache["models"][cache_key] = models
        cache["last_fetch_time"][cache_key] = current_time

        return models, None

    except requests.exceptions.ConnectionError:
        return (
            None,
            f"Error: Cannot connect to the LM Studio server at {host}:{port}. "
            "Ensure LM Studio is running and the server is enabled.",
        )
    except requests.exceptions.Timeout:
        return (
            None,
            "Error: The LM Studio server did not respond to the model list request within 5 seconds.",
        )
    except requests.exceptions.RequestException as e:
        return None, f"Error when requesting the model list: {str(e)}"


def send_chat_request(
        host: str,
        port: int,
        payload: dict,
        headers: dict,
        timeout_seconds: int,
        debug: bool = False,
        max_retries: int = 2,
) -> tuple[dict | None, str | None, int]:
    """Send a chat request to the LM Studio API with retry logic for 400 errors.

    LM Studio may return 400 Bad Request when:
    - JIT loading is disabled and the model is not yet loaded
    - The model is still being loaded in the background

    This method retries up to max_retries times with 1-second delays to
    handle these transient conditions.

    Args:
        host: The server host.
        port: The server port.
        payload: The JSON payload dict.
        headers: The request headers dict.
        timeout_seconds: Request timeout in seconds.
        debug: Whether to print debug messages.
        max_retries: Maximum number of retry attempts for 400 errors.

    Returns:
        A tuple of (data dict or None, error_message or None, status_code int).
    """
    url = f"http://{host}:{port}" + LMSTUDIO_API_CHAT_ENDPOINT

    if debug:
        print(f"[LM Studio Bridge] Sending request to {url}")

    for attempt in range(max_retries + 1):
        try:
            response = get_session().post(
                url, json=payload, headers=headers, timeout=(timeout_seconds, timeout_seconds)
            )

            if debug:
                print(f"[LM Studio Bridge] Response status: {response.status_code}")

            # Handle 400 Bad Request — retry with delay
            if response.status_code == 400 and attempt < max_retries:
                if debug:
                    print(
                        f"[LM Studio Bridge] 400 Bad Request (attempt {attempt + 1}/{max_retries + 1}), "
                        "retrying in 1s..."
                    )
                time.sleep(1.0)
                continue

            # Success or non-retryable error
            response.raise_for_status()
            return response.json(), None, response.status_code

        except requests.exceptions.ConnectionError:
            return (
                None,
                f"Error: Cannot connect to LM Studio server at {url}. "
                "Make sure LM Studio is running and the server is enabled.",
                0,
            )

        except requests.exceptions.Timeout:
            return (
                None,
                f"Error: LM Studio server response timed out after {timeout_seconds} seconds.",
                0,
            )

        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 400 and attempt == max_retries:
                return (
                    None,
                    "Error: Request to LM Studio server failed: 400 Bad Request. "
                    "The model may not be loaded in LM Studio.",
                    400,
                )
            return (
                None,
                f"Error: Request to LM Studio server failed: {str(e)}",
                e.response.status_code if e.response else 0,
            )

        except requests.exceptions.RequestException as e:
            return None, f"Error: Request to LM Studio server failed: {str(e)}", 0

        except Exception as e:
            return None, f"LM Studio Bridge Error: {str(e)}", 0