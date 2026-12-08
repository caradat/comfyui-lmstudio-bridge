---
name: comfyui-widgets
description: "ComfyUI custom node widgets: DOM and canvas widgets, initialization lifecycle, addDOMWidget, Python synchronization, backend communication, reusable components and cleanup."
type: prompt
whenToUse: When changing web/model_selector.js, web/widgets/**, addDOMWidget, widget callbacks, combo synchronization, node UI controls or widget cleanup.
---

# comfyui-widgets — Custom UI Elements Inside ComfyUI Nodes

> **Companion document:** For base infrastructure (extension registration, lifecycle hooks,
> server communication, deprecated patterns), see **ComfyUI_JS_Base.md**.
> This document focuses exclusively on **creating, managing, and synchronising UI widgets**
> inside nodes.

> **Current baseline:** Reconciled with current official widget, serialization, connection
> and canvas-pointer migrations on 2026-12-07. The installed frontend is 1.61.15; live UI
> verification is still required for project-specific workarounds.

- Widget system migration: https://docs.comfy.org/custom-nodes/js/widgets-migration
- Serialization migration: https://docs.comfy.org/custom-nodes/js/serialization-callbacks-migration
- Connection callback migration: https://docs.comfy.org/custom-nodes/js/connection-callbacks-migration
- Canvas Pointer API: https://docs.comfy.org/custom-nodes/js/canvas-pointer-api
- Node geometry migration: https://docs.comfy.org/custom-nodes/js/node-geometry-migration
- Extension hooks: https://docs.comfy.org/custom-nodes/js/javascript_hooks
- Annotated examples: https://docs.comfy.org/custom-nodes/js/javascript_examples

---

## 1. Widget Types Overview

ComfyUI supports two fundamental widget families. Choosing the right one is the
first architectural decision.

| Family | Rendering | Use case | Created via |
|---|---|---|---|
| **Canvas widgets** | Drawn by LiteGraph on `<canvas>` | Standard inputs: combo, string, number, slider, toggle, button | `node.addWidget()` / declared in Python `INPUT_TYPES` / `define_schema` |
| **DOM widgets** | HTML elements positioned over the canvas | Complex UI: custom selectors, info panels, multi-element controls | `node.addDOMWidget()` |
| **Custom canvas widgets** | Drawn by LiteGraph, but with custom draw logic | Buttons, multi-button rows, custom controls | `node.addCustomWidget()` with `app.widgets.*` helpers |

**Decision rule:**
- If you need a standard input (dropdown, text, number) → use **canvas widgets** declared in Python.
- If you need buttons → use **`app.widgets.MULTI_BUTTON`** or **`app.widgets.BUTTON`** (canvas custom widgets).
- If you need complex HTML (info panels, styled selectors, multi-row layouts) → use **`addDOMWidget`**.

---

## 2. Widget Initialisation Patterns

### ⚠️ Critical: `onCreated` vs `onNodeCreated` vs `nodeCreated`

These three names refer to **different things**. Confusing them is the #1 cause
of widgets not appearing.

| Name | What it is | Called by | Works? |
|---|---|---|---|
| `nodeType.prototype.onCreated` | Does **NOT exist** in LiteGraph | Nothing | ❌ Never fires |
| `nodeType.prototype.nodeCreated` | ComfyUI extension hook name, **NOT** a prototype method | Nothing | ❌ Never fires |
| `nodeType.prototype.onNodeCreated` | **LiteGraph callback** on node prototype | LiteGraph when a node is added to graph | ✅ Works |
| Extension-level `nodeCreated(node)` | ComfyUI extension hook in `app.registerExtension` | ComfyUI after node creation | ✅ Works |

### 2.1 Extension-level `nodeCreated(node)` — recommended for DOM widgets

```javascript
import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "publisher.my_extension",

    async nodeCreated(node) {
        // Filter: check both comfyClass and type for compatibility
        if (node.comfyClass !== "MyNodeClass" && node.type !== "my.custom.MyNode") return;

        // Guard against double-init
        if (node.__myExtInit) return;
        node.__myExtInit = true;

        // Build and register DOM widget
        const container = document.createElement("div");
        container.textContent = "Hello";
        node.addDOMWidget("myWidget", "custom", container, { minHeight: 40 });
    },
});
```

**When to use:** DOM widgets, simple per-node initialisation.

### 2.2 Canvas widgets and callback wiring — still use `nodeCreated`

The extension hook receives the live node, so `this` binding is not a reason to patch a
prototype. Standard canvas widgets, custom widgets and callbacks can be initialized in the
same per-instance hook:

```javascript
app.registerExtension({
    name: "publisher.my_extension",

    async nodeCreated(node) {
        if (node.comfyClass !== "MyNodeClass" && node.type !== "my.custom.MyNode") return;
        const widget = node.widgets?.find(w => w.name === "my_combo");
        if (widget) {
            widget.callback = (value) => console.log("Selected:", value);
        }
    },
});
```

Use `node.addWidget()` / `node.addCustomWidget()` rather than pushing unregistered objects.
Widget names must be unique and stable; the frontend may suffix duplicate names.

### 2.3 Legacy `onNodeCreated` wrappers

`nodeType.prototype.onNodeCreated` is a LiteGraph callback, unlike nonexistent `onCreated`.
Prototype wrapping remains a legacy compatibility pattern, but ComfyUI deprecates prototype
hijacking where extension hooks cover the use case. Retain it only after confirming a real
initialization gap, preserve the previous callback and document why `nodeCreated` is not
sufficient. Do not describe it as the only way to obtain the node instance.

### 2.4 Choosing the right pattern

| Scenario | Pattern |
|---|---|
| Add a DOM widget (HTML) to a node | Extension-level `nodeCreated` |
| Add canvas buttons or custom canvas widgets | Extension-level `nodeCreated` plus `addCustomWidget` |
| Wire `.callback` on existing Python-declared widgets | Extension-level `nodeCreated` |
| Override per-node behavior | Prefer instance methods in `nodeCreated`; avoid global prototype changes |
| A verified construction-time gap | Legacy `onNodeCreated` wrapper with prior-callback preservation |

### 2.5 Refresh after saved workflow state is restored

A creation-time fetch can finish before saved `widgets_values` have been applied. Store a
refresh function on the node, then invoke it from `loadedGraphNode` so the post-configuration
request sees the restored selection and cancels the creation-time request:

```javascript
app.registerExtension({
    name: "publisher.my_extension",

    loadedGraphNode(node) {
        if (node.type === "my.custom.MyNode") {
            node._refreshRemoteOptions?.();
        }
    },
});
```

The refresh implementation should use `AbortController` and a generation counter, ignore
stale success/error responses, preserve a missing saved key and close single-select popups
after explicit selection. Do not substitute arbitrary timers for the lifecycle hook.
Full browser scenarios are in `skill:comfyui-verification` §8.

---

## 3. DOM Widgets — `node.addDOMWidget()`

### 3.1 Full signature

```javascript
const widget = node.addDOMWidget(name, type, element, options);
```

| Parameter | Type | Description |
|---|---|---|
| `name` | string | Unique widget name within the node. Used for serialisation lookup. |
| `type` | string | Widget type string. Use `"custom"` or a descriptive name. |
| `element` | HTMLElement | The root DOM element to embed. |
| `options` | object | See table below. |

### 3.2 Options

```javascript
{
    minHeight: 40,          // Layout hint; choose for the widget content and renderer
    maxHeight: Infinity,    // Maximum height before scrolling
    getValue: () => value,  // Called on serialisation (workflow save)
    setValue: (v) => {},    // Called on deserialisation (workflow load)
    onRemove: () => {},     // Cleanup when node is deleted
    hideOnZoom: true,       // Hide widget when canvas zoom is below threshold
    selectOn: ["focus"],    // Events that trigger node selection
}
```

### 3.3 Critical rules

1. **Set an appropriate layout height.** `minHeight` is a useful layout hint, but visibility also depends on content, renderer and node sizing; verify the real widget rather than assuming one option is sufficient.
2. **Never add the element to `document.body`, `node.canvas`, or `app.canvas.canvas` manually.** `addDOMWidget` handles positioning.
3. **Call inside `nodeCreated` hook**, not in `beforeRegisterNodeDef`.
4. **After dynamic content changes**, resize the node:
   ```javascript
   node.setSize(node.computeSize());
   ```
5. **`container.style.width`** — set to `"100%"` if the widget should span the full node width.
6. **If your DOM widget uses CSS classes** (`container.className = "..."`), the stylesheet **MUST** be loaded explicitly — ComfyUI does not auto-load `.css` files. Use dynamic `<link>` (recommended), ES import (Vite only), or inline `<style>`. See "Loading CSS Files" in `ComfyUI_JS_Base.md`.

### 3.4 Example: combo + button + info panel

```javascript
async function initMyWidget(node) {
    const container = document.createElement("div");
    container.className = "my-widget-container";
    container.style.width = "100%";

    // Row: combo + button
    const row = document.createElement("div");
    row.style.display = "flex";
    row.style.gap = "6px";

    const combo = document.createElement("select");
    combo.style.flex = "1";

    const btn = document.createElement("button");
    btn.textContent = "🔄";
    btn.title = "Refresh";

    row.appendChild(combo);
    row.appendChild(btn);
    container.appendChild(row);

    // Info panel
    const infoDiv = document.createElement("div");
    infoDiv.style.display = "none";
    infoDiv.style.whiteSpace = "pre-wrap";
    container.appendChild(infoDiv);

    // Status line
    const statusDiv = document.createElement("div");
    container.appendChild(statusDiv);

    // Register with an explicit layout height for this content
    const widget = node.addDOMWidget("my_widget", "custom", container, {
        minHeight: 80,
        getValue: () => widget._value || "",
        setValue: (v) => { widget._value = v; },
    });
    widget._value = "";
    widget._data = [];

    // Events
    btn.addEventListener("click", () => refreshData(node, widget, combo, statusDiv));
    combo.addEventListener("change", () => {
        const idx = combo.selectedIndex;
        const item = widget._data[idx];
        if (item) {
            widget._value = item.key;
            infoDiv.textContent = formatInfo(item);
            infoDiv.style.display = "block";
            // Sync with Python widget
            syncPythonWidget(node, "model_key", item.key);
            // Resize node to fit info panel
            node.setSize(node.computeSize());
        }
    });

    // Initial load
    await refreshData(node, widget, combo, statusDiv);
}

function syncPythonWidget(node, widgetName, value) {
    const w = node.widgets?.find(w => w.name === widgetName);
    if (!w) return;
    // For io.Combo.Input: value must exist in options.values
    if (value) {
        w.options.values = [...new Set([...(w.options?.values ?? []), value])];
    }
    w.value = value;
    node.setDirtyCanvas(true, true);
}
```

---

## 4. Canvas Widgets — `node.addWidget()`

### 4.1 Built-in widget types

```javascript
// Combo (dropdown)
node.addWidget("combo", "name", "option1", callback, {
    values: ["option1", "option2", "option3"]
});

// String (text input)
node.addWidget("string", "name", "", callback, {
    multiline: false,   // true for textarea
    placeholder: "Enter text..."
});

// Number
node.addWidget("number", "name", 0, callback, {
    min: 0, max: 100, step: 1, precision: 0
});

// Slider
node.addWidget("slider", "name", 0.5, callback, {
    min: 0, max: 1, step: 0.01
});

// Toggle (boolean)
node.addWidget("toggle", "name", false, callback, {
    on: "Yes", off: "No"
});

// Button
node.addWidget("button", "name", null, callback, {});
```

### 4.2 Widget callbacks

Every canvas widget supports a `.callback` property that fires on value change:

```javascript
const combo = this.widgets?.find(w => w.name === "my_combo");
if (combo) {
    combo.callback = (value) => {
        // `value` is the new selected value
        // `this` is NOT the node — use closure or arrow function
        console.log("Selected:", value);
    };
}
```

### 4.3 Updating combo options dynamically

```javascript
const combo = this.widgets?.find(w => w.name === "my_combo");
if (combo) {
    combo.options.values = ["new1", "new2", "new3"];
    // Reset value if current is no longer valid
    if (!combo.options.values.includes(combo.value)) {
        combo.value = combo.options.values[0] || "";
    }
    this.setDirtyCanvas(true, true);
}
```

### 4.4 Pointer input for custom canvas widgets

Use `widget.onPointerDown` and the current Canvas Pointer API for clicks, double-clicks and
drags. Return `true` when the widget handles the press, assign only the needed pointer
callbacks and remove a legacy `widget.mouse` handler when migrating. Do not reimplement
click/double-click timing manually.

Reference: https://docs.comfy.org/custom-nodes/js/canvas-pointer-api

---

## 5. Buttons

### 5.1 `app.widgets.MULTI_BUTTON` — optional version-checked helper

This frontend helper may be available in some versions. It is not a reason to patch a
prototype: call it from `nodeCreated` when present, retain the returned widget and use
`node.addCustomWidget(row)`. Guard the API and provide a standard button/DOM fallback when
the feature matters.

```javascript
// Inside extension-level nodeCreated(node)
if (typeof app.widgets?.MULTI_BUTTON === "function") {
    const row = app.widgets.MULTI_BUTTON(node, "my_actions", {
        options: {
            buttons: [
                { label: "Refresh", callback: () => refreshModels(node) },
                { label: "Delete", confirm: "Are you sure?", callback: () => deleteItems(node) },
            ],
            height: 28,
            gap: 10,
            pad: 16,
            alternate: false,
        },
    }, app);

    node.addCustomWidget(row);
    node._actionRow = row;
    node._updateButtons = () => {
        node._actionRow.setDisabled(0, !canRefresh(node));
        node._actionRow.setDisabled(1, !canDelete(node));
        node._actionRow.update();
    };
    node._updateButtons();
}
```

### 5.2 `app.widgets.BUTTON` — single button

Apply the same version guard and `nodeCreated` lifecycle:

```javascript
if (typeof app.widgets?.BUTTON === "function") {
    const btn = app.widgets.BUTTON(node, "refresh_btn", {
        label: "Refresh Models",
        callback: () => refreshModels(node),
    }, app);
    node.addCustomWidget(btn);
}
```

### 5.3 DOM button via `addDOMWidget`

Use when you need HTML styling or the button is part of a larger DOM widget:

```javascript
const btn = document.createElement("button");
btn.textContent = "🔄";
btn.title = "Refresh model list";
btn.addEventListener("click", async () => {
    btn.textContent = "⏳";
    btn.style.pointerEvents = "none";
    try {
        await fetchData();
    } finally {
        btn.textContent = "🔄";
        btn.style.pointerEvents = "";
    }
});
```

---

## 6. JS ↔ Python Widget Synchronisation

### 6.1 Updating `options.values` from JS

When the Python node declares `io.Combo.Input(id="model_key", options=[""], ...)`,
the frontend creates a combo widget with `options.values = [""]`. To populate
it dynamically from JS:

```javascript
const w = node.widgets?.find(w => w.name === "model_key");
if (w && w.options) {
    // FULL REPLACEMENT — not push, to avoid accumulation of stale entries
    w.options.values = ["", ...newModelKeys];
    node.setDirtyCanvas(true, true);
}
```

> ⚠️ **Always use full replacement** (`w.options.values = [...]`), never
> incremental `push()`. Push accumulates stale entries when models are removed.

### 6.2 Store-backed values and combo updates

Widget values are store-backed, but `widget.value` remains the supported extension surface.
Do not import or call `useWidgetValueStore()` from extension code.

After a full `options.values` replacement, set a valid selection when necessary and request
a canvas redraw:

```javascript
combo.options.values = newValues;
if (!newValues.includes(combo.value)) {
    combo.value = newValues[0] ?? "";
}
node.setDirtyCanvas(true, true);
```

`widget.setValue(value, { node, canvas })` is the path used by frontend-driven edits. If an
extension overrides it, accept options shaped `{ node, e?, canvas? }`; pointer event and
canvas may be absent. Number widgets can clamp/convert the accepted value, and callbacks
receive that accepted value.

There is no official universal requirement to toggle a string through a null-byte sentinel.
The existing model selector uses that workaround for an older Vue reactivity path. Treat it
as project-specific legacy behavior and do not copy it into new code. Existing selector
selection and Python-widget synchronization were exercised successfully on frontend 1.61.15
on 2026-12-07; that verifies this workflow, not a general stable sentinel API.

### 6.3 Serialisation

- **Canvas widgets** are serialised automatically via `node.widgets_values`.
- **DOM widgets** need explicit `getValue`/`setValue` in `addDOMWidget` options when their
  own value must round-trip through workflow JSON.
- Persist other per-node extension data in `node.properties` and per-graph data in
  `graph.extra`. Runtime caches such as `node._data` are not persistence contracts.
- `onSerialize` / `onConfigure` retain their signatures, but store-backed nodes require
  care: follow the official serialization migration instead of mutating arbitrary
  top-level serialized fields.

### 6.4 Primitive Node Support (advanced)

Primitive-node combo configuration is frontend-version-specific. Do not discover private
`GET_CONFIG` symbols by enumerating object properties and do not depend on internal widget
or topology stores. Use supported widget configuration APIs where they cover the task;
otherwise inspect the installed frontend source and record a narrowly scoped compatibility
contract before implementing the integration.

For connection state, use `node.findInputSlot()`, `node.getInputLink()` and graph/node
lookup methods rather than deprecated `input.link` reads. Treat link and node IDs as strings
at frontend boundaries.

---

## 7. Backend Communication for Widgets

### 7.1 Client → Server: fetching data for widgets

```javascript
// Option A: raw fetch (full control)
const response = await fetch("/api/mynode/get_data", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ host: "localhost", port: 1234 }),
});
if (!response.ok) {
    const err = await response.json().catch(() => null);
    throw new Error(err?.error || `HTTP ${response.status}`);
}
const data = await response.json();

// Option B: app.api.fetchApi (includes base path automatically)
import { api } from "../../scripts/api.js";
const response = await api.fetchApi("/mynode/get_data", {
    method: "POST",
    body: JSON.stringify({ host: "localhost", port: 1234 }),
});
const data = await response.json();
```

> **Note:** `fetchApi` paths are relative to the ComfyUI base URL and do NOT
> include `/api` prefix. Raw `fetch` paths must include the full path.

### 7.2 Server → Client: push updates to widgets

Python side:
```python
from server import PromptServer
PromptServer.instance.send_sync("mynode.update_data", {
    "items": [...],
    "node_id": node_id,
})
```

JS side, registered from `nodeCreated(node)` or another owner lifecycle:
```javascript
import { api } from "../../scripts/api.js";

node.handleDataUpdate = (event) => {
    node._data = event.detail;
    // Update widgets...
};
api.addEventListener("mynode.update_data", node.handleDataUpdate);

const origOnRemoved = node.onRemoved;
node.onRemoved = function () {
    api.removeEventListener("mynode.update_data", node.handleDataUpdate);
    origOnRemoved?.apply(this, arguments);
};
```

---

## 8. Dynamic Updates

### 8.1 Repopulating combos after data change

```javascript
function repopulateCombo(node, widgetName, newValues) {
    const combo = node.widgets?.find(w => w.name === widgetName);
    if (!combo) return;

    combo.options.values = newValues;

    // Preserve selection if still valid, otherwise reset
    if (!newValues.includes(combo.value)) {
        combo.value = newValues[0] || "";
    }

    node.setDirtyCanvas(true, true);
}
```

### 8.2 Resizing the node after content changes

`node.setSize()` and `node.computeSize()` remain public APIs. With the Vue renderer,
`node.size` is the requested size rather than measured content bounds; use `getBounding()`
or `boundingRect` when actual rendered geometry matters.

```javascript
// After showing/hiding info panels or changing widget content:
node.setSize(node.computeSize());
// Or with minimum size:
const size = node.computeSize();
node.setSize([Math.max(size[0], 250), Math.max(size[1], 200)]);
```

### 8.3 Surviving global node-definition refresh

Node-definition refresh can restore Python-declared combo options. Reapply live options
through a refresh hook supported by the installed frontend and verify the actual path in
the UI. The following illustrates the project pattern, not a universal cross-version
contract:

```javascript
app.registerExtension({
    name: "publisher.my_extension",

    // Called by ComfyUI after global node definition reload
    refreshComboInNodes() {
        for (const node of app.graph?.nodes ?? []) {
            if (node.comfyClass === "MyNodeClass") {
                node._repopulateCombos?.();
            }
        }
    },
});
```

Store the last-known data as a runtime cache on the node instance (`node._data`) so
`_repopulateCombos?.()` can rebuild options without a server round-trip. If that data must
survive workflow serialization, store it in `node.properties` instead.

---

## 9. Resource Cleanup

**Always** clean up event listeners when their owner is removed. For shared node lifecycle
observation, prefer `graph.events` (`node:before-removed`, `node:removed`) over replacing a
single-slot handler. When using per-node `onRemoved`, preserve the previous callback.

```javascript
// Pattern A: manual cleanup in onRemoved (for api.addEventListener)
const origOnRemoved = this.onRemoved;
this.onRemoved = function () {
    api.removeEventListener("my-event", this.handleMyEvent);
    origOnRemoved?.call(this);
};

// Pattern B: AbortController (for DOM events and subgraph events)
const controller = new AbortController();
const { signal } = controller;

element.addEventListener("click", handler, { signal });

const origOnRemoved = this.onRemoved;
this.onRemoved = function () {
    controller.abort();
    origOnRemoved?.apply(this, arguments);
};
```

> DOM event listeners on elements inside `addDOMWidget` are garbage-collected
> when the node is destroyed. Cleanup is only needed for **global** listeners
> (`api.addEventListener`, `document.addEventListener`, `window.addEventListener`).

---

## 10. Debugging & Diagnostics

| Symptom | Cause | Fix |
|---|---|---|
| DOM widget not visible | Content, height or node geometry does not reserve usable space | Inspect the DOM and rendered bounds; set suitable layout options and node size |
| Widget init code never runs | Filtering by wrong property (`node.type` vs `nodeData.name`) | For V3 nodes: check `nodeData.name` in `beforeRegisterNodeDef`; check `node.comfyClass` or `node.type` in `nodeCreated` |
| Widget init runs twice | No double-init guard | Add `if (node.__myExtInit) return; node.__myExtInit = true;` |
| Combo resets after global Refresh (R) | `reloadNodeDefs` resets options to Python stub | Reapply live options through a verified refresh hook |
| `addDOMWidget` throws | Called on a node that doesn't support it | Check `typeof node.addDOMWidget === "function"` |
| Node too small for widget content | Node size not updated after dynamic content | Call `node.setSize(node.computeSize())` |
| Styles not applied to DOM widget | CSS file not loaded — ComfyUI does not auto-load `.css` | Load CSS explicitly via dynamic `<link>`, ES import, or inline `<style>`. See "Loading CSS Files" in `ComfyUI_JS_Base.md`. |

**Console debugging checklist:**
```javascript
// Check if extension is loaded
console.log(app.extensions.map(e => e.name));

// Check if node type is registered
console.log(LiteGraph.registered_node_types);

// Inspect node widgets
console.log(node.widgets?.map(w => ({ name: w.name, type: w.type, value: w.value })));

// Check widget options
const combo = node.widgets?.find(w => w.name === "model_key");
console.log(combo?.options?.values);
```

---

## 10.5 Using Reusable Component Classes

When refactoring or building widgets, you may extract common UI patterns into reusable component classes (e.g., `LMDropdown`, `AutoComplete`, `MultiButtonGroup`). These classes encapsulate their own DOM lifecycle.

**⚠️ Critical pattern to read before use:**

Many reusable component classes follow a **"create → render"** two-step lifecycle:

```javascript
// 1. Instantiate with options — does NOT create DOM yet
const dropdown = new LMDropdown({
    inputPlaceholder: "Select…",
    onSelected: (item) => { ... },
});

// 2. create() builds the internal DOM structure and returns the root element
const container = dropdown.create();

// 3. Attach the container to your widget's DOM tree
parent.appendChild(container);
```

**❌ Common mistake (agent hallucination):**
Calling only `render()` without `create()`, which results in:
```javascript
dropdown.render(parent);
// ❌ TypeError: Failed to execute 'appendChild' on 'Node': parameter 1 is not of type 'Node'.
// Because this._container is still null.
```

**Rule:** Before using any external component class, read its source to verify:
- Does it create DOM in the constructor, or via a separate `create()` / `build()` method?
- Does `render()` expect the DOM to already exist, or does it call `create()` internally?
- What is the correct invocation order?

**Variable declaration order:**
When building DOM trees, ensure variables are declared **before** they are referenced. `const` and `let` are TDZ-scoped — using them before their declaration line causes `ReferenceError: Cannot access 'X' before initialization`.

```javascript
// ❌ WRONG — btn referenced before declaration
row.appendChild(btn);           // ReferenceError!
const btn = document.createElement("button");

// ✅ CORRECT — declare first, use later
const btn = document.createElement("button");
row.appendChild(btn);
```

## 11. Complete Examples

### 11.1 Simple: node with a Refresh button (canvas)

Python (`define_schema`):
```python
io.Combo.Input(
    id="model_key",
    options=[""],
    default="",
    display_name="Model",
),
```

JavaScript, using the per-instance hook and a guarded optional button helper:

```javascript
import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "caradat.model_selector",

    async nodeCreated(node) {
        if (node.type !== "caradat.LMStudioModelSelector") return;
        if (node.__selectorInit) return;
        node.__selectorInit = true;

        if (typeof app.widgets?.MULTI_BUTTON !== "function") return;
        const row = app.widgets.MULTI_BUTTON(node, "selector_actions", {
            options: {
                buttons: [{
                    label: "Refresh Models",
                    callback: () => refreshModels(node),
                }],
                height: 28,
                gap: 10,
                pad: 16,
            },
        }, app);
        node.addCustomWidget(row);
    },
});

async function refreshModels(node) {
    const host = node.widgets?.find(w => w.name === "host")?.value || "localhost";
    const port = node.widgets?.find(w => w.name === "port")?.value || 1234;
    const response = await fetch("/api/lmstudio/fetch_models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ host, port }),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    if (data.error) throw new Error(data.error);

    const combo = node.widgets?.find(w => w.name === "model_key");
    if (!combo) return;
    combo.options.values = (data.models || []).map(model => model.key);
    if (!combo.options.values.includes(combo.value)) {
        combo.value = combo.options.values[0] || "";
    }
    node.setDirtyCanvas(true, true);
}
```

### 11.2 Medium: combo + info panel (DOM widget)

```javascript
import { app } from "../../scripts/app.js";

const link = document.createElement("link");
link.rel = "stylesheet";
link.href = new URL("./model_selector.css", import.meta.url).href;
document.head.appendChild(link);

app.registerExtension({
    name: "caradat.model_selector_dom",

    async nodeCreated(node) {
        if (node.comfyClass !== "LMStudioModelSelectorNode"
            && node.type !== "caradat.LMStudioModelSelector") return;
        if (node.__msInit) return;
        node.__msInit = true;
        if (typeof node.addDOMWidget !== "function") return;

        await initSelectorWidget(node);
    },
});

async function initSelectorWidget(node) {
    const container = document.createElement("div");
    container.style.width = "100%";

    const row = document.createElement("div");
    row.style.cssText = "display:flex;gap:6px;align-items:center;";

    const combo = document.createElement("select");
    combo.style.flex = "1";

    const btn = document.createElement("button");
    btn.textContent = "🔄";

    row.append(combo, btn);
    container.appendChild(row);

    const info = document.createElement("div");
    info.style.cssText = "display:none;white-space:pre-wrap;font-size:11px;";
    container.appendChild(info);

    const status = document.createElement("div");
    status.style.cssText = "font-size:11px;color:#888;";
    container.appendChild(status);

    const widget = node.addDOMWidget("model_selector", "custom", container, {
        minHeight: 60,
        getValue: () => widget._value || "",
        setValue: (v) => { widget._value = v; },
    });
    widget._value = "";
    widget._models = [];

    btn.addEventListener("click", () => populate(node, widget, combo, info, status));
    combo.addEventListener("change", () => {
        const m = widget._models[combo.selectedIndex];
        if (m) {
            widget._value = m.key;
            info.textContent = Object.entries(m)
                .filter(([k]) => k !== "formatted_option")
                .map(([k, v]) => `${k}: ${v}`)
                .join("\n");
            info.style.display = "block";
            syncKey(node, m.key);
            node.setSize(node.computeSize());
        }
    });

    await populate(node, widget, combo, info, status);
}

async function populate(node, widget, combo, info, status) {
    const host = node.widgets?.find(w => w.name === "host")?.value || "localhost";
    const port = node.widgets?.find(w => w.name === "port")?.value || 1234;
    status.textContent = "Loading…";
    try {
        const resp = await fetch("/api/lmstudio/fetch_models", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ host, port }),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();
        if (data.error) throw new Error(data.error);
        const models = data.models || [];
        widget._models = models;
        combo.innerHTML = "";
        for (const m of models) {
            const opt = document.createElement("option");
            opt.value = m.formatted_option;
            opt.textContent = m.formatted_option;
            combo.appendChild(opt);
        }
        status.textContent = `${models.length} model(s) loaded`;
        if (models.length > 0) {
            combo.selectedIndex = 0;
            combo.dispatchEvent(new Event("change"));
        }
        // Sync Python combo options
        const pyCombo = node.widgets?.find(w => w.name === "model_key");
        if (pyCombo?.options) {
            pyCombo.options.values = models.map(m => m.key);
        }
    } catch (err) {
        status.textContent = `❌ ${err.message}`;
        status.style.color = "#ff6b6b";
    }
}

function syncKey(node, key) {
    const w = node.widgets?.find(w => w.name === "model_key");
    if (!w) return;
    w.options.values = [...new Set([...(w.options?.values ?? []), key])];
    w.value = key;
    node.setDirtyCanvas(true, true);
}

```

---

## ✅ Validation Checklist (Widgets)

- [ ] DOM widget has a verified layout and visible rendered bounds.
- [ ] `addDOMWidget` called inside `nodeCreated` hook, not `beforeRegisterNodeDef`.
- [ ] Double-init guard present (`node.__init` flag).
- [ ] Node type filtering checks **both** `comfyClass` and `type`/`nodeData.name`.
- [ ] `options.values` updated via **full replacement**, not incremental push.
- [ ] Combo updates use public widget APIs and a valid selected value; no private store access.
- [ ] Node size or rendered bounds checked after dynamic content changes.
- [ ] Global event listeners cleaned up through owner lifecycle.
- [ ] Dynamic combos survive the installed frontend's node-definition refresh path.
- [ ] Error handling: try/catch around fetch, error displayed in status area.
- [ ] Optional `app.widgets.*` helpers guarded with `typeof` checks.
- [ ] DOM widget `getValue`/`setValue` implemented when its value must be serialized.
- [ ] Custom persisted data uses `node.properties` / `graph.extra`.
- [ ] If DOM widget uses CSS classes, stylesheet is loaded explicitly via a module-relative URL.