"""
ComfyUI LM Studio Bridge - Integration with local LLM models
"""

from .nodes import LMStudioBridgeNode, LMStudioUnloadModels, LMStudioBridgeExtension

# Optional: Path to client-side JS (relative to this __init__.py)
# WEB_DIRECTORY = "./js"

# Optional but recommended: explicit exports for clean namespace
__all__ = ["comfy_entrypoint"]

async def comfy_entrypoint():
    return LMStudioBridgeExtension()
