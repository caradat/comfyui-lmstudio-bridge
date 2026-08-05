"""
LM Studio Unload Models node — unloads all loaded model instances.

This node uses io.AnyType for the passthrough data input/output.
io.AnyType is the official V3 API type that accepts any data type
(image, latent, string, etc.) without type checking.
This allows the node to forward data unchanged while performing
its side effect (unloading models from LM Studio).

Progress reporting during the post-unload delay provides user feedback
about the node's activity when delay_seconds is large.
"""

import time
import requests
from comfy_api.latest import io, ui
from comfy_api.v0_0_2 import ComfyAPISync  # For progress reporting

from ..core.config import DEFAULT_HOST, DEFAULT_PORT
from ..core.client import get_session, fetch_models_list, invalidate_cache
from ..core.validation import is_valid_host
from ..core.models import get_all_loaded_instance_ids, format_loaded_models_list

# Global instance for progress reporting (thread-safe)
api_sync = ComfyAPISync()


class LMStudioUnloadModels(io.ComfyNode):
    """Unloads all currently loaded models from LM Studio server."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioUnloadModels",
            display_name="LM Studio Unload Models",
            category="caradat",
            description="Unloads all currently loaded models from LM Studio.",
            inputs=[
                # Passthrough input — accepts any data type
                io.AnyType.Input(
                    id="data",
                    optional=True,
                    display_name="Data In",
                    tooltip="Any input data to pass through to output",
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
                    id="debug",
                    default=False,
                    advanced=True,
                    display_name="Debug",
                    tooltip="Enable detailed logging",
                ),
                io.Int.Input(
                    id="delay_seconds",
                    default=10,
                    min=0,
                    max=300,
                    step=1,
                    advanced=True,
                    display_name="Delay After Unload",
                    tooltip="Seconds to wait after unloading models before the node completes, allowing time for full memory release",
                ),
            ],
            outputs=[
                # Passthrough output — forwards the input data unchanged
                io.AnyType.Output(
                    id="data_out",
                    display_name="Data Out",
                    tooltip="Passthrough of input data",
                ),
                io.String.Output(
                    id="models_list",
                    display_name="Models List",
                    tooltip="List of models after unloading (comma-separated)",
                ),
            ],
        )

    @classmethod
    def execute(
            cls,
            data=None,
            host="localhost",
            port=1234,
            timeout_seconds=600,
            api_token="",
            debug=False,
            delay_seconds=10,
    ) -> io.NodeOutput:
        # Normalize string inputs
        host = (host or DEFAULT_HOST).strip()
        api_token = str(api_token).strip() if api_token and api_token is not False else ""
        debug = bool(debug)

        # Validate host
        if not is_valid_host(host):
            error_msg = f"Invalid host: {host}. Only localhost and private IP addresses are permitted."
            if debug:
                print(f"[LM Studio Unload] {error_msg}")
            return io.NodeOutput(
                data, error_msg, ui=ui.PreviewText(error_msg, cls=cls)
            )

        # Fetch current model list (cached)
        models_list, error = fetch_models_list(host, port, api_token, debug)
        if error:
            if debug:
                print(f"[LM Studio Unload] {error}")
            return io.NodeOutput(data, error, ui=ui.PreviewText(error, cls=cls))

        # Get list of loaded models
        loaded_instance_ids = get_all_loaded_instance_ids(models_list)
        total_models = len(loaded_instance_ids)

        if debug:
            print(f"[LM Studio Unload] Found {total_models} loaded models")
            for instance_id in loaded_instance_ids:
                print(f"[LM Studio Unload] Will unload: {instance_id}")

        # Unload each model instance
        unload_errors = []
        for instance_id in loaded_instance_ids:
            url = f"http://{host}:{port}/api/v1/models/unload"
            payload = {"instance_id": instance_id}
            headers = {"Content-Type": "application/json"}
            if api_token:
                headers["Authorization"] = f"Bearer {api_token}"

            try:
                if debug:
                    print(f"[LM Studio Unload] Unloading model: {instance_id}")
                    print(f"[LM Studio Unload] Sending request to {url}")

                response = get_session().post(
                    url, json=payload, headers=headers, timeout=(timeout_seconds, timeout_seconds)
                )

                if debug:
                    print(f"[LM Studio Unload] Response status: {response.status_code}")

                response.raise_for_status()
            except requests.exceptions.ConnectionError:
                err = f"Cannot connect to LM Studio server at {host}:{port}"
                unload_errors.append(err)
                if debug:
                    print(f"[LM Studio Unload] Error unloading {instance_id}: {err}")
            except requests.exceptions.Timeout:
                err = f"Request to unload model timed out after {timeout_seconds} seconds"
                unload_errors.append(err)
                if debug:
                    print(f"[LM Studio Unload] Error unloading {instance_id}: {err}")
            except requests.exceptions.RequestException as e:
                err = f"Failed to unload model: {str(e)}"
                unload_errors.append(err)
                if debug:
                    print(f"[LM Studio Unload] Error unloading {instance_id}: {err}")
            except Exception as e:
                err = f"Unexpected error unloading model: {str(e)}"
                unload_errors.append(err)
                if debug:
                    print(f"[LM Studio Unload] Error unloading {instance_id}: {err}")

        # Invalidate cache before fetching again to confirm unloading
        invalidate_cache(host, port, api_token)
        models_list_after, _ = fetch_models_list(host, port, api_token, debug)

        # Format the final model list
        models_after_str = format_loaded_models_list(models_list_after)

        if debug:
            print(f"[LM Studio Unload] Models after unloading: {models_after_str}")

        # Prepare result message
        if unload_errors:
            result_msg = f"Unloaded {len(loaded_instance_ids) - len(unload_errors)}/{len(loaded_instance_ids)} models. Errors: {'; '.join(unload_errors)}"
        elif loaded_instance_ids:
            result_msg = f"Successfully unloaded {len(loaded_instance_ids)} models"
        else:
            result_msg = "No models were loaded to unload"

        # Wait to ensure models are fully unloaded before passing work to next node
        # Show progress during the delay so the user knows the node is still active
        if delay_seconds > 0:
            # Use 10 steps per second for smooth progress (adjustable)
            steps_per_second = 10
            total_steps = delay_seconds * steps_per_second
            for step in range(total_steps + 1):
                # Progress from 0 to 1 (0% to 100%)
                progress = step / total_steps
                api_sync.execution.set_progress(value=progress, max_value=1.0)
                # Sleep for 1/steps_per_second seconds
                time.sleep(1.0 / steps_per_second)
        else:
            # If no delay, just set progress to 1.0 immediately
            api_sync.execution.set_progress(value=1.0, max_value=1.0)

        return io.NodeOutput(
            data,
            models_after_str,
            ui=ui.PreviewText(
                f"Status: {result_msg}\n\nModels After: {models_after_str}",
                cls=cls,
            ),
        )