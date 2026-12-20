"""LM Studio Inference Config node — gathers inference parameters."""

from comfy_api.latest import io

from ..core.types import LMS_INFERENCE_CONFIG, LMSInferenceConfig


class LMStudioInferenceConfigNode(io.ComfyNode):
    """Gathers model selection and sampling parameters into a single LMS_INFERENCE_CONFIG object.

    This node does NOT make network requests. It only aggregates settings
    into a typed object that can be passed to LM Studio Bridge or Load Model.

    All numeric parameters use sentinel values (-1, -1.0) in the UI to represent
    "not set" (None). These are converted to None in execute() so that
    LM Studio uses its own defaults for unset parameters.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioInferenceConfig",
            display_name="LM Studio Config (Inference)",
            category="caradat/LMStudio",
            description=(
                "Collects model selection and sampling parameters into a single "
                "LMS_INFERENCE_CONFIG object."
            ),
            inputs=[
                io.String.Input(
                    id="model_key",
                    default="",
                    force_input=True,
                    display_name="Model Key",
                    tooltip="Model identifier (leave empty for auto-detection)",
                ),
                io.Float.Input(
                    id="temperature",
                    default=-1.0,
                    min=-1.0,
                    max=1.0,
                    step=0.1,
                    display_name="Temperature",
                    tooltip="Controls randomness in generation [0,1]. -1 = use LM Studio default.",
                ),
                io.Float.Input(
                    id="top_p",
                    default=-1.0,
                    min=-1.0,
                    max=1.0,
                    step=0.01,
                    display_name="Top P",
                    tooltip="Nucleus sampling minimum cumulative probability [0,1]. -1 = use LM Studio default.",
                ),
                io.Int.Input(
                    id="top_k",
                    default=-1,
                    min=-1,
                    max=100,
                    advanced=True,
                    display_name="Top K",
                    tooltip="Top-k sampling number of candidates. -1 = use LM Studio default.",
                ),
                io.Float.Input(
                    id="min_p",
                    default=-1.0,
                    min=-1.0,
                    max=1.0,
                    step=0.01,
                    advanced=True,
                    display_name="Min P",
                    tooltip="Minimum probability threshold for token selection [0,1]. -1 = use LM Studio default.",
                ),
                io.Float.Input(
                    id="repeat_penalty",
                    default=-1.0,
                    min=-1.0,
                    max=3.0,
                    step=0.1,
                    advanced=True,
                    display_name="Repeat Penalty",
                    tooltip="Repetition penalty (1.0 = no penalty, >1 reduces repetitions). -1 = use LM Studio default.",
                ),
                io.Int.Input(
                    id="max_output_tokens",
                    default=-1,
                    min=-1,
                    max=1048576,
                    display_name="Max Output Tokens",
                    tooltip="Maximum number of tokens to generate. -1 = use LM Studio default.",
                ),
                io.Combo.Input(
                    id="reasoning_enabled",
                    options=["Default", "Enable", "Disable"],
                    default="Default",
                    display_name="Enable Reasoning",
                    tooltip=(
                        "Enable reasoning output; level is controlled by Reasoning Level. "
                        "Disable sends 'off' when supported, otherwise uses the lowest "
                        "available effort where possible."
                    ),
                ),
                io.Combo.Input(
                    id="reasoning_level",
                    options=["Default", "low", "medium", "high"],
                    default="Default",
                    advanced=True,
                    display_name="Reasoning Level",
                    tooltip=(
                        "Depth of reasoning effort. 'Default' = let LM Studio choose. "
                        "Note: for effort-type models, 'Default' is treated as 'low' "
                        "when reasoning is explicitly enabled (to ensure reasoning activates)."
                    ),
                ),
            ],
            outputs=[
                LMS_INFERENCE_CONFIG.Output(
                    id="inference_config",
                    display_name="Inference Config",
                    tooltip="Inference configuration with sampling parameters",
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
        min_p: float,
        repeat_penalty: float,
        max_output_tokens: int,
        reasoning_enabled: str,
        reasoning_level: str,
    ) -> io.NodeOutput:
        # Convert sentinels to None
        _temperature = float(temperature) if temperature != -1.0 else None
        top_p = float(top_p) if top_p != -1.0 else None
        top_k = int(top_k) if top_k != -1 else None
        min_p = float(min_p) if min_p != -1.0 else None
        repeat_penalty = float(repeat_penalty) if repeat_penalty != -1.0 else None
        max_output_tokens = int(max_output_tokens) if max_output_tokens != -1 else None
        reasoning_enabled = {
            "Default": None,
            "Enable": True,
            "Disable": False,
        }.get(reasoning_enabled)
        reasoning_level = None if reasoning_level == "Default" else reasoning_level

        config = LMSInferenceConfig(
            model_key=str(model_key).strip() if model_key else "",
            temperature=_temperature,
            top_p=top_p,
            top_k=top_k,
            min_p=min_p,
            repeat_penalty=repeat_penalty,
            max_output_tokens=max_output_tokens,
            reasoning_enabled=reasoning_enabled,
            reasoning_level=reasoning_level,
        )
        return io.NodeOutput(config.to_dict())
