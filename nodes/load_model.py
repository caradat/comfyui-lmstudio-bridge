"""LM Studio Load Model node — explicit model preloading with config passthrough.

This node accepts LMS_LOAD_CONFIG and LMS_INFERENCE_CONFIG typed objects,
triggers explicit model loading via POST /api/v1/models/load, and passes
the inference config downstream. It is useful when users want to ensure
a model is loaded before running the Bridge node, avoiding 400 Bad Request
errors caused by JIT loading delays.
"""

from comfy_api.latest import io, ui
from comfy_api.v0_0_2 import ComfyAPISync

from ..core.types import (
    LMSLoadConfig,
    LMSInferenceConfig,
    LMS_LOAD_CONFIG,
    LMS_INFERENCE_CONFIG,
    _filter_http_payload,
)
from ..core.models import ensure_model_loaded, get_model_metadata
from ..core.client import fetch_models_list


# Global progress reporter for ComfyUI UI
_api_sync = ComfyAPISync()


def _progress_callback(progress: float, status: str) -> None:
    """Report model loading progress to the ComfyUI frontend.

    Args:
        progress: Float between 0.0 and 1.0.
        status: Human-readable status message.
    """
    _api_sync.execution.set_progress(value=progress, max_value=1.0)


def _resolve_load_config(load_config) -> LMSLoadConfig | None:
    """Resolve LMS_LOAD_CONFIG input to LMSLoadConfig instance or None.

    Accepts LMSLoadConfig object, dict (from ComfyUI serialization), or None.

    Args:
        load_config: The load config input (LMSLoadConfig, dict, or None).

    Returns:
        LMSLoadConfig instance, or None if input is disconnected.

    Raises:
        ValueError: If load_config is an invalid type.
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


def _resolve_inference_config(inference_config) -> LMSInferenceConfig | None:
    """Resolve LMS_INFERENCE_CONFIG input to LMSInferenceConfig instance or None.

    Accepts LMSInferenceConfig object, dict (from ComfyUI serialization), or None.

    Args:
        inference_config: The inference config input (LMSInferenceConfig, dict, or None).

    Returns:
        LMSInferenceConfig instance, or None if input is disconnected.

    Raises:
        ValueError: If inference_config is an invalid type.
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


class LMStudioLoadModelNode(io.ComfyNode):
    """Accepts LMS_LOAD_CONFIG + LMS_INFERENCE_CONFIG, loads the specified model,
    and passes the inference config through.

    This node triggers an explicit model load (POST /api/v1/models/load) and
    polls until the model appears in loaded_instances. It returns the
    LMS_INFERENCE_CONFIG object so it can be chained into LM Studio Bridge.

    If model_key in load_config is empty, auto-detection is performed using
    the same fallback hierarchy as the Bridge node.

    Model key priority:
    1. load_config.model_key (highest — this is the model we actually LOAD)
    2. inference_config.model_key (used if load_config model_key is empty)
    3. Auto-detect (if both are empty)
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioLoadModel",
            display_name="LM Studio Load Model",
            category="caradat/LMStudio",
            description=(
                "Explicitly loads the model specified in the load config and "
                "passes the inference config through. Useful for preloading "
                "before Bridge execution."
            ),
            inputs=[
                LMS_LOAD_CONFIG.Input(
                    id="load_config",
                    optional=True,
                    display_name="Load Config",
                    tooltip=(
                        "Optional: custom load parameters (context_length, flash_attention…). "
                        "If disconnected, uses LM Studio defaults for loading."
                    ),
                ),
                LMS_INFERENCE_CONFIG.Input(
                    id="inference_config",
                    optional=True,
                    display_name="Inference Config",
                    tooltip=(
                        "Optional: inference parameters passthrough. If disconnected, "
                        "LM Studio defaults are used."
                    ),
                ),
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
                    multiline=False,
                    placeholder="lms-...",
                    advanced=True,
                    display_name="API Token",
                    tooltip="Bearer token for authentication",
                ),
                io.Int.Input(
                    id="timeout_seconds",
                    default=300,
                    min=10,
                    max=3600,
                    advanced=True,
                    display_name="Timeout",
                    tooltip="Model loading timeout in seconds",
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
                LMS_LOAD_CONFIG.Output(
                    id="load_config",
                    display_name="Load Config",
                    tooltip="Passthrough load config (context_length, flash_attention…)",
                ),
                LMS_INFERENCE_CONFIG.Output(
                    id="inference_config",
                    display_name="Inference Config",
                    tooltip=(
                        "Passthrough inference config (model_key may be updated from "
                        "load_config priority)"
                    ),
                ),
                io.String.Output(
                    id="model_key",
                    display_name="Resolved Model Key",
                    tooltip=(
                        "The actual model key that was loaded (auto-detected if empty). "
                        "Always matches the model_key inside the Inference Config output."
                    ),
                ),
                io.String.Output(
                    id="status",
                    display_name="Status",
                    tooltip="Loading status message",
                ),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(
        cls,
        load_config=None,
        inference_config=None,
        host: str = "localhost",
        port: int = 1234,
        api_token: str = "",
        timeout_seconds: int = 300,
        debug: bool = False,
    ) -> io.NodeOutput:
        """Load the model and pass inference config through.

        Args:
            load_config: Optional LMS_LOAD_CONFIG input.
            inference_config: Optional LMS_INFERENCE_CONFIG input.
            host: LM Studio server host.
            port: LM Studio server port.
            api_token: Bearer token for authentication.
            timeout_seconds: Model loading timeout.
            debug: Enable detailed logging.

        Returns:
            io.NodeOutput with inference config passthrough, resolved model key, and status.
        """
        debug = bool(debug)
        load_cfg = _resolve_load_config(load_config)
        inf_cfg = _resolve_inference_config(inference_config)

        host = (host or "localhost").strip()
        api_token = (
            str(api_token).strip() if api_token and api_token is not False else ""
        )

        # Resolve effective model_key with priority:
        # 1. load_config.model_key (if non-empty)
        # 2. inference_config.model_key (if non-empty)
        # 3. Auto-detect
        load_model_key = (load_cfg.model_key or "").strip() if load_cfg else ""
        inf_model_key = (inf_cfg.model_key or "").strip() if inf_cfg else ""

        effective_model = ""
        if load_model_key:
            effective_model = load_model_key
        elif inf_model_key:
            effective_model = inf_model_key

        models_list = None

        if not effective_model:
            # Auto-detect: fetch models list once
            models_list, error = fetch_models_list(host, port, api_token, debug)
            if error:
                inf_output = inf_cfg.to_dict() if inf_cfg else None
                return io.NodeOutput(
                    inf_output,
                    "",
                    error,
                    ui=ui.PreviewText(error, cls=cls),
                )

            # Find first LLM from catalog
            for model in models_list:
                if isinstance(model, dict) and model.get("type") == "llm":
                    effective_model = model.get("key", "")
                    break

            if not effective_model:
                error_msg = (
                    "Error: No LLM models found in LM Studio. "
                    "Load a model in LM Studio and try again."
                )
                inf_output = inf_cfg.to_dict() if inf_cfg else None
                return io.NodeOutput(
                    inf_output,
                    "",
                    error_msg,
                    ui=ui.PreviewText(error_msg, cls=cls),
                )

            if debug:
                print(
                    f"[LM Studio Load Model] Auto-detected model: {effective_model}"
                )
        else:
            # Validate model exists in catalog
            models_list, error = fetch_models_list(host, port, api_token, debug)
            if error:
                inf_output = inf_cfg.to_dict() if inf_cfg else None
                return io.NodeOutput(
                    inf_output,
                    "",
                    error,
                    ui=ui.PreviewText(error, cls=cls),
                )

            valid_keys = [m.get("key") for m in models_list if isinstance(m, dict)]
            if effective_model not in valid_keys:
                error_msg = (
                    f"Error: Model key '{effective_model}' not found in LM Studio. "
                    f"Available models: {', '.join(valid_keys)}"
                )
                inf_output = inf_cfg.to_dict() if inf_cfg else None
                return io.NodeOutput(
                    inf_output,
                    "",
                    error_msg,
                    ui=ui.PreviewText(error_msg, cls=cls),
                )

            if debug:
                print(
                    f"[LM Studio Load Model] Using explicitly specified model: {effective_model}"
                )

        # Build load params from load_cfg (remove model_key, filter None)
        load_params = {}
        if load_cfg:
            load_params = _filter_http_payload(load_cfg.to_dict())
            load_params.pop("model_key", None)  # model_key is positional, not HTTP param

        # Ensure model is loaded with progress reporting
        status_msg = ""
        _progress_callback(0.0, "Starting model load...")
        try:
            success = ensure_model_loaded(
                host,
                port,
                effective_model,
                api_token,
                debug,
                timeout=timeout_seconds,
                models_list=models_list,
                progress_callback=_progress_callback,
                **load_params,
            )
            # Report final progress if callback was not invoked
            _progress_callback(
                1.0, "Model loading complete" if success else "Model loading failed"
            )
            if success:
                meta = get_model_metadata(host, port, effective_model)
                if meta and debug:
                    load_time = meta.get("load_time_seconds", "N/A")
                    ctx_len = meta.get("load_config", {}).get("context_length", "N/A")
                    print(
                        f"[LM Studio Load Model] Model '{effective_model}' loaded in {load_time}s "
                        f"(context_length={ctx_len})"
                    )
                status_msg = f"Model '{effective_model}' loaded successfully."
                if debug and meta:
                    load_time = meta.get("load_time_seconds", "N/A")
                    ctx_len = meta.get("load_config", {}).get("context_length", "N/A")
                    status_msg += f" in {load_time}s (context_length={ctx_len})"
            else:
                status_msg = (
                    f"Warning: Model '{effective_model}' preload request was not confirmed. "
                    f"It may still be loading. You can proceed, but the Bridge node might retry."
                )
                if debug:
                    print(f"[LM Studio Load Model] {status_msg}")
        except Exception as e:
            status_msg = f"Error: Model loading failed: {e}"
            if debug:
                print(f"[LM Studio Load Model] {status_msg}")

        # Update inference_config.model_key if it was overridden from load_config
        inf_output = None
        if inf_cfg:
            inf_dict = inf_cfg.to_dict()
            inf_dict["model_key"] = effective_model
            inf_output = inf_dict
        elif load_cfg:
            # If no inference config provided but load config has model_key,
            # create a minimal inference config with the resolved model_key
            inf_output = {"model_key": effective_model}
        else:
            # Neither config provided — just the resolved model_key
            inf_output = {"model_key": effective_model}

        load_output = load_cfg.to_dict() if load_cfg else None

        return io.NodeOutput(
            load_output,
            inf_output,
            effective_model,
            status_msg,
            ui=ui.PreviewText(status_msg, cls=cls),
        )
