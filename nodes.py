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
                io.String.Input("prompt", default="Make the image description. Return only a clean detailed prompt:"),
                io.String.Input("system_prompt", default="You are a helpful AI assistant."),
                io.String.Input("host", default=DEFAULT_HOST),
                io.Int.Input("port", default=DEFAULT_PORT, min=1, max=65535),
                io.Int.Input("max_output_tokens", default=4096, min=1, max=16536),
                io.Float.Input("temperature", default=0.6, min=0.0, max=2.0, step=0.1),
                io.Image.Input("images", optional=True),
                io.String.Input("model_key", default=""),
                io.Combo.Input("reasoning", options=["off", "low", "medium", "high", "on"], default="off", advanced=True),
                io.String.Input("api_token", default="", multiline=False, placeholder="lms-...", advanced=True),
                io.Boolean.Input("debug", default=False, advanced=True),
                io.Int.Input("timeout_seconds", default=300, min=10, max=3600, step=1, advanced=True),
                io.String.Input(
                    "previous_response_id",
                    default="",
                    optional=True,
                    advanced=True,
                    tooltip="ID of the previous response to continue a chat. Leave empty for a new chat."
                ),
            ],
            outputs=[
                io.String.Output(display_name="Reasoning"),
                io.String.Output(display_name="Message"),
                io.String.Output(display_name="Response ID")
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs) -> str:
        h = hashlib.sha256()
        debug = kwargs.get("debug", False) # Get debug flag early

        if debug:
            print(f"[LM Studio Bridge] Calculating fingerprint_inputs...")

        # Normalize string inputs to prevent None/False issues
        prompt = kwargs.get("prompt", "") or ""
        system_prompt = kwargs.get("system_prompt", "") or "You are a helpful AI assistant."
        host = kwargs.get("host", "") or DEFAULT_HOST
        port = kwargs.get("port", DEFAULT_PORT)
        model_key = kwargs.get("model_key", "") or ""
        api_token = str(kwargs.get("api_token", "")) if kwargs.get("api_token") and kwargs.get("api_token") is not False else ""
        previous_response_id = kwargs.get("previous_response_id", "") or ""

        # Hash scalar inputs in the order they are defined in define_schema, excluding 'images'
        for key, value in [
            ("prompt", prompt),
            ("system_prompt", system_prompt),
            ("host", host),
            ("port", str(port)),
            ("max_output_tokens", str(kwargs.get("max_output_tokens", ""))),
            ("temperature", str(kwargs.get("temperature", ""))),
            ("model_key", model_key),
            ("reasoning", str(kwargs.get("reasoning", ""))),
            ("api_token", api_token),
            ("debug", str(kwargs.get("debug", ""))),
            ("timeout_seconds", str(kwargs.get("timeout_seconds", ""))),
            ("previous_response_id", previous_response_id)
        ]:
            h.update(value.encode())
            if debug:
                print(f"[LM Studio Bridge]   Hashing input '{key}': {value}")

        # Hash the model_key deterministically; use "__auto__" if model_key is empty.
        model_id_for_hash = model_key if model_key else "__auto__"
        h.update(model_id_for_hash.encode())
        if debug:
            print(f"[LM Studio Bridge]   Hashing model_key (or auto): {model_id_for_hash}")

        # Hash image inputs
        images = kwargs.get("images")
        if images is not None:
            if isinstance(images, torch.Tensor):
                img_list = [images[i] for i in range(images.shape[0])]
            elif isinstance(images, list):
                img_list = images
            else:
                img_list = [images]

            for i, img in enumerate(img_list):
                try:
                    img_np = img.cpu().numpy() if hasattr(img, 'cpu') else np.array(img)
                    if img_np.dtype != np.uint8:
                        img_np = (np.clip(img_np, 0, 1) * 255).astype(np.uint8)
                    if img_np.ndim == 4:
                        img_np = img_np[0]
                    h.update(img_np.tobytes())
                    if debug:
                        print(f"[LM Studio Bridge]   Hashing image {i} (shape: {img_np.shape}, size: {img_np.nbytes} bytes)")
                except Exception as e:
                    h.update(b"image_error_placeholder")
                    if debug:
                        print(f"[LM Studio Bridge]   Image {i} hashing failed, using placeholder: {str(e)}")

        fingerprint = h.hexdigest()
        if debug:
            print(f"[LM Studio Bridge]   Final fingerprint: {fingerprint}")

        return fingerprint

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
    def _process_image(cls, image, debug):
        """Process the input image tensor and return base64 encoded data URL."""
        if image is None:
            return None, None

        try:
            img_np = image.cpu().numpy() if hasattr(image, 'cpu') else np.array(image)
            if img_np.ndim == 4:
                img_np = img_np[0]

            img_b64, img_mime = cls._encode_image(img_np)
            if debug:
                print(f"[LM Studio Bridge] Image encoded as PNG, base64 length: {len(img_b64)}")
            return img_b64, img_mime
        except Exception as e:
            error_msg = f"Image encoding failed: {str(e)}"
            print(f"[LM Studio Bridge] Error: {error_msg}")
            return None, None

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
    def execute(cls, prompt, system_prompt, host, port, max_output_tokens, temperature,
                images=None, model_key="", reasoning="off", api_token="",
                debug=False, timeout_seconds=300, previous_response_id="") -> io.NodeOutput:

        # Normalize string inputs to prevent None/False issues
        prompt = prompt or ""
        system_prompt = system_prompt or "You are a helpful AI assistant."
        host = host or DEFAULT_HOST
        api_token = str(api_token) if api_token and api_token is not False else ""
        previous_response_id = previous_response_id or ""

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

        # Determine which model to use
        # If model_key is provided, use it directly.
        if model_key:
            effective_model = model_key
        else:
            # Only if model_key is empty, perform the HTTP request to auto-detect the model.
            effective_model, error = cls._get_effective_model(host, port, model_key, api_token, debug)
            if error:
                print(f"[LM Studio Bridge] {error}")
                # Return an empty string for reasoning, the error message as the main message,
                # and a PreviewText UI element. This ensures the error is displayed in the Message output field.
                return io.NodeOutput("", error, ui=ui.PreviewText(error, cls=cls))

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
            print(f"[LM Studio Bridge] Executing. The input fingerprint has changed, forcing a re-execution.")

        # Process images if present
        processed_images = []
        for img in image_list:
            img_b64, img_mime = cls._process_image(img, debug)
            if img_b64 is None or img_mime is None:
                # An error occurred during image processing, the error message was already printed
                return io.NodeOutput("", "Image processing failed", ui=ui.PreviewText("Image processing failed", cls=cls))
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
            "temperature": temperature
        }

        # Conditionally include previous_response_id and set store
        if previous_response_id.startswith("resp_"):
            payload["previous_response_id"] = previous_response_id
            payload["store"] = True  # Continue and store the chat
        else:
            payload["store"] = False  # New chat, do not store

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
            # Return an empty string for reasoning, the error message as the main message,
            # and a PreviewText UI element. This ensures the error is displayed in the Message output field.
            return io.NodeOutput("", error, ui=ui.PreviewText(error, cls=cls))

        # Extract generated text and reasoning
        message_output = ""
        reasoning_output = ""
        if "output" in data:
            for item in data["output"]:
                if item.get("type") == "message":
                    message_output += item.get("content", "")
                elif item.get("type") == "reasoning":
                    reasoning_output += item.get("content", "")
        else:
            message_output = "Unexpected response format from server."

        if not message_output:
            message_output = "No content generated."

        # Strip leading and trailing whitespace and newlines from the outputs
        message_output = message_output.strip()
        reasoning_output = reasoning_output.strip()

        if debug:
            preview_text = message_output[:200] + "..." if len(message_output) > 200 else message_output
            preview_reasoning = reasoning_output[:200] + "..." if len(reasoning_output) > 200 else reasoning_output
            print(f"[LM Studio Bridge] Generated text: {preview_text}")
            print(f"[LM Studio Bridge] Reasoning output: {preview_reasoning}")

        response_id = data.get("response_id", "")

        return io.NodeOutput(
            reasoning_output,
            message_output,
            response_id,
            ui=ui.PreviewText(f"Message:\n{message_output}\n\nReasoning:\n{reasoning_output}\n\nResponse ID: {response_id}", cls=cls)
        )

    MAX_IMAGE_DIMENSION = 2048  # Adjust based on your model's capabilities

    @classmethod
    def _resize_image_if_needed(cls, pil_image):
        """
        Resize an image if its largest dimension exceeds MAX_IMAGE_DIMENSION.
        The aspect ratio is preserved.
        Args:
            pil_image (PIL.Image.Image): The input image.
        Returns:
            PIL.Image.Image: The resized image, or the original if no resize was needed.
        """
        width, height = pil_image.size
        if max(width, height) > cls.MAX_IMAGE_DIMENSION:
            ratio = cls.MAX_IMAGE_DIMENSION / max(width, height)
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
    def _encode_image(cls, image_tensor):
        """
        Convert a ComfyUI image tensor to a base64-encoded PNG string with optimizations.
        This method handles the conversion from a float32 tensor in [0,1] to a uint8 PIL image,
        resizes large images, removes unused alpha channels, and saves with PNG compression.
        Args:
            image_tensor (torch.Tensor): A (H, W, C) float32 tensor in [0,1] range.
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
        pil_image = cls._resize_image_if_needed(pil_image)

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
        return [LMStudioBridgeNode]