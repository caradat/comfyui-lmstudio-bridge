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
  correct module-relative URL). Served resource URLs do not include the `WEB_DIRECTORY`
  name; hardcoded `/extensions/comfyui-lmstudio-bridge/web/...` paths are invalid.
- Use official extension hooks and modern APIs. Do not add deprecated prototype
  monkey-patching for menus or core application methods.
- Keep extension names unique and avoid global namespace pollution.
- Remove document/window listeners and other resources when nodes or graphs are removed;
  prefer an `AbortController` where appropriate.
- Traverse nested subgraphs deliberately and check optional frontend APIs before use.
- Never inject unsanitized model data with `innerHTML`; use `textContent` for model/server
  strings and never expose API tokens in logs or DOM output.

The full lifecycle, APIs, communication patterns and diagnostics are in
`.gigacode/skills/comfyui-js/SKILL.md`.
