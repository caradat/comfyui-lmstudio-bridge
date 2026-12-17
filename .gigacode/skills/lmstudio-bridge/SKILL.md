---
name: lmstudio-bridge
description: "LM Studio Bridge node contracts and implementation rules: eight nodes, typed configs, caching, model lifecycle, chat state, images, errors, security, logging, frontend integration and known gaps."
type: prompt
whenToUse: When changing LM Studio Bridge behavior, core/**, nodes/**, typed configs, model lifecycle, chat state, image processing, security or frontend integration.
---

# lmstudio-bridge — LM Studio Bridge project rules

This document describes the current ComfyUI extension. Native LM Studio endpoint and
protocol details live in `rule:LMSTUDIO-API` and `skill:lmstudio-api`; load the skill
before changing transport, payloads, SSE, model loading or stateful chat. Update this
file whenever node schemas or runtime behavior change.

## 1. Architecture and node inventory

The extension uses the ComfyUI V3 API (`comfy_api.latest`) and registers eight nodes:

- `LMStudioBridgeNode` — non-streaming chat, optional vision input and response output.
- `LMStudioInferenceConfigNode` / `LMStudioLoadConfigNode` — typed config producers.
- `LMStudioSplitInferenceConfigNode` / `LMStudioSplitLoadConfigNode` — config readers.
- `LMStudioLoadModelNode` — explicit model loading with config passthrough.
- `LMStudioUnloadModels` — instance unloading with optional data passthrough.
- `LMStudioModelSelectorNode` — JavaScript-backed model selection.

`core/types.py` defines `LMS_LOAD_CONFIG`, `LMS_INFERENCE_CONFIG` and `LMS_RESPONSE`.
Configs are dataclasses internally and dictionaries on the wire. Optional numeric UI
values use sentinels (`-1`, `-1.0`, or `0` for load context length), converted to `None`
before constructing configs. `None` means "not sent", not a literal API value.

Layer responsibilities:

- `core/client.py`: HTTP sessions, GET model-list caching, loaded-status caching,
  chat requests (including currently dormant SSE helpers) and POST model load/unload.
- `core/models.py`: model selection, capability lookup, load orchestration, load
  confirmation and last-loaded-model persistence.
- `core/validation.py`: shared host, port, timeout and model-key validation.
- `core/image.py`: tensor conversion and PNG optimization.
- `core/api.py`: PromptServer endpoint used by the JavaScript model selector.
- `nodes/`: schemas, orchestration and user-facing outputs; avoid adding transport code.

The Bridge's `load_config` input is currently a passthrough; explicit load parameters
are applied by the Load Model node, not by Bridge's `_ensure_model_loaded` helper.
The Bridge's active chat path uses `send_chat_request`, not
`send_chat_request_streamed`. Comments and progress documentation must not imply that
SSE is active until a node actually calls the streaming path.

## 2. Request optimization and caching

- Minimize `GET /api/v1/models` calls. Fetch once during model resolution and pass the
  resulting `models_list` to capability and load checks where possible.
- `fetch_models_list` uses a thread-local raw-response cache keyed by host, port and
  API token, with a 60-second TTL. `bypass_cache=True` is for calls that require fresh
  data or run outside the execution thread's cache context.
- Every transport call disables redirects and treats 3xx as an error. Models/load responses
  are capped at 16 MiB, chat responses at 64 MiB and error bodies at 64 KiB. Streaming reads
  use a bounded cached body so retry diagnostics never re-read an unbounded stream. SSE lines
  are capped at 1,048,576 characters and aggregate event data at 67,108,864 characters.
- `_model_loaded_cache` is module-level and keyed by host, port and model key. It is
  the shared loaded-status cache; do not add another independent loaded-status cache.
- `_last_loaded_model` in `core/models.py` is business state used to recover from JIT
  auto-unload, not an HTTP response cache.
- Call `invalidate_cache(host, port, api_token)` after load/unload operations and before
  deliberate fresh reads. Invalidation clears the current thread's list cache and the
  module-level loaded-status entries for that host/port. Unload uses `bypass_cache=True`
  for its initial destructive-operation snapshot and all post-load/post-unload reads.
- No `fingerprint_inputs` implementation is required by the current design. Do not
  revive the obsolete README claim that Bridge defines one.

## 3. Model resolution and loading

When no explicit model key is supplied, `get_effective_model` uses this order:

1. Retry the model list up to three times with one-second delays and select a loaded
   LLM. If several are loaded, use the first and log a warning in debug mode.
2. If none is loaded, prefer the last successfully loaded model for that host/port when
   it still exists in the catalog.
3. Otherwise select the first catalog LLM and rely on explicit loading or JIT behavior.
4. Fail clearly if the server is unreachable or no LLM is available.

Only LLMs participate in chat auto-detection; embedding and decision models do not.

`ensure_model_loaded` checks the supplied list and shared loaded-status cache before
loading. It must not unload unrelated models. `preload_model_with_progress` sends POST
`/api/v1/models/load`, invalidates caches and confirms via model-list polling. A load
request can succeed before the confirmation loop observes the instance. In that case
`ensure_model_loaded` returns `False`; Load Model uses `ensure_model_loaded_with_status`
to distinguish this accepted-but-unconfirmed state from a rejected request, while Bridge may
still continue to chat.

Chat requests retry only model-loading-related HTTP 400 responses up to two times with
one-second delays. Validation errors are returned immediately with bounded server
message/code/param details. Other HTTP errors are not blindly retried. Preload failure is
non-fatal in Bridge: the chat request may still succeed through an existing instance or
JIT loading.

Model load rules, duplicate-instance risk and actual loaded context configuration are
specified in `skill:lmstudio-api` §3.2–§3.3.

## 4. Chat state and payload construction

- Normalize optional strings before use. `None`/`False` API tokens become `""`; empty
  system prompts fall back to `You are a helpful AI assistant.`.
- `previous_response` is an `LMS_RESPONSE` dictionary, not a response-id string. Bridge
  reads its `response_id` and sends `previous_response_id` only for a string beginning
  with `resp_`.
- The user-facing `store` boolean controls payload `store` directly; its default is
  `False`. It is no longer inferred from a special `start_chat` string.
- The full native response is emitted as `LMS_RESPONSE`, allowing a downstream Bridge
  to continue a stored chat. Error and bypass responses use response-safe dictionaries
  with `response_id`/`output` plus optional `error`/`store`; they do not guarantee all
  native success fields such as `stats` or `model_instance_id`.
- Sampling fields are added only when not `None`. Reasoning is resolved from both the
  inference config and model capabilities; unsupported values must not be sent.
- Native input text uses `type: "text"`; response message items use `type: "message"`.
  `response.output` is the non-streaming response location.

## 5. Image processing

Before sending an image:

1. Convert torch input to numpy. Preserve uint8 data; otherwise clip float data to
   `[0,1]`, multiply by 255 and cast to uint8.
2. Build RGB or RGBA from the channel count.
3. Resize the longest side to `max_image_dimension` when needed, preserving aspect
   ratio and using LANCZOS (with older-Pillow fallback).
4. Convert RGBA to RGB when the alpha channel is fully opaque.
5. Encode PNG with `optimize=True` and `compress_level=6`, then base64-encode and use
   an `image/png` data URL.

The default maximum dimension is 2048 pixels, with a node-configurable range of
256–4096. Process every image in a batch. If images are present and capabilities are
available, reject models whose `vision` capability is false with a clear error. Image
encoding failure returns an error output rather than sending a partial payload.

## 6. Error handling and outputs

- Convert connection, timeout, HTTP and parsing failures into concise English messages.
  Preserve useful server context without exposing bearer tokens.
- Critical Bridge errors return the error in `message`, an empty `reasoning`, an
  error-shaped `LMS_RESPONSE`, and `ui.PreviewText`. Images and available load config
  are passed through where possible.
- Capability-query failure is non-critical: log it and continue with `{}`. Do not block
  text generation solely because capabilities could not be read.
- Empty reasoning/message cases return empty strings. Malformed chat responses return an
  explicit error instead of sentinel prose that could be mistaken for model output.
- Bridge preserves both typed configs on success, bypass and available error paths.
- Bypass mode performs no network request. It passes images, both configs, prompt and
  previous response id into the defined bypass output shape.

## 7. Validation and security

- Allowed hosts: `localhost`, `127.0.0.1`, `::1`, and private IPv4 ranges `10/8`,
  `192.168/16`, `172.16/12`. Reject other node hosts. Every network-capable execution node
  applies shared host/port validation before transport; private IPv4 octets must be 0–255.
- `core/client.build_base_url` owns URL construction and brackets IPv6 literals (`[::1]`).
  `LMSTUDIO_SCHEME` selects `http` (default) or `https`; TLS verification remains enabled.
  Do not reintroduce raw `http://{host}:{port}` formatting in nodes.
- `resolve_api_token` gives an explicit non-empty widget token priority, then falls back to
  server-side `LMSTUDIO_API_TOKEN`. This lets users keep credentials out of workflow JSON;
  the extension does not auto-load `.env` files.
- Port range: 1–65535. Shared timeout validation: 10–3600 seconds; individual schemas
  may expose a narrower range.
- Model keys may contain letters, digits, `_`, `-`, `.`, `@` and `/`. The older rule
  that forbade `@` and `/` is obsolete.
- Send `Authorization: Bearer <token>` on every LM Studio request when a token exists.
- No `eval`, `exec` or shell execution for API data. Parse JSON with safe libraries.
- The PromptServer model-fetch endpoint applies the same `is_valid_host` policy as the
  execution nodes and returns HTTP 400 for malformed ports and disallowed hosts. It requires
  `application/json` and a top-level object; wrong media types return 415 and non-objects 400.

## 8. Logging, progress and frontend

- Debug logs and all user-facing strings are English. Use the existing `[LM Studio …]`
  prefixes and truncate long prompt/image payloads with `...[TRUNCATED]...`.
- Never print API tokens. Replace every debug image `data_url` with a length-only redaction
  marker regardless of size; do not print complete or partial base64 image bodies.
- Report progress through `ComfyAPISync`; throttle Bridge updates by progress delta or
  status change. Mutable Bridge progress state is thread-local per execution, not a shared
  module dictionary. Do not claim SSE-driven progress on the active non-streaming path.
- JavaScript uses the extension-level `nodeCreated` hook, `addDOMWidget` and the reusable
  `LMDropdown`. Keep Python `model_key` as the serialized source of truth and synchronize
  the custom widget back to it. Dynamic keys pass local Combo validation and are checked
  against the live catalog in `execute`. Both config producers expose `model_key` with
  `force_input=True`, so Selector output can drive them directly.
- A missing saved model key is preserved and reported, including when the catalog is empty;
  refresh must not silently replace it with the first catalog model. New requests abort the previous request and
  use a generation guard so stale responses cannot overwrite newer state. `loadedGraphNode`
  triggers a post-configuration refresh after saved widget values are restored, and the
  single-select dropdown closes after selection.
- Unload keep-model behavior accepts only a full `LMSLoadConfig` instance or a dictionary
  exactly matching all load-config dataclass fields. Inference configs and arbitrary
  dictionaries with `model_key` are passthrough data, not keep/load instructions.
- `web/model_selector.js` calls `/api/lmstudio/fetch_models`; backend formatting belongs
  in `core/api.py`, while node-side model information belongs in `model_selector.py`.
  Shared byte/reasoning formatters live in `core/models.py`; do not copy them into consumers.

## 9. Documentation and maintenance

- `.gigacode/rules/` and `.gigacode/skills/` are versioned with the repository. Use Git
  history for previous versions and commit rule updates together with the behavior they
  describe; local IDE state under `.gigaide/` remains untracked.
- Public classes and functions need purposeful docstrings; comments explain non-obvious
  rationale and constraints, not line-by-line mechanics. Keep comments in English.
- A node schema, payload, lifecycle or API behavior change updates this file and, when
  relevant, `rule:LMSTUDIO-API` / `skill:lmstudio-api` in the same change.
- The README must describe the current config-node workflow and typed response output,
  not the retired single-node inputs.
- Newly verified LM Studio behavior must record the verification date, model/server
  context and whether it was checked in this repository. Do not relabel adapted source
  project checks as local test results. Use `skill:comfyui-verification` for the evidence
  levels, real server/workflow recipes, browser lifecycle checks and cleanup contract.

## 10. Cleanup status

Fixed and covered by targeted mocked runtime checks against the Desktop ComfyUI API:

- Model-list polling and auto-detection retries now request fresh server state instead of
  reusing the 60-second cache; network errors are not cached as a definite unloaded state.
- Load Model error paths return all four declared outputs, and auto-detection uses the
  same fallback hierarchy as Bridge.
- `min_p` is sent by Bridge and exposed as an appended split-inference output. Native
  temperature input is limited to 0–1.
- Dormant SSE parsing reads `chat.end.result`, requires terminal `chat.end`, handles an
  absent progress callback, maps numeric load/prompt progress, keeps progress monotonic and
  reports 1.0 only after a final result is resolved.
- API tokens are not printed in cache-hit debug logs, and the model-fetch endpoint uses
  the shared host allowlist.
- Model formatting tolerates `capabilities: null`; CSS uses module-relative URLs and the
  dropdown releases its document listener through the DOM widget's `onRemove` hook.
- Chat/load/unload requests use a bounded connect timeout, and unload confirmation no
  longer ignores model-list fetch errors.
- `pyproject.toml` reads runtime dependencies from `requirements.txt` and no longer
  requests `comfy_api` from PyPI.
- Dynamic Model Selector keys pass real ComfyUI prompt validation, while Load Model and
  Model Selector reject public hosts before transport.
- Unload requires an exact Load Config shape for keep-model behavior and uses fresh model
  snapshots before and after lifecycle operations.
- Shared URL construction supports `::1`; private IPv4 validation rejects invalid octets.
- Unconfirmed loads produce warnings, non-loading HTTP 400 errors are not retried, and
  bounded LM Studio error details are preserved.
- Selector refresh aborts stale requests and preserves missing saved model keys.
- Bridge mutable progress state is execution-thread-local; dormant SSE reports numeric
  progress and resolves terminal completion only after a result.
- Byte/reasoning formatting helpers are shared from `core/models.py` rather than duplicated
  between the PromptServer endpoint and Model Selector node.
- All transports refuse redirects and bound response/SSE sizes. Server-side environment auth
  and optional HTTPS avoid mandatory workflow credentials or plaintext-only deployments.
- PromptServer JSON media/object validation and unconditional image-data redaction close the
  audit's low-severity robustness and privacy gaps.
- Publication cleanup centralizes unload HTTP in `core/client.py`, closes model/chat/load/
  unload responses and validates Unload host, port and timeout at execution.
- Bridge no longer sleeps after ensure-loaded, emits no sentinel reasoning/message text and
  preserves inference configs on bypass and errors. Unload defaults to zero delay.
- Load Model distinguishes rejected loads from accepted-but-unconfirmed requests and reports
  the actual bounded status. Rejected loads do not enter confirmation polling.
- Selector uses `nodeCreated`, preserves saved keys on empty catalogs and exposes direct
  model-key links into both config producers. Shared dropdown CSS is no longer duplicated.

## Verification records

### Current environment inspected on 2026-12-07

- The actual installation root is `F:\ComfyUI-Installs\ComfyUI (Dec26)\ComfyUI`, with
  ComfyUI 0.47.3, runtime Python 3.13.12 and installed frontend package 1.61.15.
- The project development venv was still Python 3.12.11. The initial environment/version
  inspection did not start ComfyUI, load the extension or contact LM Studio; the separate
  runtime verification below did.
- The parent installation's `requirements.txt` declares frontend 1.59.15 while its installed
  package reports 1.61.15. This discrepancy is recorded in `skill:comfyui-ide`; no parent
  installation files were changed.

### Current runtime verification completed on 2026-12-07

- An isolated real ComfyUI 0.47.3 server used runtime Python 3.13.12, frontend 1.61.15 and
  the custom-node whitelist. `/object_info` registered all eight nodes, all four JS/CSS
  resources returned HTTP 200, and the PromptServer endpoint returned the mock catalog while
  rejecting a public host with HTTP 400.
- Real `/prompt` workflows passed for a dynamic Model Selector key, Config→Bridge→Load Model
  (`MOCK_OK`), explicit load, and Unload→Load Model against a controlled local mock. Public
  hosts were rejected before execution for both Selector and Load Model. Mock unload removed
  three instances and the downstream load restored the requested mock instance.
- Against the user's LM Studio, a read-only catalog request found 75 models and the already
  loaded `gemma-4-12b-it@q6_k_xl`. Real workflows returned `BRIDGE_LIVE_OK` and recognized a
  red test image as `red`, both with `store=false`, reasoning off and no real load/unload.
  The unique uploaded test image was deleted after the vision check.
- In the built-in browser on frontend 1.61.15, the selector loaded the real catalog, switched
  to the mock server, preserved and reported a missing saved key, allowed explicit mock
  selection, synchronized the Python Combo, restored selection after reload through the
  post-configuration refresh, and closed the dropdown after selection.
- Follow-up cleanup checks verified execution-thread progress isolation, monotonic SSE
  progress with terminal-only 1.0, shared byte/reasoning formatters and all eight schemas.
  Full Ruff lint/format checks passed for all 18 Python files. Mock E2E, live text/vision and
  a browser Model Selector info/reload smoke were repeated successfully after the cleanup.

### Security patch verification completed on 2026-12-08

- Full Ruff lint/format and security (`S`) checks passed for all 18 Python files. Targeted
  checks covered redirect refusal, declared/chunked oversize bodies, cached-body reuse,
  environment token precedence, HTTPS URL construction, invalid schemes, SSE caps and full
  image-data redaction.
- A real isolated ComfyUI used only `LMSTUDIO_API_TOKEN` with a mock requiring that Bearer
  value. PromptServer and all Selector/Bridge/Load/Unload workflows succeeded with empty
  widget tokens; an explicit wrong token took precedence and received 401. Wrong media types
  returned 415, non-object JSON 400, a redirect target was not contacted, and declared
  oversize content was refused.
- `uvx pip-audit -r requirements.txt --progress-spinner off` resolved the declared dependency
  set and reported `No known vulnerabilities found`. This is the 2026-12-08 dependency-set
  result, not a guarantee for every installed runtime or future advisory database.
- Live LM Studio text and vision workflows passed again through the bounded streaming
  transport with `store=false` and no real load/unload. HTTPS policy/URL construction was
  unit-checked; a live TLS server was not part of this verification.

### Publication verification completed on 2026-12-17

- Environment: ComfyUI 0.47.5, runtime Python 3.13.12 and frontend 1.59.15. The project
  venv used for static checks remained Python 3.12.11.
- Full Ruff lint/format and security (`S`) checks passed for all 18 Python files; both JS
  modules passed Node syntax checks. `uv pip check` passed and `uvx pip-audit -r
  requirements.txt --progress-spinner off` reported no known vulnerabilities on this date.
- An isolated real ComfyUI registered all eight nodes. Real `/prompt` workflows against a
  controlled loopback mock passed for chat, empty output, malformed output, explicit load,
  rejected load, accepted-but-unconfirmed load, dynamic Selector, Selector→Config→Bridge,
  bypass config passthrough, Unload→Load Model and public-host rejection.
- Browser checks on frontend 1.59.15 covered Selector creation through `nodeCreated`, real
  read-only catalog loading, explicit selection, dropdown close, Python Combo sync, save/reload
  restoration and saved-key preservation on an empty catalog. The final example executed through
  the built-in Preview as Text node and produced the captured demonstration response.
- Current `workflow.png`, full UI, Selector, Bridge and node-library images were captured from
  this environment. No real model was loaded or unloaded. Temporary servers, tabs, scripts and
  saved test workflows were removed.

### Runtime report recorded on 2026-12-07

The original report did not preserve the LM Studio version or model IDs used for its live
checks. Do not infer those details or treat this historical report as verification on the
current ComfyUI 0.47.3 / frontend 1.61.15 environment.

- An isolated ComfyUI 0.22.3 server loaded all eight nodes using the Desktop Python 3.12
  runtime. The split-inference schema exposed nine outputs.
- Both CSS resources and the model-selector JavaScript returned HTTP 200; the PromptServer
  model endpoint returned the live LM Studio catalog, and a public host was rejected with
  HTTP 400.
- Real `/prompt` workflows completed text generation (`BRIDGE_OK`), vision recognition of a
  red image (`Red`), and a two-Bridge stored-chat continuation that recalled its code word.
- Targeted mocked checks also covered fresh polling/retries, Load Model error outputs,
  `min_p`, SSE terminal handling and null capabilities.

Still open:

- Real unload was not run on the user's loaded models; lifecycle load/unload was verified only
  against the controlled mock.
- Live HTTPS/TLS was not run; only scheme resolution and HTTPS URL construction were checked.
