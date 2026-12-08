---
apply: off
mode: all
---

# ComfyUI_JS_Widgets.md — widget digest

**Kind:** compact routing rule. Load `skill:comfyui-widgets` before creating or changing
node widgets, DOM components or Python synchronization.

- Use Python-declared canvas widgets for standard inputs and `node.addDOMWidget()` for
  complex HTML. Do not choose a DOM widget merely to restyle a standard combo.
- Creation hooks can run before saved widget values are restored. Use `loadedGraphNode` or
  the appropriate post-configuration hook for refreshes that must see workflow state; do not
  fix this race with arbitrary timers.
- Prefer extension-level `nodeCreated(node)` for per-node DOM and canvas initialization.
  `onCreated` is not a LiteGraph callback. Treat `onNodeCreated` prototype wrapping as a
  legacy compatibility pattern, not the default or the only initialization mechanism.
- Keep the Python widget (`model_key` in this project) as the serialized source of truth.
  Synchronize custom DOM selection back to it and preserve workflow load/save behavior.
- Widget values are store-backed. Use public widget methods, guard `node.widgets` reads,
  remove widgets with `node.removeWidget()` and never call Pinia stores from extensions.
- Rebuild combo options by full replacement without accumulating stale entries. Do not
  present null-byte value toggling or private `GET_CONFIG` symbol discovery as stable API;
  the existing selector workaround requires a live compatibility check in the code phase.
- Persist extension data in `node.properties` or `graph.extra`, not ad hoc serialized
  top-level fields. Use `getValue` / `setValue` for DOM-widget values where required.
- Use `textContent` for model data and set an appropriate widget height/layout. Verify
  actual rendered bounds rather than assuming every frontend renderer grows `node.size`.
- Reusable components must have a defined create/render lifecycle and release global event
  listeners when their owning node is removed.
- Check widget behavior after creation, workflow reload, global frontend refresh and
  subgraph navigation against the installed frontend version.

Full signatures, initialization patterns, synchronization, migration links, examples and
cleanup checklists are in `.gigacode/skills/comfyui-widgets/SKILL.md`.
