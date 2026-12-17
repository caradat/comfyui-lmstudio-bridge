# ComfyUI LM Studio Bridge

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![ComfyUI](https://img.shields.io/badge/ComfyUI-custom%20node-blue)](https://github.com/Comfy-Org/ComfyUI)

**LM Studio Bridge** connects ComfyUI to [LM Studio](https://lmstudio.ai/)'s native REST API. It supports local LLM and vision-model workflows such as prompt enhancement, image captioning, style analysis, and multi-turn text generation.

The extension provides eight ComfyUI V3 nodes for chat, typed configuration, model selection, model lifecycle, and config decomposition.

![LM Studio workflow with model selection, inference settings, Bridge, and text output](workflow.png)

## Documentation and examples

- [Russian user guide](docs/USER_GUIDE_RU.md) — installation, workflows, security, and troubleshooting.
- [Ready-to-import workflow](example_workflows/model-selection-and-chat.json) — Model Selector → Inference Config → Bridge → Preview as Text.
- [Full-size workflow screenshot](docs/assets/workflow-full.png).

## Features

- Text and batched image input through native `POST /api/v1/chat`.
- Automatic model detection and explicit model preloading.
- Typed load, inference, and response objects for reusable workflows.
- Optional stored-chat continuation through `previous_response_id`.
- Adaptive image resizing, opaque-alpha removal, and optimized PNG encoding.
- Persistent HTTP sessions, bounded connection timeouts, and fresh-state load polling.
- Model selector with a custom dropdown and refresh action.
- Localhost/private-network validation and optional Bearer authentication.

## Installation

### ComfyUI Manager

Install the node pack through ComfyUI Manager. The manager clones the repository and installs packages from `requirements.txt` into the Python environment used by ComfyUI.

Restart ComfyUI after installation.

### Manual installation

1. Clone the repository into the ComfyUI `custom_nodes` directory:

   ```bash
   cd /path/to/ComfyUI/custom_nodes
   git clone https://github.com/caradat/comfyui-lmstudio-bridge.git comfyui-lmstudio-bridge
   ```

2. Install dependencies **into the environment that runs ComfyUI**, not into global system Python.

   For an activated manual-install environment:

   ```bash
   python -m pip install -r comfyui-lmstudio-bridge/requirements.txt
   ```

   For Windows Portable, use its embedded interpreter:

   ```bash
   ..\..\python_embeded\python.exe -m pip install -r comfyui-lmstudio-bridge\requirements.txt
   ```

   For ComfyUI Desktop, use the interpreter shown in its startup log. ComfyUI Manager can handle this step automatically.

3. Restart ComfyUI and check the startup log for import errors. The nodes appear under `caradat/LMStudio`.

Cloning into `custom_nodes` is how ComfyUI loads the extension. `pip install -e .` is not required and is not the runtime installation mechanism.

## Prepare LM Studio

1. Launch [LM Studio](https://lmstudio.ai/).
2. Load a model. For image input, use a model with vision capability.
3. Open the Developer tab and start the server. The examples use port `1234`.
4. If authentication is enabled, create a token in Server Settings → Manage Tokens and pass it to the node's `api_token` input.

To keep a token out of workflow JSON, leave every `api_token` widget empty and set
`LMSTUDIO_API_TOKEN` in the environment of the ComfyUI process before startup. An explicit
widget token takes precedence; otherwise all execution nodes and the model-fetch endpoint
use the environment fallback. The extension does not load `.env` files automatically.

For a TLS reverse proxy on an allowed host, set `LMSTUDIO_SCHEME=https` in that same process
environment. The default is `http`. Certificate verification remains enabled; use the
standard `REQUESTS_CA_BUNDLE` environment variable when a custom CA bundle is required.
Scheme and environment token apply process-wide, not per node.

The extension uses the native `/api/v1/*` API, not an OpenAI-compatible request body.

## Quick start

1. Open `example_workflows/model-selection-and-chat.json` in ComfyUI.
2. In Model Selector, set the LM Studio host/port, refresh the catalog, and choose a model.
3. Adjust Inference Config and the Bridge prompt. Use the same host/port on Selector and Bridge.
4. Run the workflow. The generated message appears in Preview as Text and in the Bridge preview.

The Model Selector output can connect directly to `model_key` on either config node. See the [Russian user guide](docs/USER_GUIDE_RU.md) for vision, explicit loading, stored chats, and unloading examples.

## LM Studio Bridge node

The main node sends a non-streaming chat request and returns the generated message, reasoning, and full native response.

### Inputs

| Input | Type | Default | Description |
|---|---|---|---|
| `images` | `IMAGE`, optional | – | One image or a batch for a vision model. Also passed through to the output. |
| `load_config` | `LMS_LOAD_CONFIG`, optional | – | Load-config passthrough. Use Load Model to apply custom load parameters explicitly. |
| `inference_config` | `LMS_INFERENCE_CONFIG`, optional | – | Model selection and sampling parameters. Unset fields use server behavior. |
| `prompt` | `STRING` | `Make the image description...` | Main user instruction. |
| `system_prompt` | `STRING` | `You are a helpful AI assistant.` | System instruction. |
| `previous_response` | `LMS_RESPONSE`, optional | – | Response from an earlier Bridge node used to continue a stored chat. |
| `bypass` | `BOOLEAN` | `False` | Skip the API and return the defined bypass outputs. |
| `host` | `STRING` | `localhost` | LM Studio host. Only localhost and private IPv4 addresses are accepted. |
| `port` | `INT` | `1234` | LM Studio server port. |
| `timeout_seconds` | `INT` | `600` | Read/request timeout, 60–3600 seconds. Connection establishment has a separate bounded timeout. |
| `api_token` | `STRING` | `""` | Optional Bearer token. |
| `store` | `BOOLEAN` | `False` | Store the chat and return a reusable `response_id`. |
| `max_image_dimension` | `INT` | `2048` | Longest image side before encoding, 256–4096 pixels. |
| `debug` | `BOOLEAN` | `False` | Enable truncated diagnostic logging. Tokens are not printed. |

### Outputs

| Output | Type | Description |
|---|---|---|
| `images` | `IMAGE` | Input-image passthrough. |
| `load_config` | `LMS_LOAD_CONFIG` | Load-config passthrough. |
| `inference_config` | `LMS_INFERENCE_CONFIG` | Inference-config passthrough. |
| `message` | `STRING` | Generated message or a user-facing error. |
| `reasoning` | `STRING` | Reasoning content when available. |
| `response` | `LMS_RESPONSE` | Full native response, including `output`, `stats`, and optional `response_id`. |

## Inference configuration

**LM Studio Config (Inference)** collects model selection and generation parameters without making network requests.

Numeric fields use `-1` / `-1.0` to mean “not set”:

- `model_key` — empty enables auto-detection.
- `temperature` — native range 0–1.
- `top_p`, `top_k`, `min_p`, and `repeat_penalty`.
- `max_output_tokens` — includes reasoning tokens in the native API.
- `reasoning_enabled` — Default, Enable, or Disable.
- `reasoning_level` — Default, low, medium, or high.

Reasoning options vary by model. Bridge reads `capabilities.reasoning` and avoids unsupported values. Disable sends `off` when available; for effort models without `off`, it uses the lowest available effort where possible.

**LM Studio Split Inference Config** exposes the config fields as individual outputs. `min_p` is appended after the original outputs to preserve existing output positions.

## Load configuration and model lifecycle

### LM Studio Config (Load)

Creates an `LMS_LOAD_CONFIG` with:

- `model_key`;
- `context_length` (`0` means unset);
- `eval_batch_size`;
- `flash_attention`;
- `num_experts`;
- `offload_kv_cache_to_gpu`.

### LM Studio Load Model

Resolves the model using this priority:

1. `load_config.model_key`;
2. `inference_config.model_key`;
3. the shared auto-detection hierarchy.

It explicitly loads the model when needed, passes both configs downstream, and reports the resolved key and status. The load endpoint does not provide SSE progress; readiness is confirmed with fresh model-list polling. An accepted but unconfirmed load produces a warning rather than a success message.

### LM Studio Unload Models

Unloads loaded instances by instance ID using fresh model snapshots. It can pass any data through and optionally keep the model identified by a complete incoming load config. Arbitrary dictionaries that merely contain `model_key` are treated as passthrough data. An optional post-unload delay is disabled by default (`delay_seconds=0`).

### Split Load Config

Exposes the load-config fields as individual outputs.

## Model Selector

**LM Studio Model Selector** displays available models in a custom dropdown. The refresh action calls the extension's PromptServer endpoint, and the selected key is synchronized back to the serialized Python `model_key` widget. New requests cancel stale refreshes. If a saved model is absent from the server, its key is preserved and reported instead of being silently replaced with the first catalog model.

Model loading is handled by Load Model or Bridge, not by the selector itself. Connect the selector's `STRING` output to the `model_key` input on Inference Config or Load Config to make the selection part of the dataflow.

![LM Studio Model Selector](docs/assets/model-selector.png)

## Automatic model detection

When no model key is supplied, Bridge and Load Model use the same fallback hierarchy:

1. Find a currently loaded LLM, retrying with fresh server state when necessary. If several are loaded, use the first.
2. Prefer the last successfully loaded model on that host/port if it remains in the catalog.
3. Fall back to the first catalog LLM for explicit or just-in-time loading.

Embedding and decision models are not selected for chat.

## Chat context

The native API stores chats by default on the server, so this extension exposes `store` explicitly and defaults it to `False`.

- **One-shot request:** leave `store=False` and disconnect `previous_response`.
- **Start a stored chat:** set `store=True`; use the `response` output for a later turn.
- **Continue and store the next turn:** connect the earlier `response` to `previous_response` and keep `store=True`.
- **Continue without storing the new turn:** connect `previous_response` and set `store=False`. The existing stored thread is used, but no new reusable response ID is expected.

A request without `previous_response_id` starts a new chat. Stored chats are server-side state and are separate from the engine's prompt cache.

## Image optimization

Before encoding, the extension:

1. Converts ComfyUI tensors to RGB/RGBA images.
2. Resizes the longest side when it exceeds `max_image_dimension`, preserving aspect ratio.
3. Converts RGBA to RGB when alpha is fully opaque.
4. Saves PNG with `optimize=True` and `compress_level=6`.
5. Sends a base64 `data:image/png` URL.

Every image in a batch is processed. If capabilities are available and `vision` is false, the node returns a clear error instead of sending images to that model.

## Caching and retries

- Raw model-list responses use a thread-local 60-second cache keyed by host, port, and token.
- Loaded-status state is shared separately to avoid conflicting cache layers.
- State-changing operations invalidate relevant caches.
- Load confirmation, auto-detection retries, and unload lifecycle reads deliberately bypass stale cached responses.
- Chat requests retry only model-loading-related HTTP 400 responses up to two times. Validation errors preserve bounded server message/code/param details and are not blindly retried.
- The active Bridge path is non-streaming. Internal SSE helpers are not a separate user-facing generation mode.

## Security

- Every network-capable execution node and the model-fetch endpoint allow only localhost and private IP addresses. IPv4 octets are range-checked, and IPv6 loopback URLs use the required bracket notation.
- HTTP redirects are refused in every transport path. Model-list, chat, load and error responses have bounded sizes; SSE lines and aggregate event data are also capped.
- The model-fetch endpoint requires an `application/json` object body and rejects malformed/non-object JSON with client errors.
- Model keys are restricted to letters, digits, `_`, `-`, `.`, `@`, and `/`.
- Bearer tokens are sent when configured but are not included in debug logs. Image data URLs are fully redacted from debug payloads.
- Prefer `LMSTUDIO_API_TOKEN` over widget tokens for real credentials. API tokens entered in widgets can be stored in workflow values and visible to other frontend extensions. Do not commit workflows containing real tokens.
- Plain HTTP does not encrypt tokens, prompts or images. Use localhost/a trusted isolated network, or configure an HTTPS reverse proxy with `LMSTUDIO_SCHEME=https`.
- Use authentication when LM Studio is reachable by other machines.

## Development

The repository-local `.venv` is for development checks only. ComfyUI does not automatically import packages from it.

A typical isolated setup with `uv` is:

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt ruff
.venv/Scripts/python.exe -m ruff check __init__.py core nodes
```

Use the same Python minor version as the ComfyUI runtime when practical. Do not install development tools into global Python or into the ComfyUI runtime solely for linting.

Reusable environment and new-project bootstrap rules are documented in
`.gigacode/skills/comfyui-ide/SKILL.md`; its compact routing rule is
`.gigacode/rules/ComfyUI_IDE.md`.

Reusable real-server, `/prompt`, mock-service, live read-only and browser verification recipes are documented in `.gigacode/skills/comfyui-verification/SKILL.md`, with its loader in `.agents/skills/comfyui-verification/SKILL.md`.

For standalone access to a ComfyUI Desktop backend, point its runtime interpreter at the backend source with `PYTHONPATH`. Final verification still requires real ComfyUI startup and workflow execution.

Agent-facing rules and skills are versioned in `.gigacode/`; Kimi Code discovery loaders are in `.agents/skills/`.

## Troubleshooting

| Problem | Recommended action |
|---|---|
| `Cannot connect to the LM Studio server` | Start LM Studio and its Developer server; verify host and port. |
| `No models are currently loaded` / no LLM found | Load a model in LM Studio or set `model_key` explicitly. |
| `Model key ... not found` | Select the model again or copy its exact key from LM Studio. |
| Model does not support image input | Use a vision-capable model or disconnect `images`. |
| `Image processing failed` | Check that the image tensor is valid and connected. |
| Response timed out | Increase `timeout_seconds` or use a faster model. The connect timeout is intentionally shorter than the generation timeout. |
| `400 Bad Request` after retries | Confirm the model is loaded and check parameter values, especially reasoning options and temperature. |
| Model selector shows a host error | Use localhost or a private IPv4 address and verify the LM Studio token. |

## License

MIT. See [LICENSE](LICENSE).
