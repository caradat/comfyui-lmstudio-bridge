"""ComfyUI extension entrypoint for LM Studio Bridge."""

from comfy_api.latest import ComfyExtension, io

from .nodes import (
    LMStudioBridgeNode,
    LMStudioUnloadModels,
    LMStudioConfigAdvancedNode,
    LMStudioConfigSimpleNode,
    LMStudioModelLoaderNode,
)


class LMStudioBridgeExtension(ComfyExtension):
    """Main extension registering all LM Studio Bridge nodes."""

    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [
            LMStudioBridgeNode,
            LMStudioUnloadModels,
            LMStudioConfigAdvancedNode,
            LMStudioConfigSimpleNode,
            LMStudioModelLoaderNode,
        ]
