---
name: comfyui-data
description: "ComfyUI V3 type system reference: built-in and custom types, Python data structures, input and output constructors, schemas, NodeOutput, validation and migration errors."
type: prompt
whenToUse: When changing core/types.py, node schemas, custom types, input or output constructors, NodeOutput, or V3 data structures.
---

# comfyui-data — ComfyUI V3 Type System

This document describes the built-in data types of the ComfyUI API V3, including all documented and advanced constructor parameters, plus the exact Python structures required for complex outputs.

> **Version**: Reconciled with ComfyUI 0.47.3 and current V3 migration documentation on 2026-12-07
> **Sources**: the local installation's `comfy_api/latest/_io.py` (authoritative for runtime signatures) and [upstream `_io.py`](https://raw.githubusercontent.com/Comfy-Org/ComfyUI/master/comfy_api/latest/_io.py)
> **Migration guide**: https://docs.comfy.org/custom-nodes/v3_migration

---

## Links
V3 API types file (`_io.py`):  
https://raw.githubusercontent.com/Comfy-Org/ComfyUI/master/comfy_api/latest/_io.py

## Imports
```python
from comfy_api.latest import io, ComfyNode, NodeOutput
```

*Note: `ComfyNode` is also accessible as `io.ComfyNode`. Both styles work.*

## Basic Principles
- A node inherits from `io.ComfyNode` (or directly from `ComfyNode`).
- Override:
  - `define_schema(cls) -> io.Schema` — node declaration
  - `execute(cls, **kwargs) -> NodeOutput` — execution logic
- Data types are set via `io.*.Input` / `io.*.Output` classes.
- All types have attributes `Type` (type hint) and `io_type` (string identifier).
- **Input parameter name is `id`** (not `name`) — this matches the source API exactly.

## Dynamic Combo and `AnyType` contracts

### Dynamic Combo values

Server-side prompt validation compares Combo values against the options in the Python
schema. Frontend-only updates to `widget.options.values` do not mutate that schema. For a
Python stub such as `io.Combo.Input("model_key", options=[""])`, a non-empty dynamic key is
rejected with `value_not_in_list` unless the node supplies an appropriate `validate_inputs`
contract.

- Validate the dynamic key format and current catalog yourself; do not blindly return `True`.
- Inputs requested by a custom validation function skip corresponding default checks, so
  preserve min/max, host/port and other security validation manually.
- Revalidate at `execute` for linked values and direct invocation.
- Verify with real `execution.validate_prompt()` and a real `/prompt` workflow. See
  `skill:comfyui-verification` §3.3 and §9.1.

### `AnyType` and typed dictionaries

`AnyType` accepts unrelated data and does not preserve the original custom wire type for
runtime branching. A dictionary with `model_key` can be an inference config, load config or
arbitrary user data. Shared field presence is not a type discriminator.

For side effects restricted to a typed config, accept the actual dataclass or require an
exact dictionary shape matching all of its dataclass fields. Otherwise treat the value as
opaque passthrough data. Add a negative check with a different config containing the same
common key.

---

## Complete List of Built-in Types

### 1. Primitives (Widgets)
| Type | Input class | Output class | Python type |
|------|-------------|--------------|-------------|
| Boolean | `io.Boolean.Input` | `io.Boolean.Output` | `bool` |
| Integer | `io.Int.Input` | `io.Int.Output` | `int` |
| Float | `io.Float.Input` | `io.Float.Output` | `float` |
| String | `io.String.Input` | `io.String.Output` | `str` |
| Dropdown | `io.Combo.Input` | `io.Combo.Output` | `str` |
| Multi-select | `io.MultiCombo.Input` | — (value is `list[str]`) | `list[str]` |

> **Note on `MultiCombo`:** While the UI widget is serialized to the frontend as a `multi_select` configuration object, the value received in the `execute` method is strictly a `list[str]`.

### 2. Visual / Multimedia
| Type | Input | Output | Python type |
|------|-------|--------|-------------|
| Image | `io.Image.Input` | `io.Image.Output` | `torch.Tensor` |
| Mask | `io.Mask.Input` | `io.Mask.Output` | `torch.Tensor` |
| Latent | `io.Latent.Input` | `io.Latent.Output` | `LatentDict` (dict with `samples`, `noise_mask`, …) |
| Audio | `io.Audio.Input` | `io.Audio.Output` | `AudioDict` (dict with `waveform`, `sampler_rate`) |
| Video | `io.Video.Input` | `io.Video.Output` | `VideoInput` (custom class) |
| SVG | `io.SVG.Input` | `io.SVG.Output` | `_SVG` (custom class) |
| Webcam | `io.Webcam.Input` | `io.Webcam.Output` | `str` |
| WanCameraEmbedding | `io.WanCameraEmbedding.Input` | `io.WanCameraEmbedding.Output` | `torch.Tensor` |

### 3. Models and Encoders
| Type | Input / Output class | Python type (if TYPE_CHECKING) |
|------|----------------------|-------------------------------|
| Diffusion Model | `io.Model` | `ModelPatcher` |
| CLIP text encoder | `io.Clip` | `CLIP` |
| VAE | `io.Vae` | `VAE` |
| ControlNet | `io.ControlNet` | `ControlNet` |
| GLIGEN | `io.Gligen` | `ModelPatcher` |
| CLIP Vision | `io.ClipVision` | `ClipVisionModel` |
| CLIP Vision Output | `io.ClipVisionOutput` | `ClipVisionOutput_` |
| Style Model | `io.StyleModel` | `StyleModel_` |
| Upscale Model | `io.UpscaleModel` | `ImageModelDescriptor` |
| Latent Upscale Model | `io.LatentUpscaleModel` | `Any` |
| Background Removal | `io.BackgroundRemoval` | `BackgroundRemovalModel` |
| LoRA Model | `io.LoraModel` | `dict[str, torch.Tensor]` |
| Audio Encoder | `io.AudioEncoder` | `Any` |
| Audio Encoder Output | `io.AudioEncoderOutput` | `Any` |
| Photomaker | `io.Photomaker` | `Any` |

### 4. Generation Control
| Type | Input / Output class | Python type |
|------|----------------------|-------------|
| Conditioning | `io.Conditioning` | `list[tuple[torch.Tensor, PooledDict]]` |
| Sampler | `io.Sampler` | `Sampler` |
| Sigmas | `io.Sigmas` | `torch.Tensor` |
| Noise | `io.Noise` | `torch.Tensor` |
| Guider | `io.Guider` | `CFGGuider` |
| Timesteps Range | `io.TimestepsRange` | `tuple[int, int]` |
| Latent Operation | `io.LatentOperation` | `Callable[[torch.Tensor], torch.Tensor]` |

### 5. 3D Types
| Type | Input / Output | Python type |
|------|----------------|-------------|
| Voxels | `io.Voxel` | `VOXEL` |
| Meshes | `io.Mesh` | `MESH` |
| Gaussian splats | `io.Splat` | `SPLAT` |
| File 3D (any) | `io.File3DAny` | `File3D` |
| File 3D GLB | `io.File3DGLB` | `File3D` |
| File 3D GLTF | `io.File3DGLTF` | `File3D` |
| File 3D FBX | `io.File3DFBX` | `File3D` |
| File 3D OBJ | `io.File3DOBJ` | `File3D` |
| File 3D STL | `io.File3DSTL` | `File3D` |
| File 3D USDZ | `io.File3DUSDZ` | `File3D` |
| File 3D PLY | `io.File3DPLY` | `File3D` |
| File 3D SPLAT | `io.File3DSPLAT` | `File3D` |
| File 3D SPZ | `io.File3DSPZ` | `File3D` |
| File 3D KSPLAT | `io.File3DKSPLAT` | `File3D` |
| File 3D splat (any supported container) | `io.File3DSplatAny` | `File3D` |
| File 3D point cloud (any supported container) | `io.File3DPointCloudAny` | `File3D` |
| Load 3D Camera | `io.Load3DCamera` | `CameraInfo` (TypedDict) |
| Load 3D Model Info | `io.Load3DModelInfo` | `list[Model3DTransform]` |
| Load 3D | `io.Load3D` | `Model3DDict` |
| Load 3D Animation | `io.Load3DAnimation` | (same as above) |

### 6. Flow Control and Dynamic Types
| Type | Purpose | Python type |
|------|---------|---------|
| `io.AnyType` | Accepts any type. **Use `io.AnyType` (not the string `"*"`)** for passthrough nodes. Disables static connection type checking. | `Any` |
| `io.MultiType` | Input that accepts several distinct types | `Any` |
| `io.MatchType` | Types matched by a template pattern | `Any` |
| `io.Autogrow` | Dynamically creates inputs with a prefix/naming scheme | `dict[str, Any]` in `execute` |
| `io.DynamicCombo` | Dropdown that changes which inputs appear | `dict[str, Any]` containing the selected key and its inputs |
| `io.DynamicSlot` | Advanced dynamic connection slot | varies |

**Supplement: Examples and details**
- **`io.AnyType`** – The preferred way to accept any type. **Never use the literal string `"*"`** as a type; it is not officially supported and may break connections. Use `io.AnyType.Input(id="...")` and `io.AnyType.Output()` instead.
- `io.MatchType.Input(id="model", template=io.MatchType.Template(template_id="MyModelType", allowed_types=[io.Model, io.LoraModel]))` – enforces that all inputs sharing `MyModelType` have the same concrete type.
- `io.Autogrow.Input(id="latent", template=io.Autogrow.TemplatePrefix(io.Latent.Input("latent"), prefix="latent_", min=1, max=4))` – the UI will let users add `latent_1`, `latent_2`, … dynamically.
- `io.Autogrow.Input(id="images", template=io.Autogrow.TemplateNames(io.Image.Input("image"), names=["main", "secondary", "backup"], min=1))` – uses explicit slot names instead of a numeric prefix.
- `io.DynamicCombo.Input(id="mode", options=[io.DynamicCombo.Option(key="simple", inputs=[...])])` – used with additional logic to show/hide other inputs.
- `io.DynamicSlot.Input(slot=io.Image.Input("slot"), inputs=[...])` – a slot that can be connected to any type; often used with `check_lazy_status`.

### 7. Other Utility Types
| Type | Python type |
|------|-------------|
| `io.Hooks` | `HookGroup` |
| `io.HookKeyframes` | `HookKeyframeGroup` |
| `io.FlowControl` | `tuple[str, Any]` |
| `io.Accumulation` | `AccumulationDict` (dict with `accum: list[Any]`) |
| `io.Point` | `Any` (deprecated) |
| `io.FaceAnalysis` | `Any` |
| `io.BBOX` | `Any` |
| `io.SEGS` | `Any` |
| `io.ModelPatch` | `Any` |
| `io.Tracks` | `TrackDict` (dict with `track_path` and `track_visibility` tensors) |
| `io.Color` | `str` (color picker widget) |
| `io.ImageCompare` | `dict` (image comparison widget) |
| `io.BoundingBox` | `BoundingBoxDict` (x,y,width,height) |
| `io.Curve` | `CurveInput_` (list of points) |
| `io.Histogram` | `list[int]` |
| `io.Range` | `RangeInput` (range widget) |
| `io.LossMap` | `LossMapDict` (dict with `loss: list[torch.Tensor]`) |
| `io.Dict` | `dict` |
| `io.Array` | `list` |
| `io.Layers` | `Layers.Document` (version, optional canvas and layer items) |
| `io.Compositor` | `Compositor.LayerState` (canvas, layers and optional state) |
| `io.CameraInfoState` | `dict`; input-only widget type |
| `io.Colors` | `list[str]` |
| `io.BoundingBoxes` | `list[BoundingBoxWithMetadata]` |
| `io.VideoEdit` | `VideoEditDict` with optional `trim` and `crop` |
| `io.ResolutionPreview` | `dict` |


## Basic Examples

Basic examples of some io types usage.

```python
# V3 requires explicit class definition (Enum) for Combo inputs

# Basic Primitives
io.Int.Input("steps", default=20, min=1, max=150, step=1, tooltip="Number of sampling steps")
io.Float.Input("cfg", default=7.0, min=0.0, max=30.0, tooltip="CFG scale")
io.String.Input("prompt", default="", multiline=True, tooltip="Text prompt")
io.Boolean.Input("use_control", default=False, tooltip="Enable control net")

# Combo Types (using explicit Enum classes - V3 Standard)
class InterpolationMethod(str, Enum):
  LINEAR = "linear"
  CUBIC = "cubic"
  NEAREST = "nearest"

class ProcessingMode(str, Enum):
  FAST = "fast"
  BALANCED = "balanced"
  QUALITY = "quality"
  
io.Combo.Input("method", options=InterpolationMethod, default=InterpolationMethod.LINEAR, tooltip="Interpolation method")
io.Combo.Input("mode", options=ProcessingMode, default=ProcessingMode.BALANCED, tooltip="Processing mode")

# MultiType
io.MultiType.Input("input", types=[io.Image, io.Latent])

# AutoGrow (TemplatePrefix)
io.Autogrow.Input("latent", template=io.Autogrow.TemplatePrefix(
  io.Latent.Input("latent"), prefix="latent_", min=1, max=4
))

# AutoGrow (TemplateNames)
io.Autogrow.Input("images", template=io.Autogrow.TemplateNames(
  io.Image.Input("image"), names=["main", "alt_1", "alt_2"], min=1
))

# DynamicCombo: Dropdown that reveals specific sub-inputs based on the selected option
io.DynamicCombo.Input(
  id="processing_mode",
  options=[
    io.DynamicCombo.Option(
      key="fast",
      inputs=[
        io.Int.Input("speed", default=10, tooltip="Processing speed"),
      ]
    ),
    io.DynamicCombo.Option(
      key="quality",
      inputs=[
        io.Float.Input("detail", default=0.8, min=0.0, max=1.0, tooltip="Detail level"),
        io.Boolean.Input("use_hq", default=True, tooltip="High quality mode"),
      ]
    ),
  ]
)
```

---

## 🧱 Data Structures for Outputs (Python Types Reference)

For many node outputs, the value is a simple `torch.Tensor` (Image, Mask, Sigmas, etc.) or a primitive.
However, some types require **specific dictionary or object structures**. This section describes
the exact fields and types you must construct when returning an output of that type.

### General Rules
- The `io.*.Type` annotation in `execute` signature is only a type hint; you must return the **concrete Python object** described below.
- Always construct a new instance (or dict) for each execution; never mutate a global object.
- For typed outputs, returning an invalid structure will cause downstream node failures.
- ✅ **For `io.String.Output`**: it is acceptable to `return io.NodeOutput("Error: ...")`
- ❌ **For typed outputs** (`io.BoundingBox`, `io.Image`, `io.Latent`, `io.Mask`, etc.):
  **NEVER return a string**. Doing so will crash downstream nodes expecting a tensor or dict.
  **Always raise an exception instead:**
  ```python
  if image is None:
      raise ValueError("Image input is required.")
  ```
  ComfyUI will catch the ValueError, mark the node red, and safely halt the execution branch.

---

### 2. Visual / Multimedia – Detailed Structures

#### `io.Latent` (`LatentDict`)
```python
# TypedDict fields:
{
    "samples": torch.Tensor,          # shape (B, C, H, W), float32
    "noise_mask": torch.Tensor | None, # NotRequired, shape (B, H, W)
    "batch_index": list[int] | None,   # NotRequired
    "type": str | None                 # NotRequired, e.g. "audio", "hunyuan3dv2"
}
```

#### `io.Audio` (`AudioDict`)
```python
{
    "waveform": torch.Tensor,    # shape (channels, samples) or (batch, channels, samples)
    "sampler_rate": int,         # e.g., 44100
}
```

#### `io.Video`
Python type is `VideoInput` from `comfy_api.input`. Treat it as a video interface, not as
a guessed tensor constructor. Use a concrete video object supplied by ComfyUI or inspect
the installed `comfy_api.input` implementations and native video nodes before constructing
one. Do not invent `frames`, `frame_rate` or `duration` constructor arguments.

#### `io.SVG`
Python type is `_SVG` (internal class). Typically you pass a string of valid SVG markup.
```python
from comfy_api.latest.io import _SVG
svg_obj = _SVG("<svg ...>...</svg>")
```

---

### 3. Models and Encoders – Structures
Most model types (Model, Clip, VAE, ControlNet, …) are **opaque internal wrappers**.
As a node author, you typically receive them from upstream and forward them downstream;
you do **not** construct them manually. If you need to load a model, use ComfyUI's model
management functions (e.g., `folder_paths`, `comfy.sd.load_checkpoint_guess_config`).

---

### 5. 3D Types – Structures

#### `io.Load3DCamera` (`CameraInfo`)
```python
{
    "position": dict[str, float | int],   # e.g., {"x": 0, "y": 0, "z": 1}
    "target": dict[str, float | int],
    "zoom": float | int,
    "cameraType": str,                     # "perspective" | "orthographic"
    "quaternion": dict[str, float | int] | None,   # NotRequired
    "fov": float | int | None,                    # NotRequired, vertical FOV in degrees
    "aspect": float | int | None,                 # NotRequired
    "near": float | int | None,                   # NotRequired
    "far": float | int | None,                    # NotRequired
    "frustum": dict[str, float | int] | None      # NotRequired, orthographic only
}
```

#### `io.Load3DModelInfo` (`list[Model3DTransform]`)
```python
# Each Model3DTransform:
{
    "position": dict[str, float | int],   # world position
    "quaternion": dict[str, float | int], # normalized, dimensionless
    "scale": dict[str, float | int]       # dimensionless multiplier
}
```

#### `io.Load3D` / `io.Load3DAnimation` (`Model3DDict`)
```python
{
    "image": str,            # file path or identifier
    "mask": str,
    "normal": str,
    "camera_info": CameraInfo,
    "recording": str | None,                        # NotRequired
    "model_3d_info": list[Model3DTransform] | None  # NotRequired
}
```

---

### 7. Other Utility Types – Detailed Structures

#### `io.BoundingBox` (`BoundingBoxDict`)
```python
{
    "x": int,
    "y": int,
    "width": int,
    "height": int
}
# Coordinates are in pixels, not normalized.
```

#### `io.LossMap` (`LossMapDict`)
```python
{
    "loss": list[torch.Tensor]   # list of loss tensors
}
```

#### `io.Tracks` (`TrackDict`)
```python
{
    "track_path": torch.Tensor,
    "track_visibility": torch.Tensor
}
```

#### `io.Accumulation` (`AccumulationDict`)
```python
{
    "accum": list[Any]
}
```

#### `io.ImageCompare`
A simple widget input, no complex output structure. Typically not used as an output type.

#### `io.Curve`
Type is `CurveInput_`. Usually a list of `(float, float)` points (e.g. `[(0.0,0.0), (1.0,1.0)]`). Default for widget is `[(0.0, 0.0), (1.0, 1.0)]` with interpolation `"monotone_cubic"`.

#### `io.Range`
Type is `RangeInput` (imported). Often a dict with `"min"` and `"max"` keys (e.g. `{"min": 0.0, "max": 1.0}`).

#### `io.Color`
Hex color string, e.g., `"#FF5733"`.

#### `io.Histogram`
`list[int]` – a list of bin counts.

#### `io.BBOX` / `io.SEGS` / `io.Point` / `io.FaceAnalysis`
Opaque legacy integration types whose current `Type` is `Any`. The local `_io.py` does not
mark all of them as formally deprecated, but new nodes should avoid them unless a concrete
compatibility requirement exists.

---

### Usage in `execute` and `NodeOutput`
When your node outputs one of these types, construct the appropriate dictionary or object and pass it positionally to `NodeOutput(...)`.

```python
class DetectBoundingBoxNode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="MyOrg.DetectBBox",
            inputs=[io.Image.Input(id="image")],
            outputs=[io.BoundingBox.Output()],
        )

    @classmethod
    def execute(cls, image: torch.Tensor) -> io.NodeOutput:
        bbox = {"x": 10, "y": 20, "width": 200, "height": 150}
        return io.NodeOutput(bbox)
```

> **Agent Note:** Always check the linked `_io.py` file for the exact TypedDict definitions,
> as field names or types may evolve. The structures above reflect the current source.

---

### 8. Hidden Variables
Used inside `io.Schema(hidden=[...])`:
- `io.Hidden.unique_id` — node ID
- `io.Hidden.prompt` — full prompt data
- `io.Hidden.extra_pnginfo` — PNG metadata
- `io.Hidden.dynprompt` — dynamic prompt
- `io.Hidden.auth_token_comfy_org` — auth token
- `io.Hidden.api_key_comfy_org` — ComfyOrg API key

*Example:*
```python
io.Schema(
    node_id="MyNode",
    hidden=[io.Hidden.unique_id, io.Hidden.prompt]
)
```

> **Note on `ui.ImageSaveHelper`:** If your node saves images to disk, use `ui.ImageSaveHelper.get_save_images_ui(..., cls=cls)`. Passing `cls` allows the helper to automatically extract and embed `prompt` and `extra_pnginfo` into the saved PNG, provided you declared them in `io.Schema(hidden=[...])`.

---

## 📋 Input Constructor Parameters (Complete Reference)

> **⚠️ Directives for the Agent**  
> The following tables list **all stable parameters** for each input type based on `_io.py`.  
> **Always refer to the official `_io.py` source file** (linked at the top) for the full, authoritative signature.  
> The file may contain additional optional arguments, display‑mode enums, or new features.  
> When in doubt, open that file and inspect the `__init__` method of the relevant `Input` class.

### 🔧 Common Parameters for ALL Input Types

These parameters are available on the base `Input` class and apply to **every** input type:

| Parameter | Type | Description |
|-----------|------|-------------|
| `id` | `str` | **Required.** Input identifier (must match `execute` parameter name) |
| `display_name` | `str` | Display name for the input slot |
| `optional` | `bool` | If `True`, input may be left unconnected; default is `False` |
| `tooltip` | `str` | Hover text for the widget/slot |
| `lazy` | `bool` | Enable lazy evaluation — value loaded only when needed |
| `raw_link` | `bool` | Pass raw data reference without automatic deserialization |
| `extra_dict` | `dict` | Arbitrary metadata passed to frontend (advanced use) |
| `advanced` | `bool` | If `True`, hides this input under an “Advanced” collapsible section |

---

### Primitives / Widgets (`WidgetInput` subclasses)

*Applies to: `Int`, `Float`, `String`, `Boolean`, `Combo`, `MultiCombo`, `Webcam`, `BoundingBox`, `Color`, `Curve`, `Range`*

| Parameter | Type | Description |
|-----------|------|-------------|
| `default` | varies | Default value (required unless `optional=True`) |
| `socketless` | `bool` | If `True`, widget has no connection slot (visual‑only) |
| `force_input` | `bool` | Force frontend to **show a connection slot** even for widget inputs; serialized as `forceInput` |
| `widget_type` | `str` | Override the frontend widget type (advanced) |

#### `io.Int.Input` / `io.Float.Input` — Additional Parameters
| Parameter | Type | Description |
|-----------|------|-------------|
| `min` | `int` / `float` | Minimum value |
| `max` | `int` / `float` | Maximum value |
| `step` | `int` / `float` | Step increment |
| `display_mode` | `io.NumberDisplay` | `io.NumberDisplay.number`, `io.NumberDisplay.slider`, `io.NumberDisplay.gradient_slider` (Float only) |
| `control_after_generate` | `io.ControlAfterGenerate` | `fixed`, `increment`, `decrement`, `randomize` |
| `round` | `float` | (Float only) rounding increment |
| `gradient_stops` | `list[dict]` | (Float only) gradient stops for `gradient_slider` |

#### `io.String.Input` — Additional Parameters
| Parameter | Type | Description |
|-----------|------|-------------|
| `multiline` | `bool` | Multiline text box |
| `placeholder` | `str` | Placeholder text |
| `dynamic_prompts` | `bool` | Enable dynamic prompts |

#### `io.Boolean.Input` — Additional Parameters
| Parameter | Type | Description |
|-----------|------|-------------|
| `label_on` | `str` | Text for true state |
| `label_off` | `str` | Text for false state |

#### `io.Combo.Input` — Additional Parameters
| Parameter | Type | Description |
|-----------|------|-------------|
| `options` | `list[str]`, `list[int]`, `Enum` | Dropdown choices; Enum values are extracted |
| `default` | `str` / `int` / `Enum` member | Default selected value |
| `control_after_generate` | `io.ControlAfterGenerate` | After‑queue behaviour |
| `upload` | `UploadType` | `image_upload`, `audio_upload`, `video_upload`, `file_upload` |
| `image_folder` | `FolderType` | `input`, `output`, `temp` |
| `remote` | `RemoteOptions` | Remote data source configuration |

#### `io.MultiCombo.Input` — Additional Parameters
| Parameter | Type | Description |
|-----------|------|-------------|
| `options` | `list[str]` | Choices (multi‑select) |
| `default` | `list[str]` | Default selected values |
| `placeholder` | `str` | Placeholder text |
| `chip` | `bool` | Show as chips |

---

### Data / Connection Types

#### `io.Image.Input` / `io.Mask.Input` / `io.Latent.Input` / `io.Audio.Input` / `io.Video.Input` / `io.SVG.Input`
| Parameter | Type | Description |
|-----------|------|-------------|
| `id` | `str` | **Required.** Input identifier |
| `optional` | `bool` | Allow unconnected |
| `tooltip` | `str` | Hover text |
| `lazy` | `bool` | Lazy evaluation |
| `raw_link` | `bool` | Pass raw reference |
| `extra_dict` | `dict` | Arbitrary metadata |
| `advanced` | `bool` | Hide under Advanced |

#### Model & Object Inputs (`io.Model.Input`, `io.Clip.Input`, `io.Vae.Input`, …)
Same parameters as above.

#### `io.MultiType.Input`
| Parameter | Type | Description |
|-----------|------|-------------|
| `id` | `str` or `Input` | Can be a string or an `Input` object to override widget properties |
| `types` | `list[type]` | List of acceptable type classes |
| `optional` | `bool` | Default `False` |
| `tooltip` | `str` |  |
| `lazy` | `bool` |  |
| `extra_dict` | `dict` |  |
| `advanced` | `bool` |  |

#### `io.MatchType.Input`
| Parameter | Type | Description |
|-----------|------|-------------|
| `id` | `str` |  |
| `template` | `MatchType.Template` | Template with `template_id` and `allowed_types` |
| `optional` | `bool` |  |
| `tooltip` | `str` |  |
| `lazy` | `bool` |  |
| `extra_dict` | `dict` |  |
| `advanced` | `bool` |  |

> **Note on `MatchType.Output`:** `template` is required and may be passed positionally or as `template=...`; `id`, `display_name`, `tooltip` and `is_output_list` follow the normal output contract.

#### `io.Autogrow.Input`
| Parameter | Type | Description |
|-----------|------|-------------|
| `id` | `str` | Group name |
| `template` | `Autogrow.TemplatePrefix` or `TemplateNames` | Defines repeated slot |
| `optional` | `bool` |  |
| `tooltip` | `str` |  |
| `lazy` | `bool` |  |
| `extra_dict` | `dict` |  |

#### `io.DynamicCombo.Input`
| Parameter | Type | Description |
|-----------|------|-------------|
| `id` | `str` |  |
| `options` | `list[DynamicCombo.Option]` | Each `Option(key, inputs)` defines which inputs appear when that key is selected |
| `optional` | `bool` |  |
| `tooltip` | `str` |  |
| `lazy` | `bool` |  |
| `extra_dict` | `dict` |  |

#### `io.DynamicSlot.Input`
| Parameter | Type | Description |
|-----------|------|-------------|
| `slot` | `Input` | The main connection slot (e.g., `io.Image.Input("slot")`) |
| `inputs` | `list[Input]` | The additional inputs that appear when a connection is made to the slot |
| `tooltip` | `str` |  |
| `lazy` | `bool` |  |
| `extra_dict` | `dict` |  |

#### `io.BoundingBox.Input` (WidgetInput)
| Parameter | Type | Description |
|-----------|------|-------------|
| `default` | `dict` | Default `{"x": 0, "y": 0, "width": 512, "height": 512}` |
| `component` | `str` | UI component override |
| `force_input` | `bool` | Show connection slot (default `False`; the widget is socketless by default) |
| `socketless` | `bool` | True by default |

---

### Output Constructors
Output classes (`io.Image.Output`, `io.String.Output`, …) accept:

| Parameter | Type | Description |
|-----------|------|-------------|
| `id` | `str` | Output identifier; auto‑generated if omitted |
| `display_name` | `str` | Label in the UI; defaults to `id` |
| `tooltip` | `str` |  |
| `is_output_list` | `bool` | If `True`, output is a list of this type |

> For `io.MatchType.Output`, `template` is required and may be passed by keyword.
> For `io.Combo.Output`, you can pass `options` list.

---

## Node Schema Construction Rules (V3)

### Required Methods
```python
@classmethod
def define_schema(cls) -> io.Schema:
    return io.Schema(
        node_id="UniqueNodeName",          # unique ID
        display_name="My Node",            # UI name
        category="example",                # menu path
        inputs=[ ... ],
        outputs=[ ... ],
        is_output_node=False,
        description="Node description",
        # additional flags (all optional):
        is_deprecated=False,
        is_experimental=False,
        is_dev_only=False,
        is_api_node=False,
        enable_expand=False,
        is_input_list=False,
        not_idempotent=False,
        accept_all_inputs=False,
        has_intermediate_output=False,
        price_badge=None,
        essentials_category=None,
        search_aliases=[],                 # Alternative names for search (e.g. old node names)
    )

@classmethod
def execute(cls, **kwargs) -> NodeOutput:
    return NodeOutput(result)
```

### Type-Specific Details
- **WidgetInput** subclasses automatically create a UI widget. Use `force_input=True` if you want the widget to also accept connections.
- `io.Combo.Input` requires `options`. It can also use `upload`, `image_folder`, `remote` for file uploads or remote data.
- `io.MultiCombo.Input` requires `options`.
- `io.AnyType` gives maximum flexibility but disables static type checking.
- `io.MultiType.Input(id, types=[io.Image, io.Mask])` – accepts multiple types.
- `io.MatchType` – use `template=io.MatchType.Template(template_id="...", allowed_types=[...])`.
- `io.Autogrow.Input(id, template=io.Autogrow.TemplatePrefix(input, prefix, min, max))` – dynamic input list.
- `io.DynamicCombo.Input(id, options=[io.DynamicCombo.Option(key, inputs)])` – conditional inputs.
- `io.DynamicSlot.Input(slot=some_input, inputs=[...])` – slot with sub‑inputs.

### Return Values
```python
# normal output
return NodeOutput(result1, result2, ui=some_ui_object_or_dict) 
# Note: Prefer using `comfy_api.latest.ui` objects (like ui.PreviewImage) instead of raw dicts.

# block downstream execution with a message
return NodeOutput(block_execution="Invalid input data")
# Raising an exception is the normal choice for an invalid node execution.
# For general execution blocking and propagation semantics, see the official
# lazy-evaluation documentation and ExecutionBlocker.

# expand node (if enable_expand=True)
return NodeOutput(expand={"new_node_id": "..."})
```

### Node Expansion with `GraphBuilder`
When using `expand` to dynamically generate subgraphs, you **must** use `GraphBuilder` from `comfy_execution.graph_utils` to ensure node IDs remain unique and deterministic. Manually building dictionaries of nodes is error-prone and will break caching.

```python
from comfy_api.latest import io, ComfyNode, NodeOutput
from comfy_execution.graph_utils import GraphBuilder

class ExpandableNode(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MyExpandable",
            inputs=[io.Image.Input("image")],
            outputs=[io.Image.Output()],
            enable_expand=True, # REQUIRED for expansion
        )

    @classmethod
    def execute(cls, image):
        graph = GraphBuilder()
        # Create nodes in the subgraph
        resize = graph.node("ImageScale", image=image, width=512, height=512)
        # Return the expand dictionary
        return NodeOutput(expand=graph.finalize())
```

### Additional Overridable Methods
```python
@classmethod
def validate_inputs(cls, **kwargs) -> bool | str:
    return True

@classmethod
def fingerprint_inputs(cls, **kwargs) -> Any:
    return tuple(kwargs.values())

@classmethod
def check_lazy_status(cls, **kwargs) -> list[str]:
    return [name for name, val in kwargs.items() if val is None]
```

### Replacing Legacy Nodes (NodeReplace)
To seamlessly migrate users from an old/deprecated node to a new one, use `NodeReplace`.
**You must register the replacement** via `ComfyAPI` inside your extension's `on_load` lifecycle hook.

```python
from comfy_api.latest import ComfyExtension, io, ComfyAPI

api = ComfyAPI()

async def register_my_replacements():
    await api.node_replacement.register(io.NodeReplace(
        new_node_id="NewNodeName",
        old_node_id="OldNodeName",
        old_widget_ids=["seed", "steps"], # Ordered list for positional mapping
        input_mapping=[
            {"new_id": "seed", "old_id": "seed_old"}, # Map old input to new input
            {"new_id": "steps", "set_value": 20}      # Set fixed value for new input
        ],
        output_mapping=[{"new_idx": 0, "old_idx": 0}] # Map outputs via indexes
    ))

class MyExtension(ComfyExtension):
    async def on_load(self) -> None:
        await register_my_replacements()
        
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [MyNewNode]
```

---

## Common Migration Errors (V1 → V3)
- Do **not** use string constants like `"IMAGE"` or `"*"` – always use classes (e.g., `io.Image`, `io.AnyType`).
- Do **not** define `RETURN_TYPES` or `INPUT_TYPES` – they are generated from `Schema`.
- All inputs must be instances of `io.Input` (or its subclasses).
- For `INPUT_IS_LIST = True`, use the flag `is_input_list=True` in `Schema`.
- Lazy evaluation requires both `lazy=True` on each deferred input and `check_lazy_status` on the node.
- **Use `id` (not `name`)** for input identifiers to match the V3 API.

---

## Full V3 Node Example
```python
import torch
from comfy_api.latest import io, ComfyNode, NodeOutput

class MyUpscaleNode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="ExampleUpscale",
            display_name="Upscaler",
            category="image/upscaling",
            inputs=[
                io.Image.Input(id="image"),
                io.Float.Input(
                    id="scale", 
                    default=2.0, min=1.0, max=4.0, step=0.1,
                    force_input=True,
                    tooltip="Upscale factor"
                ),
            ],
            outputs=[io.Image.Output(display_name="upscaled_image")],
            is_output_node=False,
            description="Simple bicubic upscaling",
        )

    @classmethod
    def execute(cls, image: torch.Tensor, scale: float) -> NodeOutput:
        from torch.nn.functional import interpolate
        upscaled = interpolate(image.permute(0,3,1,2), scale_factor=scale, mode='bicubic')
        upscaled = upscaled.permute(0,2,3,1)
        return NodeOutput(upscaled)
```

---

## Usage in a ComfyUI Extension
```python
from comfy_api.latest import io, ComfyExtension

class MyExtension(ComfyExtension):
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [MyUpscaleNode]

async def comfy_entrypoint() -> ComfyExtension:
    return MyExtension()
```

---

## 🔑 Advanced Parameters Quick Reference

| Parameter | Applies To | Serialized As | Purpose |
|-----------|-----------|---------------|---------|
| `force_input` | `WidgetInput` subclasses | `forceInput` | Show connection slot for widget inputs |
| `socketless` | `WidgetInput` subclasses | `socketless` | Hide connection slot (visual-only widget) |
| `lazy` | All `Input` | `lazy` | Enable lazy loading of input value |
| `raw_link` | All `Input` | `raw_link` | Pass raw data reference |
| `extra_dict` | All `Input` | *(merged)* | Frontend metadata |
| `widget_type` | `WidgetInput` subclasses | `widgetType` | Override widget rendering |
| `advanced` | All `Input` | `advanced` | Hide under Advanced section |

---

> **Agent Reminder:**
> 1. Always consult the **official `_io.py`** (link at the top) for the exact parameters.
> 2. Use `id` (not `name`) for input identifiers.
> 3. The tables above are derived from the source; do not invent parameters.
> 4. When outputting complex types, construct the exact Python structure shown in the **Data Structures** section.
> 5. `io.BoundingBox` uses `{x, y, width, height}` in pixels, and its input is a widget with `force_input` support.
> 6. `io.Load3DCamera` and `io.Load3D` structures are now correctly defined above.
> 7. Use `NodeOutput(block_execution="msg")` to halt execution gracefully, or raise Exceptions for hard errors.
> 8. When expanding nodes, strictly use `GraphBuilder` from `comfy_execution.graph_utils`.