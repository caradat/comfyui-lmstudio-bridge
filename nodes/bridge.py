"""LM Studio Bridge node — chat and generation."""

import copy
import time
import torch
from comfy_api.latest import io, ui

from ..core.config import DEFAULT_HOST, DEFAULT_PORT
from ..core.client import send_chat_request, fetch_models_list
from ..core.validation import is_valid_host, validate_common_inputs
from ..core.models import (
    ensure_model_loaded,
    get_effective_model,
    get_model_capabilities,
)
from ..core.image import process_image
from ..core.types import LMSConfig, LMS_CONFIG


class LMStudioBridgeNode(io.ComfyNode):
    """Integrates with LM Studio's REST API for local LLM inference."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioBridge",
            display_name="LM Studio Bridge",
            category="caradat",
            description="Integrates with LM Studio's REST API for local LLM inference.",
            inputs=[
                io.Image.Input(
                    id="images",
                    optional=True,
                    display_name="Images",
                    tooltip="Input images to include in the request",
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
                io.String.Input(
                    id="previous_response_id",
                    default="start_chat",
                    optional=True,
                    advanced=True,
                    display_name="Previous Response ID",
                    tooltip="Enter 'start_chat' to begin a new chat, 'resp_...' ID to continue, or leave empty to disable chat context.",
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
                LMS_CONFIG.Input(
                    id="config",
                    optional=True,
                    advanced=True,
                    display_name="Model Config",
                    tooltip="Configuration from LM Studio Model Config node. When connected, sampling parameters come from here; otherwise LM Studio defaults are used.",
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
                io.String.Output(
                    id="response_id",
                    display_name="Response ID",
                    tooltip="ID for continuing the chat conversation",
                ),
            ],
        )

    @classmethod
    def _resolve_config(cls, config=None):
        """Resolve LMS_CONFIG input to LMSConfig instance or None.

        Accepts LMSConfig object, dict (from ComfyUI serialization), or None.
        Returns None when config is not connected.
        """
        if config is None:
            return None
        if isinstance(config, LMSConfig):
            return config
        if isinstance(config, dict):
            return LMSConfig(**config)
        raise ValueError(f"Expected LMS_CONFIG, dict, or None, got {type(config).__name__}")

    @classmethod
    def validate_inputs(cls, **kwargs) -> bool | str:
        port = kwargs.get("port", DEFAULT_PORT)
        timeout_seconds = kwargs.get("timeout_seconds", 300)
        host = kwargs.get("host", DEFAULT_HOST)

        # Extract model_key from config if provided
        config = kwargs.get("config")
        model_key = ""
        if config is not None:
            if isinstance(config, LMSConfig):
                model_key = config.model_key or ""
            elif isinstance(config, dict):
                model_key = config.get("model_key", "") or ""

        return validate_common_inputs(
            port=port,
            timeout_seconds=timeout_seconds,
            host=host,
            model_key=model_key,
        )

    @classmethod
    def execute(
        cls,
        images=None,
        prompt="",
        system_prompt="",
        previous_response_id="",
        bypass=False,
        host="localhost",
        port=1234,
        timeout_seconds=600,
        api_token="",
        config=None,
        max_image_dimension=2048,
        debug=False,
    ) -> io.NodeOutput:
        # 1. Normalize string inputs to prevent None/False issues
        prompt = (prompt or "").strip()
        system_prompt = (system_prompt or "You are a helpful AI assistant.").strip()
        previous_response_id = (previous_response_id or "").strip()
        host = (host or DEFAULT_HOST).strip()
        api_token = str(api_token).strip() if api_token and api_token is not False else ""

        # Resolve config — may be None if Model Config node not connected
        cfg = cls._resolve_config(config)

        # model_key from config takes priority; fallback to empty string
        if cfg is not None:
            model_key = (cfg.model_key or "").strip()
        else:
            model_key = ""

        if debug:
            if cfg is not None:
                non_none_params = sum(
                    1
                    for v in [
                        cfg.temperature,
                        cfg.top_p,
                        cfg.top_k,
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
                        f"[LM Studio Bridge] Using simple config. "
                        f"Unset fields will use server defaults."
                    )
            else:
                print("[LM Studio Bridge] No config node connected. Using LM Studio defaults for sampling parameters.")

        # Parse image batch
        if images is not None:
            if isinstance(images, torch.Tensor):
                image_list = [images[i] for i in range(images.shape[0])]
            elif isinstance(images, list):
                image_list = images
            else:
                image_list = [images]
        else:
            image_list = []

        debug = bool(debug)

        # 2. Bypass mode: pass inputs directly to outputs without API call
        if bypass:
            if debug:
                print("[LM Studio Bridge] Bypass mode enabled - passing inputs directly to outputs")
            return io.NodeOutput(
                images,
                prompt,
                "Bypass mode enabled",
                previous_response_id if previous_response_id else "none",
                ui=ui.PreviewText(
                    f"Bypass Mode:\nPrompt: {prompt}\n\nSystem Prompt: {system_prompt}\n\nResponse ID: {previous_response_id if previous_response_id else 'none'}",
                    cls=cls,
                ),
            )

        # 3. Validate common inputs
        validation_result = validate_common_inputs(port, timeout_seconds, host, model_key)
        if validation_result is not True:
            return io.NodeOutput(
                images,
                validation_result,
                "",
                "",
                ui=ui.PreviewText(validation_result, cls=cls),
            )

        # 4. Determine which model to use
        # Single GET /models per execution cycle: the fetched list is passed through
        # the call chain (get_effective_model / fetch_models_list → ensure_model_loaded →
        # get_model_capabilities) to avoid redundant HTTP requests and state drift.
        effective_model = model_key
        cached_models_list = None

        if model_key:
            # Explicit model_key: validate it exists, capture models_list for later reuse
            if debug:
                print(f"[LM Studio Bridge] Using explicitly specified model: {model_key}")
            cached_models_list, error = fetch_models_list(host, port, api_token, debug)
            if not error:
                valid_keys = [m.get("key") for m in cached_models_list if isinstance(m, dict)]
                if model_key not in valid_keys:
                    error_msg = f"Error: Model key '{model_key}' not found in LM Studio. Available models: {', '.join(valid_keys)}"
                    return io.NodeOutput(
                        images,
                        error_msg,
                        "",
                        "",
                        ui=ui.PreviewText(error_msg, cls=cls),
                    )
        else:
            # Auto-detect: find the first loaded LLM, return (model_key, error, models_list)
            effective_model, error, cached_models_list = get_effective_model(
                host, port, model_key, api_token, debug
            )
            if error:
                print(f"[LM Studio Bridge] {error}")
                return io.NodeOutput(
                    images,
                    error,
                    "",
                    "",
                    ui=ui.PreviewText(error, cls=cls),
                )

        if not model_key and effective_model:
            model_key = effective_model

        # 5. Get model capabilities (reuses cached_models_list — no extra HTTP call)
        model_capabilities, error = get_model_capabilities(
            host, port, effective_model, api_token, debug, cached_models_list
        )
        if error:
            print(f"[LM Studio Bridge] {error}")
        
        if debug and model_capabilities:
            reasoning_raw = model_capabilities.get("reasoning")
            print(f"[LM Studio Bridge] DEBUG: raw reasoning capability = {reasoning_raw!r}")

        # 6. Process images if present
        processed_images = []
        for img in image_list:
            img_b64, img_mime = process_image(img, debug, max_image_dimension)
            if img_b64 is None or img_mime is None:
                return io.NodeOutput(
                    images,
                    "Image processing failed",
                    "",
                    "",
                    ui=ui.PreviewText("Image processing failed", cls=cls),
                )
            processed_images.append((img_b64, img_mime))

        # 6b. Check if model supports vision (images)
        if processed_images and model_capabilities:
            vision_supported = model_capabilities.get("vision", False)
            if not vision_supported:
                error_msg = (
                    f"Error: The model '{effective_model}' does not support image input. "
                    f"Please use a vision-capable model (e.g., with `capabilities.vision == true`) "
                    f"or send text-only prompts."
                )
                if debug:
                    print(f"[LM Studio Bridge] {error_msg}")
                return io.NodeOutput(
                    images,
                    error_msg,
                    "",
                    "",
                    ui=ui.PreviewText(error_msg, cls=cls),
                )

        # 7. Build input array for LM Studio API
        input_data = [{"type": "text", "content": prompt}]
        for img_b64, img_mime in processed_images:
            input_data.append(
                {"type": "image", "data_url": f"data:{img_mime};base64,{img_b64}"}
            )

        # 8. Prepare payload
        payload = {
            "model": effective_model,
            "input": input_data,
            "system_prompt": system_prompt,
        }
        if cfg is not None:
            # Only send parameters that are not None — None values let
            # LM Studio use its own server defaults.
            if cfg.temperature is not None:
                payload["temperature"] = cfg.temperature
            if cfg.top_p is not None:
                payload["top_p"] = cfg.top_p
            if cfg.top_k is not None:
                payload["top_k"] = cfg.top_k
            if cfg.repeat_penalty is not None:
                payload["repeat_penalty"] = cfg.repeat_penalty
            if cfg.max_output_tokens is not None:
                payload["max_output_tokens"] = cfg.max_output_tokens

            # Reasoning: send only if reasoning_enabled is not None
            # and model supports it.
            #
            # Model reasoning support types (from LM Studio capabilities):
            #   "effort"  -> values are "low", "medium", "high" (no "on"/"off" toggle)
            #   "toggle"  -> values are "on" / "off"
            #   boolean   -> legacy models (reasoning: true) -> use "on"/"off"
            #   list      -> array of supported values, e.g. ["low", "medium", "high"]
            if (
                cfg.reasoning_enabled is not None
                and model_capabilities
                and model_capabilities.get("reasoning")
            ):
                reasoning_info = model_capabilities["reasoning"]
                reasoning_value = None
                if isinstance(reasoning_info, dict):
                    reasoning_type = reasoning_info.get("type", "toggle")
                    if reasoning_type == "effort":
                        # Effort-based models use level values directly.
                        # Send the user's selected level (low/medium/high)
                        # instead of the legacy "on" value.
                        reasoning_value = (
                            cfg.reasoning_level
                            if cfg.reasoning_level
                            and cfg.reasoning_level not in ("on", "off")
                            else "low"
                        )
                    elif reasoning_type == "toggle":
                        reasoning_value = "on" if cfg.reasoning_enabled else "off"
                    else:
                        # Unknown type — default to toggle for compatibility
                        reasoning_value = "on" if cfg.reasoning_enabled else "off"
                elif isinstance(reasoning_info, list):
                    # List of supported reasoning values, e.g. ["low", "medium", "high"]
                    # Pick the first value (or user's selected level if it's in the list)
                    if cfg.reasoning_level and cfg.reasoning_level in reasoning_info:
                        reasoning_value = cfg.reasoning_level
                    elif reasoning_info:
                        reasoning_value = reasoning_info[0]  # e.g. "low"
                    else:
                        reasoning_value = None
                else:
                    # Legacy boolean reasoning support or other type -> use toggle
                    reasoning_value = "on" if cfg.reasoning_enabled else "off"
                
                if debug:
                    print(f"[LM Studio Bridge] DEBUG: reasoning type detected = {type(reasoning_info).__name__}, value={reasoning_value!r}")
                
                if reasoning_value is not None:
                    payload["reasoning"] = reasoning_value

            # Debug: log whether full config or simple config is used
            non_none_params = sum(
                1
                for v in [
                    cfg.temperature,
                    cfg.top_p,
                    cfg.top_k,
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
                    f"[LM Studio Bridge] Using simple config. "
                    f"Unset fields will use server defaults."
                )

        # Conditionally include previous_response_id and set store
        if previous_response_id and previous_response_id.startswith("resp_"):
            payload["previous_response_id"] = previous_response_id
            payload["store"] = True
        elif previous_response_id == "start_chat":
            payload["store"] = True
        else:
            payload["store"] = False

        if debug:
            if model_capabilities and model_capabilities.get("reasoning"):
                if cfg is not None:
                    reasoning_info = model_capabilities["reasoning"]
                    if isinstance(reasoning_info, dict):
                        reasoning_type = reasoning_info.get("type", "toggle")
                        if reasoning_type == "effort":
                            debug_value = (
                                cfg.reasoning_level
                                if cfg.reasoning_level
                                and cfg.reasoning_level not in ("on", "off")
                                else "low"
                            )
                        else:
                            debug_value = "on" if cfg.reasoning_enabled else "off"
                    else:
                        reasoning_type = "toggle (boolean)"
                        debug_value = "on" if cfg.reasoning_enabled else "off"
                    print(f"[LM Studio Bridge] Model supports reasoning (type={reasoning_type}). Sending: reasoning={debug_value}")
                else:
                    print("[LM Studio Bridge] Model supports reasoning, but no config node connected — not sending reasoning parameter.")
            else:
                print("[LM Studio Bridge] Model does not support reasoning. Parameter will not be sent.")

        # 9. Ensure the model is loaded in LM Studio
        # Pass cached_models_list so ensure_model_loaded can check loaded_instances
        # without making another GET /models call. The module-level _model_loaded_cache
        # in client.py prevents redundant POST /models/load calls within 60 seconds.
        if debug:
            print(f"[LM Studio Bridge] Ensuring model '{effective_model}' is loaded...")
        try:
            ensure_model_loaded(
                host, port, effective_model, api_token, debug, timeout=timeout_seconds,
                models_list=cached_models_list,
            )
        except Exception as e:
            error_msg = f"Model loading failed: {e}"
            if debug:
                print(f"[LM Studio Bridge] {error_msg}")
            return io.NodeOutput(
                images,
                error_msg,
                "",
                "",
                ui=ui.PreviewText(error_msg, cls=cls),
            )

        # Brief pause to allow LM Studio to finalize model state
        time.sleep(0.5)

        # 10. Debug logging (truncated payload)
        if debug:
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
                        if len(data_url) > 100:
                            item["data_url"] = (
                                data_url[:50] + "...[TRUNCATED]..." + data_url[-50:]
                            )
            print(f"[LM Studio Bridge] Payload: {debug_payload}")

        # 11. Build request headers
        headers = {"Content-Type": "application/json"}
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"

        # 12. Send the request
        data, error, status_code = send_chat_request(
            host, port, payload, headers, timeout_seconds, debug
        )
        if error:
            print(f"[LM Studio Bridge] {error}")
            return io.NodeOutput(
                images,
                error,
                "",
                "",
                ui=ui.PreviewText(error, cls=cls),
            )

        # 13. Parse response
        message_output = ""
        reasoning_output = ""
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

        response_id = data.get("response_id", "")
        if not response_id and debug:
            print(
                "[LM Studio Bridge] Warning: API did not return a response_id. Subsequent chat continuation may fail."
            )

        return io.NodeOutput(
            images,
            message_output,
            reasoning_output,
            response_id,
            ui=ui.PreviewText(
                f"Reasoning:\n{reasoning_output}\n\nMessage:\n{message_output}\n\nResponse ID: {response_id}",
                cls=cls,
            ),
        )
