"""Custom data types for LM Studio Bridge."""

from dataclasses import dataclass, asdict

from comfy_api.latest import io


@dataclass
class LMSConfig:
    """Model configuration dataclass for LM Studio inference settings.

    Collects model selection and sampling parameters into a single
    typed object that can be passed between nodes via the LMS_CONFIG
    custom dataflow type.
    """

    model_key: str
    temperature: float
    top_p: float
    top_k: int
    repeat_penalty: float
    max_output_tokens: int
    reasoning_enabled: bool
    reasoning_level: str  # "low", "medium", "high"

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return asdict(self)


# Custom type for LMS_CONFIG dataflow between nodes.
# io.Custom() is the supported way to define custom data types in ComfyUI V3.
LMS_CONFIG = io.Custom("LMS_CONFIG")
