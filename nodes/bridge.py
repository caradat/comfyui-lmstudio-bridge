"""LM Studio Bridge node — chat and generation."""

import copy
import threading
import time

import torch
from comfy_api.latest import io, ui
from comfy_api.v0_0_2 import ComfyAPISync

from ..core.client import fetch_models_list, send_chat_request
from ..core.config import DEFAULT_HOST, DEFAULT_PORT, resolve_api_token
from ..core.image import process_image
from ..core.models import (
    ensure_model_loaded,
    get_effective_model,
    get_model_capabilities,
    get_model_metadata,
)
from ..core.types import (
    LMS_INFERENCE_CONFIG,
    LMS_LOAD_CONFIG,
    LMS_RESPONSE,
    LMSInferenceConfig,
    LMSLoadConfig,
)
from ..core.validation import validate_common_inputs

# Global progress reporter; mutable progress state is local to each execution thread.
_api_sync = ComfyAPISync()
_progress_local = threading.local()


def _get_progress_state() -> dict:
    state = getattr(_progress_local, "state", None)
    if state is None:
        state = {"progress": 0.0, "status": ""}
        _progress_local.state = state
    return state


def _progress_callback(progress: float, status: str) -> None:
    """Report progress to ComfyUI UI.

    Reports when progress increases by at least 0.005 (0.5%) or when
    status message changes, to ensure smooth updates during generation
    while avoiding excessive UI refreshes.

    Args:
        progress: Float between 0.0 and 1.0.
        status: Human-readable status message.
    """
    state = _get_progress_state()
    prev = state["progress"]
    if progress > prev + 0.005 or (
        progress <= prev + 0.005 and status != state.get("status", "")
    ):
        _api_sync.execution.set_progress(value=progress, max_value=1.0)
        state["progress"] = progress
        state["status"] = status


class LMStudioBridgeNode(io.ComfyNode):
    """Integrates with LM Studio's REST API for local LLM inference."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioBridge",
            display_name="LM Studio Bridge",
            category="caradat/LMStudio",
            description="Integrates with LM Studio's REST API for local LLM inference.",
            inputs=[
                io.Image.Input(
                    id="images",
                    optional=True,
                    display_name="Images",
                    tooltip="Input images to include in the request",
                ),
                LMS_LOAD_CONFIG.Input(
                    id="load_config",
                    optional=True,
                    advanced=True,
                    display_name="Load Config",
                    tooltip="Optional: load parameters passthrough (context_length, flash_attention…). If disconnected, uses LM Studio defaults.",
                ),
                LMS_INFERENCE_CONFIG.Input(
                    id="inference_config",
                    optional=True,
                    advanced=True,
                    display_name="Inference Config",
                    tooltip="Inference parameters (temperature, top_p, etc.). If disconnected, LM Studio defaults are used.",
                ),
                io.String.Input(
                    id="prompt",
                    default="Make the image description. Return only a clean detailed prompt:",
                    display_name="Prompt",
                    tooltip="Text prompt to send to the model",
                ),
                io.String.Input(
                    id="system_prompt",
                    default="You are a helpful AI assistant.",
                    display_name="System Prompt",
                    tooltip="System message that sets model behavior",
                ),
                LMS_RESPONSE.Input(
                    id="previous_response",
                    optional=True,
                    display_name="Previous Response",
                    tooltip="Link to the Response output of a previous Bridge node to continue chat context. If disconnected, starts a new conversation.",
                ),
                io.Boolean.Input(
                    id="bypass",
                    default=False,
                    display_name="Bypass API",
                    tooltip="If enabled, bypass LM Studio API and pass inputs directly to outputs",
                ),
                io.String.Input(
                    id="host",
                    default=DEFAULT_HOST,
                    display_name="Host",
                    tooltip="LM Studio server host address",
                ),
                io.Int.Input(
                    id="port",
                    default=DEFAULT_PORT,
                    min=1,
                    max=65535,
                    display_name="Port",
                    tooltip="LM Studio server port",
                ),
                io.Int.Input(
                    id="timeout_seconds",
                    default=600,
                    min=60,
                    max=3600,
                    step=1,
                    advanced=True,
                    display_name="Timeout",
                    tooltip="Request timeout in seconds",
                ),
                io.String.Input(
                    id="api_token",
                    default="",
                    multiline=False,
                    placeholder="lms-...",
                    advanced=True,
                    display_name="API Token",
                    tooltip="Bearer token for authentication",
                ),
                io.Boolean.Input(
                    id="store",
                    default=False,
                    display_name="Store Chat",
                    tooltip="Whether to store the chat and return a response_id for continuation. Default false (no storage).",
                ),
                io.Int.Input(
                    id="max_image_dimension",
                    default=2048,
                    min=256,
                    max=4096,
                    step=256,
                    advanced=True,
                    display_name="Max Image Dimension",
                    tooltip="Maximum dimension for input images (larger images will be resized)",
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
                io.Image.Output(
                    id="images",
                    display_name="Images",
                    tooltip="Pass-through the input image for downstream processing",
                ),
                LMS_LOAD_CONFIG.Output(
                    id="load_config",
                    display_name="Load Config",
                    tooltip="Passthrough load config (context_length, flash_attention…)",
                ),
                LMS_INFERENCE_CONFIG.Output(
                    id="inference_config",
                    display_name="Inference Config",
                    tooltip="Passthrough inference config (model_key may be updated)",
                ),
                io.String.Output(
                    id="message",
                    display_name="Message",
                    tooltip="Generated message from the model",
                ),
                io.String.Output(
                    id="reasoning",
                    display_name="Reasoning",
                    tooltip="Model's reasoning process (if supported)",
                ),
                LMS_RESPONSE.Output(
                    id="response",
                    display_name="Response",
                    tooltip="Full LM Studio API response object (includes output, stats, response_id, etc.)",
                ),
            ],
        )

    @classmethod
    def _resolve_load_config(cls, load_config=None):
        """Resolve LMS_LOAD_CONFIG input to LMSLoadConfig instance or None.

        Accepts LMSLoadConfig object, dict (from ComfyUI serialization), or None.
        Returns None when load_config is not connected.
        """
        if load_config is None:
            return None
        if isinstance(load_config, LMSLoadConfig):
            return load_config
        if isinstance(load_config, dict):
            return LMSLoadConfig(**load_config)
        raise ValueError(
            f"Expected LMS_LOAD_CONFIG, dict, or None, got {type(load_config).__name__}"
        )

    @classmethod
    def _resolve_inference_config(cls, inference_config=None):
        """Resolve LMS_INFERENCE_CONFIG input to LMSInferenceConfig instance or None.

        Accepts LMSInferenceConfig object, dict (from ComfyUI serialization), or None.
        Returns None when inference_config is not connected.
        """
        if inference_config is None:
            return None
        if isinstance(inference_config, LMSInferenceConfig):
            return inference_config
        if isinstance(inference_config, dict):
            return LMSInferenceConfig(**inference_config)
        raise ValueError(
            f"Expected LMS_INFERENCE_CONFIG, dict, or None, got {type(inference_config).__name__}"
        )

    @classmethod
    def validate_inputs(cls, **kwargs) -> bool | str:
        port = kwargs.get("port", DEFAULT_PORT)
        timeout_seconds = kwargs.get("timeout_seconds", 300)
        host = kwargs.get("host", DEFAULT_HOST)

        # Extract model_key from inference_config if provided
        inference_config = kwargs.get("inference_config")
        model_key = ""
        if inference_config is not None:
            if isinstance(inference_config, LMSInferenceConfig):
                model_key = inference_config.model_key or ""
            elif isinstance(inference_config, dict):
                model_key = inference_config.get("model_key", "") or ""

        return validate_common_inputs(
            port=port,
            timeout_seconds=timeout_seconds,
            host=host,
            model_key=model_key,
        )

    # ------------------------------------------------------------------
    # Private helpers – each returns data or error according to contract
    # ------------------------------------------------------------------

    @classmethod
    def _normalize_inference_inputs(
        cls,
        prompt,
        system_prompt,
        previous_response,
        host,
        api_token,
        inference_config,
        debug,
    ):
        """Normalize all string inputs and resolve inference_config/model_key.

        Extracts response_id from previous_response dict if provided.

        Returns: (prompt, system_prompt, response_id, host, api_token, cfg, model_key)
        """
        prompt = (prompt or "").strip()
        system_prompt = (system_prompt or "You are a helpful AI assistant.").strip()
        # Extract response_id from previous_response dict
        response_id = ""
        if previous_response and isinstance(previous_response, dict):
            response_id = previous_response.get("response_id", "")
            if not isinstance(response_id, str):
                response_id = str(response_id)
            response_id = response_id.strip()
        host = (host or DEFAULT_HOST).strip()
        api_token = resolve_api_token(api_token)

        cfg = cls._resolve_inference_config(inference_config)
        model_key = (cfg.model_key or "").strip() if cfg is not None else ""
        # No debug output here – configuration logging is done once in _build_payload
        return (
            prompt,
            system_prompt,
            response_id,
            host,
            api_token,
            cfg,
            model_key,
        )

    @classmethod
    def _parse_image_batch(cls, images) -> list[torch.Tensor]:
        """Convert any valid image input into a list of tensors."""
        if images is None:
            return []
        if isinstance(images, torch.Tensor):
            return [images[i] for i in range(images.shape[0])]
        if isinstance(images, list):
            return images
        return [images]

    @classmethod
    def _handle_bypass_mode(
        cls,
        images,
        load_config,
        inference_config,
        prompt,
        system_prompt,
        previous_response,
        debug,
    ):
        """Return a bypass NodeOutput that passes inputs directly to outputs."""
        if debug:
            print(
                "[LM Studio Bridge] Bypass mode enabled - passing inputs directly to outputs"
            )
        # Extract response_id from previous_response if provided
        response_id = ""
        if previous_response and isinstance(previous_response, dict):
            response_id = previous_response.get("response_id", "")
            if not isinstance(response_id, str):
                response_id = str(response_id)
        load_output = load_config.to_dict() if load_config else None
        inf_output = None  # bypass doesn't produce inference_config
        return io.NodeOutput(
            images,
            load_output,
            inf_output,
            prompt,
            "Bypass mode enabled",
            {"response_id": response_id, "output": [], "store": False},
            ui=ui.PreviewText(
                f"Bypass Mode:\nPrompt: {prompt}\n\nSystem Prompt: {system_prompt}\n\nResponse ID: {response_id}",
                cls=cls,
            ),
        )

    @classmethod
    def _validate_network_inputs(
        cls, port, timeout_seconds, host, model_key
    ) -> str | None:
        """Validate network inputs; return error string or None if OK."""
        result = validate_common_inputs(port, timeout_seconds, host, model_key)
        # validate_common_inputs returns True on success; convert to None
        return None if result is True else result

    @classmethod
    def _resolve_model(cls, model_key, host, port, api_token, debug):
        """Determine effective model key and fetch/cache model list.

        Returns: (effective_model, models_list, error)
        """
        models_list = None
        if model_key:
            # Explicit model: verify it exists
            if debug:
                print(
                    f"[LM Studio Bridge] Using explicitly specified model: {model_key}"
                )
            models_list, error = fetch_models_list(host, port, api_token, debug)
            if error:
                # fetch error is treated as fatal here
                return model_key, models_list, error
            valid_keys = [m.get("key") for m in models_list if isinstance(m, dict)]
            if debug and models_list:
                # Only print info for the selected model, not the full catalog
                for m in models_list:
                    if isinstance(m, dict) and m.get("key") == model_key:
                        mkey = m.get("key", "unknown")
                        mname = m.get("display_name", "")
                        mtype = m.get("type", "unknown")
                        loaded = len(m.get("loaded_instances", []))
                        ctx = m.get("max_context_length", "N/A")
                        caps = m.get("capabilities", {})
                        print(
                            f"  [{mtype}] key={mkey} name={mname} "
                            f"loaded_instances={loaded} max_context={ctx} capabilities={caps!r}"
                        )
                        break
            if model_key not in valid_keys:
                error_msg = (
                    f"Error: Model key '{model_key}' not found in LM Studio. "
                    f"Available models: {', '.join(valid_keys)}"
                )
                return model_key, models_list, error_msg
            return model_key, models_list, None

        # Auto-detect: get_effective_model returns (model_id, error, models_list)
        effective_model, error, models_list = get_effective_model(
            host, port, model_key, api_token, debug
        )
        # Reorder to (effective_model, models_list, error)
        if debug and models_list and effective_model:
            # Only print info for the resolved model, not the full catalog
            for m in models_list:
                if isinstance(m, dict) and m.get("key") == effective_model:
                    mkey = m.get("key", "unknown")
                    mname = m.get("display_name", "")
                    mtype = m.get("type", "unknown")
                    loaded = len(m.get("loaded_instances", []))
                    ctx = m.get("max_context_length", "N/A")
                    caps = m.get("capabilities", {})
                    print(
                        f"  [{mtype}] key={mkey} name={mname} "
                        f"loaded_instances={loaded} max_context={ctx} capabilities={caps!r}"
                    )
                    break
        return effective_model, models_list, error

    @classmethod
    def _get_model_capabilities(
        cls, effective_model, host, port, api_token, debug, models_list
    ):
        """Retrieve model capabilities; never raises, returns empty dict on error."""
        capabilities, error = get_model_capabilities(
            host, port, effective_model, api_token, debug, models_list
        )
        if error:
            print(f"[LM Studio Bridge] {error}")
            return {}
        if debug and capabilities:
            print(
                f"[LM Studio Bridge] DEBUG: === Model capabilities for '{effective_model}' ==="
            )
            for cap_key, cap_val in capabilities.items():
                print(f"  {cap_key}: {cap_val!r}")
            print("[LM Studio Bridge] DEBUG: === End of model capabilities ===")
        return capabilities

    @classmethod
    def _process_images(
        cls, image_list, model_capabilities, effective_model, debug, max_image_dimension
    ):
        """Process image tensors into base64 strings and verify vision support.

        Returns: (processed_images, error)
        """
        processed = []
        for img in image_list:
            img_b64, img_mime = process_image(img, debug, max_image_dimension)
            if img_b64 is None or img_mime is None:
                return None, "Image processing failed"
            processed.append((img_b64, img_mime))

        # Vision capability check
        if processed and model_capabilities:
            if not model_capabilities.get("vision", False):
                error_msg = (
                    f"Error: The model '{effective_model}' does not support image input. "
                    f"Please use a vision-capable model (e.g., with `capabilities.vision == true`) "
                    f"or send text-only prompts."
                )
                if debug:
                    print(f"[LM Studio Bridge] {error_msg}")
                return None, error_msg

        return processed, None

    @classmethod
    def _build_input_data(cls, prompt, processed_images):
        """Build the 'input' list for the LM Studio API payload."""
        input_data = [{"type": "text", "content": prompt}]
        for img_b64, img_mime in processed_images:
            input_data.append(
                {"type": "image", "data_url": f"data:{img_mime};base64,{img_b64}"}
            )
        return input_data

    @classmethod
    def _resolve_reasoning_value(cls, model_capabilities, cfg, debug):
        """Determines the reasoning parameter value based on model capabilities and config.

        Supports all reasoning formats documented in models.py:
          1. True/False (bool)                  → toggle on/off
          2. {"type": "toggle"}                 → toggle on/off
          3. {"type": "effort"}                 → effort (level from reasoning_level)
          4. ["low", "medium", "high"]          → list of allowed values
          5. {"allowed_options": [...], "default": ...}  → named list with default
          6. {"type": "list", "values": [...]}  → named list
          7. {"allowed_options": ["on"]}        → single mandatory value (no toggle)
          8. {"allowed_options": ["off", "on"]} → toggle-style list
          9. Absent from capabilities           → no reasoning support

        Returns a string value for the payload, or None (parameter not sent).
        """
        # --- No config or reasoning not configured ---
        if cfg is None or cfg.reasoning_enabled is None:
            return None

        # --- Model does not support reasoning at all ---
        if not model_capabilities or not model_capabilities.get("reasoning"):
            return None

        reasoning_info = model_capabilities["reasoning"]

        # --- Categorise the format ---
        if isinstance(reasoning_info, bool):
            rtype = "toggle"
        elif isinstance(reasoning_info, list):
            rtype = "list"
        elif isinstance(reasoning_info, dict):
            explicit_type = reasoning_info.get("type")
            if explicit_type in ("toggle", "effort"):
                rtype = explicit_type
            elif explicit_type == "list":
                rtype = "list_with_values"
            elif "allowed_options" in reasoning_info:
                rtype = "allowed_options"
            else:
                if debug:
                    print(
                        "[LM Studio Bridge] Unknown reasoning capability format, "
                        "omitting the reasoning parameter."
                    )
                rtype = "unknown"
        else:
            rtype = "unknown"

        if debug:
            print(
                f"[LM Studio Bridge] Reasoning format: {rtype} (raw: {reasoning_info!r})"
            )

        # --- Helper: extract list of allowed values ---
        def _get_allowed_values(info):
            if isinstance(info, list):
                return info
            if isinstance(info, dict):
                return info.get("allowed_options") or info.get("values") or []
            return []

        # --- Case: reasoning disabled by user ---
        if cfg.reasoning_enabled is False:
            # Only send 'off' if the model explicitly accepts it
            if rtype == "toggle":
                return "off"
            if rtype == "allowed_options":
                allowed = _get_allowed_values(reasoning_info)
                if allowed and "off" in allowed:
                    return "off"
            if rtype == "effort":
                if debug:
                    print(
                        "[LM Studio Bridge] Reasoning 'off' is unavailable for this "
                        "effort model; using the lowest effort 'low'."
                    )
                return "low"
            if rtype in ("list", "list_with_values", "allowed_options"):
                allowed = _get_allowed_values(reasoning_info)
                if "low" in allowed:
                    if debug:
                        print(
                            "[LM Studio Bridge] Reasoning 'off' is unavailable; "
                            "using the lowest supported effort 'low'."
                        )
                    return "low"
            # Other formats cannot be disabled safely; omitting selects the model default.
            if debug:
                print(
                    "[LM Studio Bridge] Reasoning disabled, but model does not support 'off'. "
                    "Skipping reasoning parameter."
                )
            return None

        # --- Reasoning enabled: select appropriate value ---
        if rtype == "toggle":
            return "on"

        if rtype == "effort":
            level = cfg.reasoning_level  # None when "Default"
            if level is None:
                # Omission selects the model default, which may consume a much
                # larger reasoning budget. Explicit activation starts at "low".
                return "low"
            if level not in ("on", "off"):
                return level
            if debug:
                print(
                    f"[LM Studio Bridge] Effort model: invalid level '{level}', "
                    f"falling back to 'low'."
                )
            return "low"

        # List (explicit array of strings), list_with_values, or allowed_options
        if rtype in ("list", "list_with_values", "allowed_options"):
            allowed = _get_allowed_values(reasoning_info)
            if not allowed:
                return None

            # If the allowed list contains only 'on' (single mandatory value),
            # we must send that value — treat as non-toggle.
            if len(allowed) == 1 and allowed[0] == "on":
                return "on"

            # Prefer user-selected level if present and valid
            if cfg.reasoning_level and cfg.reasoning_level in allowed:
                return cfg.reasoning_level

            # Use model's default if available
            if isinstance(reasoning_info, dict):
                default_val = reasoning_info.get("default")
                if default_val and default_val in allowed:
                    if debug:
                        print(f"[LM Studio Bridge] Using model default: {default_val}")
                    return default_val

            # Fall back to first supported value
            fallback = allowed[0]
            if debug:
                print(
                    f"[LM Studio Bridge] Reasoning level not specified or invalid, "
                    f"using first supported value: {fallback}"
                )
            return fallback

        # Unknown formats must not receive invented toggle values.
        if debug:
            print(
                f"[LM Studio Bridge] Unknown reasoning type '{rtype}', "
                "omitting the reasoning parameter."
            )
        return None

    @classmethod
    def _build_payload(
        cls,
        effective_model,
        input_data,
        system_prompt,
        cfg,
        previous_response,
        model_capabilities,
        debug,
        store=True,
    ):
        """Assemble the full JSON payload for the chat completion request.

        Args:
            effective_model: The model identifier to use.
            input_data: The input list for the API.
            system_prompt: System message.
            cfg: LMSInferenceConfig or None.
            previous_response: Dict with 'response_id' for context continuation, or None.
            model_capabilities: Model capability dict.
            debug: Whether to print debug messages.

        Returns:
            The payload dict for the API request.
        """
        payload = {
            "model": effective_model,
            "input": input_data,
            "system_prompt": system_prompt,
        }

        if cfg is not None:
            # Add sampling parameters only when explicitly set
            if cfg.temperature is not None:
                payload["temperature"] = cfg.temperature
            if cfg.top_p is not None:
                payload["top_p"] = cfg.top_p
            if cfg.top_k is not None:
                payload["top_k"] = cfg.top_k
            if cfg.min_p is not None:
                payload["min_p"] = cfg.min_p
            if cfg.repeat_penalty is not None:
                payload["repeat_penalty"] = cfg.repeat_penalty
            if cfg.max_output_tokens is not None:
                payload["max_output_tokens"] = cfg.max_output_tokens

            # Reasoning parameter
            reasoning_value = cls._resolve_reasoning_value(
                model_capabilities, cfg, debug
            )
            if reasoning_value is not None:
                payload["reasoning"] = reasoning_value

            # One-time config debug (full vs simple)
            if debug:
                non_none_params = sum(
                    1
                    for v in [
                        cfg.temperature,
                        cfg.top_p,
                        cfg.top_k,
                        cfg.min_p,
                        cfg.repeat_penalty,
                        cfg.max_output_tokens,
                    ]
                    if v is not None
                )
                if non_none_params >= 5:
                    print(
                        f"[LM Studio Bridge] Using full config: "
                        f"temperature={cfg.temperature}, top_p={cfg.top_p}, "
                        f"top_k={cfg.top_k}, max_output_tokens={cfg.max_output_tokens}"
                    )
                else:
                    print(
                        "[LM Studio Bridge] Using simple config. "
                        "Unset fields will use server defaults."
                    )

                # Reasoning sending debug (the block that was previously duplicated)
                if model_capabilities and model_capabilities.get("reasoning"):
                    reasoning_info = model_capabilities["reasoning"]
                    if isinstance(reasoning_info, dict):
                        rtype = reasoning_info.get("type", "toggle")
                    else:
                        rtype = "toggle (boolean)"
                    if reasoning_value is not None:
                        print(
                            f"[LM Studio Bridge] Model supports reasoning "
                            f"(type={rtype}). Sending: reasoning={reasoning_value}"
                        )
                    else:
                        print(
                            "[LM Studio Bridge] Model supports reasoning, "
                            "but reasoning value could not be determined."
                        )
                else:
                    print(
                        "[LM Studio Bridge] Model does not support reasoning. "
                        "Parameter will not be sent."
                    )
        else:
            if debug:
                print(
                    "[LM Studio Bridge] No config node connected. "
                    "Using LM Studio defaults for sampling parameters."
                )

        # Chat history/state controls
        if previous_response and isinstance(previous_response, dict):
            prev_id = previous_response.get("response_id", "")
            if isinstance(prev_id, str) and prev_id.startswith("resp_"):
                payload["previous_response_id"] = prev_id
        # store controlled by user input (default false for stateless by default)
        payload["store"] = store

        return payload

    @classmethod
    def _ensure_model_loaded(
        cls,
        effective_model,
        host,
        port,
        api_token,
        debug,
        timeout_seconds,
        models_list,
        progress_callback=None,
    ):
        """Ensure the requested model is loaded; returns error string or None.

        Args:
            progress_callback: Optional callable for progress reporting.
        """
        if debug:
            print(f"[LM Studio Bridge] Ensuring model '{effective_model}' is loaded...")
        try:
            # The boolean return value is intentionally ignored (backward compatibility)
            ensure_model_loaded(
                host,
                port,
                effective_model,
                api_token,
                debug,
                timeout=timeout_seconds,
                models_list=models_list,
                progress_callback=progress_callback,
            )
        except Exception as e:
            error_msg = f"Model loading failed: {e}"
            if debug:
                print(f"[LM Studio Bridge] {error_msg}")
            return error_msg
        return None

    @classmethod
    def _log_debug_payload(cls, payload):
        """Print a truncated copy of the payload for debugging."""
        debug_payload = copy.deepcopy(payload)
        if "input" in debug_payload and isinstance(debug_payload["input"], list):
            for item in debug_payload["input"]:
                if isinstance(item, dict) and item.get("type") == "text":
                    content = item.get("content", "")
                    if len(content) > 100:
                        item["content"] = (
                            content[:50] + "...[TRUNCATED]..." + content[-50:]
                        )
                elif isinstance(item, dict) and item.get("type") == "image":
                    data_url = item.get("data_url", "")
                    item["data_url"] = (
                        f"<redacted image data URL; length={len(data_url)}>"
                    )
        print(f"[LM Studio Bridge] Payload: {debug_payload}")

    @classmethod
    def _build_headers(cls, api_token):
        """Build HTTP headers, optionally including Bearer auth."""
        headers = {"Content-Type": "application/json"}
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"
        return headers

    @classmethod
    def _send_chat_request(
        cls,
        host,
        port,
        payload,
        headers,
        timeout_seconds,
        debug,
    ):
        """Send a non-streaming chat request and return the result.

        Returns: (data, error)
        """
        data, error, _ = send_chat_request(
            host,
            port,
            payload,
            headers,
            timeout_seconds,
            debug,
        )
        return data, error

    @classmethod
    def _parse_response(cls, images, load_config, inference_config, data, debug):
        """Extract message, reasoning from API response and return full data.

        Args:
            images: Input images for passthrough.
            load_config: LMSLoadConfig or None.
            inference_config: LMSInferenceConfig or None.
            data: Full API response dict.
            debug: Whether to print debug messages.

        Returns:
            io.NodeOutput with images, configs, message, reasoning, and full response.
        """
        reasoning_output = ""
        message_output = ""
        if "output" in data:
            for item in data["output"]:
                if item.get("type") == "reasoning":
                    reasoning_output += item.get("content", "")
                if item.get("type") == "message":
                    message_output += item.get("content", "")
        else:
            message_output = "Unexpected response format from server."

        if not reasoning_output:
            reasoning_output = "No reasoning generated."
        if not message_output:
            message_output = "No message generated."

        reasoning_output = reasoning_output.strip()
        message_output = message_output.strip()

        if debug:
            preview_reasoning = (
                reasoning_output[:200] + "..."
                if len(reasoning_output) > 200
                else reasoning_output
            )
            preview_message = (
                message_output[:200] + "..."
                if len(message_output) > 200
                else message_output
            )
            print(f"[LM Studio Bridge] Reasoning output: {preview_reasoning}")
            print(f"[LM Studio Bridge] Generated message: {preview_message}")

        load_output = load_config.to_dict() if load_config else None
        inf_output = inference_config.to_dict() if inference_config else None
        return io.NodeOutput(
            images,
            load_output,
            inf_output,
            message_output,
            reasoning_output,
            data,
            ui=ui.PreviewText(
                f"Reasoning:\n{reasoning_output}\n\nMessage:\n{message_output}\n\nResponse: {data}",
                cls=cls,
            ),
        )

    @classmethod
    def _error_output(cls, images, load_config, error_message):
        """Create a NodeOutput carrying an error message."""
        load_output = load_config.to_dict() if load_config else None
        inf_output = None
        error_response = {
            "error": error_message,
            "output": [],
            "response_id": "",
            "store": False,
        }
        return io.NodeOutput(
            images,
            load_output,
            inf_output,
            error_message,
            "",
            error_response,
            ui=ui.PreviewText(error_message, cls=cls),
        )

    # ------------------------------------------------------------------
    # Main execution orchestrator
    # ------------------------------------------------------------------

    @classmethod
    def execute(
        cls,
        images=None,
        load_config=None,
        inference_config=None,
        prompt="",
        system_prompt="",
        previous_response=None,
        bypass=False,
        host="localhost",
        port=1234,
        timeout_seconds=600,
        api_token="",
        store=False,
        max_image_dimension=2048,
        debug=False,
    ) -> io.NodeOutput:
        # Reset progress tracking for this execution thread.
        _progress_local.state = {"progress": 0.0, "status": ""}

        # Resolve configs
        load_cfg = cls._resolve_load_config(load_config)
        inf_cfg = cls._resolve_inference_config(inference_config)

        # Phase 1: Normalize inputs & parse image batch
        prompt, system_prompt, response_id, host, api_token, cfg, model_key = (
            cls._normalize_inference_inputs(
                prompt,
                system_prompt,
                previous_response,
                host,
                api_token,
                inf_cfg,
                debug,
            )
        )
        image_list = cls._parse_image_batch(images)
        debug = bool(debug)

        # Phase 2: Bypass mode
        if bypass:
            return cls._handle_bypass_mode(
                images,
                load_cfg,
                inf_cfg,
                prompt,
                system_prompt,
                previous_response,
                debug,
            )

        # Phase 3: Input validation
        _progress_callback(0.05, "Validating inputs...")
        error = cls._validate_network_inputs(port, timeout_seconds, host, model_key)
        if error:
            _progress_callback(0.0, "Validation error")
            return cls._error_output(images, load_cfg, error)

        # Phase 4: Model resolution
        _progress_callback(0.15, "Resolving model...")
        effective_model, models_list, error = cls._resolve_model(
            model_key, host, port, api_token, debug
        )
        if error:
            _progress_callback(0.0, "Model resolution error")
            return cls._error_output(images, load_cfg, error)

        # Phase 5: Model capabilities (non-fatal – returns {} on error)
        model_capabilities = cls._get_model_capabilities(
            effective_model, host, port, api_token, debug, models_list
        )

        # Phase 6: Process images
        processed_images, error = cls._process_images(
            image_list, model_capabilities, effective_model, debug, max_image_dimension
        )
        if error:
            return cls._error_output(images, load_cfg, error)

        # Phase 7: Build input data and full payload
        input_data = cls._build_input_data(prompt, processed_images)
        payload = cls._build_payload(
            effective_model,
            input_data,
            system_prompt,
            cfg,
            previous_response,
            model_capabilities,
            debug,
            store=store,
        )

        # Phase 8: Ensure model is loaded with progress reporting
        # Progress during preload is capped at 0.5 so the final response
        # phase remains visually distinct from model preparation.
        _progress_callback(0.1, "Starting...")
        load_error = cls._ensure_model_loaded(
            effective_model,
            host,
            port,
            api_token,
            debug,
            timeout_seconds,
            models_list,
            _progress_callback,
        )
        if load_error:
            return cls._error_output(images, load_cfg, load_error)

        # Heartbeat during the 0.5s delay after model load to keep the
        # progress bar visually alive (LM Studio needs ~0.5s to finalise
        # model state after ensure_model_loaded completes).
        # Keep the post-load heartbeat below the response phase's range.
        # This also avoids reporting completion before the chat request starts.
        heartbeat_interval = 0.1
        heartbeat_count = 0
        progress_state = _get_progress_state()
        while heartbeat_count < 5:
            progress_state["progress"] = min(progress_state["progress"] + 0.05, 0.5)
            _api_sync.execution.set_progress(
                value=progress_state["progress"], max_value=1.0
            )
            time.sleep(heartbeat_interval)
            heartbeat_count += 1

        # Phase 9: Debug log of model load metadata and request payload
        if debug:
            meta = get_model_metadata(host, port, effective_model)
            if meta:
                instance_id = meta.get("instance_id", "N/A")
                load_time = meta.get("load_time_seconds", "N/A")
                ctx_len = meta.get("load_config", {}).get("context_length", "N/A")
                print(
                    f"[LM Studio Bridge] Model loaded: "
                    f"instance_id={instance_id}, "
                    f"load_time={load_time}s, "
                    f"context_length={ctx_len}"
                )
            else:
                print("[LM Studio Bridge] Model loaded (metadata not available)")

        # Phase 10: Debug log of the request payload
        if debug:
            cls._log_debug_payload(payload)

        # Phase 11: Send request (non-streaming)
        headers = cls._build_headers(api_token)
        data, error = cls._send_chat_request(
            host,
            port,
            payload,
            headers,
            timeout_seconds,
            debug,
        )
        if error:
            return cls._error_output(images, load_cfg, error)

        # Phase 12: Parse and return the response
        # Ensure final progress is reported
        _progress_callback(1.0, "Complete")
        return cls._parse_response(images, load_cfg, inf_cfg, data, debug)
