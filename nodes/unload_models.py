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

from ..core.client import (
    build_base_url,
    fetch_models_list,
    get_session,
    invalidate_cache,
    raise_for_http_error,
)
from ..core.config import (
    CONNECT_TIMEOUT_SECONDS,
    DEFAULT_HOST,
    DEFAULT_PORT,
    MODELS_UNLOAD_ENDPOINT,
    resolve_api_token,
)
from ..core.models import (
    ensure_model_loaded,
    format_loaded_models_list,
    get_all_loaded_instance_ids,
)
from ..core.types import LMSLoadConfig
from ..core.validation import is_valid_host

# Global instance for progress reporting (thread-safe)
api_sync = ComfyAPISync()
_LOAD_CONFIG_KEYS = frozenset(LMSLoadConfig.__dataclass_fields__)


def _as_load_config(value) -> LMSLoadConfig | None:
    if isinstance(value, LMSLoadConfig):
        return value
    if not isinstance(value, dict) or set(value) != _LOAD_CONFIG_KEYS:
        return None
    try:
        return LMSLoadConfig(**value)
    except (TypeError, ValueError):
        return None


class LMStudioUnloadModels(io.ComfyNode):
    """Unloads all currently loaded models from LM Studio server."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioUnloadModels",
            display_name="LM Studio Unload Models",
            category="caradat/LMStudio",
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
                io.Boolean.Input(
                    id="keep_data_model",
                    default=True,
                    advanced=True,
                    display_name="Keep Model from Data In",
                    tooltip="When True and 'data' is LMS_LOAD_CONFIG, the matching loaded model is kept and only other models are unloaded. Set to False to force-unload everything including the model from 'data'.",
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
        keep_data_model=True,
    ) -> io.NodeOutput:
        # Normalize string inputs
        host = (host or DEFAULT_HOST).strip()
        api_token = resolve_api_token(api_token)
        debug = bool(debug)

        # Validate host
        if not is_valid_host(host):
            error_msg = f"Invalid host: {host}. Only localhost and private IP addresses are permitted."
            if debug:
                print(f"[LM Studio Unload Models] {error_msg}")
            return io.NodeOutput(data, error_msg, ui=ui.PreviewText(error_msg, cls=cls))

        # Fetch current model list without reusing a stale pre-unload snapshot.
        models_list, error = fetch_models_list(
            host, port, api_token, debug, bypass_cache=True
        )
        if error:
            if debug:
                print(f"[LM Studio Unload Models] {error}")
            return io.NodeOutput(data, error, ui=ui.PreviewText(error, cls=cls))

        # Get list of loaded models
        loaded_instance_ids = get_all_loaded_instance_ids(models_list)

        # AnyType erases the wire type, so only the complete Load Config shape
        # is eligible for keep-model behavior. Inference configs and arbitrary
        # dictionaries with a model_key must remain ordinary passthrough data.
        target_config = _as_load_config(data) if keep_data_model else None

        # If target_config is provided, find and preserve the matching model
        instance_ids_to_unload = loaded_instance_ids
        kept_model_display = ""
        if target_config is not None:
            target_config = LMSLoadConfig(
                model_key=target_config.model_key.strip(),
                context_length=target_config.context_length,
                eval_batch_size=target_config.eval_batch_size,
                flash_attention=target_config.flash_attention,
                num_experts=target_config.num_experts,
                offload_kv_cache_to_gpu=target_config.offload_kv_cache_to_gpu,
            )

            if target_config.model_key:
                # Match only by model_key — LM Studio may return different values
                # for context_length, flash_attention, etc. (sentinels, defaults)
                matching_instance_ids: list[str] = []
                for model in models_list:
                    if not isinstance(model, dict):
                        continue
                    if model.get("key") != target_config.model_key:
                        continue
                    for instance in model.get("loaded_instances", []):
                        if isinstance(instance, dict) and instance.get("id"):
                            matching_instance_ids.append(instance["id"])
                            break

                if matching_instance_ids:
                    # Model already loaded — keep it, unload everything else
                    instance_ids_to_unload = [
                        iid
                        for iid in loaded_instance_ids
                        if iid not in matching_instance_ids
                    ]
                    # Get display name for the kept model
                    for model in models_list:
                        if (
                            isinstance(model, dict)
                            and model.get("key") == target_config.model_key
                        ):
                            kept_model_display = model.get(
                                "display_name", target_config.model_key
                            )
                            break
                    if debug:
                        print(
                            f"[LM Studio Unload Models] Keeping {len(matching_instance_ids)} model(s) "
                            f"with matching config: {kept_model_display} (kept via 'data' input)"
                        )
                else:
                    # Model not loaded — load it first, then unload everything else
                    if debug:
                        print(
                            f"[LM Studio Unload Models] Model '{target_config.model_key}' not loaded. Loading with provided config..."
                        )
                    # Extract load params (filter out None values)
                    load_params = {
                        k: v
                        for k, v in {
                            "context_length": target_config.context_length,
                            "eval_batch_size": target_config.eval_batch_size,
                            "flash_attention": target_config.flash_attention,
                            "num_experts": target_config.num_experts,
                            "offload_kv_cache_to_gpu": target_config.offload_kv_cache_to_gpu,
                        }.items()
                        if v is not None
                    }
                    loaded = ensure_model_loaded(
                        host,
                        port,
                        target_config.model_key,
                        api_token,
                        debug,
                        models_list=models_list,
                        **load_params,
                    )
                    if not loaded:
                        error_msg = f"Failed to load model '{target_config.model_key}'."
                        return io.NodeOutput(
                            data, error_msg, ui=ui.PreviewText(error_msg, cls=cls)
                        )
                    # Invalidate cache and re-fetch to find the newly loaded model
                    invalidate_cache(host, port, api_token)
                    models_list_after_load, load_list_error = fetch_models_list(
                        host, port, api_token, debug, bypass_cache=True
                    )
                    if load_list_error:
                        return io.NodeOutput(
                            data,
                            load_list_error,
                            ui=ui.PreviewText(load_list_error, cls=cls),
                        )
                    # Find the loaded instance of the target model and keep it
                    for model in models_list_after_load:
                        if (
                            isinstance(model, dict)
                            and model.get("key") == target_config.model_key
                        ):
                            for instance in model.get("loaded_instances", []):
                                if isinstance(instance, dict) and instance.get("id"):
                                    kept_model_display = model.get(
                                        "display_name", target_config.model_key
                                    )
                                    # Unload everything except this instance
                                    instance_ids_to_unload = [
                                        iid
                                        for iid in get_all_loaded_instance_ids(
                                            models_list_after_load
                                        )
                                        if iid != instance["id"]
                                    ]
                                    break
                            break
                    if debug and not kept_model_display:
                        print(
                            f"[LM Studio Unload Models] Model '{target_config.model_key}' loaded but not found in catalog"
                        )

        total_models = len(loaded_instance_ids)
        unloading_count = len(instance_ids_to_unload)

        if debug:
            if kept_model_display:
                print(
                    f"[LM Studio Unload Models] Found {total_models} loaded models, keeping {total_models - unloading_count}, unloading {unloading_count}"
                )
            else:
                print(f"[LM Studio Unload Models] Found {total_models} loaded models")
            for instance_id in instance_ids_to_unload:
                print(f"[LM Studio Unload Models] Will unload: {instance_id}")

        # Unload each model instance
        unload_errors = []
        for instance_id in instance_ids_to_unload:
            url = build_base_url(host, port) + MODELS_UNLOAD_ENDPOINT
            payload = {"instance_id": instance_id}
            headers = {"Content-Type": "application/json"}
            if api_token:
                headers["Authorization"] = f"Bearer {api_token}"

            response = None
            try:
                if debug:
                    print(f"[LM Studio Unload Models] Unloading model: {instance_id}")
                    print(f"[LM Studio Unload Models] Sending request to {url}")

                response = get_session().post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=(CONNECT_TIMEOUT_SECONDS, timeout_seconds),
                    stream=True,
                    allow_redirects=False,
                )

                if debug:
                    print(
                        f"[LM Studio Unload Models] Response status: {response.status_code}"
                    )

                raise_for_http_error(response)
            except requests.exceptions.ConnectionError:
                err = f"Cannot connect to LM Studio server at {host}:{port}"
                unload_errors.append(err)
                if debug:
                    print(
                        f"[LM Studio Unload Models] Error unloading {instance_id}: {err}"
                    )
            except requests.exceptions.Timeout:
                err = (
                    f"Request to unload model timed out after {timeout_seconds} seconds"
                )
                unload_errors.append(err)
                if debug:
                    print(
                        f"[LM Studio Unload Models] Error unloading {instance_id}: {err}"
                    )
            except requests.exceptions.RequestException as e:
                err = f"Failed to unload model: {str(e)}"
                unload_errors.append(err)
                if debug:
                    print(
                        f"[LM Studio Unload Models] Error unloading {instance_id}: {err}"
                    )
            except Exception as e:
                err = f"Unexpected error unloading model: {str(e)}"
                unload_errors.append(err)
                if debug:
                    print(
                        f"[LM Studio Unload Models] Error unloading {instance_id}: {err}"
                    )
            finally:
                if response is not None:
                    response.close()

        # Invalidate cache before fetching again to confirm unloading
        invalidate_cache(host, port, api_token)
        models_list_after, refresh_error = fetch_models_list(
            host, port, api_token, debug, bypass_cache=True
        )
        if refresh_error:
            return io.NodeOutput(
                data,
                refresh_error,
                ui=ui.PreviewText(refresh_error, cls=cls),
            )

        # Format the final model list
        models_after_str = format_loaded_models_list(models_list_after)

        if debug:
            print(
                f"[LM Studio Unload Models] Models after unloading: {models_after_str}"
            )

        # Prepare result message
        if unload_errors:
            result_msg = f"Unloaded {unloading_count - len(unload_errors)}/{unloading_count} models. Errors: {'; '.join(unload_errors)}"
        elif unloading_count > 0:
            result_msg = f"Successfully unloaded {unloading_count} models"
        elif kept_model_display:
            result_msg = f"Kept '{kept_model_display}' (matching config), no other models to unload"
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
