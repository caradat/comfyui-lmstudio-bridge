"""LM Studio Load Config node — gathers model loading parameters."""

from comfy_api.latest import io

from ..core.types import LMS_LOAD_CONFIG, LMSLoadConfig


class LMStudioLoadConfigNode(io.ComfyNode):
    """Gathers model loading parameters (GPU, context, etc.) into LMS_LOAD_CONFIG.

    This node does NOT make network requests. It only aggregates settings
    into a typed object that can be passed to the Load Model node.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="caradat.LMStudioLoadConfig",
            display_name="LM Studio Config (Load)",
            category="caradat/LMStudio",
            description=(
                "Creates an LMS_LOAD_CONFIG with model loading parameters. "
                "Connect to Load Model node for custom GPU/memory settings."
            ),
            inputs=[
                io.String.Input(
                    id="model_key",
                    default="",
                    force_input=True,
                    display_name="Model Key",
                    tooltip="Model identifier (leave empty for auto-detect)",
                ),
                io.Int.Input(
                    id="context_length",
                    default=0,
                    min=0,
                    max=262144,
                    step=1024,
                    display_name="Context Length",
                    tooltip="Maximum context length in tokens (0 = use LM Studio default)",
                ),
                io.Int.Input(
                    id="eval_batch_size",
                    default=-1,
                    min=-1,
                    max=4096,
                    advanced=True,
                    display_name="Eval Batch Size",
                    tooltip="Input tokens per batch (llama.cpp only). -1 = use LM Studio default.",
                ),
                io.Combo.Input(
                    id="flash_attention",
                    options=["Default", "On", "Off"],
                    default="Default",
                    advanced=True,
                    display_name="Flash Attention",
                    tooltip="Enable Flash Attention (llama.cpp only). Default = use LM Studio default.",
                ),
                io.Int.Input(
                    id="num_experts",
                    default=-1,
                    min=-1,
                    advanced=True,
                    display_name="Num Experts (MoE)",
                    tooltip="Number of experts for MoE models (llama.cpp only). -1 = use LM Studio default.",
                ),
                io.Combo.Input(
                    id="offload_kv_cache_to_gpu",
                    options=["Default", "On", "Off"],
                    default="Default",
                    advanced=True,
                    display_name="Offload KV Cache to GPU",
                    tooltip="Offload KV cache to GPU (llama.cpp only). Default = use LM Studio default.",
                ),
            ],
            outputs=[
                LMS_LOAD_CONFIG.Output(
                    id="load_config",
                    display_name="Load Config",
                    tooltip="Model loading configuration (GPU, context, etc.)",
                ),
            ],
        )

    @classmethod
    def execute(
        cls,
        model_key: str,
        context_length: int,
        eval_batch_size: int,
        flash_attention: str,
        num_experts: int,
        offload_kv_cache_to_gpu: str,
    ) -> io.NodeOutput:
        # Convert sentinels to None
        _context_length = int(context_length) if context_length != 0 else None
        _eval_batch_size = int(eval_batch_size) if eval_batch_size != -1 else None
        _flash_attention = {
            "Default": None,
            "On": True,
            "Off": False,
        }.get(flash_attention)
        _num_experts = int(num_experts) if num_experts != -1 else None
        _offload_kv = {
            "Default": None,
            "On": True,
            "Off": False,
        }.get(offload_kv_cache_to_gpu)

        config = LMSLoadConfig(
            model_key=str(model_key).strip() if model_key else "",
            context_length=_context_length,
            eval_batch_size=_eval_batch_size,
            flash_attention=_flash_attention,
            num_experts=_num_experts,
            offload_kv_cache_to_gpu=_offload_kv,
        )
        return io.NodeOutput(config.to_dict())
