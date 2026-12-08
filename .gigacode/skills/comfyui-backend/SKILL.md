---
name: comfyui-backend
description: "ComfyUI V3 backend architecture for this node pack: package layout, one node per file, schemas, lazy inputs, fingerprinting, progress, dependencies, validation and migration workflows."
type: prompt
whenToUse: When changing root __init__.py, nodes/**, backend structure, registration, inputs, execution, progress or package architecture.
---

# comfyui-backend — ComfyUI Architecture & Context Management

This document defines the architectural patterns and file organization rules for developing multi-node Custom Node packs for ComfyUI (V3 API).

> **Scope:** This document combines official ComfyUI V3 API requirements with project-specific architectural conventions designed to optimize AI agent workflow and prevent context window bloat.
>
> **Local API baseline:** ComfyUI 0.47.3, inspected on 2026-12-07 in the installation root identified by `skill:comfyui-ide`. For exact runtime signatures, inspect that installation's `comfy_api/latest/_io.py`; for migration guidance, see https://docs.comfy.org/custom-nodes/v3_migration.

The primary goal of this architecture is to **prevent Context Window Bloat**. When a node pack grows beyond 3-5 nodes, keeping all code in a single `nodes.py` file forces the AI agent to load thousands of lines of irrelevant code into its context, leading to hallucinations, degraded performance, and logic errors.

To solve this, this repository MUST use the **Aggregator Pattern** combined with the **One Node Per File** principle.

---

## 📁 Canonical Directory Structure

You MUST organize the project using a `nodes/` directory package instead of a single `nodes.py` file. **Each node class MUST live in its own dedicated file**, named as the snake_case version of the class name.

```
your-node-pack/
├── pyproject.toml              # Package metadata, dependencies, and [tool.comfy] section
├── requirements.txt            # Python dependencies
├── __init__.py                 # [BRIDGE] Only imports the entrypoint
├── web/                        # [OPTIONAL] Client-side JS extensions (preferred over js/)
├── locales/                    # [OPTIONAL] Translation files for i18n
├── example_workflows/          # [OPTIONAL] Example workflows for users
├── core/                       # [OPTIONAL] Complex stateful shared logic
│   ├── __init__.py
│   ├── config.py               # Constants, API endpoints, defaults
│   ├── client.py               # HTTP clients with thread-local storage + caching
│   ├── validation.py           # Input validators (pure functions)
│   ├── base_nodes.py           # Abstract base node classes (NOT registered)
│   └── models.py               # Complex business logic with state
└── nodes/                      # [PACKAGE] All backend node logic
    ├── __init__.py             # [AGGREGATOR] Registers all nodes via ComfyExtension
    ├── helpers.py              # [SHARED] Simple stateless utilities
    ├── bridge.py                 # One node per file — concise snake_case name
    ├── unload_models.py          # One node per file
    ├── image_resizer.py        # One node per file
    ├── regex_replace.py        # One node per file
    └── ...                     # Other node files
```

### Why One Node Per File?

| Benefit | Explanation |
|---|---|
| **Clean Context Window** | Agent loads only the single relevant node, not unrelated ones |
| **Instant Navigation** | `grep "class TargetNode" nodes/*.py` finds exactly one file |
| **No Merge Conflicts** | Parallel edits to different nodes never collide |
| **Focused Testing** | Each node file can be tested in isolation |
| **No Domain Ambiguity** | No subjective decision "is this an API node or an image node?" |

### File Naming Convention

Node file names MUST use concise, stable **snake_case** names that match the node's responsibility. They do not have to reproduce the full class name. Preserve existing file names unless a rename is explicitly requested.

| Class Name | File Name |
|---|---|
| `LMStudioBridgeNode` | `bridge.py` |
| `LMStudioUnloadModels` | `unload_models.py` |
| `ImageResizerNode` | `image_resizer.py` |
| `RegexReplaceNode` | `regex_replace.py` |

### When to Use `core/` vs `nodes/helpers.py`

| Use `nodes/helpers.py` | Use `core/` directory |
|---|---|
| Stateless tensor utilities (`tensor_to_pil`, `_unpack_batch`) | HTTP clients with thread-local storage |
| Simple validators (`_is_safe_host`) | Persistent caches with TTL |
| Pure functions with no side effects | Complex state machines (model loading logic) |
| Used by 2-3 nodes, <50 lines total | Used across many nodes AND has significant complexity |
| No external dependencies beyond stdlib/torch | Requires external packages (`requests`, `aiohttp`, etc.) |

**Rule of thumb:** If a utility is stateless and <50 lines → `helpers.py`. If it has state, caching, or >100 lines → `core/`.

---

## 🧩 File Responsibilities

### 1. Root `__init__.py` (The Bridge)

This file acts as a static bridge for the ComfyUI loader. It must **NEVER** be modified when adding, editing, or removing nodes.

```python
# __init__.py
from .nodes import comfy_entrypoint

WEB_DIRECTORY = "./web"   # or "./js" — must point to the frontend folder
__all__ = ["WEB_DIRECTORY", "comfy_entrypoint"]
```

### 2. `nodes/__init__.py` (The Aggregator)

This is the central registry. It imports node classes from sibling files and registers them in a single `ComfyExtension`.

It must contain **ONLY** imports and the `ComfyExtension` class — no helper functions, no constants, no extra logic.

```python
# nodes/__init__.py
from comfy_api.latest import ComfyExtension, io

# Explicit imports — one per node file
from .bridge import LMStudioBridgeNode
from .unload_models import LMStudioUnloadModels
from .image_resizer import ImageResizerNode
from .regex_replace import RegexReplaceNode


class MyExtension(ComfyExtension):
   async def get_node_list(self) -> list[type[io.ComfyNode]]:
      return [
         LMStudioBridgeNode,
         LMStudioUnloadModels,
         ImageResizerNode,
         RegexReplaceNode,
      ]


async def comfy_entrypoint() -> ComfyExtension:
   return MyExtension()
```

### 3. Node Files (One Per Node Class)

Each node class lives in its **own dedicated file**, named as the snake_case version of the class name.

**Inside each node file:**
- Define the `io.ComfyNode` subclass with `define_schema()`, `execute()`, and optionally `validate_inputs()` / `fingerprint_inputs()`.
- Node-specific helper methods can be `@classmethod` inside the class.
- Import shared logic from `nodes/helpers.py` or `core/` — do **NOT** duplicate.

```python
# nodes/image_resizer.py
import torch
from comfy_api.latest import io
from .helpers import tensor_to_pil, pil_to_tensor


class ImageResizerNode(io.ComfyNode):
   @classmethod
   def define_schema(cls) -> io.Schema:
      return io.Schema(
         node_id="ImageResizer",
         display_name="Image Resizer",
         category="image",
         inputs=[
            io.Image.Input("image", tooltip="Input image to resize"),
            io.Int.Input("width", default=512, min=64, max=8192, step=8,
                         tooltip="Target width (multiple of 8)"),
         ],
         outputs=[io.Image.Output(display_name="Resized Image")],
      )

   @classmethod
   def execute(cls, image, width):
      # Use shared helpers, don't reimplement
      pil_img = tensor_to_pil(image)
      resized = pil_img.resize((width, width))
      # io.NodeOutput only accepts positional arguments in output order
      return io.NodeOutput(pil_to_tensor(resized))
```

> **Critical:** `io.NodeOutput` **must** be called with **positional arguments only** for the output values, in the exact order the outputs were declared in `define_schema`. Named arguments like `config=...` will cause `TypeError`. Control arguments such as `ui`, `expand` and `block_execution` are passed as keyword arguments and do not affect output order.

### 4. `nodes/helpers.py` (Simple Shared Utilities)

Contains **stateless**, reusable functions used across multiple node files. Examples:

- `_unpack_batch(tensor) -> list[Tensor]`
- `_repack_batch(list[Tensor]) -> Tensor`
- `tensor_to_pil(tensor) -> PIL.Image`
- `pil_to_tensor(image) -> Tensor`
- `_is_safe_host(host) -> bool`

These functions must be pure and not depend on node-specific state or framework internals.

### 5. `core/` Directory (Complex Shared Logic)

For shared logic that is **too complex** for `helpers.py`: has state, uses caching, performs HTTP requests, or exceeds ~100 lines.

Typical modules:
- `core/config.py` — constants, API endpoints, defaults
- `core/client.py` — HTTP client with thread-local sessions and caching
- `core/validation.py` — input validators (pure functions, testable in isolation)
- `core/base_nodes.py` — abstract base node classes for inheritance (not registered directly)
- `core/models.py` — complex business logic (e.g., model management with state)

`core/` modules must **NOT** import from `comfy_api` or any node files, **with one exception**: `core/base_nodes.py` is explicitly allowed to import `comfy_api.latest` in order to define abstract base classes (e.g., `class BaseNode(io.ComfyNode)`). All other `core/` modules must remain free of `comfy_api` dependencies to enable standalone testing without ComfyUI installed.

## External-Service Node Contracts

- Validate host, port, paths and security-sensitive inputs again in `execute`; early widget
  validation does not cover every linked or direct value.
- Dynamic Combo options updated only in JavaScript still fail Python prompt validation. See
  `skill:comfyui-data` “Dynamic Combo and `AnyType` contracts”.
- Treat external acceptance and confirmed readiness as different states. Confirm with fresh
  reads and return a warning for unconfirmed operations instead of false success.
- Use fresh snapshots before destructive operations, invalidate caches after state changes
  and confirm the resulting state without stale responses.
- Preserve bounded server error details and retry only identifiable transient failures.
- Keep progress bookkeeping scoped to one execution when concurrent runs are possible.
- Verify these contracts with real prompt validation and `/prompt` workflows using a local
  mock before optional live checks. Load `skill:comfyui-verification` for the full recipe.

---

## Advanced Input Configuration (UX Enhancements)

### Custom Data Types

To create a custom wire type that connects specific nodes, use `io.Custom`:

```python
from comfy_api.latest import io

MY_TYPE = io.Custom("MY_TYPE_NAME")
```

Then use `MY_TYPE.Input(...)` and `MY_TYPE.Output(...)` in schemas. This is the official V3 API mechanism for typed connections between custom nodes.

### The "Any Type" Pattern (Passthrough)

For nodes that need to accept and pass through **any** data type (images, latents, strings, etc.) without modification, use the `io.AnyType` type provided by the V3 API. This is the official and recommended way.

**Why not `"*"`?**  
The string literal `"*"` is **not officially supported** by ComfyUI and may cause type mismatch errors or unexpected behavior. Always use `io.AnyType` instead.

**Correct Implementation (V3 Style):**

```python
from comfy_api.latest import io

class MyPassthroughNode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="MyPassthrough",
            display_name="Passthrough",
            inputs=[
                io.AnyType.Input(
                    id="data",
                    optional=True,
                    display_name="Data In",
                    tooltip="Any data to pass through",
                ),
                # ... other inputs
            ],
            outputs=[
                io.AnyType.Output(
                    id="data_out",
                    display_name="Data Out",
                    tooltip="Passthrough of input data",
                ),
                # ... other outputs
            ],
        )
    
    @classmethod
    def execute(cls, data=None):
        return io.NodeOutput(data)
```

> **Important:**
> - When using `io.AnyType`, you do **not** need to override `VALIDATE_INPUTS` – the V3 API handles it automatically.
> - This pattern is preferred over the legacy `AnyType` class (which overrides `__ne__`), as it is cleaner and officially supported.
> - Use `io.AnyType` sparingly – only for nodes that genuinely need to accept any type (e.g., passthrough or logging nodes).
> - `AnyType` erases wire-type identity. Do not interpret a dictionary as a typed config from
>   one shared key; require the dataclass or an exact config shape before typed side effects.

### List Inputs and Outputs (V3 List Processing)

ComfyUI list processing is explicit. Do not infer list behavior from `force_input`.

| Task | Correct V3 mechanism |
|---|---|
| Node must receive inputs as lists | Set `is_input_list=True` on `io.Schema` |
| Output must be a list | Set `is_output_list=True` on the specific `Output` |
| Force a widget to behave as an input socket | Use `force_input=True` |
| Per-input `is_input_list` flag | Not supported by standard `Input` classes |

Important:

- `is_input_list` is a schema-level flag, not an input-level flag.
- `is_output_list` is an output-level flag.
- `force_input=True` does not make an input or output a list.
- If `Schema.is_input_list=True` is used, all node inputs may be received as lists, including scalar widget inputs such as `Int`, `Float`, `Boolean`, or `String`.

Correct list-input node example:

```python
from comfy_api.latest import io


class StringIndexSelectorNode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="cara.StringIndexSelector",
            display_name="String Index Selector",
            category="caradat/Text",
            description="Selects strings from a list by their indices.",
            is_input_list=True,
            inputs=[
                io.String.Input(
                    id="strings",
                    force_input=True,
                    tooltip="List of strings to filter",
                ),
                io.Int.Input(
                    id="indices",
                    force_input=True,
                    optional=True,
                    tooltip="List of integer indices to select",
                ),
            ],
            outputs=[
                io.String.Output(
                    display_name="Selected Strings",
                    is_output_list=True,
                ),
            ],
        )

    @classmethod
    def execute(
        cls,
        strings: list[str],
        indices: list[int] | None = None,
    ) -> io.NodeOutput:
        if not indices:
            return io.NodeOutput([])

        result = []
        for idx in indices:
            if idx < 0 or idx >= len(strings):
                raise ValueError(
                    f"Index {idx} out of range. "
                    f"List length: {len(strings)}, valid range: [0, {len(strings) - 1}]."
                )
            result.append(strings[idx])

        return io.NodeOutput(result)
```

If a node uses `Schema.is_input_list=True` but has scalar widget inputs, normalize them inside `execute()`:

```python
@classmethod
def execute(cls, strings: list[str], count: int | list[int] = 5) -> io.NodeOutput:
    if isinstance(count, list):
        count = count[0] if count else 5

    if not strings:
        return io.NodeOutput([])

    result = random.choices(strings, k=count)
    return io.NodeOutput(result)
```

Do not use list defaults for scalar widget inputs:

```python
# Incorrect for Int.Input:
io.Int.Input(
    id="indices",
    default=[],
)

# Better:
io.Int.Input(
    id="indices",
    optional=True,
    force_input=True,
)
```

Reference: ComfyUI list processing documentation:  
`https://docs.comfy.org/custom-nodes/backend/lists#list-processing`

When defining inputs and outputs, use additional parameters to improve user experience:

| Parameter | Type | Description |
|---|---|---|
| `tooltip` | `str` | Short help text shown on hover. **Always provide this.** |
| `display_mode` | `io.NumberDisplay` | `io.NumberDisplay.number` (default) or `io.NumberDisplay.slider` |
| `min` / `max` | `int` or `float` | Required when using `display_mode=slider` |
| `step` | `int` or `float` | Step increment for slider controls |
| `round` | `float` | Rounding increment for float display |
| `gradient_stops` | `list[dict]` | Gradient-stop objects for float gradient sliders; check the installed frontend for their exact shape |
| `multiline` | `bool` | Enable multi-line text area for string inputs |
| `dynamic_prompts` | `bool` | Enable wildcard syntax for string inputs |
| `placeholder` | `str` | Placeholder text shown when the field is empty |

**Example:**
```python
@classmethod
def define_schema(cls) -> io.Schema:
   return io.Schema(
      node_id="ImageResizer",
      inputs=[
         io.Image.Input("image", tooltip="Input image to resize"),
         io.Int.Input(
            "width",
            default=512,
            display_mode=io.NumberDisplay.slider,
            min=64,
            max=8192,
            step=8,
            tooltip="Target width (must be multiple of 8)",
         ),
         io.String.Input(
            "prefix",
            multiline=False,
            placeholder="e.g. 'resized_'",
            tooltip="Optional prefix for output filename",
         ),
      ],
      outputs=[io.Image.Output(display_name="Resized Image")],
   )
```

> **Important:** The first positional argument of `Input()` and `Output()` is the internal `id`. To set a user-friendly display name, use the `display_name` keyword argument. **Always use keyword arguments for all other parameters.** See the Best Practices below for details.

### Handling New Inputs in Existing Nodes

When adding a new input to a node that already has published workflows:
- Use `optional=True` to avoid breaking existing user workflows.
- In `execute()`, handle `None` by supplying sensible defaults identical to the previous behaviour.
- This ensures that saved `.json` workflows continue to function without modification.

### Best Practices for Input/Output Definitions

To ensure compatibility across ComfyUI versions and avoid common pitfalls, **always use keyword arguments (named arguments)** when defining inputs and outputs in `define_schema()`. Never rely on positional arguments for `display_name`, `tooltip`, `optional`, `default`, `min`, `max`, etc.

- **Internal `id`:** If you need a distinct internal identifier that differs from the display name, pass it as the first positional argument (or as a keyword if the API version supports it). In many V3 API versions, `id` is accepted as a keyword, but the safest approach is to **only use keyword arguments** for all parameters other than the internal `id`.
- **Avoid mixing positional and keyword arguments for the same parameter.** Class signatures (e.g., `io.Image.Input`, `io.String.Output`) can change between ComfyUI releases. Positional arguments may be misinterpreted if the parameter order shifts, leading to errors like:
  ```
  Output.__init__() got multiple values for argument 'display_name'
  ```

**✅ Correct (using keyword arguments):**

```python
io.String.Output(
    display_name="Models List",
    tooltip="List of models after unloading"
)
```

**❌ Incorrect (mixing positional and named arguments):**

```python
io.String.Output(
    "Models List",               # positional argument (may be interpreted as display_name)
    display_name="Models List"   # named argument → conflict!
)
```

> **Note:** If you need to set an internal `id` that is different from the display name, check whether your ComfyUI version supports an explicit `id` keyword. In many newer versions the first positional is already `display_name` and `id` is not a separate parameter. When in doubt, always use only keyword arguments for everything except possibly the internal `id`, and never duplicate the same value as both positional and keyword.

- List behavior must be explicit:
   - `is_input_list=True` belongs to `io.Schema`, not to individual inputs.
   - `is_output_list=True` belongs to individual outputs.
   - `force_input=True` only affects widget/input socket behavior and does not create list inputs or list outputs.

---

## Lazy Inputs (Performance Optimization)

Some inputs are expensive to compute or retrieve. Mark them as lazy so their value is only fetched when needed.

1. Set `lazy=True` on the input definition.
2. Implement `check_lazy_status(cls, *args, **kwargs)` returning a list of input names that must be resolved before `execute()`.

```python
class ConditionalProcessor(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="ConditionalProcessor",
            inputs=[
                io.Image.Input("image"),
                io.Boolean.Input("enable_heavy_processing", default=False),
                io.Int.Input("iterations", default=10, lazy=True),
                io.String.Input("model_path", lazy=True),
            ],
            outputs=[io.Image.Output(display_name="Processed Image")],
        )

    @classmethod
    def check_lazy_status(cls, image, enable_heavy_processing, iterations, model_path):
        if enable_heavy_processing:
            return ["iterations", "model_path"]
        return []

    @classmethod
    def execute(cls, image, enable_heavy_processing, iterations=None, model_path=None):
        if not enable_heavy_processing:
            return io.NodeOutput(image)
        # Now iterations and model_path are guaranteed available
        ...
```

> **Important:** If you omit an input from the returned list, `execute()` will receive `None` for that parameter.

---

## `fingerprint_inputs` — Re-execution Control

Override this method to provide a fingerprint that determines whether the node needs to be re-executed. This is most useful when the node reads external files (images, models, configs) that may change on disk.

```python
import os

class ImageLoaderNode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="ImageLoader",
            inputs=[io.String.Input("file_path")],
            outputs=[io.Image.Output(display_name="Loaded Image")],
        )

    @classmethod
    def fingerprint_inputs(cls, file_path):
        if not os.path.exists(file_path):
            return file_path
        stat = os.stat(file_path)
        return f"{file_path}:{stat.st_mtime}:{stat.st_size}"
```

⚠️ **When to add `validate_inputs` or `fingerprint_inputs`:**
In most cases, these methods are **not needed**. Only add them if the node genuinely requires early validation or external-state caching. **Always prefer the simpler approach.**

---

## UI Helpers and Output Nodes

Nodes that produce previews or save files to disk should use the `ui` module from `comfy_api.latest`. This ensures proper frontend integration and correct metadata handling (e.g., embedding workflow in PNGs).

- For image preview: `ui.PreviewImage`
- For saving images with metadata: `ui.ImageSaveHelper.get_save_images_ui()`
- Set `is_output_node=True` for nodes with side effects or nodes that should be explicit partial-execution targets; do not set it merely because a node is the last data producer in a branch

```python
from comfy_api.latest import io, ui

class SaveImageNode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="SaveImage",
            inputs=[
                io.Image.Input("images"),
                io.String.Input("filename_prefix", default="ComfyUI"),
            ],
            hidden=[
                io.Hidden.unique_id,
                io.Hidden.prompt,
                io.Hidden.extra_pnginfo,
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, images, filename_prefix):
        save_ui = ui.ImageSaveHelper.get_save_images_ui(
            images=images,
            filename_prefix=filename_prefix,
            cls=cls,
        )
        return io.NodeOutput(ui=save_ui)
```

> **Note on `io.NodeOutput` with UI:** When using `ui`, it is passed as a keyword argument `ui=...`. This does not interfere with positional output values. If your node has both data outputs and a UI preview, pass the data outputs positionally first, then add `ui=...`:
> ```python
> return io.NodeOutput(image_tensor, ui=ui.PreviewImage(image_tensor, cls=cls))
> ```

---

## Hidden Inputs (Accessing Prompt Metadata)

In V3 API, metadata (`UNIQUE_ID`, `PROMPT`, `EXTRA_PNGINFO`) must be declared in the `hidden` list and accessed via `cls.hidden`:

```python
@classmethod
def define_schema(cls) -> io.Schema:
    return io.Schema(
        node_id="MyNode",
        inputs=[...],
        hidden=[
            io.Hidden.unique_id,
            io.Hidden.prompt,
            io.Hidden.extra_pnginfo,
        ],
        outputs=[...],
    )

@classmethod
def execute(cls, ...):
    prompt_id = cls.hidden.unique_id
    prompt_data = cls.hidden.prompt
    extra_info = cls.hidden.extra_pnginfo
```

---

## GPU Memory Management in `execute`

When working with large tensors on GPU, process data in batches and free memory when possible.

```python
import torch

class BatchProcessor(io.ComfyNode):
    @classmethod
    def execute(cls, large_tensor):
        batch_size = 8
        results = []
        for i in range(0, len(large_tensor), batch_size):
            batch = large_tensor[i:i+batch_size].cuda()
            processed = process_batch(batch)
            results.append(processed.cpu())
            del batch, processed
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        final = torch.cat(results).cuda()
        return io.NodeOutput(final)
```

> **Note:** Over-aggressive cache clearing slows performance; use it judiciously only for operations that allocate large temporary tensors.

> **Cross-platform compatibility:** For better support across different backends (CPU, CUDA, MPS), consider using `.to(device)` instead of `.cuda()`:
> ```python
> device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
> batch = large_tensor[i:i+batch_size].to(device)
> ```

---

## 📊 Progress Reporting (User Feedback)

Long-running nodes can report progress to the frontend. Current V3 documentation uses
`ComfyAPI` with async `execute`; existing synchronous nodes can use `ComfyAPISync`.
Official reference: https://docs.comfy.org/custom-nodes/v3_migration#progress-reporting

Async V3 pattern:

```python
from comfy_api.latest import ComfyAPI, io

api = ComfyAPI()

class MyNode(io.ComfyNode):
    @classmethod
    async def execute(cls, images):
        total = len(images)
        for index, image in enumerate(images):
            process(image)
            await api.execution.set_progress(value=index + 1, max_value=total)
        return io.NodeOutput(result)
```

Synchronous pattern used by this project:

```python
from comfy_api.latest import io
from comfy_api.v0_0_2 import ComfyAPISync

api_sync = ComfyAPISync()

class MyNode(io.ComfyNode):
    @classmethod
    def execute(cls, items):
        total = len(items)
        for index, item in enumerate(items):
            process(item)
            api_sync.execution.set_progress(value=index + 1, max_value=total)
        return io.NodeOutput(result)
```

- Call progress during `execute`; the execution context determines the node automatically.
- Throttle chatty external-operation updates by meaningful progress or status changes.
- Do not add artificial sleeps just to make a progress bar visible.
- Verify progress in the real frontend after changing the execution path.

--- 

## 📦 Dependency Management & Package Metadata

Declare runtime dependencies in `requirements.txt` and expose them through
`pyproject.toml` using `dynamic = ["dependencies"]` plus `[tool.setuptools.dynamic]`.
Do not maintain two independent lists. `comfy_api` and torch are supplied by the ComfyUI
runtime rather than installed as standalone node dependencies.

> **Important:** For ComfyUI Portable on Windows, the Python executable is located at `ComfyUI_windows_portable/python_embeded/python.exe`. Users must install dependencies into that environment. Provide clear instructions in your README.

### `[tool.comfy]` Section for Registry Publication

To be discoverable in the ComfyUI Registry, include a `[tool.comfy]` section in `pyproject.toml`:

```toml
[tool.comfy]
PublisherId = "your_publisher_id"         # e.g., your GitHub username
DisplayName = "My Node Pack"              # Human-readable name
Icon = "icon.png"                         # Path to icon (optional)
requires-comfyui = ">=3.0.0"              # Minimum ComfyUI version
```

---

## 🤖 STRICT AGENT DIRECTIVES (Context Window Protection)

### ⛔ Rule 1: Never Read the Entire `nodes/` Directory

**NEVER** use recursive read commands (e.g., `cat nodes/*.py` or `grep -r`) or attempt to load all node files simultaneously. This will pollute your context window and cause logic mix-ups.

### ⛔ Rule 2: Targeted Context Loading

Before writing or editing code, load **ONLY**:
1. The specific node file you are working on
2. `nodes/helpers.py` (to reuse existing utilities)
3. Relevant `core/*` modules (only those your node actually imports)
4. `nodes/__init__.py` (if and only if registering a new node)

**Ignore all other node files.**

### ⛔ Rule 3: Prevent Cross-Imports Between Node Files

Node files must **NEVER** import from *other concrete node files*. They should only import from:
- `comfy_api.latest`
- Standard Python libraries
- `nodes/helpers.py` (relative: `from .helpers import ...`)
- `core/*` modules (including `core/base_nodes.py` for abstract base classes)

If logic is needed across multiple nodes, extract it into `helpers.py` or `core/`.

### ⛔ Rule 4: Keep `nodes/__init__.py` Clean

No helper functions, utility classes, constants, or logic other than imports and the `ComfyExtension` registration.

### ✅ Rule 5: Use Inheritance Instead of Copy-Paste

If you need a variation of an existing node (different defaults, different display name), **use inheritance** by placing the shared logic in an abstract base class within `core/base_nodes.py` (this base class is **never registered** in the aggregator). Each concrete variant then lives in its own node file.

```python
# core/base_nodes.py
from comfy_api.latest import io   # allowed exception

class BaseResizerNode(io.ComfyNode):
    @classmethod
    def _validate_size(cls, size):
        if size % 8 != 0:
            raise ValueError("Size must be a multiple of 8")
```

```python
# nodes/image_resizer.py
from comfy_api.latest import io
from ..core.base_nodes import BaseResizerNode

class ImageResizerNode(BaseResizerNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        ...
```

```python
# nodes/upscale_resizer.py  (another variant in its own file)
from ..core.base_nodes import BaseResizerNode

class UpscaleResizerNode(BaseResizerNode):
    ...
```

This keeps every `nodes/*.py` file strictly single-class and avoids the "domain bucket" anti-pattern.

### 🔍 Rule 6: Testing and Verification

When testing a single node, load **only** its file and relevant shared modules. Rely on ComfyUI's startup logs to catch import and syntax errors.

### ✅ Rule 7: API Migration Must Preserve Node Semantics

When an API argument is unsupported, do not merely delete it. Check whether the behavior has a supported replacement.

Example:

- If `Input(is_input_list=True)` is unsupported, check whether list behavior should be moved to `Schema.is_input_list=True`.
- If an output returns a list, preserve `Output(is_output_list=True)` unless the actual installed API signature proves it unsupported.
- Never infer list processing from `force_input=True`.

---

## 🔄 Standard Workflows

### Workflow A: Creating a New Node

1. **Create a new file** `nodes/<snake_case_node_name>.py`.
   Use the existing concise naming style; do not rename existing files merely to reproduce their class names.
   If the node is a variation of an existing one, first extract the common logic into an abstract base class in `core/base_nodes.py` (do **not** register it in the Aggregator), then create a new file for the variant.
2. **Write the node class** with `define_schema()` and `execute()`.
   - Use helpers from `nodes/helpers.py` or `core/` where applicable.
   - Consider lazy inputs for performance-critical inputs.
   - Add `tooltip` and appropriate display modes to improve UX.
   - For output nodes, set `is_output_node=True` and use `ui` helpers.
   - If you need metadata, declare in `hidden` and access via `cls.hidden`.
   - Avoid `validate_inputs` / `fingerprint_inputs` unless truly needed.
   - **Use keyword arguments** for all input/output parameters; do not mix positional and keyword arguments for the same parameter.
   - **`io.NodeOutput` must be called with positional arguments only** for output values, in declaration order.
3. **Register the node:**
   - Open `nodes/__init__.py`
   - Add: `from .<file_name> import NewNodeClass`
   - Add `NewNodeClass` to the `get_node_list()` return array
4. **Leave root `__init__.py` alone.**

### Workflow B: Modifying an Existing Node

1. **Locate the file:** `grep "class TargetNode" nodes/*.py`
2. **Load context:** Read only that file + `nodes/helpers.py` + relevant `core/*`
3. **Apply changes.** Do not read or modify unrelated node files.
4. **Skip aggregator** — don't touch `nodes/__init__.py` unless renaming the class.

### Workflow C: Extracting Shared Logic

If you write the same utility function in multiple node files:

1. **Small & stateless (<50 lines):** Move to `nodes/helpers.py`
2. **Complex or stateful (>100 lines):** Move to an appropriate `core/` module
3. Import into relevant node files using relative imports
4. Delete duplicated code from the node files

---

## 🚫 Anti-Patterns (Strictly Forbidden)

❌ **The Monolith:** Creating a single `nodes.py` file with all node classes. This is the exact problem this architecture is designed to prevent.

❌ **The Domain Bucket:** Grouping multiple node classes into one file (e.g., `api_nodes.py` containing 5 HTTP nodes, or placing a base class and its variants together). Every `nodes/*.py` file must contain **exactly one concrete, registered node class**. Domain boundaries are ambiguous and counterproductive.

❌ **The Blind Import:** Using `from .nodes import *` in the Aggregator. You must explicitly import each node class.

❌ **Context Dumping:** Reading all node files to "understand the project". Rely on `pyproject.toml`, `README.md`, and targeted file searches.

❌ **God-Helpers:** Placing node class definitions inside `helpers.py`. It is strictly for stateless utility functions.

❌ **Cross-Node Imports:** One concrete node file must NEVER import from another concrete node file. Shared logic goes to `helpers.py` or `core/`.

❌ **Polluting the Aggregator:** Adding helper functions, constants, or logic other than imports and the extension class inside `nodes/__init__.py`.

❌ **Unnecessary Over-engineering:** Adding `validate_inputs` or `fingerprint_inputs` "just in case". Most nodes need neither method.

❌ **Ignoring UX:** Omitting `tooltip`, `display_mode`, `placeholder`, or `multiline` when they would clearly improve usability.

❌ **Mishandling Output Names:** Using internal `id` as display name without `display_name`.

❌ **Mixing Positional and Named Arguments in Input/Output Definitions:** Passing a positional argument for `display_name` (or other parameters) while also providing it as a keyword argument. This causes errors like `got multiple values for argument 'display_name'` and breaks node registration. Always use keyword-only arguments for `display_name`, `tooltip`, and all optional parameters. Only use a positional argument for the internal `id` when necessary, and never duplicate the same value as both positional and keyword.

❌ **Omitting `[tool.comfy]`:** Missing metadata section prevents registry discovery.

❌ **Framework Leaks in `core/`:** Importing `comfy_api` in `core/` modules breaks standalone testing. **Exception:** `core/base_nodes.py` is allowed to import `io` strictly for abstract base classes that are never registered.

❌ **Duplicate Logic:** Copying helper functions between node files instead of extracting to `helpers.py` or `core/`.

❌ **Using named arguments for output values in `io.NodeOutput`:** Only positional arguments are allowed for data outputs. Named arguments like `result=...` will cause `TypeError`. Supported control arguments such as `ui`, `expand` and `block_execution` remain keyword-only.

❌ Passing `is_input_list` to individual inputs such as `io.String.Input`, `io.Int.Input`, or `io.Float.Input`. In V3, list input behavior is defined by `Schema.is_input_list`.

❌ Assuming that `force_input=True` makes an input or output a list. `force_input` is unrelated to list processing.

❌ Removing `is_output_list=True` from an output that returns a list unless the actual installed API version proves that this flag is unsupported.

❌ Enabling `Schema.is_input_list=True` without adapting `execute()` to handle scalar widget inputs as potential lists.

❌ Using list defaults such as `default=[]` for scalar widget inputs like `io.Int.Input`, `io.Float.Input`, or `io.Boolean.Input`.

---

## 🧪 Testing and Validation

- **Isolation:** Test each node independently via a minimal ComfyUI workflow.
- **Console Logs:** After restarting ComfyUI, check the terminal for errors.
- **Incremental Changes:** Register and test nodes one at a time.
- **Don't Test All at Once:** Avoid running every node simultaneously.

Schema Smoke Check: `py_compile` is not enough. It only verifies syntax, not runtime schema correctness. After modifying `define_schema()`, verify that the module imports and `define_schema()` can be executed.

List Node Check: For nodes that consume or produce lists, verify:

- `Schema.is_input_list` is set if the node must receive list inputs.
- Output definitions still use `is_output_list=True` if they return lists.
- `execute()` handles inputs that may arrive as lists, including scalar widget values.

---

## ✅ Summary of Key Principles

- **One node per file:** Each node class in its own `nodes/<snake_case_name>.py`.
- **Split, don't pile:** Never group multiple nodes into a single "domain" file.
- **Base classes in `core/`:** For inheritance, place abstract bases in `core/base_nodes.py`, never in `nodes/`. (This file is an exception to the `comfy_api` import ban.)
- **Aggregate explicitly:** `nodes/__init__.py` is only for registration.
- **Bridge stays minimal:** Root `__init__.py` is only a pass-through.
- **Reuse via shared modules:** `helpers.py` for simple utilities, `core/` for complex logic.
- **Keep context lean:** Load only what you need; never read the whole `nodes/` directory.
- **Prefer inheritance over copy-paste:** Subclass via `core/base_nodes.py`, keeping each variant in its own file.
- **Start simple:** Avoid `validate_inputs` / `fingerprint_inputs` unless required.
- **No cross-imports between concrete nodes:** Node files must not depend on each other.
- **Enhance UX:** Tooltips, display modes, lazy inputs, placeholders.
- **Manage memory:** Process tensors in batches, clear GPU cache judiciously.
- **Use UI helpers:** `ui.PreviewImage` / `ui.ImageSaveHelper`, mark output nodes `is_output_node=True`.
- **Access metadata via `hidden`:** `io.Hidden.unique_id`, `io.Hidden.prompt`, `io.Hidden.extra_pnginfo`.
- **Publish correctly:** Include `[tool.comfy]` in `pyproject.toml`.
- **Use keyword arguments:** Never mix positional and named arguments for input/output definitions to avoid version-specific conflicts.
- **`io.NodeOutput` is positional for data outputs:** Output values are passed as positional arguments; `ui`, `expand` and `block_execution` are separate keyword arguments.
- **Ensure backwards compatibility:** When adding new inputs to existing nodes, use `optional=True` and supply legacy defaults in `execute`.
- Handle lists explicitly: Use `Schema.is_input_list=True` for nodes that consume list inputs, use `Output(is_output_list=True)` for list outputs, and never treat `force_input=True` as list processing.

---

> **Agent Reminder:** This architecture keeps your context window clean and your reasoning sharp. By following these rules, you avoid the common pitfalls of monolithic codebases and ensure every node can be developed, modified, and tested in isolation. Always refer back to these guidelines when adding or changing nodes.