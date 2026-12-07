"""LM Studio Model Selector node — UI node for selecting models from LM Studio.

This node provides a UI widget with a dropdown list of available models
and a refresh button. It outputs the selected model key as a string.

The actual model loading is handled by a separate node (LMStudioLoadModelNode).
"""

from comfy_api.latest import io, ui

from ..core.client import fetch_models_list

# ============================================================================
# Helper functions for model formatting
# ============================================================================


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


def _format_bytes(size_bytes: int) -> str:
    """Convert bytes to human-readable format (B, KB, MB, GB).

    Args:
        size_bytes: Size in bytes.

    Returns:
        Human-readable string (e.g. "15.9 GB").
    """
    if size_bytes <= 0:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(size_bytes) < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"


def _format_model_option(model: dict) -> str:
    """Format a model dict as display string for dropdown.

    Format: {size_in_tokens} - {key}@{quantization} - {human_readable_size}
    Example: 31B - gemma-4-31b-it@q3_k_m - 15.9 GB

    Args:
        model: Raw model dict from LM Studio API.

    Returns:
        Formatted string for display.
    """
    size_in_tokens = model.get("params_string") or "N/A"
    key = model.get("key", "unknown")
    quantization = model.get("quantization") or {}
    quant_name = quantization.get("name", "") if quantization else ""
    size_bytes = model.get("size_bytes", 0)
    human_size = _format_bytes(size_bytes)

    quant_str = f"@{quant_name}" if quant_name else ""
    return f"{size_in_tokens} - {key}{quant_str} - {human_size}"


def _format_model_info(model: dict) -> str:
    """Format a model dict as multi-line info block.

    Args:
        model: Raw model dict from LM Studio API.

    Returns:
        Multi-line string with model information.
    """
    capabilities = model.get("capabilities") or {}

    return (
        f"Type:               {model.get('type', 'N/A')}\n"
        f"Publisher:          {model.get('publisher', 'N/A')}\n"
        f"Key:                {model.get('key', 'N/A')}\n"
        f"Display Name:       {model.get('display_name', 'N/A')}\n"
        f"Format:             {model.get('format') or 'N/A'}\n"
        f"Max Context Length: {model.get('max_context_length', 'N/A')}\n"
        f"Size:               {_format_bytes(model.get('size_bytes', 0))}\n"
        f"Quantization:       {(model.get('quantization') or {}).get('name', 'N/A')}\n"
        f"Vision:             {'Yes' if capabilities.get('vision') else 'No'}\n"
        f"Reasoning:          {'Yes' if _reasoning_supported(capabilities) else 'No'}\n"
        f"Architecture:       {model.get('architecture') or 'N/A'}"
    )


def _find_model_by_key(models_list: list, key: str) -> dict | None:
    """Find a model in the list by its key.

    Args:
        models_list: List of model dicts from LM Studio API.
        key: Model key to find.

    Returns:
        Model dict if found, None otherwise.
    """
    for model in models_list:
        if isinstance(model, dict) and model.get("key") == key:
            return model
    return None


# ============================================================================
# Node class
# ============================================================================


class LMStudioModelSelectorNode(io.ComfyNode):
    """Select a model from LM Studio.

    This node provides a UI widget (via JavaScript extension) with a
    dropdown list of available models from LM Studio and a refresh button.
    It outputs the selected model key as a string.

    The actual model loading is handled by a separate node (LMStudioLoadModelNode).
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioModelSelector",
            display_name="LM Studio Model Selector",
            category="caradat/LMStudio",
            description=(
                "Select a model from LM Studio. "
                "The actual model loading is handled by a separate node."
            ),
            inputs=[
                io.String.Input(
                    id="host",
                    default="localhost",
                    display_name="Host",
                    tooltip="LM Studio server host address",
                ),
                io.Int.Input(
                    id="port",
                    default=1234,
                    min=1,
                    max=65535,
                    display_name="Port",
                    tooltip="LM Studio server port",
                ),
                io.String.Input(
                    id="api_token",
                    default="",
                    placeholder="lms-...",
                    advanced=True,
                    display_name="API Token",
                    tooltip="Bearer token for authentication",
                ),
                io.Combo.Input(
                    id="model_key",
                    options=[""],
                    default="",
                    display_name="Model",
                    tooltip="Select a model from the list (populated by JS widget)",
                ),
                io.Boolean.Input(
                    id="debug",
                    default=False,
                    advanced=True,
                    display_name="Debug",
                    tooltip="Enable detailed logging",
                ),
            ],
            outputs=[
                io.String.Output(
                    id="model_key",
                    display_name="Model Key",
                    tooltip="Selected model key",
                ),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(
        cls,
        host: str,
        port: int,
        model_key: str,
        api_token: str = "",
        debug: bool = False,
    ) -> io.NodeOutput:
        """Execute the model selector node.

        This method fetches the models list from LM Studio and returns
        the selected model key. Model information is displayed via
        ui.PreviewText.

        Args:
            host: LM Studio server host.
            port: LM Studio server port.
            model_key: Selected model key (from UI widget).
            api_token: Bearer token for authentication.
            debug: Enable detailed logging.

        Returns:
            io.NodeOutput with the selected model key.
        """
        debug = bool(debug)

        # Normalize inputs
        host = (host or "localhost").strip()
        port = int(port or 1234)
        api_token = str(api_token).strip() if api_token and api_token is not False else ""
        model_key = (model_key or "").strip()

        if not host:
            host = "localhost"

        # Fetch models list directly (bypass thread-local cache) because
        # the JS widget fetches via API in aiohttp thread, not in execution
        # thread — so the execution thread has no cached data.
        models_list, error = fetch_models_list(
            host, port, api_token, debug, bypass_cache=True
        )
        if error:
            if debug:
                print(f"[LM Studio Model Selector] {error}")
            return io.NodeOutput(
                "",
                ui=ui.PreviewText(error, cls=cls),
            )

        if not models_list:
            if debug:
                print("[LM Studio Model Selector] No models found in LM Studio")
            return io.NodeOutput(
                "",
                ui=ui.PreviewText(
                    "No models found — load a model in LM Studio",
                    cls=cls,
                ),
            )

        # Find selected model
        model = _find_model_by_key(models_list, model_key) if model_key else None

        if model_key and not model:
            if debug:
                print(
                    f"[LM Studio Model Selector] Model '{model_key}' not found in list"
                )
            return io.NodeOutput(
                "",
                ui=ui.PreviewText(
                    f"Model '{model_key}' not found in LM Studio model list",
                    cls=cls,
                ),
            )

        if model:
            info = _format_model_info(model)
            if debug:
                print(f"[LM Studio Model Selector] Selected: {model_key}")

            return io.NodeOutput(
                model_key,
                ui=ui.PreviewText(info, cls=cls),
            )

        # No model selected
        return io.NodeOutput(
            "",
            ui=ui.PreviewText("No model selected", cls=cls),
        )
