"""ComfyUI LM Studio Bridge - Node package."""

from .extension import LMStudioBridgeExtension

async def comfy_entrypoint():
    return LMStudioBridgeExtension()
