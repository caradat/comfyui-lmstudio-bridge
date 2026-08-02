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
                io.String.Input(
                    id="model_key",
                    default="",
                    display_name="Model Key",
                    tooltip="Model identifier (leave empty for auto-detect)",
                ),
                io.Combo.Input(
                    id="reasoning",
                    options=["off", "on", "low", "medium", "high"],
                    default="off",
                    display_name="Reasoning",
                    tooltip="Reasoning effort level",
                ),
                io.Float.Input(
                    id="temperature",
                    default=0.6,
                    min=0.0,
                    max=2.0,
                    step=0.1,
                    display_name="Temperature",
                    tooltip="Controls randomness in generation [0,1]",
                ),
                io.Float.Input(
                    id="top_p",
                    default=0.95,
                    min=0.0,
                    max=1.0,
                    step=0.01,
                    advanced=True,
                    display_name="Top P",
                    tooltip="Nucleus sampling minimum cumulative probability [0,1]",
                ),
                io.Int.Input(
                    id="top_k",
                    default=40,
                    min=0,
                    max=100,
                    step=1,
                    advanced=True,
                    display_name="Top K",
                    tooltip="Top-k sampling number of candidates",
                ),
                io.Float.Input(
                    id="repeat_penalty",
                    default=1.1,
                    min=0.0,
                    max=3.0,
                    step=0.1,
                    advanced=True,
                    display_name="Repeat Penalty",
                    tooltip="Repetition penalty (1.0 = no penalty, >1 reduces repetitions)",
                ),
                io.Int.Input(
                    id="max_output_tokens",
                    default=8192,
                    min=1,
                    max=1048576,
                    display_name="Max Output Tokens",
                    tooltip="Maximum number of tokens to generate",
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
    def validate_inputs(cls, **kwargs) -> bool | str:
        return validate_common_inputs(
            port=kwargs.get("port", DEFAULT_PORT),
            timeout_seconds=kwargs.get("timeout_seconds", 300),
            host=kwargs.get("host", DEFAULT_HOST),
            model_key=kwargs.get("model_key", ""),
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
        model_key="",
        reasoning="off",
        temperature=0.6,
        top_p=1.0,
        top_k=40,
        repeat_penalty=1.1,
        max_output_tokens=8192,
        max_image_dimension=2048,
        debug=False,
    ) -> io.NodeOutput:
        # 1. Normalize string inputs to prevent None/False issues
        prompt = (prompt or "").strip()
        system_prompt = (system_prompt or "You are a helpful AI assistant.").strip()
        previous_response_id = (previous_response_id or "").strip()
        host = (host or DEFAULT_HOST).strip()
        api_token = str(api_token).strip() if api_token and api_token is not False else ""
        model_key = (model_key or "").strip()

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
            "max_output_tokens": max_output_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "repeat_penalty": repeat_penalty,
        }

        # Conditionally include previous_response_id and set store
        if previous_response_id and previous_response_id.startswith("resp_"):
            payload["previous_response_id"] = previous_response_id
            payload["store"] = True
        elif previous_response_id == "start_chat":
            payload["store"] = True
        else:
            payload["store"] = False

        # Only add reasoning parameter if the model supports it
        if model_capabilities and model_capabilities.get("reasoning"):
            payload["reasoning"] = reasoning
            if debug:
                print(f"[LM Studio Bridge] Model supports reasoning. Sending parameter: {reasoning}")
        elif debug:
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
