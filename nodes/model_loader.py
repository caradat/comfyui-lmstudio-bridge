"""LM Studio Model Loader node — explicit model preloading with config passthrough.

This node accepts an LMS_CONFIG typed object, triggers explicit model loading
via POST /api/v1/models/load, and passes the config downstream. It is useful
when users want to ensure a model is loaded before running the Bridge node,
avoiding 400 Bad Request errors caused by JIT loading delays.
"""

from comfy_api.latest import io, ui
from comfy_api.v0_0_2 import ComfyAPISync

from ..core.types import LMSConfig, LMS_CONFIG
from ..core.models import ensure_model_loaded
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


class LMStudioModelLoaderNode(io.ComfyNode):
    """Accepts LMS_CONFIG, loads the specified model, and passes config through.

    This node triggers an explicit model load (POST /api/v1/models/load) and
    polls until the model appears in loaded_instances. It returns the same
    LMS_CONFIG object so it can be chained into LM Studio Bridge or other
    nodes that consume LMS_CONFIG.

    If model_key in the config is empty, auto-detection is performed using
    the same fallback hierarchy as the Bridge node.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioModelLoader",
            display_name="LM Studio Model Loader",
            category="caradat",
            description="Explicitly loads the model specified in the config and passes it through. Useful for preloading before Bridge execution.",
            inputs=[
                LMS_CONFIG.Input(
                    id="config",
                    display_name="Config",
                    tooltip="LMS_CONFIG from a Model Config node. The model_key determines which model to load.",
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
                LMS_CONFIG.Output(
                    id="config",
                    display_name="Config",
                    tooltip="The same LMS_CONFIG passed in, ready to connect to Bridge or other nodes.",
                ),
                io.String.Output(
                    id="status",
                    display_name="Status",
                    tooltip="Loading status message (success or error)",
                ),
            ],
            is_output_node=True,
        )

    @classmethod
    def _resolve_config(cls, config) -> LMSConfig:
        """Resolve LMS_CONFIG input to LMSConfig instance.

        Accepts LMSConfig object, dict (from ComfyUI serialization), or None.

        Args:
            config: The config input (LMSConfig, dict, or None).

        Returns:
            LMSConfig instance.

        Raises:
            ValueError: If config is None.
        """
        if config is None:
            raise ValueError("LMS_CONFIG input is required")
        if isinstance(config, LMSConfig):
            return config
        if isinstance(config, dict):
            return LMSConfig(**config)
        raise ValueError(
            f"Expected LMS_CONFIG, dict, or None, got {type(config).__name__}"
        )

    @classmethod
    def execute(
        cls,
        config,
        host: str = "localhost",
        port: int = 1234,
        api_token: str = "",
        timeout_seconds: int = 300,
        debug: bool = False,
    ) -> io.NodeOutput:
        """Load the model and pass config through.

        Args:
            config: LMS_CONFIG input (LMSConfig or dict).
            host: LM Studio server host.
            port: LM Studio server port.
            api_token: Bearer token for authentication.
            timeout_seconds: Model loading timeout.
            debug: Enable detailed logging.

        Returns:
            io.NodeOutput with config passthrough and status message.
        """
        debug = bool(debug)
        cfg = cls._resolve_config(config)
        model_key = (cfg.model_key or "").strip()
        host = (host or "localhost").strip()
        api_token = (
            str(api_token).strip() if api_token and api_token is not False else ""
        )

        # Resolve effective model (auto-detect if empty)
        models_list = None
        effective_model = model_key

        if not model_key:
            # Auto-detect: fetch models list once
            models_list, error = fetch_models_list(host, port, api_token, debug)
            if error:
                return io.NodeOutput(
                    config.to_dict() if isinstance(config, LMSConfig) else config,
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
                return io.NodeOutput(
                    config.to_dict() if isinstance(config, LMSConfig) else config,
                    error_msg,
                    ui=ui.PreviewText(error_msg, cls=cls),
                )

            if debug:
                print(
                    f"[LM Studio Model Loader] Auto-detected model: {effective_model}"
                )
        else:
            # Validate model exists in catalog
            models_list, error = fetch_models_list(host, port, api_token, debug)
            if error:
                return io.NodeOutput(
                    config.to_dict() if isinstance(config, LMSConfig) else config,
                    error,
                    ui=ui.PreviewText(error, cls=cls),
                )

            valid_keys = [m.get("key") for m in models_list if isinstance(m, dict)]
            if model_key not in valid_keys:
                error_msg = (
                    f"Error: Model key '{model_key}' not found in LM Studio. "
                    f"Available models: {', '.join(valid_keys)}"
                )
                return io.NodeOutput(
                    config.to_dict() if isinstance(config, LMSConfig) else config,
                    error_msg,
                    ui=ui.PreviewText(error_msg, cls=cls),
                )

            effective_model = model_key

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
            )
            # Report final progress if callback was not invoked
            _progress_callback(
                1.0, "Model loading complete" if success else "Model loading failed"
            )
            if success:
                status_msg = f"Model '{effective_model}' loaded successfully."
                if debug:
                    print(f"[LM Studio Model Loader] {status_msg}")
            else:
                status_msg = (
                    f"Warning: Model '{effective_model}' preload request was not confirmed. "
                    f"It may still be loading. You can proceed, but the Bridge node might retry."
                )
                if debug:
                    print(f"[LM Studio Model Loader] {status_msg}")
        except Exception as e:
            status_msg = f"Error: Model loading failed: {e}"
            if debug:
                print(f"[LM Studio Model Loader] {status_msg}")

        return io.NodeOutput(
            config.to_dict() if isinstance(config, LMSConfig) else config,
            status_msg,
            ui=ui.PreviewText(status_msg, cls=cls),
        )
