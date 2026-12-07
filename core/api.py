"""Custom API endpoints for LM Studio Bridge.

Registers endpoints on ComfyUI's PromptServer for JS extensions
to communicate with the Python backend (e.g., refresh model lists).
"""

from aiohttp import web

from .client import fetch_models_list, invalidate_cache
from .validation import is_valid_host

# ============================================================================
# Model formatting helpers (used by API endpoint)
# ============================================================================


def _format_bytes(size_bytes: int | float) -> str:
    """Convert bytes to human-readable format (B, KB, MB, GB)."""
    if size_bytes <= 0:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(size_bytes) < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"


def _format_model_for_js(model: dict) -> dict:
    """Format a model dict for JS consumption.

    Args:
        model: Raw model dict from LM Studio API.

    Returns:
        Dict with formatted fields for JS widget.
    """
    quantization = model.get("quantization") or {}
    quantization_name = quantization.get("name", "") if quantization else ""

    return {
        "key": model.get("key", ""),
        "display_name": model.get("display_name", ""),
        "type": model.get("type", ""),
        "publisher": model.get("publisher", ""),
        "architecture": model.get("architecture") or "N/A",
        "format": model.get("format") or "N/A",
        "max_context_length": model.get("max_context_length", 0),
        "size_bytes": model.get("size_bytes", 0),
        "size_human": _format_bytes(model.get("size_bytes", 0)),
        "quantization": quantization_name,
        "params_string": model.get("params_string") or "N/A",
        "vision": (model.get("capabilities") or {}).get("vision", False),
        "reasoning": _reasoning_supported(model.get("capabilities")),
        "loaded_instances": model.get("loaded_instances", []),
        "formatted_option": _format_model_option(model),
    }


def _reasoning_supported(capabilities: dict | None) -> bool:
    """Check if reasoning is supported by this model.

    Handles all LM Studio capability formats:
    - bool (True/False)
    - dict with 'type' key (toggle/effort/list)
    - list of options
    - absent/None

    Args:
        capabilities: The capabilities dict from the model.

    Returns:
        True if reasoning is supported, False otherwise.
    """
    if not isinstance(capabilities, dict):
        return False

    reasoning = capabilities.get("reasoning")
    if reasoning is None:
        return False

    # bool value
    if isinstance(reasoning, bool):
        return reasoning

    # dict/list/str — presence of the key means support
    return True


def _format_model_option(model: dict) -> str:
    """Format a model dict as display string for dropdown.

    Format: {size_in_tokens} - {key}@{quantization} - {human_readable_size}

    Example: 31B - gemma-4-31b-it@q3_k_m - 15.9 GB

    Args:
        model: Raw model dict from LM Studio API.

    Returns:
        Formatted string for dropdown option.
    """
    size_in_tokens = model.get("params_string") or "N/A"
    key = model.get("key", "unknown")
    quantization = model.get("quantization") or {}
    quant_name = quantization.get("name", "") if quantization else ""
    size_bytes = model.get("size_bytes", 0)
    human_size = _format_bytes(size_bytes)

    quant_str = f"@{quant_name}" if quant_name else ""
    return f"{size_in_tokens} - {key}{quant_str} - {human_size}"


# ============================================================================
# API Endpoint Handlers
# ============================================================================


def _register_api():
    """Register custom API endpoints on PromptServer.

    This function registers all custom endpoints and is called once
    at module import time (see core/__init__.py).
    """
    from server import PromptServer

    @PromptServer.instance.routes.post("/api/lmstudio/fetch_models")
    async def handle_fetch_models(request: web.Request) -> web.Response:
        """Fetch fresh models list from LM Studio.

        Endpoint for JS widget to refresh the model list.
        Invalidates cache before fetching to ensure fresh data.

        Request body (JSON):
            {
                "host": str,
                "port": int,
                "api_token": str
            }

        Response (JSON):
            {
                "models": [...],
                "error": str (optional)
            }
        """
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON body"}, status=400)

        host = data.get("host", "localhost")
        try:
            port = int(data.get("port", 1234))
        except (TypeError, ValueError):
            return web.json_response({"error": "Invalid port"}, status=400)
        api_token = data.get("api_token", "") or ""

        # Validate port
        if not (1 <= port <= 65535):
            return web.json_response(
                {"error": f"Invalid port: {port}"}, status=400
            )

        # Apply the same SSRF policy as the execution nodes.
        if not isinstance(host, str) or not is_valid_host(host):
            return web.json_response(
                {"error": "Invalid or disallowed host"}, status=400
            )

        # Invalidate cache for fresh data
        invalidate_cache(host, port, api_token)

        # Fetch fresh models list (bypass thread-local cache since this
        # runs in aiohttp server thread, not execution thread)
        models, error = fetch_models_list(
            host, port, api_token, debug=False, bypass_cache=True
        )
        if error:
            return web.json_response({"error": error}, status=500)

        # Format models for JS
        formatted_models = []
        if models:
            for model in models:
                if isinstance(model, dict):
                    formatted_models.append(_format_model_for_js(model))

        return web.json_response({"models": formatted_models})


# Register API endpoints when this module is imported
_register_api()
