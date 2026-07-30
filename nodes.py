import base64
import hashlib
import re
import urllib.parse
import copy
import threading
import time
import requests
import numpy as np
import torch
from PIL import Image

# Import the standard library 'io' module under an alias to avoid naming conflict.
# The 'comfy_api.latest' package also exports an 'io' module for ComfyUI node definitions.
import io as system_io
from comfy_api.latest import ComfyExtension, io, ui

# Thread-local storage for HTTP sessions and API response cache.
# Each thread gets its own Session object and cache dictionary,
# ensuring thread safety and preventing cross-request contamination.
_thread_local = threading.local()

def _get_session() -> requests.Session:
    """Return a thread-local requests.Session, creating it if necessary."""
    if not hasattr(_thread_local, 'session'):
        _thread_local.session = requests.Session()
    return _thread_local.session


def _get_cache() -> dict:
    """Return a thread-local cache dictionary for API responses, creating it if necessary."""
    if not hasattr(_thread_local, 'cache'):
        _thread_local.cache = {
            'models': {},  # Cache for /api/v1/models responses
            'last_fetch_time': {}  # Timestamps for cache invalidation
        }
    return _thread_local.cache

# Default server settings
DEFAULT_HOST = "localhost"
DEFAULT_PORT = 1234

# API endpoints
LMSTUDIO_API_CHAT_ENDPOINT = "/api/v1/chat"
MODELS_ENDPOINT = "/api/v1/models"

class LMStudioBridgeNode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioBridge",
            display_name="LM Studio Bridge",
            category="caradat",
            description="Integrates with LM Studio's REST API for local LLM inference.",
            inputs=[
                io.Image.Input("images", optional=True, display_name="Images", tooltip="Input images to include in the request"),
                io.String.Input("prompt", default="Make the image description. Return only a clean detailed prompt:", display_name="Prompt", tooltip="Text prompt to send to the model"),
                io.String.Input("system_prompt", default="You are a helpful AI assistant.", display_name="System Prompt", tooltip="System message that sets model behavior"),
                io.String.Input(
                    "previous_response_id",
                    default="start_chat",
                    optional=True,
                    advanced=True,
                    display_name="Previous Response ID",
                    tooltip="Enter 'start_chat' to begin a new chat, 'resp_...' ID to continue, or leave empty to disable chat context."
                ),
                io.Boolean.Input("bypass", default=False, display_name="Bypass API", tooltip="If enabled, bypass LM Studio API and pass inputs directly to outputs"),
                io.String.Input("host", default=DEFAULT_HOST, display_name="Host", tooltip="LM Studio server host address"),
                io.Int.Input("port", default=DEFAULT_PORT, min=1, max=65535, display_name="Port", tooltip="LM Studio server port"),
                io.Int.Input("timeout_seconds", default=600, min=60, max=3600, step=1, advanced=True, display_name="Timeout", tooltip="Request timeout in seconds"),
                io.String.Input("api_token", default="", multiline=False, placeholder="lms-...", advanced=True, display_name="API Token", tooltip="Bearer token for authentication"),
                io.String.Input("model_key", default="", display_name="Model Key", tooltip="Model identifier (leave empty for auto-detect)"),
                io.Combo.Input("reasoning", options=["off", "on", "low", "medium", "high"], default="off", display_name="Reasoning", tooltip="Reasoning effort level"),
                io.Float.Input("temperature", default=0.6, min=0.0, max=2.0, step=0.1, display_name="Temperature", tooltip="Controls randomness in generation [0,1]"),
                io.Float.Input("top_p", default=0.95, min=0.0, max=1.0, step=0.01, advanced=True, display_name="Top P", tooltip="Nucleus sampling minimum cumulative probability [0,1]"),
                io.Int.Input("top_k", default=40, min=0, max=100, step=1, advanced=True, display_name="Top K", tooltip="Top-k sampling number of candidates"),
                io.Float.Input("repeat_penalty", default=1.1, min=0.0, max=3.0, step=0.1, advanced=True, display_name="Repeat Penalty", tooltip="Repetition penalty (1.0 = no penalty, >1 reduces repetitions)"),
                io.Int.Input("max_output_tokens", default=8192, min=1, max=1048576, display_name="Max Output Tokens", tooltip="Maximum number of tokens to generate"),
                io.Int.Input("max_image_dimension", default=2048, min=256, max=4096, step=256, advanced=True, display_name="Max Image Dimension", tooltip="Maximum dimension for input images (larger images will be resized)"),
                io.Boolean.Input("debug", default=False, advanced=True, display_name="Debug", tooltip="Enable detailed logging"),
            ],
            outputs=[
                io.Image.Output(display_name="Images", tooltip="Pass-through the input image for downstream processing"),
                io.String.Output(display_name="Message", tooltip="Generated message from the model"),
                io.String.Output(display_name="Reasoning", tooltip="Model's reasoning process (if supported)"),
                io.String.Output(display_name="Response ID", tooltip="ID for continuing the chat conversation")
            ],
        )

    @classmethod
    def _is_valid_host(cls, host: str) -> bool:
        """Check if the host is a valid and safe address."""
        allowed_hosts = ["localhost", "127.0.0.1", "::1"]
        if host in allowed_hosts:
            return True
        private_ip_pattern = re.compile(r"^(10\.\d{1,3}\.\d{1,3}\.\d{1,3})|" \
                                        r"(192\.168\.\d{1,3}\.\d{1,3})|" \
                                        r"(172\.(1[6-9]|2[0-9]|3[0-1])\.\d{1,3}\.\d{1,3})$")
        return bool(private_ip_pattern.match(host))

    @classmethod
    def validate_inputs(cls, **kwargs) -> bool | str:
        port = kwargs.get("port", DEFAULT_PORT)
        if not (1 <= port <= 65535):
            return "Port must be between 1 and 65535"
        timeout = kwargs.get("timeout_seconds", 300)
        if not (10 <= timeout <= 3600):
            return "Timeout must be between 10 and 3600 seconds"
        host = kwargs.get("host", DEFAULT_HOST)
        if not cls._is_valid_host(host):
            return "Host is not valid or not allowed. Only localhost and private IP addresses are permitted."
        model_key = kwargs.get("model_key", "")
        if model_key and not re.match(r"^[a-zA-Z0-9_\-\.]+$", model_key):
            return "model_key contains invalid characters. Only letters, numbers, hyphens, underscores, and dots are allowed."
        return True

    @classmethod
    def _send_request(cls, url, payload, headers, timeout_seconds, debug):
        """Send the HTTP request to LM Studio and return the response data."""
        if debug:
            print(f"[LM Studio Bridge] Sending request to {url}")

        try:
            response = _get_session().post(url, json=payload, headers=headers, timeout=(timeout_seconds, timeout_seconds))

            if debug:
                print(f"[LM Studio Bridge] Response status: {response.status_code}")

            response.raise_for_status()
            return response.json(), None
        except requests.exceptions.ConnectionError:
            error_msg = f"Error: Cannot connect to LM Studio server at {url}. Make sure LM Studio is running and the server is enabled."
            return None, error_msg
        except requests.exceptions.Timeout:
            error_msg = f"Error: LM Studio server response timed out after {timeout_seconds} seconds."
            return None, error_msg
        except requests.exceptions.RequestException as e:
            error_msg = f"Error: Request to LM Studio server failed: {str(e)}"
            return None, error_msg
        except Exception as e:
            error_msg = f"LM Studio Bridge Error: {str(e)}"
            return None, error_msg

    @classmethod
    def execute(cls, images=None, prompt="", system_prompt="", previous_response_id="", bypass=False,
                host="localhost", port=1234, timeout_seconds=600,
                api_token="", model_key="",
                reasoning="off", temperature=0.6, top_p=1.0, top_k=40, repeat_penalty=1.1,
                max_output_tokens=8192, max_image_dimension=2048,
                debug=False) -> io.NodeOutput:

        # Normalize string inputs to prevent None/False issues
        prompt = (prompt or "").strip()
        system_prompt = (system_prompt or "You are a helpful AI assistant.").strip()
        previous_response_id = (previous_response_id or "").strip()
        host = (host or DEFAULT_HOST).strip()
        api_token = str(api_token).strip() if api_token and api_token is not False else ""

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

        # Bypass mode: pass inputs directly to outputs without API call
        if bypass:
            if debug:
                print("[LM Studio Bridge] Bypass mode enabled - passing inputs directly to outputs")
            return io.NodeOutput(
                images,
                prompt,
                system_prompt,
                previous_response_id,
                ui=ui.PreviewText(f"Bypass Mode:\nPrompt: {prompt}\n\nSystem Prompt: {system_prompt}\n\nResponse ID: {previous_response_id}", cls=cls)
            )

        # Determine which model to use
        # If model_key is provided, use it directly.
        if model_key:
            effective_model = model_key
        else:
            # Only if model_key is empty, perform the HTTP request to auto-detect the model.
            effective_model, error = cls._get_effective_model(host, port, model_key, api_token, debug)
            if error:
                print(f"[LM Studio Bridge] {error}")
                # Return empty Images, the error message as the reasoning output,
                # and a PreviewText UI element. This ensures the error is displayed in the Reasoning output field.
                return io.NodeOutput(images, error, ui=ui.PreviewText(error, cls=cls))

        # If the model was auto-detected (model_key was empty), update the model_key output to show the used model
        if not model_key and effective_model:
            model_key = effective_model

        # Query model capabilities to check for reasoning support.
        # The models list is fetched from the cache, preventing duplicate HTTP requests.
        model_capabilities, error = cls._get_model_capabilities(host, port, effective_model, api_token, debug)
        if error:
            print(f"[LM Studio Bridge] {error}")
            # Proceed without reasoning, as the main generation might still work

        if debug:
            print(f"[LM Studio Bridge] Starting generation")
            print(f"[LM Studio Bridge] Model: {effective_model}")
            print(f"[LM Studio Bridge] Server: {host}:{port}")
            print(f"[LM Studio Bridge] Max tokens: {max_output_tokens}, Temperature: {temperature}")
            print(f"[LM Studio Bridge] Images provided: {len(image_list)}")

        # Process images if present
        processed_images = []
        for img in image_list:
            img_b64, img_mime = cls._process_image(img, debug, max_image_dimension)
            if img_b64 is None or img_mime is None:
                # An error occurred during image processing, the error message was already printed
                return io.NodeOutput(images, "Image processing failed", ui=ui.PreviewText("Image processing failed", cls=cls))
            processed_images.append((img_b64, img_mime))

        # Prepare input for LM Studio API
        input_data = [{"type": "text", "content": prompt}]

        # Add all processed images to the input
        for img_b64, img_mime in processed_images:
            input_data.append({
                "type": "image",
                "data_url": f"data:{img_mime};base64,{img_b64}"
            })

        # Prepare payload for LM Studio API
        payload = {
            "model": effective_model,
            "input": input_data,
            "system_prompt": system_prompt,
            "max_output_tokens": max_output_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "repeat_penalty": repeat_penalty
        }

        # Conditionally include previous_response_id and set store
        # If previous_response_id is a valid LM Studio response ID, continue the chat
        if previous_response_id and previous_response_id.startswith("resp_"):
            payload["previous_response_id"] = previous_response_id
            payload["store"] = True  # Continue existing chat
        elif previous_response_id == "start_chat":
            payload["store"] = True  # Start new chat — store it
            # Do NOT include previous_response_id to signal a new conversation
        else:
            # For any other value (including empty or invalid), disable chat context
            payload["store"] = False  # Do not store the chat
            # Do NOT include previous_response_id

        # Only add the reasoning parameter if the model supports it
        if model_capabilities and model_capabilities.get("reasoning", False):
            payload["reasoning"] = reasoning
            if debug:
                print(f"[LM Studio Bridge] Model supports reasoning. Sending parameter: {reasoning}")
        elif debug:
            print(f"[LM Studio Bridge] Model does not support reasoning. Parameter will not be sent.")

        base_url = f"http://{host}:{port}"
        url = urllib.parse.urljoin(base_url, LMSTUDIO_API_CHAT_ENDPOINT)

        headers = {"Content-Type": "application/json"}
        # Add Authorization header if api_token is provided
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"

        if debug:
            # Create a deep copy of the payload to avoid mutating the original data
            # This is necessary because we will be modifying the copy (truncating strings) for logging.
            # A shallow copy would still reference the original mutable objects (like lists and dicts).
            debug_payload = copy.deepcopy(payload)
            # Truncate text and image data for logging to prevent console spam
            # This prevents enormous base64-encoded image strings from flooding the debug logs.
            if 'input' in debug_payload:
                if isinstance(debug_payload['input'], list):
                    for item in debug_payload['input']:
                        if isinstance(item, dict) and item.get('type') == 'text':
                            content = item.get('content', '')
                            if len(content) > 100:
                                item['content'] = content[:50] + '...[TRUNCATED]...' + content[-50:]
                        elif isinstance(item, dict) and item.get('type') == 'image':
                            data_url = item.get('data_url', '')
                            if len(data_url) > 100:
                                item['data_url'] = data_url[:50] + '...[TRUNCATED]...' + data_url[-50:]
            else:
                # This is a string, can be truncated if desired
                if isinstance(debug_payload['input'], str) and len(debug_payload['input']) > 100:
                    debug_payload['input'] = debug_payload['input'][:50] + '...[TRUNCATED]...' + debug_payload['input'][-50:]

            print(f"[LM Studio Bridge] Payload: {debug_payload}")

        # Send the request
        data, error = cls._send_request(url, payload, headers, timeout_seconds, debug)
        if error:
            print(f"[LM Studio Bridge] {error}")
            # Return an empty Images, the error message as the reasoning output,
            # and a PreviewText UI element. This ensures the error is displayed in the Reasoning output field.
            return io.NodeOutput(images, error, ui=ui.PreviewText(error, cls=cls))

        # Extract generated text and reasoning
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

        # Strip leading and trailing whitespace and newlines from the outputs
        reasoning_output = reasoning_output.strip()
        message_output = message_output.strip()

        if debug:
            preview_reasoning = reasoning_output[:200] + "..." if len(reasoning_output) > 200 else reasoning_output
            preview_message = message_output[:200] + "..." if len(message_output) > 200 else message_output
            print(f"[LM Studio Bridge] Reasoning output: {preview_reasoning}")
            print(f"[LM Studio Bridge] Generated message: {preview_message}")

        response_id = data.get("response_id", "")
        if not response_id and debug:
            print("[LM Studio Bridge] Warning: API did not return a response_id. Subsequent chat continuation may fail.")

        # Return images, message, reasoning, response_id
        return io.NodeOutput(
            images,
            message_output,
            reasoning_output,
            response_id,
            ui=ui.PreviewText(f"Reasoning:\n{reasoning_output}\n\nMessage:\n{message_output}\n\nResponse ID: {response_id}", cls=cls)
        )

    @classmethod
    def _process_image(cls, image, debug, max_dimension):
        """Process the input image tensor and return base64 encoded data URL."""
        if image is None:
            return None, None

        try:
            img_np = image.cpu().numpy() if hasattr(image, 'cpu') else np.array(image)
            if img_np.ndim == 4:
                img_np = img_np[0]

            img_b64, img_mime = cls._encode_image(img_np, max_dimension)
            if debug:
                print(f"[LM Studio Bridge] Image encoded as PNG, base64 length: {len(img_b64)}")
            return img_b64, img_mime
        except Exception as e:
            error_msg = f"Image encoding failed: {str(e)}"
            print(f"[LM Studio Bridge] Error: {error_msg}")
            return None, None

    @classmethod
    def _resize_image_if_needed(cls, pil_image, max_dimension):
        """
        Resize an image if its largest dimension exceeds max_dimension.
        The aspect ratio is preserved.
        Args:
            pil_image (PIL.Image.Image): The input image.
            max_dimension (int): Maximum allowed dimension.
        Returns:
            PIL.Image.Image: The resized image, or the original if no resize was needed.
        """
        width, height = pil_image.size
        if max(width, height) > max_dimension:
            ratio = max_dimension / max(width, height)
            new_size = (int(width * ratio), int(height * ratio))

            # Pillow version compatibility for resampling filter
            try:
                # Pillow 10.0.0+
                resample_filter = Image.Resampling.LANCZOS
            except AttributeError:
                # Pillow < 10.0.0
                resample_filter = Image.LANCZOS

            return pil_image.resize(new_size, resample_filter)
        return pil_image

    @classmethod
    def _encode_image(cls, image_tensor, max_dimension):
        """
        Convert a ComfyUI image tensor to a base64-encoded PNG string with optimizations.
        This method handles the conversion from a float32 tensor in [0,1] to a uint8 PIL image,
        resizes large images, removes unused alpha channels, and saves with PNG compression.
        Args:
            image_tensor (torch.Tensor): A (H, W, C) float32 tensor in [0,1] range.
            max_dimension (int): Maximum allowed dimension for resizing.
        Returns:
            tuple[str, str]: A tuple containing the base64-encoded PNG string and the MIME type ('image/png').
        """
        # 1. Efficient Tensor to Numpy conversion
        # Ensure contiguous memory layout for PIL
        if image_tensor.dtype == np.uint8:
            img_array = image_tensor
        else:
            img_array = np.clip(image_tensor, 0, 1)
            img_array = (img_array * 255).astype(np.uint8)

        # 2. Create PIL Image
        if img_array.shape[-1] == 4:
            mode = 'RGBA'
        else:
            mode = 'RGB'

        pil_image = Image.fromarray(img_array, mode=mode)

        # 3. Optimization: Resize if too large (Reduces token/bandwidth usage)
        pil_image = cls._resize_image_if_needed(pil_image, max_dimension)

        # 4. Optimization: Check Alpha Channel (Save RGB if alpha is unused)
        if pil_image.mode == 'RGBA':
            # Check if alpha channel is fully opaque
            alpha = pil_image.split()[3]
            if alpha.getextrema()[0] == 255:  # Min value is 255, so all are opaque
                pil_image = pil_image.convert('RGB')
                mode = 'RGB'

        # 5. Encode to PNG with compression optimization
        # Use the standard io.BytesIO to avoid any potential conflicts
        buffer = system_io.BytesIO()
        save_kwargs = {
            'format': 'PNG',
            'optimize': True,        # Enables optimization passes
            'compress_level': 6      # Balance between speed and size (0-9)
        }

        # PNG does not support 'quality' parameter like JPEG, but optimize helps significantly
        pil_image.save(buffer, **save_kwargs)

        img_b64 = base64.b64encode(buffer.getvalue()).decode()
        mime = 'image/png'

        return img_b64, mime

    @classmethod
    def _fetch_models_list(cls, host, port, api_token, debug):
        """
        Fetch the list of available models from the LM Studio server with caching.
        This method uses a thread-local cache to store the response, preventing duplicate
        HTTP requests within the same execution cycle.
        Args:
            host (str): The server host.
            port (int): The server port.
            api_token (str): The API token for authentication.
            debug (bool): Whether to print debug messages.
        Returns:
            tuple[list, str | None]: A tuple containing the list of models and an error message (or None on success).
        """
        # Create a cache key from the request parameters
        cache_key = f"{host}:{port}:{api_token}"
        cache = _get_cache()

        # Check if we have a cached response and it's still valid (60 seconds TTL)
        current_time = time.time()
        if (cache_key in cache['models'] and 
            cache_key in cache['last_fetch_time'] and
            current_time - cache['last_fetch_time'][cache_key] < 60):
            
            if debug:
                print(f"[LM Studio Bridge] Using cached models list for {cache_key}")
            return cache['models'][cache_key], None

        # Cache is missing or stale, perform the HTTP request
        base_url = f"http://{host}:{port}"
        url = urllib.parse.urljoin(base_url, MODELS_ENDPOINT)
        headers = {}
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"

        try:
            if debug:
                print(f"[LM Studio Bridge] Fetching models list from {url}")
            resp = _get_session().get(url, headers=headers, timeout=(5, 5))
            resp.raise_for_status()
            data = resp.json()
            models = data.get("models", [])
            
            # Cache the successful response
            cache['models'][cache_key] = models
            cache['last_fetch_time'][cache_key] = current_time
            
            return models, None
            
        except requests.exceptions.ConnectionError:
            return None, f"Error: Cannot connect to the LM Studio server at {host}:{port}. Ensure LM Studio is running and the server is enabled."
        except requests.exceptions.Timeout:
            return None, "Error: The LM Studio server did not respond to the model list request within 5 seconds."
        except requests.exceptions.RequestException as e:
            return None, f"Error when requesting the model list: {str(e)}"

    @classmethod
    def _get_effective_model(cls, host, port, model_key, api_token, debug):
        """
        Determines the effective model ID to use.
        This method is only called when model_key is empty to auto-detect the model.
        It queries the server for the list of loaded models and returns the first one.
        Args:
            host (str): The server host.
            port (int): The server port.
            model_key (str): The unique identifier of the model (expected to be empty).
            api_token (str): The API token for authentication.
            debug (bool): Whether to print debug messages.
        Returns:
            tuple[str, str | None]: A tuple containing the model_id and an error message (or None on success).
        """
        # This method is only called when model_key is empty

        # Automatically determine the model by querying the server (request is always made when model_key is empty)
        # The api_token is passed through from the execute method to authorize this request.
        models_list, error = cls._fetch_models_list(host, port, api_token, debug)
        if error:
            return None, error

        if not models_list:
            return None, ("Error: The LM Studio server is accessible, but no models are known. "
                          "Load a model in LM Studio and try again.")

        loaded_models = [model.get("key") for model in models_list if isinstance(model, dict) and model.get("loaded_instances")]
        if len(loaded_models) == 0:
            return None, ("Error: No models are currently loaded in LM Studio. "
                          "Load a model in LM Studio and try again.")
        elif len(loaded_models) > 1:
            return None, ("Error: Multiple models are loaded in LM Studio. "
                          "Please specify the model_key explicitly to avoid ambiguity.")
        else:
            model_id = loaded_models[0]
            if debug:
                print(f"[LM Studio Bridge] Found loaded model: {model_id}")
            return model_id, None

    @classmethod
    def _get_model_capabilities(cls, host, port, model_key, api_token, debug, models_list=None):
        """
        Query the LM Studio server for the capabilities of a specific model.
        This is used to check if the model supports features like reasoning.
        The api_token parameter is used to authenticate the request.
        Args:
            host (str): The server host.
            port (int): The server port.
            model_key (str): The unique identifier of the model.
            api_token (str): The API token for authentication.
            debug (bool): Whether to print debug messages.
            models_list (list, optional): A pre-fetched list of models. If not provided, the method will fetch it.
        Returns:
            tuple[dict, str | None]: A tuple containing the capabilities dictionary and an error message (or None on success).
        """
        if models_list is None:
            models_list, error = cls._fetch_models_list(host, port, api_token, debug)
            if error:
                return None, error

        # Find the model by its key
        for model in models_list:
            if model.get("key") == model_key:
                # Return the reasoning capability flag
                capabilities = model.get("capabilities", {})
                reasoning_supported = "reasoning" in capabilities
                if debug:
                    print(f"[LM Studio Bridge] Model {model_key} reasoning support: {reasoning_supported}")
                return capabilities, None

        # Model key not found in the list
        return None, f"Error: Model '{model_key}' not found in the list of available models."

    @classmethod
    def _determine_model(cls, host, port, model_key, debug, api_token="", models_list=None):
        """
        Determines the model ID to use.
        This is a thin wrapper around _get_effective_model for backward compatibility.
        Args:
            host (str): The server host.
            port (int): The server port.
            model_key (str): The unique identifier of the model.
            debug (bool): Whether to print debug messages.
            api_token (str): The API token for authentication.
            models_list (list, optional): This parameter is ignored. Use _get_effective_model for the actual logic.
        Returns:
            tuple[str, str | None]: A tuple containing the model_id and an error message (or None on success).
        """
        # This method is deprecated. Use _get_effective_model instead.
        return cls._get_effective_model(host, port, model_key, api_token, debug)

class LMStudioBridgeExtension(ComfyExtension):
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [LMStudioBridgeNode, LMStudioUnloadModels]


class LMStudioUnloadModels(io.ComfyNode):
    """Unloads all currently loaded models from LM Studio."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioUnloadModels",
            display_name="LM Studio Unload Models",
            category="caradat",
            description="Unloads all currently loaded models from LM Studio.",
            inputs=[
                io.MultiType.Input(
                    id="data",
                    types=[io.Image, io.Latent, io.Mask, io.String, io.Int, io.Float, io.Boolean],
                    optional=True,
                    display_name="Data In",
                    tooltip="Any input data to pass through to output"
                ),
                io.String.Input(
                    id="host",
                    default=DEFAULT_HOST,
                    display_name="Host",
                    tooltip="LM Studio server host address"
                ),
                io.Int.Input(
                    id="port",
                    default=DEFAULT_PORT,
                    min=1,
                    max=65535,
                    display_name="Port",
                    tooltip="LM Studio server port"
                ),
                io.Int.Input(
                    id="timeout_seconds",
                    default=600,
                    min=60,
                    max=3600,
                    step=1,
                    advanced=True,
                    display_name="Timeout",
                    tooltip="Request timeout in seconds"
                ),
                io.String.Input(
                    id="api_token",
                    default="",
                    multiline=False,
                    placeholder="lms-...",
                    advanced=True,
                    display_name="API Token",
                    tooltip="Bearer token for authentication"
                ),
                io.Boolean.Input(
                    id="debug",
                    default=False,
                    advanced=True,
                    display_name="Debug",
                    tooltip="Enable detailed logging"
                ),
                io.Int.Input(
                    id="delay_seconds",
                    default=10,
                    min=0,
                    max=300,
                    step=1,
                    advanced=True,
                    display_name="Delay After Unload",
                    tooltip="Seconds to wait after unloading models before the node completes, allowing time for full memory release"
                ),
            ],
            outputs=[
                io.MultiType.Output(display_name="Data Out", tooltip="Passthrough of input data"),
                io.String.Output(display_name="Models List", tooltip="List of models after unloading (comma-separated)"),
            ],
        )

    @classmethod
    def _is_valid_host(cls, host: str) -> bool:
        """Check if the host is a valid and safe address."""
        allowed_hosts = ["localhost", "127.0.0.1", "::1"]
        if host in allowed_hosts:
            return True
        private_ip_pattern = re.compile(r"^(10\.\d{1,3}\.\d{1,3}\.\d{1,3})|" \
                                        r"(192\.168\.\d{1,3}\.\d{1,3})|" \
                                        r"(172\.(1[6-9]|2[0-9]|3[0-1])\.\d{1,3}\.\d{1,3})$")
        return bool(private_ip_pattern.match(host))

    @classmethod
    def _fetch_models_list(cls, host, port, api_token, debug):
        """Fetch the list of available models from the LM Studio server with caching.
        
        Args:
            host: The server host.
            port: The server port.
            api_token: The API token for authentication.
            debug: Whether to print debug messages.
        
        Returns:
            tuple[list, str | None]: A tuple containing the list of models and an error message (or None on success).
        """
        # Create a cache key from the request parameters
        cache_key = f"{host}:{port}:{api_token}"
        cache = _get_cache()

        # Check if we have a cached response and it's still valid (60 seconds TTL)
        current_time = time.time()
        if (cache_key in cache['models'] and 
            cache_key in cache['last_fetch_time'] and
            current_time - cache['last_fetch_time'][cache_key] < 60):
            
            if debug:
                print(f"[LM Studio Unload] Using cached models list for {cache_key}")
            return cache['models'][cache_key], None

        # Cache is missing or stale, perform the HTTP request
        base_url = f"http://{host}:{port}"
        url = urllib.parse.urljoin(base_url, MODELS_ENDPOINT)
        headers = {}
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"

        try:
            if debug:
                print(f"[LM Studio Unload] Fetching models list from {url}")
            resp = _get_session().get(url, headers=headers, timeout=(5, 5))
            resp.raise_for_status()
            data = resp.json()
            models = data.get("models", [])
            
            # Cache the successful response
            cache['models'][cache_key] = models
            cache['last_fetch_time'][cache_key] = current_time
            
            return models, None
            
        except requests.exceptions.ConnectionError:
            return None, f"Error: Cannot connect to the LM Studio server at {host}:{port}. Ensure LM Studio is running and the server is enabled."
        except requests.exceptions.Timeout:
            return None, "Error: The LM Studio server did not respond to the model list request within 5 seconds."
        except requests.exceptions.RequestException as e:
            return None, f"Error when requesting the model list: {str(e)}"

    @classmethod
    def _unload_model(cls, host, port, instance_id, api_token, timeout_seconds, debug):
        """Unload a single model instance from LM Studio.
        
        Args:
            host: Server hostname
            port: Server port
            instance_id: The instance_id to unload
            api_token: Optional bearer token for authentication
            timeout_seconds: Request timeout
            debug: Enable debug logging
        
        Returns:
            tuple[bool, str]: (success, error_message or empty string)
        """
        base_url = f"http://{host}:{port}"
        url = urllib.parse.urljoin(base_url, "/api/v1/models/unload")
        payload = {"instance_id": instance_id}
        headers = {"Content-Type": "application/json"}
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"

        try:
            if debug:
                print(f"[LM Studio Unload] Unloading model: {instance_id}")
                print(f"[LM Studio Unload] Sending request to {url}")

            response = _get_session().post(url, json=payload, headers=headers, timeout=(timeout_seconds, timeout_seconds))

            if debug:
                print(f"[LM Studio Unload] Response status: {response.status_code}")

            response.raise_for_status()
            return True, ""
        except requests.exceptions.ConnectionError:
            return False, f"Cannot connect to LM Studio server at {host}:{port}"
        except requests.exceptions.Timeout:
            return False, f"Request to unload model timed out after {timeout_seconds} seconds"
        except requests.exceptions.RequestException as e:
            return False, f"Failed to unload model: {str(e)}"
        except Exception as e:
            return False, f"Unexpected error unloading model: {str(e)}"

    @classmethod
    def _get_all_loaded_models(cls, models_list):
        """Extract list of loaded model keys from models list.
        
        Args:
            models_list: List of model dictionaries from /api/v1/models
        
        Returns:
            list: List of model keys that have loaded instances
        """
        return [model.get("key") for model in models_list if isinstance(model, dict) and model.get("loaded_instances")]

    @classmethod
    def _format_model_list(cls, models_list):
        """Format models list as comma-separated string of model keys only.
        
        Args:
            models_list: List of model dictionaries
        
        Returns:
            str: Comma-separated string of model keys, or "No models loaded"
        """
        if not models_list:
            return "No models loaded"
        
        loaded_models = cls._get_all_loaded_models(models_list)
        if not loaded_models:
            return "No models loaded"
        
        # Return only the model keys, comma-separated
        return ", ".join(loaded_models)

    @classmethod
    def execute(cls, data=None, host="localhost", port=1234, timeout_seconds=600,
                api_token="", debug=False, delay_seconds=10) -> io.NodeOutput:
        """Execute the node: unload all models and return passthrough data.
        
        Args:
            data: Input data to passthrough (any type)
            host: LM Studio server host
            port: LM Studio server port
            timeout_seconds: Request timeout
            api_token: Optional bearer token for authentication
            debug: Enable debug logging
        
        Returns:
            io.NodeOutput: (passthrough_data, models_list_string)
        """
        # Normalize string inputs
        host = (host or DEFAULT_HOST).strip()
        api_token = str(api_token).strip() if api_token and api_token is not False else ""
        debug = bool(debug)

        # Validate host
        if not cls._is_valid_host(host):
            error_msg = f"Invalid host: {host}. Only localhost and private IP addresses are permitted."
            if debug:
                print(f"[LM Studio Unload] {error_msg}")
            return io.NodeOutput(data, error_msg, ui=ui.PreviewText(error_msg, cls=cls))

        # Fetch current model list (cached)
        models_list, error = cls._fetch_models_list(host, port, api_token, debug)
        if error:
            if debug:
                print(f"[LM Studio Unload] {error}")
            # Still pass through data, but return error message
            return io.NodeOutput(data, error, ui=ui.PreviewText(error, cls=cls))

        # Get list of loaded models
        loaded_models = cls._get_all_loaded_models(models_list)
        
        if debug:
            print(f"[LM Studio Unload] Found {len(loaded_models)} loaded models")
            for model_key in loaded_models:
                print(f"[LM Studio Unload] Will unload: {model_key}")

        # Unload each model
        unload_errors = []
        for model_key in loaded_models:
            success, err = cls._unload_model(host, port, model_key, api_token, timeout_seconds, debug)
            if not success:
                unload_errors.append(err)
                if debug:
                    print(f"[LM Studio Unload] Error unloading {model_key}: {err}")

        # Fetch model list again to confirm unloading
        models_list_after, _ = cls._fetch_models_list(host, port, api_token, debug)
        
        # Format the final model list
        models_after_str = cls._format_model_list(models_list_after)
        
        if debug:
            print(f"[LM Studio Unload] Models after unloading: {models_after_str}")

        # Prepare result message
        if unload_errors:
            result_msg = f"Unloaded {len(loaded_models) - len(unload_errors)}/{len(loaded_models)} models. Errors: {'; '.join(unload_errors)}"
        elif loaded_models:
            result_msg = f"Successfully unloaded {len(loaded_models)} models"
        else:
            result_msg = "No models were loaded to unload"

        # Wait to ensure models are fully unloaded before passing work to next node
        # This guarantees proper sequential execution in the workflow
        time.sleep(delay_seconds)

        # Return passthrough data and formatted model list
        return io.NodeOutput(
            data,
            models_after_str,
            ui=ui.PreviewText(f"Status: {result_msg}\n\nModels After: {models_after_str}", cls=cls)
        )