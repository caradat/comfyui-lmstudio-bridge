---
apply: always
mode: all
---

# LMBridge_Notes.md — LM Studio Bridge project digest

**Kind:** compact always-on project rule. Load `skill:lmstudio-bridge` before changing
node behavior, transport, configs, model lifecycle or frontend integration. Native API
protocol details are in `rule:LMSTUDIO-API` and `skill:lmstudio-api`.

## Current architecture

- The extension registers eight V3 nodes. `core/client.py` owns HTTP and caches;
  `core/models.py` owns model selection/loading; `nodes/` owns schemas and orchestration.
- `LMS_LOAD_CONFIG`, `LMS_INFERENCE_CONFIG` and `LMS_RESPONSE` are typed dataflow objects.
  Configs cross node boundaries as dictionaries matching their dataclass fields.
- Bridge uses non-streaming `/api/v1/chat`. SSE helpers exist but are not active; do not
  describe their progress behavior as live.
- Bridge's `load_config` is a passthrough. The Load Model node applies explicit load
  parameters.
- Minimize model-list requests by passing `models_list` through the call chain. Fresh-state
  polling/retries and unload lifecycle snapshots must not reuse the 60-second response cache.
- `store` is a user boolean defaulting to `False`. `previous_response` is an LMS_RESPONSE
  dictionary, and only a `resp_...` id is sent as `previous_response_id`.

## Safety and user experience

- Only localhost and private IP node hosts are allowed. Every network node validates before
  transport; `core/client.build_base_url` handles IPv6 brackets. Model keys may include
  letters, digits, `_`, `-`, `.`, `@` and `/`.
- Unload keep-model behavior requires a full Load Config shape; arbitrary dictionaries with
  `model_key` are passthrough data. A missing saved selector key is preserved and reported.
- Send bearer tokens when configured, but never print tokens or image data URLs. Empty
  widget tokens may use server-side `LMSTUDIO_API_TOKEN`; `LMSTUDIO_SCHEME=https` enables
  TLS through the shared URL builder. Refuse all HTTP redirects and preserve response limits.
- Critical errors use English messages and `ui.PreviewText`; capability-query failures are
  non-critical. Every return path must match the node's declared output count.
- The PromptServer model-fetch route accepts only an `application/json` object and applies
  the same host policy as execution nodes. Malformed and non-object bodies are client errors.
- Process every image as an optimized PNG data URL, resizing the longest side and removing
  fully opaque alpha. Reject known non-vision models when images are present.
- Model Selector output connects directly to `model_key` on either config producer; both
  inputs use `force_input=True`. Empty-catalog refreshes preserve a saved key and report it.
- Bridge leaves absent reasoning/message content as empty strings and preserves both configs
  on bypass/error outputs. Unload defaults to no artificial delay (`delay_seconds=0`).
- Update rules and skills in the same change as behavior. Keep `.gigacode/` and `.agents/`
  versioned; local IDE state stays untracked.

## Known gaps during the current cleanup

The detailed list is in `skill:lmstudio-bridge` §10. Do not treat known gaps as intended
behavior or claim them fixed until code and checks confirm the change.

The complete node inventory, caching, loading, payload, image, error, security, logging and
maintenance contracts are in `.gigacode/skills/lmstudio-bridge/SKILL.md`.
