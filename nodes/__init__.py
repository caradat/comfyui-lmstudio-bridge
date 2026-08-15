"""Nodes package for LM Studio Bridge."""

from comfy_api.latest import ComfyExtension, io

# Explicit imports — one per node file
from .bridge import LMStudioBridgeNode
from .unload_models import LMStudioUnloadModels
from .inference_config import LMStudioInferenceConfigNode
from .load_config import LMStudioLoadConfigNode
from .load_model import LMStudioLoadModelNode
from .split_inference_config import LMStudioSplitInferenceConfigNode
from .split_load_config import LMStudioSplitLoadConfigNode
from .model_selector import LMStudioModelSelectorNode

__all__ = [
    "LMStudioBridgeNode",
    "LMStudioUnloadModels",
    "LMStudioInferenceConfigNode",
    "LMStudioLoadConfigNode",
    "LMStudioLoadModelNode",
    "LMStudioSplitInferenceConfigNode",
    "LMStudioSplitLoadConfigNode",
    "LMStudioModelSelectorNode",
]


class LMStudioBridgeExtension(ComfyExtension):
    """Main extension registering all LM Studio Bridge nodes."""

    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [
            LMStudioBridgeNode,
            LMStudioUnloadModels,
            LMStudioInferenceConfigNode,
            LMStudioLoadConfigNode,
            LMStudioLoadModelNode,
            LMStudioSplitInferenceConfigNode,
            LMStudioSplitLoadConfigNode,
            LMStudioModelSelectorNode,
        ]


async def comfy_entrypoint() -> ComfyExtension:
    return LMStudioBridgeExtension()
