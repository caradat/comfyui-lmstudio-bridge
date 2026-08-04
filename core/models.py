"""Model management utilities for LM Studio API.

ARCHITECTURE: BUSINESS LOGIC LAYER
==================================
This module handles model detection, loading, and lifecycle management.
It does NOT make HTTP requests directly (except for POST /models/load).
Instead, it relies on client.py as the Single Source of Truth for all
GET /models data and model loaded status.

KEY DESIGN PRINCIPLES:
---------------------
1. Single HTTP request per execution cycle:
   The models list is fetched once by the calling node and passed through
   the call chain (get_effective_model → ensure_model_loaded →
   get_model_capabilities) to avoid redundant GET /models calls.

2. No model unloading:
   LM Studio supports multiple models loaded simultaneously. We never
   unload models unless explicitly asked via the Unload node.

3. Unified cache delegation:
   client.py's is_model_loaded() is the single source of truth for model
   loaded status. This module does NOT maintain its own loaded status cache,
   eliminating race conditions between layers.

4. Model persistence (_last_loaded_model):
   Tracks the last successfully loaded model per host/port to prevent
   switching models after LM Studio auto-unloads (JIT auto-unload behavior).

RESPONSIBILITY BOUNDARY:
-----------------------
This module does:
- Decide which model to use (auto-detection with fallback strategies)
- Check model capabilities (reasoning support, etc.)
- Trigger model loading via POST /models/load
- Poll to confirm model is actually loaded in VRAM
- Remember last loaded model for JIT auto-unload protection

This module does NOT:
- Make GET /models requests (delegates to client.py)
- Cache raw API responses (client.py handles this)
- Determine if a model is loaded (asks client.py via is_model_loaded)
"""

import time
import requests
from collections.abc import Callable

from .config import MODELS_LOAD_ENDPOINT
from .client import (
    get_session,
    fetch_models_list,
    is_model_loaded,
    invalidate_cache,
    load_model_with_progress,
)


# ============================================================================
# LM Studio API response formats (GET /api/v1/models)
# ============================================================================
# Each item in the models list is a dict with these fields:
#   - type:          "llm" | "embedding"
#   - publisher:     string (e.g. "google", "qwen")
#   - key:           string (unique identifier, used in API calls)
#   - display_name:  string (human-readable)
#   - architecture:  string | null (e.g. "llama", "mistral"; absent for embeddings)
#   - quantization:  dict | null  {"name": str, "bits_per_weight": float}
#   - size_bytes:    number
#   - params_string: string | null (e.g. "7B")
#   - loaded_instances: list — non-empty if actively loaded in VRAM
#   - max_context_length: number (token limit)
#   - format:        "gguf" | "mlx" | null
#   - capabilities:  dict with these possible keys:
#       - vision:            bool
#       - trained_for_tool_use: bool
#       - reasoning:  see reasoning formats below
#
# reasoning field formats (all possible variations observed from LM Studio):
#   1. bool True/False             → simple toggle support
#   2. {"type": "toggle"}          → explicit toggle (on/off)
#   3. {"type": "effort"}          → effort-style (no off, level from config)
#   4. ["low", "medium", "high"]   → list of allowed string values
#   5. {"allowed_options": [...], "default": ...}  → named list with default
#   6. {"type": "list", "values": [...]}            → named list
#   7. {"allowed_options": ["on"]}                   → single-option list (must send "on")
#   8. {"allowed_options": ["off", "on"]}            → toggle-style list
#   9. Absent from capabilities dict entirely         → no reasoning support
#
# Example model dict:
#   {
#     "type": "llm",
#     "publisher": "google",
#     "key": "google/gemma-4-12b",
#     "display_name": "Gemma 4 12B",
#     "architecture": "llama",
#     "quantization": {"name": "Q4_K_M", "bits_per_weight": 4.0},
#     "size_bytes": 8234567890,
#     "params_string": "12B",
#     "loaded_instances": ["instance_id_1"],
#     "max_context_length": 262144,
#     "format": "gguf",
#     "capabilities": {
#       "vision": True,
#       "trained_for_tool_use": True,
#       "reasoning": {"allowed_options": ["off", "on"], "default": "on"}
#     }
#   }


# ============================================================================
# Model persistence: remember last loaded model per (host, port)
# ============================================================================
# LM Studio may auto-unload models after use (JIT auto-unload). When no model
# is loaded on the next call, we prefer re-loading the SAME model instead of
# blindly picking the first one from the catalog list.
#
# This is BUSINESS LOGIC (not a cache), so it lives in models.py, not client.py.
_last_loaded_model: dict[tuple[str, int], str | None] = {}


def preload_model_with_progress(
    host: str,
    port: int,
    model_key: str,
    api_token: str,
    debug: bool = False,
    progress_callback: Callable[[float, str], None] | None = None,
) -> tuple[bool, str]:
    """Load a model and report progress via callback using polling confirmation.

    Combines POST /models/load (no SSE — LM Studio does not support streaming
    for this endpoint) with polling GET /models to confirm the model appears
    in loaded_instances.

    Progress flow:
    1. load_model_with_progress() returns progress=0.4 → callback(0.4, "Loading...")
    2. Each polling attempt increments progress (capped at 0.5)
    3. On confirmation: callback(0.5, "Model loaded and confirmed")
       SSE events then clamp to 0.5 and smoothly continue to 1.0

    Args:
        host: The server host.
        port: The server port.
        model_key: The model identifier to load.
        api_token: The API token for authentication.
        debug: Whether to print debug messages.
        progress_callback: Optional callable(progress: float, status: str) for UI updates.

    Returns:
        A tuple of (success_bool, final_status_message).
    """
    # Step 1: Send POST /models/load (no SSE support)
    if progress_callback:
        if debug:
            print(f"[LM Studio Model Loader] Starting model load for '{model_key}'...")

    sse_progress, sse_status, sse_success = load_model_with_progress(
        host, port, model_key, api_token, debug
    )

    # Report initial progress (0.4) — cap at 0.5 so SSE can clamp and
    # smoothly continue from here to 1.0 without overshooting.
    if progress_callback:
        progress_callback(min(sse_progress, 0.5), sse_status)

    # Step 2: Invalidate cache and poll for confirmation
    invalidate_cache(host, port, api_token)

    poll_attempts = 5
    poll_delay = 1.0
    for poll in range(poll_attempts):
        models_list, _ = fetch_models_list(host, port, api_token, debug=False)
        if models_list:
            for model in models_list:
                if isinstance(model, dict) and model.get("key") == model_key:
                    if (
                        model.get("loaded_instances")
                        and len(model["loaded_instances"]) > 0
                    ):
                        if progress_callback:
                            progress_callback(0.5, "Model loaded and confirmed")
                        if debug:
                            print(
                                f"[LM Studio Model Loader] Model '{model_key}' confirmed after {poll + 1} poll(s)."
                            )
                        return True, f"Model '{model_key}' loaded successfully."

        if poll < poll_attempts - 1:
            # Interim progress during polling (0.5 to 0.5 — capped at 0.5)
            interim_progress = min(0.5, 0.5 + 0.3 * (poll / poll_attempts))
            if progress_callback:
                progress_callback(interim_progress, "Confirming load...")
            if debug:
                print(
                    f"[LM Studio Model Loader] Waiting for confirmation (attempt {poll + 1}/{poll_attempts})"
                )
            time.sleep(poll_delay)

    # Fallback: if SSE was successful, consider it a partial success
    if sse_success:
        if progress_callback:
            progress_callback(0.5, "Model loading accepted, may still initialise")
        return True, f"Model '{model_key}' load accepted (may still be initialising)."

    if progress_callback:
        progress_callback(0.0, sse_status or "Model loading failed")
    return False, sse_status or "Model loading failed"


def preload_model(
    host: str,
    port: int,
    model_key: str,
    api_token: str,
    debug: bool = False,
    timeout: int = 300,
) -> bool:
    """Attempt to explicitly preload a model into LM Studio.

    Sends a POST to /api/v1/models/load, then polls GET /models to confirm
    the model actually appears in loaded_instances before returning True.

    IMPORTANT: POST /models/load returning 200 OK does NOT mean the model is
    ready. LM Studio accepts the request and loads asynchronously. We must
    poll GET /models until the model appears in loaded_instances.

    Args:
        host: The server host.
        port: The server port.
        model_key: The model identifier to preload.
        api_token: The API token for authentication.
        debug: Whether to print debug messages.
        timeout: Request timeout in seconds (default 300, model loading can take minutes).

    Returns:
        True if the preload request was accepted AND the model is confirmed loaded,
        False on failure.
    """
    url = f"http://{host}:{port}" + MODELS_LOAD_ENDPOINT
    payload = {"model": model_key, "echo_load_config": True}
    headers = {"Content-Type": "application/json"}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"

    try:
        resp = get_session().post(
            url, json=payload, headers=headers, timeout=(timeout, timeout)
        )

        # 200 OK or 409 Conflict both mean the model load was accepted
        # (409 = already loaded, which is fine)
        if resp.status_code not in (200, 409):
            # 400 means invalid request (e.g. bad model_key, malformed payload) — not success
            if resp.status_code == 400:
                if debug:
                    print(
                        f"[LM Studio Bridge] Model '{model_key}' preload returned 400 Bad Request. "
                        f"Response: {resp.text.strip()[:200]}"
                    )
                return False
            # For other non-success status codes, log a warning but don't fail hard
            if debug:
                print(
                    f"[LM Studio Bridge] Model preload returned status {resp.status_code}: {resp.text.strip()[:200]}"
                )
            return False

        if debug:
            print(
                f"[LM Studio Bridge] Model '{model_key}' preload accepted (status: {resp.status_code}), waiting for loaded_instances..."
            )

        # CRITICAL: Invalidate cache before polling.
        # Otherwise fetch_models_list will return the stale cached list
        # where the model is not yet in loaded_instances.
        invalidate_cache(host, port, api_token)

        # Poll GET /models to confirm the model actually appears in loaded_instances.
        # POST /models/load may return 200 while the model is still loading in background.
        poll_attempts = 5
        poll_delay = 1.0
        for poll in range(poll_attempts):
            models_list, _ = fetch_models_list(host, port, api_token, debug=False)
            if models_list:
                for model in models_list:
                    if isinstance(model, dict) and model.get("key") == model_key:
                        if (
                            model.get("loaded_instances")
                            and len(model["loaded_instances"]) > 0
                        ):
                            if debug:
                                print(
                                    f"[LM Studio Bridge] Model '{model_key}' confirmed loaded after {poll + 1} poll(s)."
                                )
                            return True

            if poll < poll_attempts - 1:
                if debug:
                    print(
                        f"[LM Studio Bridge] Model '{model_key}' not yet in loaded_instances, polling again in {poll_delay}s (attempt {poll + 1}/{poll_attempts})"
                    )
                time.sleep(poll_delay)

        if debug:
            print(
                f"[LM Studio Bridge] Model '{model_key}' preload accepted but not confirmed in loaded_instances after {poll_attempts} polls."
            )
        return False

    except requests.exceptions.RequestException as e:
        # Preload failure is not critical — LM Studio may already have the model
        if debug:
            print(f"[LM Studio Bridge] Model preload request failed: {str(e)}")
        return False


def find_loaded_models(
    models_list: list,
    model_type: str | None = None,
) -> list:
    """Extract keys of models that have loaded instances, optionally filtered by type.

    Checks 'loaded_instances' key existence (not truthiness) — an empty list []
    is still a valid indicator that the model instance was queried.

    Args:
        models_list: List of model dictionaries from /api/v1/models.
        model_type: Optional type filter, e.g. "llm" or "embedding".

    Returns:
        List of model keys with active loaded_instances, optionally filtered by type.
    """
    results = []
    for model in models_list:
        if not isinstance(model, dict):
            continue
        loaded_instances = model.get("loaded_instances")
        # Check the key exists AND has at least one instance AND type matches
        if loaded_instances and len(loaded_instances) > 0:
            if model_type is None or model.get("type") == model_type:
                results.append(model.get("key"))
    return results


def find_fallback_model(
    models_list: list, debug: bool = False
) -> tuple[str | None, str | None]:
    """Fallback strategy when no models are currently loaded (JIT loading).

    When no models are in loaded_instances, LM Studio will load the model
    on first chat request (JIT loading). We pick the first LLM from the
    catalog as a reasonable default.

    Args:
        models_list: List of model dictionaries from /api/v1/models.
        debug: Whether to print debug messages.

    Returns:
        A tuple of (model_id or None, error_message or None).
    """
    llm_models = [
        model.get("key")
        for model in models_list
        if isinstance(model, dict) and model.get("type") == "llm"
    ]

    if not llm_models:
        return (
            None,
            "Error: No models are currently loaded in LM Studio. "
            "Load a model in LM Studio and try again, or specify model_key explicitly.",
        )

    model_id = llm_models[0]
    if len(llm_models) > 1:
        if debug:
            print(
                f"[LM Studio Bridge] Multiple LLMs available, no loaded models. Using first: {model_id}"
            )
    else:
        if debug:
            print(
                f"[LM Studio Bridge] No loaded_instances found, relying on JIT loading for: {model_id}"
            )
    return model_id, None


def ensure_model_loaded(
    host: str,
    port: int,
    model_key: str,
    api_token: str,
    debug: bool = False,
    timeout: int = 300,
    models_list: list | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
) -> bool:
    """Ensures the specified model is loaded in LM Studio.

    This is the main entry point for model loading. It delegates to client.py's
    is_model_loaded() for status checking (single source of truth) and only
    triggers preload_model_with_progress() when necessary.

    Logic:
    1. Check unified cache in client.py (is_model_loaded) — shared source of truth
       prevents race conditions between client.py and models.py caches.
    2. If pre-fetched models_list is provided, check it directly (no HTTP call).
    3. If not loaded, send POST /models/load with SSE progress tracking.
    4. Remember the model in _last_loaded_model for JIT auto-unload protection.
    5. Invalidate caches so next check sees fresh state.

    Important: LM Studio supports multiple models loaded simultaneously.
    We never unload other models — only load the requested one.

    Args:
        host: The server host.
        port: The server port.
        model_key: The model identifier to ensure is loaded.
        api_token: The API token for authentication.
        debug: Whether to print debug messages.
        timeout: Request timeout in seconds for preload (default 300).
        models_list: Optional pre-fetched models list. If provided, avoids an extra GET /models call.
        progress_callback: Optional callable(progress: float, status: str) for UI progress updates.

    Returns:
        True if the model is now loaded, False on failure.
    """
    # 1. If models_list was passed in, check it first (Single Request per Cycle optimization)
    if models_list:
        for model in models_list:
            if isinstance(model, dict) and model.get("key") == model_key:
                loaded_instances = model.get("loaded_instances")
                if loaded_instances and len(loaded_instances) > 0:
                    if debug:
                        print(
                            f"[LM Studio Bridge] Model '{model_key}' confirmed loaded via passed models_list."
                        )
                    return True
                break

    # 2. Check unified cache (single source of truth in client.py)
    cached_loaded = is_model_loaded(host, port, model_key, api_token, debug)
    if cached_loaded:
        if debug:
            print(
                f"[LM Studio Bridge] Model '{model_key}' confirmed loaded via client.py cache."
            )
        return True

    # 3. Requested model is not loaded — preload it.
    # Do NOT unload other models: LM Studio supports multiple simultaneous loads.
    if debug:
        print(f"[LM Studio Bridge] Model '{model_key}' is not loaded. Preloading...")

    success, _ = preload_model_with_progress(
        host, port, model_key, api_token, debug, progress_callback=progress_callback
    )
    if success:
        # Remember this model for next auto-detect (JIT auto-unload protection)
        host_port = (host, port)
        _last_loaded_model[host_port] = model_key
        if debug:
            print(
                f"[LM Studio Bridge] Remembered last loaded model for this host: {model_key}"
            )

        # Invalidate cached status so next check will be fresh
        invalidate_cache(host, port, api_token)
    return success


def get_effective_model(
    host: str,
    port: int,
    model_key: str,
    api_token: str,
    debug: bool = False,
    max_retries: int = 3,
    retry_delay: float = 1.0,
) -> tuple[str | None, str | None, list | None]:
    """Determines the effective model ID to use (auto-detect).

    Called when model_key is empty to auto-detect the model.
    Only considers LLM models (excludes embedding models and other types).
    Includes retry logic to handle race conditions where LM Studio hasn't yet
    updated the loaded_instances status after a model is loaded.

    Returns the models_list along with the model ID so that subsequent calls
    (ensure_model_loaded, get_model_capabilities) can reuse the same data
    without making additional HTTP requests.

    Fallback hierarchy:
    1. Currently loaded LLM (from loaded_instances)
    2. Last successfully loaded model (from _last_loaded_model) — protects against JIT auto-unload
    3. First LLM in catalog (for JIT loading on first request)

    Args:
        host: The server host.
        port: The server port.
        model_key: The unique identifier (expected to be empty for auto-detect).
        api_token: The API token for authentication.
        debug: Whether to print debug messages.
        max_retries: Maximum number of retry attempts for race condition handling.
        retry_delay: Delay in seconds between retry attempts.

    Returns:
        A tuple of (model_id or None, error_message or None, models_list or None).
        The models_list is the last fetched list of models, suitable for passing
        to ensure_model_loaded and get_model_capabilities to avoid extra HTTP calls.
    """
    for attempt in range(max_retries):
        if attempt > 0 and debug:
            print(
                f"[LM Studio Bridge] Retry attempt {attempt}/{max_retries - 1} waiting for loaded model..."
            )

        models_list, error = fetch_models_list(host, port, api_token, debug)
        if error:
            return None, error, None

        if not models_list:
            if attempt < max_retries - 1:
                if debug:
                    print(
                        f"[LM Studio Bridge] Models list empty, retrying in {retry_delay}s..."
                    )
                time.sleep(retry_delay)
                continue
            return (
                None,
                "Error: The LM Studio server is accessible, but no models are known. "
                "Load a model in LM Studio and try again.",
                None,
            )

        # Filter for loaded LLM models only (exclude embedding and other types)
        loaded_models = find_loaded_models(models_list, model_type="llm")

        if loaded_models:
            if len(loaded_models) > 1:
                if debug:
                    print(
                        f"[LM Studio Bridge] WARNING: Multiple LLMs loaded ({', '.join(loaded_models)}), using first: {loaded_models[0]}"
                    )
                return loaded_models[0], None, models_list

            if debug:
                print(
                    f"[LM Studio Bridge] Found loaded LLM: {loaded_models[0]} (attempt {attempt + 1})"
                )
            return loaded_models[0], None, models_list

        if attempt < max_retries - 1:
            if debug:
                print(
                    f"[LM Studio Bridge] No loaded LLMs yet, retrying in {retry_delay}s..."
                )
            time.sleep(retry_delay)

    # All retries exhausted, try fallback strategies
    # Use the last successfully loaded model as a hint instead of blindly
    # picking the first one from the catalog — this prevents switching models
    # after LM Studio auto-unloads the working one (JIT auto-unload).
    last_loaded = _last_loaded_model.get((host, port))
    if last_loaded:
        if debug:
            print(
                f"[LM Studio Bridge] No loaded LLMs found, preferring last loaded model: {last_loaded}"
            )
        # Check if last_loaded is still in the catalog
        for model in models_list:
            if isinstance(model, dict) and model.get("key") == last_loaded:
                # Return it as the fallback — it will be loaded by ensure_model_loaded
                return last_loaded, None, models_list

    fb = find_fallback_model(models_list, debug)
    return (fb[0], fb[1], models_list)


def get_model_capabilities(
    host: str,
    port: int,
    model_key: str,
    api_token: str,
    debug: bool = False,
    models_list: list | None = None,
) -> tuple[dict | None, str | None]:
    """Query the LM Studio server for the capabilities of a specific model.

    Used to check if the model supports features like reasoning.

    Args:
        host: The server host.
        port: The server port.
        model_key: The unique identifier of the model.
        api_token: The API token for authentication.
        debug: Whether to print debug messages.
        models_list: A pre-fetched list of models. If not provided, fetched automatically.

    Returns:
        A tuple of (capabilities dict or None, error_message or None).
    """
    if models_list is None:
        models_list, error = fetch_models_list(host, port, api_token, debug)
        if error:
            return None, error

    for model in models_list:
        if model.get("key") == model_key:
            capabilities = model.get("capabilities", {})
            reasoning_supported = "reasoning" in capabilities
            if debug:
                print(
                    f"[LM Studio Bridge] Model {model_key} reasoning support: {reasoning_supported}"
                )
            return capabilities, None

    return (
        None,
        f"Error: Model '{model_key}' not found in the list of available models.",
    )


def get_all_loaded_instance_ids(models_list: list) -> list:
    """Extract all loaded model instance IDs from the models list.

    The LM Studio API requires instance IDs (from loaded_instances[].id) for unloading.

    Args:
        models_list: List of model dictionaries from /api/v1/models.

    Returns:
        List of instance IDs that have loaded instances.
    """
    instance_ids = []
    for model in models_list:
        if isinstance(model, dict) and model.get("loaded_instances"):
            for instance in model["loaded_instances"]:
                if isinstance(instance, dict) and "id" in instance:
                    instance_ids.append(instance["id"])
    return instance_ids


def format_loaded_models_list(models_list: list) -> str:
    """Format models list as comma-separated string of model display names.

    Maps instance IDs back to their parent model keys for user-friendly output.

    Args:
        models_list: List of model dictionaries from /api/v1/models.

    Returns:
        Comma-separated string of model display names, or "No models loaded".
    """
    if not models_list:
        return "No models loaded"

    # Build a mapping of instance_id -> model_key for user-friendly display
    instance_to_model = {}
    for model in models_list:
        if isinstance(model, dict) and model.get("loaded_instances"):
            model_key = model.get("key", "unknown")
            for instance in model["loaded_instances"]:
                if isinstance(instance, dict) and "id" in instance:
                    instance_to_model[instance["id"]] = model_key

    loaded_instance_ids = get_all_loaded_instance_ids(models_list)
    if not loaded_instance_ids:
        return "No models loaded"

    model_names = [instance_to_model.get(iid, iid) for iid in loaded_instance_ids]
    return ", ".join(model_names)
