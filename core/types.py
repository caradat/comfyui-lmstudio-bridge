"""Custom data types for LM Studio Bridge."""

from dataclasses import dataclass, asdict

from comfy_api.latest import io


@dataclass
class LMSLoadConfig:
    """Parameters for POST /api/v1/models/load.

    Collects model loading parameters (GPU, context, etc.) into a single
    typed object that can be passed between nodes via the LMS_LOAD_CONFIG
    custom dataflow type.
    """

    model_key: str
    context_length: int | None = None
    eval_batch_size: int | None = None
    flash_attention: bool | None = None
    num_experts: int | None = None
    offload_kv_cache_to_gpu: bool | None = None

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return asdict(self)


@dataclass
class LMSInferenceConfig:
    """Parameters for POST /api/v1/chat (inference).

    Collects model selection and sampling parameters into a single
    typed object that can be passed between nodes via the LMS_INFERENCE_CONFIG
    custom dataflow type.
    """

    model_key: str
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    min_p: float | None = None
    repeat_penalty: float | None = None
    max_output_tokens: int | None = None
    reasoning_enabled: bool | None = None
    reasoning_level: str | None = None
    # "low", "medium", "high", or None (use LM Studio default)

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization.

        Note: Does NOT filter None values — all fields are preserved
        so that the receiving node can reconstruct the dataclass.
        Filtering of None values happens only before HTTP requests
        (in bridge.py::_build_payload and load_model.py).
        """
        return asdict(self)


# Custom types for dataflow between nodes.
# io.Custom() is the supported way to define custom data types in ComfyUI V3.
LMS_LOAD_CONFIG = io.Custom("LMS_LOAD_CONFIG")
LMS_INFERENCE_CONFIG = io.Custom("LMS_INFERENCE_CONFIG")
LMS_RESPONSE = io.Custom("LMS_RESPONSE")


def _filter_http_payload(d: dict) -> dict:
    """Remove None values from a dict before sending to HTTP.

    Used by nodes and client layers to strip unset optional parameters
    (represented as ``None``) from serialised config objects before
    passing them to the LM Studio API.

    Args:
        d: Dictionary with potentially ``None`` values.

    Returns:
        A new dictionary containing only key/value pairs where value
        is not ``None``.
    """
    return {k: v for k, v in d.items() if v is not None}

