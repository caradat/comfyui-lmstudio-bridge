"""LM Studio Model Config node — gathers inference parameters."""

from comfy_api.latest import io

from ..core.types import LMSConfig, LMS_CONFIG


class LMStudioConfigAdvancedNode(io.ComfyNode):
    """Gathers model selection and sampling parameters into a single LMS_CONFIG object.

    This node does NOT make network requests. It only aggregates settings
    into a typed object that can be passed to LM Studio Bridge.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioConfigAdvanced",
            display_name="LM Studio Config (Advanced)",
            category="caradat",
            description="Collects model selection and sampling parameters into a single LMS_CONFIG object.",
            inputs=[
                io.String.Input(
                    id="model_key",
                    default="",
                    display_name="Model Key",
                    tooltip="Model identifier (leave empty for auto-detection)",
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
                    display_name="Top P",
                    tooltip="Nucleus sampling minimum cumulative probability [0,1]",
                ),
                io.Int.Input(
                    id="top_k",
                    default=40,
                    min=0,
                    max=100,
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
                io.Boolean.Input(
                    id="reasoning_enabled",
                    default=False,
                    display_name="Enable Reasoning",
                    tooltip="Enable reasoning output; level is controlled by Reasoning Level dropdown (low/medium/high)",
                ),
                io.Combo.Input(
                    id="reasoning_level",
                    options=["low", "medium", "high"],
                    default="low",
                    advanced=True,
                    display_name="Reasoning Level",
                    tooltip="Depth of reasoning effort (applied when model supports effort-based reasoning)",
                ),
            ],
            outputs=[
                LMS_CONFIG.Output(
                    id="config",
                    display_name="Config (Advanced)",
                    tooltip="Advanced configuration with full sampling parameters",
                ),
            ],
        )

    @classmethod
    def execute(
        cls,
        model_key: str,
        temperature: float,
        top_p: float,
        top_k: int,
        repeat_penalty: float,
        max_output_tokens: int,
        reasoning_enabled: bool,
        reasoning_level: str,
    ) -> io.NodeOutput:
        config = LMSConfig(
            model_key=str(model_key).strip() if model_key else "",
            temperature=float(temperature),
            top_p=float(top_p),
            top_k=int(top_k),
            repeat_penalty=float(repeat_penalty),
            max_output_tokens=int(max_output_tokens),
            reasoning_enabled=bool(reasoning_enabled),
            reasoning_level=str(reasoning_level),
        )
        return io.NodeOutput(config.to_dict())
