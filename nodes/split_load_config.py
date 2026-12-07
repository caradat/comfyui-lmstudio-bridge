"""LM Studio Split Load Config node — decomposes LMS_LOAD_CONFIG into individual fields."""

from comfy_api.latest import io

from ..core.types import LMS_LOAD_CONFIG, LMSLoadConfig


class LMStudioSplitLoadConfigNode(io.ComfyNode):
    """Splits an LMS_LOAD_CONFIG object into individual parameter outputs.

    Useful for extracting specific fields from a config and wiring them
    to different nodes or for inspection/debugging.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioSplitLoadConfig",
            display_name="LM Studio Split Load Config",
            category="caradat/LMStudio",
            description=(
                "Decomposes an LMS_LOAD_CONFIG object into individual "
                "parameter outputs (model_key, context_length, flash_attention, etc.)."
            ),
            inputs=[
                LMS_LOAD_CONFIG.Input(
                    id="load_config",
                    display_name="Load Config",
                    tooltip="LMS_LOAD_CONFIG object to split into individual parameters",
                ),
            ],
            outputs=[
                io.String.Output(
                    id="model_key",
                    display_name="Model Key",
                    tooltip="Model identifier",
                ),
                io.Int.Output(
                    id="context_length",
                    display_name="Context Length",
                    tooltip="Context length value (None = use LM Studio default)",
                ),
                io.Int.Output(
                    id="eval_batch_size",
                    display_name="Eval Batch Size",
                    tooltip="Eval batch size value (None = use LM Studio default)",
                ),
                io.Boolean.Output(
                    id="flash_attention",
                    display_name="Flash Attention",
                    tooltip="Flash attention flag (None = use LM Studio default)",
                ),
                io.Int.Output(
                    id="num_experts",
                    display_name="Num Experts",
                    tooltip="Number of experts for MoE models (None = use LM Studio default)",
                ),
                io.Boolean.Output(
                    id="offload_kv_cache_to_gpu",
                    display_name="Offload KV Cache to GPU",
                    tooltip="Offload KV cache to GPU flag (None = use LM Studio default)",
                ),
            ],
        )

    @classmethod
    def execute(cls, load_config=None) -> io.NodeOutput:
        cfg = None
        if load_config is None:
            return io.NodeOutput(
                "",
                None,
                None,
                None,
                None,
                None,
                None,
            )

        if isinstance(load_config, LMSLoadConfig):
            cfg = load_config
        elif isinstance(load_config, dict):
            cfg = LMSLoadConfig(**load_config)
        else:
            return io.NodeOutput(
                "",
                None,
                None,
                None,
                None,
                None,
                None,
            )

        return io.NodeOutput(
            cfg.model_key or "",
            cfg.context_length,
            cfg.eval_batch_size,
            cfg.flash_attention,
            cfg.num_experts,
            cfg.offload_kv_cache_to_gpu,
        )
