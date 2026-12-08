"""Image processing utilities for LM Studio Bridge.

Handles tensor-to-PIL conversion, resizing, alpha channel optimization,
and base64 PNG encoding. No dependency on ComfyUI io/ui modules.
"""

import base64
import io as system_io

import numpy as np
import torch
from PIL import Image


def resize_image_if_needed(pil_image: Image.Image, max_dimension: int) -> Image.Image:
    """Resize an image if its largest dimension exceeds max_dimension.

    The aspect ratio is preserved.

    Args:
        pil_image: The input PIL Image.
        max_dimension: Maximum allowed width or height.

    Returns:
        The resized image, or the original if no resize was needed.
    """
    width, height = pil_image.size
    if max(width, height) > max_dimension:
        ratio = max_dimension / max(width, height)
        new_size = (int(width * ratio), int(height * ratio))

        # Pillow version compatibility for resampling filter
        try:
            # Pillow 10.0.0+
            resample_filter = Image.Resampling.LANCZOS
        except AttributeError:
            # Pillow < 10.0.0
            resample_filter = Image.LANCZOS

        return pil_image.resize(new_size, resample_filter)
    return pil_image


def encode_image(image_tensor, max_dimension: int) -> tuple[str, str]:
    """Convert a ComfyUI image tensor to a base64-encoded PNG string.

    Handles float32 [0,1] and uint8 [0,255] dtypes, resizes large images,
    removes unused alpha channels, and saves with PNG compression.

    Args:
        image_tensor: A (H, W, C) numpy array or torch tensor.
        max_dimension: Maximum allowed dimension for resizing.

    Returns:
        A tuple of (base64-encoded PNG string, MIME type "image/png").
    """
    # 1. Efficient Tensor to Numpy conversion
    if isinstance(image_tensor, torch.Tensor):
        img_array = image_tensor.cpu().numpy()
    else:
        img_array = np.array(image_tensor)

    if img_array.dtype == np.uint8:
        pass  # already uint8
    else:
        img_array = np.clip(img_array, 0, 1)
        img_array = (img_array * 255).astype(np.uint8)

    # 2. Create PIL Image
    if img_array.shape[-1] == 4:
        mode = "RGBA"
    else:
        mode = "RGB"

    pil_image = Image.fromarray(img_array, mode=mode)

    # 3. Resize if too large (reduces token/bandwidth usage)
    pil_image = resize_image_if_needed(pil_image, max_dimension)

    # 4. Optimization: Check Alpha Channel (Save RGB if alpha is unused)
    if pil_image.mode == "RGBA":
        alpha = pil_image.split()[3]
        if alpha.getextrema()[0] == 255:  # Min value is 255, so all are opaque
            pil_image = pil_image.convert("RGB")
            mode = "RGB"

    # 5. Encode to PNG with compression optimization
    buffer = system_io.BytesIO()
    save_kwargs = {
        "format": "PNG",
        "optimize": True,
        "compress_level": 6,
    }
    pil_image.save(buffer, **save_kwargs)

    img_b64 = base64.b64encode(buffer.getvalue()).decode()
    return img_b64, "image/png"


def process_image(
    image, debug: bool, max_dimension: int
) -> tuple[str | None, str | None]:
    """Process a single image from a batch and return base64 encoded data.

    Args:
        image: A single image tensor (H, W, C) or numpy array.
        debug: Whether to print debug messages.
        max_dimension: Maximum allowed dimension for resizing.

    Returns:
        A tuple of (base64 string or None, MIME type or None).
    """
    if image is None:
        return None, None

    try:
        img_b64, img_mime = encode_image(image, max_dimension)
        if debug:
            print(
                f"[LM Studio Bridge] Image encoded as PNG, base64 length: {len(img_b64)}"
            )
        return img_b64, img_mime
    except Exception as e:
        error_msg = f"Image encoding failed: {str(e)}"
        print(f"[LM Studio Bridge] Error: {error_msg}")
        return None, None
