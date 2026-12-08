---
name: lmstudio-api
description: "LM Studio native REST API reference (/api/v1/*): chat and vision payloads, sampling and reasoning, model list/load/unload, stateful chats, SSE event parsing, errors and compatible API surfaces. Load when integrating or debugging LM Studio, changing core/client.py or core/models.py, or when the user mentions LM Studio or port 1234."
---

# lmstudio-api — LM Studio REST API v1

**Kind:** on-demand skill (`skill:lmstudio-api`), not an always-on rule. The compact
core is `rule:LMSTUDIO-API`; project behavior is in `.gigacode/rules/LMBridge_Notes.md`.

Adapted from OmniPicture's `lmstudio-api` skill on 2026-12-05. The source was checked
against lmstudio.ai documentation on 2026-11-04 and 2026-11-08, with live checks on
2026-11-09 through 2026-11-24. Official REST chat, model list/load/unload, download,
download-status, streaming and authentication pages were read again on 2026-12-07 for
this repository; no new live API probes were run during that documentation pass.
The live-check dates describe verification in the source project; the 2026-12-07 pass was
documentation-only in this repository. Live results can be model- or version-specific, so
statements marked *verified live* are evidence, not universal guarantees.

## 1. Overview

LM Studio exposes a native v1 REST API at `/api/v1/*` (LM Studio 0.4.0+). It provides
local inference, model management, MCP integration, stateful chat, SSE streaming and
performance statistics. OpenAI-compatible `/v1/*`, Anthropic-compatible `/v1/messages`
and Jev-compatible `/v1/systemone` endpoints are separate surfaces. Choose by required
features rather than mixing their request bodies.

### 1.1 Base URLs

| API surface | Base URL |
|---|---|
| Native v1 REST API | `http://localhost:1234/api/v1` |
| OpenAI-compatible | `http://localhost:1234/v1` |
| Anthropic-compatible | `http://localhost:1234/v1` |
| Jev (TypeSafe AI)-compatible | `http://localhost:1234/v1` |

The examples use port `1234`; the user can change it in Developer → Server Settings.

### 1.2 Server startup

- GUI: Developer tab → **Start Server**.
- CLI: `lms server start`; optional `--port <N>` and `--cors`.

## 2. Authentication

Authentication is disabled by default. With **Require Authentication** enabled, every
request needs a valid token:

```http
Authorization: Bearer <LM_API_TOKEN>
```

Anthropic-compatible endpoints also accept `x-api-key: <token>`. Tokens are created in
Server Settings → Manage Tokens and may have scoped permissions. Do not log token values.

## 3. Native endpoints

### Input/output type asymmetry

When `input` is an array, text input uses `{"type": "text", "content": "..."}`.
Response text uses `{"type": "message", "content": "..."}`. Do not send `message` as
an input type or expect `text` as an output item.

### 3.1 `POST /api/v1/chat`

Chat supports text, images, MCP integrations, stored conversations and optional SSE.
It is the only native endpoint that supports `stream: true`.

Docs: https://lmstudio.ai/docs/developer/rest/chat

#### 3.1.1 Request body

Required:

| Parameter | Type | Description |
|---|---|---|
| `model` | string | Model key from `GET /api/v1/models`. |
| `input` | string or array | Plain prompt, or an array of input parts. |

Input parts:

| Part | Required fields |
|---|---|
| Text | `{"type": "text", "content": "..."}` |
| Image | `{"type": "image", "data_url": "data:image/png;base64,..."}` |

Optional:

| Parameter | Type | Default | Description |
|---|---|---|---|
| `system_prompt` | string | – | System instruction. |
| `integrations` | array | – | Plugin IDs or ephemeral MCP definitions. |
| `stream` | boolean | `false` | Emit SSE events. |
| `temperature` | number | – | Native range 0–1; values above 1 are rejected. |
| `top_p` | number | – | Nucleus sampling. |
| `top_k` | integer | – | Top-k sampling. |
| `min_p` | number | – | Minimum token probability threshold. |
| `repeat_penalty` | number | – | Repetition penalty. |
| `max_output_tokens` | integer | – | Total output budget, including reasoning. |
| `reasoning` | string | model default | Must be supported by the selected model. |
| `context_length` | integer | – | Request context size. |
| `store` | boolean | `true` | Store the chat and return a response id. |
| `previous_response_id` | string | – | Continue a stored `resp_...` response. |

`integrations` accepts a plugin ID string or an object. Plugin objects contain
`type: "plugin"`, `id` and optional `allowed_tools`. Ephemeral MCP objects contain
`type: "ephemeral_mcp"`, `server_label`, `server_url`, optional `allowed_tools` and
optional `headers`. `/api/v1/chat` has no custom `tools` field; see §6 for tool-calling
surfaces.

**Sampling and reasoning rules:**

- *Verified live:* `temperature > 1` produced HTTP 400 (`too_big`), rather than being
  clamped. In a separate Gemma 4 check, omitted temperature produced the same answers
  as `temperature: 0`, while `1.0` sampled differently. Set temperature explicitly when
  sampling matters; do not call omission "the model recommendation".
- Read reasoning support from `GET /api/v1/models` → `capabilities.reasoning`. Current
  documentation emphasizes `allowed_options` and `default`; older or model-specific
  responses may use booleans or other shapes, so parse defensively.
- *Verified live:* an unsupported reasoning value returns HTTP 400 `invalid_value`.
  A model may support effort levels but no `off`. Omitting `reasoning` then selects its
  default (observed as `high` on some models), not "disabled". There is no universal
  value that disables reasoning on every model.
- Image input must be a data URL, not a file path or remote URL. PNG and JPEG were
  verified live. A broken image produced HTTP 500 outside a stream.
- `ttl` is not documented in the native chat parameter list; do not assume it works.
- No defaults are documented for `max_output_tokens`, `context_length` or
  `system_prompt`.

**Output budget and truncation:**

`max_output_tokens` includes reasoning. A small budget can be consumed entirely by a
`reasoning` item, leaving no `message`. The native response has no finish reason.
Treat a response with no message and `stats.total_output_tokens >= max_output_tokens`
as truncated; disable reasoning when supported or increase the budget.

#### Stored chats

- A request without `previous_response_id` starts a new chat. With a valid `resp_...`
  id it continues that thread.
- The server feeds the whole stored thread back to the model; this is not summarization
  and does not save context tokens. `stats.input_tokens` grows with the thread.
- Continuing the same response id twice creates independent branches.
- `store: false` on a continuation uses the existing thread but does not store the new
  branch or return a new response id.
- A continuation with `system_prompt` replaces the stored system prompt for that request;
  without it, the stored prompt remains.
- A malformed id returns 400 `invalid_string`; an unknown id returns 400. The server's
  error states that responses older than 30 days are deleted. No list/delete endpoint is
  documented.
- `/api/v1/chat` and `/v1/responses` share stored responses, but their id field names
  differ (`response_id` versus `id`). `/v1/chat/completions` does not use this store.

#### 3.1.1a Stored chats versus prompt cache

These are independent kinds of server memory:

| | Stored chats | Engine prompt cache |
|---|---|---|
| Contents | Conversation text | Computed KV prefix |
| Client control | `store`, `previous_response_id` | Server-managed |
| Surfaces | Native chat, `/v1/responses` | All inference surfaces |
| Effect | Continues a thread | Avoids recomputing a repeated prefix |
| Lifetime | 30 days according to server error | Until eviction or model unload |

`store: false` does not disable the prompt cache. Repeating an identical prompt is not
necessarily an independent sampling experiment; benchmarks should vary the prompt prefix.

#### 3.1.2 Non-streaming response

```json
{
  "model_instance_id": "string",
  "output": [
    {"type": "message", "content": "string"},
    {"type": "reasoning", "content": "string"}
  ],
  "stats": {
    "input_tokens": 0,
    "total_output_tokens": 0,
    "reasoning_output_tokens": 0,
    "tokens_per_second": 0.0,
    "time_to_first_token_seconds": 0.0,
    "model_load_time_seconds": 0.0
  },
  "response_id": "resp_..."
}
```

Output can also contain `tool_call` and `invalid_tool_call` items when MCP integrations
are used. `reasoning_output_tokens` and `model_load_time_seconds` are conditional.
`response_id` is returned for stored native chats; `store: false` normally omits it.

### 3.2 `GET /api/v1/models`

Returns available LLM, embedding and decision models. No request parameters.

Docs: https://lmstudio.ai/docs/developer/rest/list

Important fields:

| Field | Type | Description |
|---|---|---|
| `type` | string | `llm`, `embedding` or `decision`. |
| `publisher` | string | Publisher name. |
| `key` | string | Unique key used in API calls. |
| `display_name` | string | Human-readable name. |
| `architecture` | string or null | Model architecture. |
| `quantization` | object or null | `name`, `bits_per_weight`; inner values may be null. |
| `size_bytes` | number | File size. |
| `params_string` | string or null | Parameter label; MoE formats vary. |
| `loaded_instances` | array | Current instances and their loaded configs. |
| `max_context_length` | number or null | Model maximum, not necessarily loaded window. |
| `format` | string or null | For example `gguf` or `mlx`. |
| `capabilities` | object | `vision`, `trained_for_tool_use`, optional `reasoning`. |
| `variants` | array | Available quantization variants, when present. |
| `selected_variant` | string | Selected variant, when present. |

`loaded_instances[]` has this general shape:

```json
{
  "id": "model-key",
  "config": {
    "context_length": 8192,
    "parallel": 4,
    "eval_batch_size": 512,
    "flash_attention": true,
    "num_experts": 4,
    "offload_kv_cache_to_gpu": true
  }
}
```

Only some config keys are present on a given instance. `config.context_length` is the
loaded window; `max_context_length` is the model's supported maximum. Capabilities may
be absent for embedding and decision models, so use `model.get("capabilities") or {}`
in Python.

### 3.3 `POST /api/v1/models/load`

Loads a model with optional configuration. It does not support SSE and rejects
`stream: true` with `unrecognized_keys`. `model_load.*` events belong to a chat stream
that triggers JIT loading, not to this endpoint.

Docs: https://lmstudio.ai/docs/developer/rest/load

Common body fields:

| Parameter | Type | Required | Description |
|---|---|---|---|
| `model` | string | yes | Model key. |
| `context_length` | number | no | Loaded context window. |
| `eval_batch_size` | number | no | Input tokens per batch, llama.cpp only. |
| `flash_attention` | boolean | no | Flash Attention, llama.cpp only. |
| `num_experts` | number | no | Active MoE experts, llama.cpp only. |
| `offload_kv_cache_to_gpu` | boolean | no | KV cache offload, llama.cpp only. |
| `echo_load_config` | boolean | no | Return final load config; default false. |

`parallel` appears in `loaded_instances[].config`, but is not listed as a request field in
the current official Load documentation. Do not add it to load payloads from this reference.

The load schema is strict. Live checks also accepted `physical_batch_size`, `lazy_mode`,
`context_checkpoints`, `reasoning_budget_message` and speculative-decoding fields. Do
not forward arbitrary UI settings: GPU offload, CPU threads, Unified KV Cache, RoPE,
TTL, mmap and several other window settings were rejected by the checked version.
Prefer the keys reported in `loaded_instances[].config` for the server's version.

Response:

```json
{
  "type": "llm",
  "instance_id": "string",
  "load_time_seconds": 0.0,
  "status": "loaded",
  "load_config": {}
}
```

Rules and live findings:

- Loading an already loaded model created a second instance `<key>:2` and consumed
  memory twice. Call load only when the desired `loaded_instances` is empty.
- The checked call blocked until the model was in memory. Still confirm via
  `GET /api/v1/models` if readiness is critical; this is a cheap confirmation, not a
  requirement for a long polling loop.
- A load without `context_length` uses the model's saved server defaults. Read the
  loaded config afterward when the actual window matters.
- Concurrent requests can share the instance window. With Unified KV Cache enabled,
  the sum of concurrent prompt + generated tokens must fit `context_length`; requests
  beyond `parallel` queue. The API does not expose the Unified KV Cache toggle.
- Explicit loads did not show the JIT idle TTL. JIT-loaded models showed a 3600-second
  TTL in the source checks.
- For load progress, poll `GET /api/v1/models` and synthesize UI progress. Never invent
  a load SSE stream.

### 3.4 `POST /api/v1/models/unload`

Body: `{"instance_id": "..."}`. Response: `{"instance_id": "..."}`.

Docs: https://lmstudio.ai/docs/developer/rest/unload

Unload every desired id from `loaded_instances` (`key`, `key:2`, ...). An id that is not
loaded returned HTTP 404 `model_not_found` in live checks; treat it as already unloaded
when appropriate.

### 3.5 Model downloads

- `POST /api/v1/models/download`: body `model` (catalog id or Hugging Face URL) and
  optional `quantization` for Hugging Face links.
- `GET /api/v1/models/download/status/:job_id`: reports job state and, when available,
  byte counts, speed and estimated completion.

Download initiation returns `status` (`downloading`, `paused`, `completed`, `failed` or
`already_downloaded`) and usually `job_id`; the id is absent for `already_downloaded`.
Status responses use `downloading`, `paused`, `completed` or `failed`, with conditional
`downloaded_bytes`, `total_size_bytes`, `bytes_per_second`, `started_at`, `completed_at`
and `estimated_completion` fields. Parse fields conditionally rather than assuming every
status carries the same shape.

These endpoints are not currently used by this repository.

## 4. Streaming events (SSE)

Only `POST /api/v1/chat` with `stream: true` uses native SSE. Documented order:

```text
chat.start
  model_load.start / progress / end          (when JIT loads the model)
  prompt_processing.start / progress / end
  reasoning.start / delta / end              (when reasoning is present)
  tool_call.start / arguments / success|failure (when MCP tools run)
  message.start / delta / end
  error                                      (when an error occurs)
chat.end
```

The docs say the stream begins with `chat.start` and ends with `chat.end`. Live checks
found a broken-image stream that closed after `chat.start` without either `error` or
`chat.end`. Therefore, EOF without `chat.end` is always an error.

### 4.1 Wire format and parsing

Each event normally has an `event:` line and a `data:` JSON line. Current docs and live
responses repeat the event name as the payload's `type`. Dispatch on `event:` and use
payload `type` only as fallback; do not require both.

Python `requests` pattern:

```python
current_event = ""
for line in response.iter_lines(decode_unicode=True):
    if not line:
        continue
    if line.startswith("event:"):
        current_event = line[len("event:"):].strip()
        continue
    if not line.startswith("data:"):
        continue

    raw = line[len("data:"):].strip()
    if not raw:
        continue
    try:
        event_data = json.loads(raw)
    except json.JSONDecodeError:
        continue

    payload_type = event_data.get("type", "") if isinstance(event_data, dict) else ""
    event_type = current_event or payload_type
    current_event = ""
    if event_type:
        dispatch(event_type, event_data)
```

Use `response.iter_lines(decode_unicode=True)`. `decode_with_encoding` is not a valid
`requests` argument. One malformed data line must not abort the whole stream.

### 4.2 Event payloads

- `message.delta`: `{"type": "message.delta", "content": "partial text"}`.
- `reasoning.delta`: `{"type": "reasoning.delta", "content": "partial reasoning"}`.
- `tool_call.arguments`: a whole `arguments` object in current docs, not a delta string.
- `tool_call.success`: tool, arguments, output and provider information.
- `tool_call.failure`: reason plus invalid-name/invalid-arguments metadata.

Read `content` defensively and concatenate every message/reasoning delta in order.
Deltas are for live rendering and fallback; the aggregate is authoritative.

### 4.3 `chat.end.result`

The documented final event nests the non-streaming response under `result`:

```json
{
  "type": "chat.end",
  "result": {
    "model_instance_id": "...",
    "output": [{"type": "message", "content": "..."}],
    "stats": {},
    "response_id": "resp_..."
  }
}
```

Reading top-level `chat.end.output` is incorrect. On `chat.end`, use `result` with the
same parser as a non-streaming response. Accumulated deltas are a defensive fallback
only when a received final event lacks `result.output`; they do not make a stream
without `chat.end` successful.

```python
def final_result(end_event, accumulated_message, accumulated_reasoning):
    result = end_event.get("result") or {}
    if result.get("output"):
        return result

    output = []
    if accumulated_reasoning:
        output.append({"type": "reasoning", "content": accumulated_reasoning})
    if accumulated_message:
        output.append({"type": "message", "content": accumulated_message})
    if not output:
        raise ValueError("LM Studio returned no output")
    return {**result, "output": output}
```

### 4.4 Progress reporting

A reasonable nominal mapping:

| Event | Progress | Status |
|---|---:|---|
| `model_load.start` | 0.10 | Loading model |
| `model_load.progress` | 0.10 + 0.20 × event progress | Event status |
| `model_load.end` | 0.30 | Processing prompt |
| `prompt_processing.start` | 0.30 | Processing prompt |
| `prompt_processing.end` | 0.40 | Generating |
| `reasoning.start` | 0.45 | Reasoning |
| `reasoning.end` | 0.55 | Generating message |
| `tool_call.*` | at least 0.60 | Event name |
| `message.start` | at least 0.60 | Generating message |
| `message.delta` | at least 0.65 | Generating message |
| `message.end` | at least 0.90 | Finalizing |
| `chat.end` | 1.00 | Complete |

Throttle UI callbacks by a small progress threshold or status change. Clamp values so
progress never moves backward. Report 1.0 only after the final result is resolved.
For explicit model loading, synthesize progress from the load request and model-list
confirmation instead of expecting SSE.

### 4.5 Streaming errors and truncation

- Request validation errors can be ordinary HTTP 4xx JSON before SSE starts.
- Mid-stream errors can be `event: error` in an HTTP 200 stream. The docs say a final
  `chat.end` may still contain generated content; continue handling the terminal event.
- EOF without `chat.end` is an error, even if deltas were accumulated.
- No finish reason exists. Apply the same token-budget truncation check as in §3.1.1.
- Return an object shaped like the non-streaming response, not a raw SSE fragment.

## 5. Server settings

Documented defaults observed during the source documentation pass:

| Setting | Default/status |
|---|---|
| Server port | Examples use 1234; docs did not state a default |
| Require Authentication | Off |
| Just in Time Model Loading | Enabled |
| Auto Unload Unused JIT Models | Idle TTL 60 minutes |
| Only Keep Last JIT Loaded Model | Auto-Evict enabled |
| Serve on Local Network, CORS, MCP toggles | Defaults not stated |

Do not assume the user's toggles match defaults. With JIT off, explicitly load before
chat. With JIT on, chat can load the requested model and emit `model_load.*` events.
Explicit loads are not subject to the JIT idle TTL by default.

## 6. Choosing an API surface

| Feature | `/api/v1/chat` | `/v1/responses` | `/v1/chat/completions` | `/v1/messages` |
|---|:---:|:---:|:---:|:---:|
| Streaming | yes | yes | yes | yes |
| Stateful chat | yes | yes | no | no |
| Remote/local MCP | yes | yes | no | no |
| Custom function tools | no | yes | yes | yes |
| Client-held assistant history | no | yes | yes | yes |
| Native model-load/prompt events | yes | no | no | no |
| Per-request `context_length` | yes | no | no | no |

Never send a native body to `/v1/*` or an OpenAI/Anthropic body to `/api/v1/chat`.
Using `/api/v1/models/*` for lifecycle management while chatting through a compatible
surface is valid; the surfaces share loaded instances.

For custom tools, `/v1/chat/completions` accepts OpenAI-style `tools`. Tool calls use
JSON-string `arguments`; streamed fragments are accumulated by `index`. Tool support
can be native or emulated depending on the model template, and unparseable calls may
return as plain content. Check `capabilities.trained_for_tool_use` and validate output.
Live checks found `tool_choice` accepted string forms (`auto`, `none`, `required`) but
rejected the object form. These compatible-surface details are not used by the current
Bridge nodes.

## 7. Operational rules

### 7.1 Do

- Send `store: false` for one-shot requests; use storage only for intended continuations.
- Use model keys and capabilities from `GET /api/v1/models`.
- Check `loaded_instances` before explicit loading and unload by instance id.
- Set sampling parameters deliberately; omit only when server behavior is acceptable.
- Keep native and compatible payload builders separate.
- Parse non-streaming responses and `chat.end.result` through one response parser.
- Treat partial streams, reasoning-only truncation and HTTP/SSE errors explicitly.

### 7.2 Do not

- Do not send `stream` to model load or any native endpoint other than chat.
- Do not read top-level `chat.end.output`.
- Do not assume `reasoning: "off"` exists or that omission disables reasoning.
- Do not send custom `tools` to `/api/v1/chat`.
- Do not treat `parallel` as separate full context windows without checking the server
  configuration.
- Do not expose API tokens in logs, previews or committed fixtures.
- Do not claim a behavior is verified in this repository merely because it is marked
  *verified live* in this adapted reference.

### 7.3 Error handling

- Non-streaming failures use HTTP status plus JSON error bodies; preserve useful server
  details in user-facing errors without dumping secrets.
- A 401 with authentication enabled means the bearer token is missing or invalid.
- A 404 during unload can mean the instance is already gone.
- Handle both pre-stream HTTP errors and in-stream `error` events.
- There is no documented cancellation endpoint. Closing a native stream stopped
  generation in live checks; for non-streaming requests, a client timeout does not
  guarantee immediate server-side cancellation.

### 7.4 Rate and size limits

The local API documents no rate limits; throughput is hardware-bound. Per-instance
parallelism is reported as `loaded_instances[].config.parallel`. Image MIME and size
limits are not comprehensively documented, so encode defensively and surface server
errors.

## 8. cURL examples

```bash
curl http://localhost:1234/api/v1/models
```

```bash
curl -X POST http://localhost:1234/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama-3.2-3b-instruct",
    "input": "Hello, how are you?",
    "temperature": 0.7,
    "max_output_tokens": 256,
    "store": false
  }'
```

```bash
curl -X POST http://localhost:1234/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama-3.2-3b-instruct",
    "input": "Tell me a story",
    "stream": true,
    "store": false
  }'
```

```bash
curl -X POST http://localhost:1234/api/v1/models/load \
  -H "Content-Type: application/json" \
  -d '{"model": "llama-3.2-3b-instruct", "context_length": 4096}'
```

```bash
curl http://localhost:1234/api/v1/models \
  -H "Authorization: Bearer lms-your-api-token-here"
```

## 9. References

- Native REST API: https://lmstudio.ai/docs/developer/rest
- Chat: https://lmstudio.ai/docs/developer/rest/chat
- List models: https://lmstudio.ai/docs/developer/rest/list
- Load: https://lmstudio.ai/docs/developer/rest/load
- Unload: https://lmstudio.ai/docs/developer/rest/unload
- Download: https://lmstudio.ai/docs/developer/rest/download
- Download status: https://lmstudio.ai/docs/developer/rest/download-status
- Streaming events: https://lmstudio.ai/docs/developer/rest/streaming-events
- Authentication: https://lmstudio.ai/docs/developer/core/authentication
- Server settings: https://lmstudio.ai/docs/developer/core/server/settings
- OpenAI-compatible API: https://lmstudio.ai/docs/developer/openai-compat
- Anthropic-compatible API: https://lmstudio.ai/docs/developer/anthropic-compat
- Jev-compatible API: https://lmstudio.ai/docs/developer/jev-compat
