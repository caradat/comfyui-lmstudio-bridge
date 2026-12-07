"""LM Studio Split Inference Config node — decomposes LMS_INFERENCE_CONFIG into individual fields."""

from comfy_api.latest import io

from ..core.types import LMS_INFERENCE_CONFIG, LMSInferenceConfig


class LMStudioSplitInferenceConfigNode(io.ComfyNode):
    """Splits an LMS_INFERENCE_CONFIG object into individual parameter outputs.

    Useful for extracting specific fields from a config and wiring them
    to different nodes or for inspection/debugging.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioSplitInferenceConfig",
            display_name="LM Studio Split Inference Config",
            category="caradat/LMStudio",
            description=(
                "Decomposes an LMS_INFERENCE_CONFIG object into individual "
                "parameter outputs (model_key, temperature, top_p, etc.)."
            ),
            inputs=[
                LMS_INFERENCE_CONFIG.Input(
                    id="inference_config",
                    display_name="Inference Config",
                    tooltip="LMS_INFERENCE_CONFIG object to split into individual parameters",
                ),
            ],
            outputs=[
                io.String.Output(
                    id="model_key",
                    display_name="Model Key",
                    tooltip="Model identifier",
                ),
                io.Float.Output(
                    id="temperature",
                    display_name="Temperature",
                    tooltip="Temperature value (None = use LM Studio default)",
                ),
                io.Float.Output(
                    id="top_p",
                    display_name="Top P",
                    tooltip="Top-p value (None = use LM Studio default)",
                ),
                io.Int.Output(
                    id="top_k",
                    display_name="Top K",
                    tooltip="Top-k value (None = use LM Studio default)",
                ),
                io.Float.Output(
                    id="repeat_penalty",
                    display_name="Repeat Penalty",
                    tooltip="Repeat penalty value (None = use LM Studio default)",
                ),
                io.Int.Output(
                    id="max_output_tokens",
                    display_name="Max Output Tokens",
                    tooltip="Max output tokens value (None = use LM Studio default)",
                ),
                io.Boolean.Output(
                    id="reasoning_enabled",
                    display_name="Reasoning Enabled",
                    tooltip="Reasoning enabled flag (None = use LM Studio default)",
                ),
                io.String.Output(
                    id="reasoning_level",
                    display_name="Reasoning Level",
                    tooltip="Reasoning level string (None = use LM Studio default)",
                ),
                io.Float.Output(
                    id="min_p",
                    display_name="Min P",
                    tooltip="Min-p value (None = use LM Studio default)",
                ),
            ],
        )

    @classmethod
    def execute(cls, inference_config=None) -> io.NodeOutput:
        cfg = None
        if inference_config is None:
            return io.NodeOutput(
                "",
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            )

        if isinstance(inference_config, LMSInferenceConfig):
            cfg = inference_config
        elif isinstance(inference_config, dict):
            cfg = LMSInferenceConfig(**inference_config)
        else:
            return io.NodeOutput(
                "",
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            )

        return io.NodeOutput(
            cfg.model_key or "",
            cfg.temperature,
            cfg.top_p,
            cfg.top_k,
            cfg.repeat_penalty,
            cfg.max_output_tokens,
            cfg.reasoning_enabled,
            cfg.reasoning_level,
            cfg.min_p,
        )
