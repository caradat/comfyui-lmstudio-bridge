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
  polling/retries must not reuse the 60-second response cache.
- `store` is a user boolean defaulting to `False`. `previous_response` is an LMS_RESPONSE
  dictionary, and only a `resp_...` id is sent as `previous_response_id`.

## Safety and user experience

- Only localhost and private IP node hosts are allowed. Model keys may include letters,
  digits, `_`, `-`, `.`, `@` and `/`.
- Send bearer tokens when configured, but never print tokens or full base64 image bodies.
- Critical errors use English messages and `ui.PreviewText`; capability-query failures are
  non-critical. Every return path must match the node's declared output count.
- Process every image as an optimized PNG data URL, resizing the longest side and removing
  fully opaque alpha. Reject known non-vision models when images are present.
- Update rules and skills in the same change as behavior. Keep `.gigacode/` and `.agents/`
  versioned; local IDE state stays untracked.

## Known gaps during the current cleanup

The detailed list is in `skill:lmstudio-bridge` §10. Do not treat known gaps as intended
behavior or claim them fixed until code and checks confirm the change.

The complete node inventory, caching, loading, payload, image, error, security, logging and
maintenance contracts are in `.gigacode/skills/lmstudio-bridge/SKILL.md`.
