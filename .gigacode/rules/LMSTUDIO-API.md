---
apply: always
mode: all
---

# LMSTUDIO-API — LM Studio native API tripwires

**Kind:** always-on rule (`rule:LMSTUDIO-API`), not a skill. Rule names are uppercase; skill names are lowercase.

Always-on digest for LM Studio's native API on `localhost:1234`. Load
`skill:lmstudio-api` for any `/api/v1/*` work: endpoint details, payload and
response shapes, SSE parsing, model lifecycle, stateful chat and compatible API
surfaces. When LM Studio behavior changes, update this rule and the skill together.

**Scope in this repository:** `core/client.py` owns HTTP transport and caches;
`core/models.py` owns model selection and lifecycle; `nodes/` builds user-facing
requests. The active Bridge path is non-streaming `/api/v1/chat`. The API facts below
were adapted from OmniPicture's documentation and live checks (2026-11-04 through
2026-11-24); they were not independently live-verified by this rules-only port. Official
REST endpoint, streaming and authentication pages were read again on 2026-12-07 without
running new live probes.

## 1. Tripwires

1. Use native request bodies only with `/api/v1/*`. `/api/v1/chat` has no custom
   `tools` field; `integrations` is for plugins and ephemeral MCP. OpenAI-compatible
   `/v1/*` is a different request dialect, though it shares loaded model instances.
   → `skill:lmstudio-api` §3.1, §6
2. Input text parts use `type: "text"`; output text items use `type: "message"`.
   This asymmetry is intentional. → `skill:lmstudio-api` §3
3. `store` defaults to `true`. One-shot requests should send `store: false`; a request
   without `previous_response_id` starts a new chat. Stored responses expire after
   30 days. The engine's prompt cache is separate and remains active even for
   `store: false`. → `skill:lmstudio-api` §3.1.1–§3.1.1a
4. Native `temperature` accepts 0–1 and rejects values above 1. In one live check an
   omitted temperature behaved like 0, so omission must not be described as the
   model's recommended sampling. → `skill:lmstudio-api` §3.1.1
5. Reasoning options are model-specific. Read `capabilities.reasoning`; never invent
   `off`, `on` or effort levels. Some effort models have no `off`, and omitting the
   field selects their default, which may be `high`. → `skill:lmstudio-api` §3.1.1
6. `max_output_tokens` includes reasoning tokens and the native response has no finish
   reason. No `message` item plus `stats.total_output_tokens >= max_output_tokens`
   indicates truncation. → `skill:lmstudio-api` §3.1.1–§3.1.2
7. Only `/api/v1/chat` supports `stream: true`. Never send `stream` to
   `/api/v1/models/load`; explicit load progress requires polling `GET /api/v1/models`.
   Loading an already loaded model can create a second instance, so check
   `loaded_instances` first. → `skill:lmstudio-api` §3.3, §4
8. SSE dispatch uses the `event:` line, with the payload's repeated `type` as fallback.
   The final aggregate is **`chat.end.result`**, not top-level `chat.end.output`.
   Accumulate deltas for display and defensive fallback. A stream that closes without
   `chat.end` is an error, not a successful fallback. → `skill:lmstudio-api` §4.1–§4.4
9. Request validation failures can be plain HTTP 4xx JSON even when streaming was
   requested. Mid-stream failures can instead arrive as an `error` event in HTTP 200.
   Handle both forms. → `skill:lmstudio-api` §3.1.1, §7.3
10. JIT loading, idle TTL (60 minutes) and Auto-Evict are documented defaults, but user
    settings can differ. Do not assume a toggle's state. Explicitly loaded models have
    no idle TTL by default. → `skill:lmstudio-api` §5
11. Concurrent predictions can share one instance's `context_length`; `parallel` is a
    slot count, not a multiplication of the context window. Read the actual loaded
    config after loading when window size matters. → `skill:lmstudio-api` §3.2–§3.3
12. Authentication is off by default. When enabled, every surface requires
    `Authorization: Bearer <token>` (Anthropic also accepts `x-api-key`).
    → `skill:lmstudio-api` §2

## 2. Endpoint map

- Native base: `http://localhost:1234/api/v1` (the port used by LM Studio examples).
- Models: `GET /api/v1/models`, `POST /api/v1/models/load`,
  `POST /api/v1/models/unload`.
- Chat: `POST /api/v1/chat`; SSE only with `stream: true`.
- Downloads: `POST /api/v1/models/download`,
  `GET /api/v1/models/download/status/:job_id`.
- Compatible surfaces on the same server: OpenAI `/v1/*`, Anthropic `/v1/messages`,
  Jev `/v1/systemone`; availability depends on LM Studio version.

Project-specific behavior and known implementation gaps are in
`.gigacode/rules/LMBridge_Notes.md`.
