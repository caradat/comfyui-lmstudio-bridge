---
apply: off
mode: all
---

# ComfyUI_JS_Base.md — JavaScript infrastructure digest

**Kind:** compact routing rule. Load `skill:comfyui-js` before changing frontend
registration, lifecycle, menus, communication, CSS loading or cleanup.

- Export `WEB_DIRECTORY = "./web"` from the Python package. JavaScript files are served
  from that directory; the directory name itself is not included in `/extensions/...`
  resource URLs.
- Load CSS explicitly with `new URL("./file.css", import.meta.url).href` (or an equivalent
  correct module-relative URL). Hardcoded `/extensions/comfyui-lmstudio-bridge/web/...`
  paths are invalid.
- Use official extension hooks and modern APIs. Prefer `nodeCreated` and other extension
  hooks over prototype monkey-patching; keep legacy wrappers only when a verified gap
  requires them and preserve the previous callback.
- Keep extension names unique and avoid global namespace pollution.
- Current frontend IDs are strings at LiteGraph boundaries. Do not compare `node.id`,
  `LLink.origin_id` or `LLink.target_id` numerically.
- Do not read deprecated `input.link` / `output.links` state. Use callback arguments and
  node methods such as `getInputLink`, `isInputConnected` and `getOutputNodes`.
- Widget and graph state is store-backed. Use `addWidget` / `addCustomWidget` /
  `addDOMWidget` / `removeWidget`; guard `node.widgets` reads and do not access Pinia
  stores directly. Persist custom data in `node.properties` or `graph.extra`.
- PrimeVue has been removed from the host frontend. Use design-system theme variables and
  Lucide icon classes for new code; do not add new `pi pi-*` icons.
- Remove document/window/API listeners and other resources when their owner is removed;
  prefer `AbortController` or `graph.events` where appropriate.
- Traverse nested subgraphs deliberately and check optional frontend APIs before use.
- Never inject unsanitized model data with `innerHTML`; use `textContent` for model/server
  strings and never expose API tokens in logs or DOM output.

The full lifecycle, APIs, communication patterns, migrations and diagnostics are in
`.gigacode/skills/comfyui-js/SKILL.md`.
