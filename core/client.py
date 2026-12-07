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

import json
import threading
import time
from typing import Any

import requests

from .config import (
    CONNECT_TIMEOUT_SECONDS,
    LMSTUDIO_API_CHAT_ENDPOINT,
    MODELS_ENDPOINT,
)
from .types import _filter_http_payload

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
        key for key in _model_loaded_cache if key[0] == host and key[1] == port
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
                print(
                    f"[LM Studio Client] Model '{model_key}' loaded check cached: {is_loaded}"
                )
            return is_loaded

    # 2. Fetch fresh models list (uses thread-local cache internally)
    models_list, error = fetch_models_list(host, port, api_token, debug)
    if error:
        if debug:
            print(
                f"[LM Studio Client] Error checking model '{model_key}' loaded status: {error}"
            )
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
        print(f"[LM Studio Client] Model '{model_key}' loaded check: {is_loaded}")
    return is_loaded


def fetch_models_list(
    host: str,
    port: int,
    api_token: str,
    debug: bool = False,
    bypass_cache: bool = False,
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
        bypass_cache: If True, skip thread-local cache and make a direct HTTP
            request. Required when calling from non-execution threads (e.g.
            API endpoints or background tasks) where the thread-local cache
            would be in a different thread than the caller.

    Returns:
        A tuple containing the list of models and an error message (or None on success).
    """
    cache_key = f"{host}:{port}:{api_token}"
    cache = get_cache()

    # Check cache validity (60s TTL) — skip if bypass_cache is True
    if not bypass_cache:
        current_time = time.time()
        if (
            cache_key in cache["models"]
            and cache_key in cache["last_fetch_time"]
            and current_time - cache["last_fetch_time"][cache_key] < 60
        ):
            if debug:
                print(
                    f"[LM Studio Client] Using cached models list for {host}:{port}"
                )
            return cache["models"][cache_key], None

    # Perform the HTTP request
    base_url = f"http://{host}:{port}"
    url = base_url + MODELS_ENDPOINT
    headers = {}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"

    try:
        if debug:
            print(f"[LM Studio Client] Fetching models list from {url}")
        resp = get_session().get(url, headers=headers, timeout=(5, 5))
        resp.raise_for_status()
        data = resp.json()
        models = data.get("models", [])

        # Cache the successful response (only if not bypassing)
        if not bypass_cache:
            cache["models"][cache_key] = models
            cache["last_fetch_time"][cache_key] = time.time()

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
    """Send a non-streaming chat request to the LM Studio API.

    This is the default mode for most nodes (e.g. bridge.py). It sends
    ``stream: false`` and waits for the complete response.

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
        print(f"[LM Studio Client] Sending request to {url}")

    return _send_non_streaming_chat(url, payload, headers, timeout_seconds, debug, max_retries)


def send_chat_request_streamed(
    host: str,
    port: int,
    payload: dict,
    headers: dict,
    timeout_seconds: int,
    debug: bool = False,
    max_retries: int = 2,
    progress_callback=None,
    start_progress: float = 0.0,
) -> tuple[dict | None, str | None, int]:
    """Send a streaming chat request to the LM Studio API.

    This mode uses ``stream: true`` and parses SSE events, reporting
    progress through *progress_callback*. Intended for nodes that need
    real-time progress tracking.

    Args:
        host: The server host.
        port: The server port.
        payload: The JSON payload dict.
        headers: The request headers dict.
        timeout_seconds: Request timeout in seconds.
        debug: Whether to print debug messages.
        max_retries: Maximum number of retry attempts for 400 errors.
        progress_callback: Optional callable(progress: float, status: str).
        start_progress: Minimum progress clamp for SSE events.

    Returns:
        A tuple of (data dict or None, error_message or None, status_code int).
    """
    url = f"http://{host}:{port}" + LMSTUDIO_API_CHAT_ENDPOINT

    if debug:
        print(f"[LM Studio Client] Sending streaming request to {url}")

    return _send_sse_chat(
        url, payload, headers, timeout_seconds, debug, max_retries,
        progress_callback, start_progress,
    )


# ============================================================================
# Internal chat helpers
# ============================================================================


def _send_sse_chat(
    url: str,
    payload: dict,
    headers: dict,
    timeout_seconds: int,
    debug: bool,
    max_retries: int,
    progress_callback,
    start_progress: float,
) -> tuple[dict | None, str | None, int]:
    """POST /chat with stream=True and retry on transient 400 errors.

    Args:
        url: The full chat endpoint URL.
        payload: The JSON payload dict.
        headers: The request headers dict.
        timeout_seconds: Request timeout in seconds.
        debug: Whether to print debug messages.
        max_retries: Maximum number of retry attempts for 400 errors.
        progress_callback: Callable(progress: float, status: str).
        start_progress: Minimum progress clamp for SSE events.

    Returns:
        A tuple of (data dict or None, error_message or None, status_code int).
    """
    stream_payload = {**payload, "stream": True}

    if debug:
        print("[LM Studio Client] Using SSE streaming for progress tracking")

    # Retry loop for transient 400 (model loading in progress)
    for attempt in range(max_retries + 1):
        try:
            response = get_session().post(
                url,
                json=stream_payload,
                headers=headers,
                timeout=(CONNECT_TIMEOUT_SECONDS, timeout_seconds),
                stream=True,
            )

            if debug:
                print(f"[LM Studio Client] SSE response status: {response.status_code}")

            if response.status_code == 400 and attempt < max_retries:
                if debug:
                    print(
                        f"[LM Studio Client] 400 Bad Request (attempt {attempt + 1}/{max_retries + 1}), "
                        "retrying in 1s..."
                    )
                time.sleep(1.0)
                continue

            # Parse SSE stream and build the final response
            return _build_response_from_sse(response, progress_callback, start_progress)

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

        except requests.exceptions.RequestException as e:
            return None, f"Error: Request to LM Studio server failed: {str(e)}", 0

        except Exception as e:
            return None, f"LM Studio Bridge Error: {str(e)}", 0

    # All retries exhausted — return error from last response status
    return None, "Error: Request to LM Studio server failed: 400 Bad Request. The model may not be loaded in LM Studio.", 400


# SSE progress mapping (used by _accumulate_sse_stream when streaming is re-enabled)
_SSE_PROGRESS_MAP: dict[str, float] = {
    "model_load.start": 0.1,
    "model_load.end": 0.3,
    "prompt_processing.start": 0.3,
    "prompt_processing.end": 0.4,
    "reasoning.start": 0.45,
    "reasoning.end": 0.55,
    "tool_call.start": 0.6,
    "tool_call.arguments": 0.6,
    "tool_call.success": 0.6,
    "tool_call.failure": 0.6,
    "message.start": 0.6,
    "message.delta": 0.65,
    "message.end": 0.9,
    "chat.end": 1.0,
}


def _extract_sse_progress_from_event(event_type: str) -> float | None:
    """Return the nominal progress value for an SSE event type.

    Returns ``None`` for events that do not carry a named progress level
    (e.g. data-only events like prompt_processing.progress).

    Args:
        event_type: The SSE event type string.

    Returns:
        Nominal progress value in [0, 1], or ``None`` if not applicable.
    """
    return _SSE_PROGRESS_MAP.get(event_type)


def _accumulate_sse_stream(
    response: requests.Response,
    debug: bool,
    progress_callback,
    start_progress: float,
) -> tuple[dict | None, dict | None, str, str, int, bool]:
    """Parse SSE events and return aggregated state.

    Iterates over the SSE response, dispatching each event to
    :func:`_handle_sse_event`. Returns the accumulated state after
    ``chat.end`` or an error is received.

    Args:
        response: The streaming ``requests.Response``.
        debug: Whether to print debug messages.
        progress_callback: Callable(progress: float, status: str).
        start_progress: Minimum progress clamp for SSE events.

    Returns:
        A tuple of (final_data, error_event, accumulated_message,
        accumulated_reasoning, status_code, chat_end_received).
    """
    current_event = ""
    # Shared mutable state passed to _handle_sse_event
    state: dict = {
        "final_data": None,
        "error_event": None,
        "accumulated_message": "",
        "accumulated_reasoning": "",
        "chat_end_received": False,
    }

    for line in response.iter_lines(decode_unicode=True):
        if not line:
            continue

        if line.startswith("event:"):
            current_event = line[6:].strip()
            continue

        if line.startswith("data:"):
            data_str = line[5:].lstrip()
            event_type = current_event
            current_event = ""

            # Parse JSON from data line (separate from event type)
            event_data = None
            if data_str:
                try:
                    event_data = json.loads(data_str)
                except json.JSONDecodeError:
                    pass

            # Dispatch to handler
            should_continue, last_status = _handle_sse_event(
                event_type, event_data, state
            )

            # Clamp and report progress (only for events with a named level)
            progress = _extract_sse_progress_from_event(event_type)
            if progress is not None and progress_callback is not None:
                # Clamp against start_progress to prevent backward jumps
                # after preloading has already advanced the progress bar
                clamped_progress = max(progress, start_progress)
                clamped_progress = min(clamped_progress, 1.0)
                progress_callback(clamped_progress, last_status)

            if not should_continue:
                break

    return (
        state["final_data"],
        state["error_event"],
        state["accumulated_message"],
        state["accumulated_reasoning"],
        response.status_code,
        state["chat_end_received"],
    )


def _handle_sse_event(
    event_type: str,
    event_data: dict | None,
    state: dict,
) -> tuple[bool, str]:
    """Process a single SSE event and update the shared state dict.

    **State mutations (``state`` is passed by reference):**
        ``chat_end_received`` (bool) – set on ``chat.end``.
        ``final_data`` (dict) – set from ``chat.end.result``.
        ``error_event`` (dict) – set on ``error``.
        ``accumulated_message`` (str) – updated on ``message.delta``.
        ``accumulated_reasoning`` (str) – updated on ``reasoning.delta``.

    Args:
        event_type: The SSE event type string.
        event_data: Parsed JSON payload, or ``None``.
        state: Mutable state dictionary updated in-place.

    Returns:
        ``(should_continue, last_status)`` – ``False`` to stop parsing
        on ``chat.end``. Errors are accumulated until the terminal event or EOF.
    """
    # ---- model_load events ----
    if event_type in ("model_load.start", "model_load.progress", "model_load.end"):
        if event_type == "model_load.start":
            return True, "Loading model..."
        if event_type == "model_load.progress" and event_data:
            return True, event_data.get("status", "Loading...")
        return True, "Model loaded, processing prompt..."

    # ---- prompt_processing events ----
    if event_type in ("prompt_processing.start", "prompt_processing.progress", "prompt_processing.end"):
        if event_type == "prompt_processing.start":
            return True, "Processing prompt..."
        return True, "Generating..."

    # ---- reasoning events ----
    if event_type in ("reasoning.start", "reasoning.delta", "reasoning.end"):
        if event_type == "reasoning.start":
            return True, "Reasoning..."
        if event_type == "reasoning.delta" and event_data:
            reasoning_content = event_data.get("content", "")
            if reasoning_content:
                state["accumulated_reasoning"] += reasoning_content
            return True, "Reasoning..."
        return True, "Generating message..."

    # ---- tool_call events ----
    if event_type in ("tool_call.start", "tool_call.arguments", "tool_call.success", "tool_call.failure"):
        return True, event_type.replace("_", " ")

    # ---- message events ----
    if event_type in ("message.start", "message.delta", "message.end"):
        if event_type == "message.start":
            return True, "Generating message..."
        if event_type == "message.delta" and event_data:
            message_content = event_data.get("content", "")
            if message_content:
                state["accumulated_message"] += message_content
            return True, "Generating message..."
        return True, "Finalizing response..."

    # ---- terminal events ----
    if event_type == "chat.end":
        state["chat_end_received"] = True
        if isinstance(event_data, dict):
            result = event_data.get("result")
            if isinstance(result, dict):
                state["final_data"] = result
        return False, "Complete"

    if event_type == "error":
        if event_data:
            state["error_event"] = event_data
        else:
            state["error_event"] = {"message": "Unknown error"}
        return True, "Error"

    # Unknown event type — ignore and continue
    return True, "Processing..."


def _build_response_from_sse(
    response: requests.Response,
    progress_callback,
    start_progress: float,
) -> tuple[dict | None, str | None, int]:
    """Parse SSE stream and build the final chat response.

    Implements the priority chain:
    1. ``chat.end.result`` aggregated ``output`` (canonical)
    2. Fallback from accumulated delta content
    3. Error message if an error event occurred
    4. Generic "no response" error

    Args:
        response: The streaming ``requests.Response``.
        progress_callback: Callable(progress: float, status: str).
        start_progress: Minimum progress clamp for SSE events.

    Returns:
        A tuple of (data dict or None, error_message or None, status_code int).
    """
    (
        final_data,
        error_event,
        accumulated_message,
        accumulated_reasoning,
        status_code,
        chat_end_received,
    ) = _accumulate_sse_stream(response, False, progress_callback, start_progress)

    # Handle errors
    if error_event:
        error_msg = error_event.get("message")
        if not error_msg and isinstance(error_event.get("error"), dict):
            error_msg = error_event["error"].get("message")
        return None, f"Error during generation: {error_msg or 'Unknown error'}", 0

    if not chat_end_received:
        return (
            None,
            "Error: LM Studio stream ended before chat.end was received.",
            status_code,
        )

    # Return the final aggregated response from chat.end
    if final_data:
        # If chat.end lacks 'output' field, enrich it with accumulated content
        if "output" not in final_data and (accumulated_message or accumulated_reasoning):
            output_items = []
            if accumulated_reasoning:
                output_items.append({
                    "type": "reasoning",
                    "content": accumulated_reasoning,
                })
            if accumulated_message:
                output_items.append({
                    "type": "message",
                    "content": accumulated_message,
                })
            if output_items:
                final_data["output"] = output_items
                final_data["response_id"] = final_data.get("response_id", "")
        return final_data, None, status_code

    # If no final_data but we have accumulated content, build a minimal response
    if accumulated_message or accumulated_reasoning:
        fallback_data = {
            "output": [],
            "response_id": "",
        }
        if accumulated_reasoning:
            fallback_data["output"].append({
                "type": "reasoning",
                "content": accumulated_reasoning,
            })
        if accumulated_message:
            fallback_data["output"].append({
                "type": "message",
                "content": accumulated_message,
            })
        return fallback_data, None, status_code

    return None, "Error: No response received from server", 0


def _send_non_streaming_chat(
    url: str,
    payload: dict,
    headers: dict,
    timeout_seconds: int,
    debug: bool,
    max_retries: int,
) -> tuple[dict | None, str | None, int]:
    """POST /chat without streaming, with retry on transient 400 errors.

    ACTIVE: This is the code path used when streaming is disabled.
    Uses synchronous requests.post() — no SSE parsing, no progress tracking.

    Args:
        url: The full chat endpoint URL.
        payload: The JSON payload dict.
        headers: The request headers dict.
        timeout_seconds: Request timeout in seconds.
        debug: Whether to print debug messages.
        max_retries: Maximum number of retry attempts for 400 errors.

    Returns:
        A tuple of (data dict or None, error_message or None, status_code int).
    """
    # Retry loop for transient 400 (model loading in progress)
    for attempt in range(max_retries + 1):
        try:
            response = get_session().post(
                url,
                json=payload,
                headers=headers,
                timeout=(CONNECT_TIMEOUT_SECONDS, timeout_seconds),
            )

            if debug:
                print(f"[LM Studio Client] Response status: {response.status_code}")

            if response.status_code == 400 and attempt < max_retries:
                if debug:
                    print(
                        f"[LM Studio Client] 400 Bad Request (attempt {attempt + 1}/{max_retries + 1}), "
                        "retrying in 1s..."
                    )
                time.sleep(1.0)
                continue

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
            if (
                e.response is not None
                and e.response.status_code == 400
                and attempt == max_retries
            ):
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


def load_model_with_progress(
    host: str,
    port: int,
    model_key: str,
    api_token: str,
    debug: bool = False,
    timeout: int = 300,
    **load_params: Any,
) -> tuple[float, str, bool, dict | None]:
    """Send POST /api/v1/models/load and return a progress snapshot.

    LM Studio does NOT support SSE streaming for the /models/load endpoint.
    Progress tracking is handled by polling in models.py.

    Optional ``**load_params`` are forwarded to the LM Studio API payload
    (e.g. ``context_length``, ``flash_attention``). ``None`` values are
    silently excluded.

    Returns:
        A tuple of (progress_float, status_message, success_bool, response_data).
        Progress is 0.4 on success (polling will carry it to 1.0).
        response_data is the JSON body from LM Studio (or None on error).
    """
    from .config import MODELS_LOAD_ENDPOINT

    url = f"http://{host}:{port}" + MODELS_LOAD_ENDPOINT
    payload = {"model": model_key, "echo_load_config": True}
    payload.update(_filter_http_payload(load_params))
    headers = {"Content-Type": "application/json"}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"

    try:
        response = get_session().post(
            url, json=payload, headers=headers, timeout=(CONNECT_TIMEOUT_SECONDS, timeout)
        )

        if response.status_code in (200, 409):
            try:
                resp_data = response.json()
            except json.JSONDecodeError:
                resp_data = None
            if debug:
                print(
                    f"[LM Studio Client] Model '{model_key}' load accepted (status {response.status_code})"
                )
                print("[LM Studio Client] === Full /models/load Response ===")
                if resp_data:
                    print(f"  Keys: {list(resp_data.keys())}")
                    for key, value in resp_data.items():
                        val_str = str(value)
                        if len(val_str) > 200:
                            val_str = val_str[:200] + "..."
                        print(f"  {key}: {val_str!r}")
                    print("[LM Studio Client] === End of /models/load Response ===")
                else:
                    print("  (resp_data is None — JSON parse failed)")
            return 0.4, "Loading model...", True, resp_data

        error_text = response.text.strip()[:200] if response.text else "Unknown error"
        if debug:
            print(f"[LM Studio Client] Load request failed: {error_text}")
        return 0.0, f"Load failed: {error_text}", False, None

    except requests.exceptions.ConnectionError:
        return 0.0, "Error: Cannot connect to LM Studio server.", False, None
    except requests.exceptions.Timeout:
        return 0.0, f"Error: Model loading timed out after {timeout} seconds.", False, None
    except requests.exceptions.RequestException as e:
        return 0.0, f"Error during model loading: {str(e)}", False, None
    except Exception as e:
        return 0.0, f"Unexpected error during model loading: {str(e)}", False, None
