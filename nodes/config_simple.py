"""LM Studio Simple Config node — lightweight model configuration.

This node outputs an LMS_CONFIG with only model_key set, all other
fields are None. The Bridge node will skip sending None fields to
the LM Studio server, letting it use its own defaults.
"""

from comfy_api.latest import io

from ..core.types import LMSConfig, LMS_CONFIG


class LMStudioConfigSimpleNode(io.ComfyNode):
    """Outputs a simplified LMS_CONFIG with only model_key (server defaults for everything else).

    This is a lightweight alternative to LMStudioConfigAdvancedNode for users
    who want to specify only the model and let LM Studio handle sampling
    parameters (temperature, top_p, etc.) via its own defaults.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioConfigSimple",
            display_name="LM Studio Config (Simple)",
            category="caradat",
            description="Creates an LMS_CONFIG with only model_key. Server defaults are used for sampling parameters.",
            inputs=[
                io.String.Input(
                    id="model_key",
                    default="",
                    display_name="Model Key",
                    tooltip="Model identifier (leave empty for auto-detection in Bridge node)",
                ),
            ],
            outputs=[
                LMS_CONFIG.Output(
                    id="config",
                    display_name="Config (Simple)",
                    tooltip="Simple configuration using server defaults for sampling parameters",
                ),
            ],
        )

    @classmethod
    def execute(
        cls,
        model_key: str,
    ) -> io.NodeOutput:
        config = LMSConfig(
            model_key=str(model_key).strip() if model_key else "",
            temperature=None,
            top_p=None,
            top_k=None,
            repeat_penalty=None,
            max_output_tokens=None,
            reasoning_enabled=None,
            reasoning_level=None,
        )
        return io.NodeOutput(config.to_dict())
