---
apply: off
mode: all
---

# ComfyUI_JS_Widgets.md — widget digest

**Kind:** compact routing rule. Load `skill:comfyui-widgets` before creating or changing
node widgets, DOM components or Python synchronization.

- Use Python-declared canvas widgets for standard inputs and `node.addDOMWidget()` for
  complex HTML. Do not choose a DOM widget merely to restyle a standard combo.
- Follow the actual lifecycle for the chosen pattern: extension `nodeCreated(node)` or the
  established `beforeRegisterNodeDef` wrapper; nonexistent `onCreated` hooks are not valid.
- Keep the Python widget (`model_key` in this project) as the serialized source of truth.
  Synchronize custom DOM selection back to it and preserve workflow load/save behavior.
- Use `textContent` for model data and rebuild combo options without accumulating stale
  entries.
- Reusable components must have a defined create/render lifecycle and release global event
  listeners when their owning node is removed.
- Check widget behavior after creation, workflow reload and global frontend refresh.

Full signatures, initialization patterns, synchronization, examples and cleanup checklists
are in `.gigacode/skills/comfyui-widgets/SKILL.md`.
