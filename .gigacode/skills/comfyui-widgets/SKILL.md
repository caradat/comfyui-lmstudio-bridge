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

- Custom Widgets docs: https://docs.comfy.org/custom-nodes/js/javascript_widgets
- Annotated Examples: https://docs.comfy.org/custom-nodes/js/javascript_examples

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

### 2.2 Prototype patching: `beforeRegisterNodeDef` + `onNodeCreated` — for canvas widgets

Despite the general deprecation of prototype hijacking in ComfyUI_Base.md,
patching `nodeType.prototype.onNodeCreated` is the **standard LiteGraph pattern**
and is safe. It is the only way to run code at node construction time with
`this` bound to the node instance, which is required for `addWidget`,
`addCustomWidget`, and callback wiring.

```javascript
import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "publisher.my_extension",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        // For legacy nodes: nodeData.name is the Python class name
        // For V3 API nodes (io.ComfyNode + define_schema): nodeData.name is the node_id
        if (nodeData.name !== "MyNodeClass" && nodeData.name !== "my.custom.MyNode") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            onNodeCreated?.apply(this, arguments);

            // `this` is the node instance
            // Add canvas widgets, set callbacks, wire events
            const myWidget = this.widgets?.find(w => w.name === "my_combo");
            if (myWidget) {
                myWidget.callback = (value) => {
                    console.log("Combo changed:", value);
                };
            }
        };
    },
});
```

**When to use:** Canvas widgets, `app.widgets.MULTI_BUTTON`, callback wiring,
any case where you need `this` = node instance.

### 2.3 Choosing the right pattern

| Scenario | Pattern |
|---|---|
| Add a DOM widget (HTML) to a node | Extension-level `nodeCreated` |
| Add canvas buttons (`MULTI_BUTTON`, `BUTTON`) | Prototype `onNodeCreated` |
| Wire `.callback` on existing Python-declared widgets | Prototype `onNodeCreated` |
| Override `computeSize` | Prototype `onNodeCreated` |
| Both DOM widget + canvas callbacks | Use **both** patterns in the same extension |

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
    minHeight: 40,          // REQUIRED — without this the widget has 0 height and is invisible
    maxHeight: Infinity,    // Maximum height before scrolling
    getValue: () => value,  // Called on serialisation (workflow save)
    setValue: (v) => {},    // Called on deserialisation (workflow load)
    onRemove: () => {},     // Cleanup when node is deleted
    hideOnZoom: true,       // Hide widget when canvas zoom is below threshold
    selectOn: ["focus"],    // Events that trigger node selection
}
```

### 3.3 Critical rules

1. **Always set `minHeight`.** Without it the widget has zero height and is invisible.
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

    // Register with ComfyUI — minHeight is CRITICAL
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
    if (Array.isArray(w.options?.values) && value && !w.options.values.includes(value)) {
        w.options.values.push(value);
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
    triggerComboReactivity(combo);  // See §6.2
    this.setDirtyCanvas(true, true);
}
```

---

## 5. Buttons

### 5.1 `app.widgets.MULTI_BUTTON` — multiple buttons in a row (recommended)

This is a **native ComfyUI canvas widget**. It renders buttons directly on the
canvas, supports enable/disable, confirm dialogs, and dynamic state.

```javascript
// Inside nodeType.prototype.onNodeCreated
if (typeof app.widgets?.MULTI_BUTTON === "function") {
    const row = app.widgets.MULTI_BUTTON(this, "my_actions", {
        options: {
            buttons: [
                {
                    label: "🔄 Refresh",
                    callback: () => {
                        // Refresh logic here
                    },
                },
                {
                    label: "🗑️ Delete",
                    confirm: "Are you sure?",  // shows confirmation dialog
                    callback: () => {
                        // Delete logic here
                    },
                },
            ],
            height: 28,   // button height in px
            gap: 10,      // gap between buttons
            pad: 16,      // horizontal padding
            alternate: false,  // true = alternating colors for >2 buttons
        },
    }, app);  // NOTE: 4th argument is `app`

    this.addCustomWidget(row);

    // Store reference for later state updates
    this._actionRow = row;

    // Enable/disable individual buttons
    this._updateButtons = () => {
        if (!this._actionRow) return;
        this._actionRow.setDisabled(0, !this._canRefresh());  // button index 0
        this._actionRow.setDisabled(1, !this._canDelete());   // button index 1
        this._actionRow.update();  // repaint
    };

    this._updateButtons();
}
```

### 5.2 `app.widgets.BUTTON` — single button

```javascript
if (typeof app.widgets?.BUTTON === "function") {
    const btn = app.widgets.BUTTON(this, "refresh_btn", {
        label: "🔄 Refresh Models",
        callback: () => {
            // Refresh logic
        },
    }, app);

    this.addCustomWidget(btn);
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
    triggerComboReactivity(w);
    node.setDirtyCanvas(true, true);
}
```

> ⚠️ **Always use full replacement** (`w.options.values = [...]`), never
> incremental `push()`. Push accumulates stale entries when models are removed.

### 6.2 Vue Reactivity Workaround (Nodes 2.0 / V3 frontend)

ComfyUI's modern frontend uses Vue reactivity. Directly mutating
`widget.options.values` does **NOT** trigger a re-render. The combo keeps
showing stale options until the next Run.

**Fix: force a reactive update by re-assigning `widget.value`:**

```javascript
function triggerComboReactivity(widget) {
    const cur = widget.value;
    // Vue's reactive setter short-circuits on Object.is(old, new),
    // so we write a transient sentinel first to defeat the equality check.
    widget.value = cur + "\x00";
    widget.value = cur;
}
```

Call this **every time** you mutate `options.values`.

Additionally, to clear the backend `value_not_in_list` validation error
(the red outline on the widget):

```javascript
function forceWidgetReactiveUpdate(node, widget) {
    if (!widget) return;
    const value = widget.value;
    if (typeof value === "string") {
        widget.value = value + "\x00";
        widget.value = value;
    }
    node?.onWidgetChanged?.(widget.name, value, value, widget);
}
```

### 6.3 Serialisation

- **Canvas widgets** are serialised automatically via `node.widgets_values`.
- **DOM widgets** need explicit `getValue`/`setValue` in `addDOMWidget` options.
- To force serialisation of a widget that normally isn't saved:
  ```javascript
  node.serialize_widgets = true;
  ```

### 6.4 Primitive Node Support (advanced)

If your combo input should be connectable to a **Primitive node**, you need to
override the internal `GET_CONFIG` symbol so Primitives read live options
instead of the static Python stub.

```javascript
function findGetConfigSymbol(node) {
    for (const input of node.inputs ?? []) {
        if (!input.widget) continue;
        for (const sym of Object.getOwnPropertySymbols(input.widget)) {
            const val = input.widget[sym];
            if (typeof val === "function") {
                try {
                    if (Array.isArray(val())) return sym;
                } catch {}
            }
        }
    }
    return null;
}

function installComboGetConfig(node, widgetName) {
    const sym = findGetConfigSymbol(node);
    if (!sym) return;
    const input = node.inputs?.find(i => i.widget?.name === widgetName);
    const combo = node.widgets?.find(w => w.name === widgetName);
    if (!input?.widget || !combo) return;

    input.widget[sym] = () => {
        return [(combo.options?.values ?? []).slice(), {}];
    };
}

// Call after node creation:
installComboGetConfig(node, "model_key");

// And after every options update, notify connected Primitives:
function refreshConnectedPrimitives(node, widgetName) {
    const input = node.inputs?.find(i => i.widget?.name === widgetName);
    if (!input || input.link == null) return;
    const link = node.graph?.links?.[input.link];
    if (!link) return;
    const sourceNode = node.graph?.getNodeById?.(link.origin_id);
    if (typeof sourceNode?.refreshComboInNode === "function") {
        sourceNode.refreshComboInNode();
    }
}
```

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

JS side (register in `onNodeCreated` or `setup`):
```javascript
import { api } from "../../scripts/api.js";

this.handleDataUpdate = (event) => {
    this._data = event.detail;
    // Update widgets...
};
api.addEventListener("mynode.update_data", this.handleDataUpdate);

// Cleanup on node removal
const origOnRemoved = this.onRemoved;
this.onRemoved = function () {
    api.removeEventListener("mynode.update_data", this.handleDataUpdate);
    origOnRemoved?.call(this);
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

    triggerComboReactivity(combo);
    node.setDirtyCanvas(true, true);
}
```

### 8.2 Resizing the node after content changes

```javascript
// After showing/hiding info panels or changing widget content:
node.setSize(node.computeSize());
// Or with minimum size:
const size = node.computeSize();
node.setSize([Math.max(size[0], 250), Math.max(size[1], 200)]);
```

### 8.3 Surviving global Refresh (R key / refresh button)

ComfyUI's global Refresh (`reloadNodeDefs`) resets all combo `options.values`
to the static Python stub. If your combos are populated dynamically, implement
the `refreshComboInNodes` extension hook to restore them:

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

Store the last-known data on the node instance (`node._data`) so
`_repopulateCombos` can rebuild options without a server round-trip.

---

## 9. Resource Cleanup

**Always** clean up event listeners when a node is removed:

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
| DOM widget not visible | Missing `minHeight` in `addDOMWidget` options | Add `{ minHeight: 40 }` (or appropriate value) |
| DOM widget not visible | Widget created in `beforeRegisterNodeDef` instead of `nodeCreated` | Move to `nodeCreated` hook |
| Canvas button not appearing | `app.widgets.MULTI_BUTTON` not available | Check `typeof app.widgets?.MULTI_BUTTON === "function"` |
| Combo shows stale options | `options.values` mutated without Vue reactivity trigger | Call `triggerComboReactivity(widget)` after mutation |
| Combo shows red "value not in list" outline | Value not present in `options.values` | Ensure value is pushed/replaced in `options.values` before setting `widget.value` |
| Widget init code never runs | Filtering by wrong property (`node.type` vs `nodeData.name`) | For V3 nodes: check `nodeData.name` in `beforeRegisterNodeDef`; check `node.comfyClass` or `node.type` in `nodeCreated` |
| Widget init runs twice | No double-init guard | Add `if (node.__myExtInit) return; node.__myExtInit = true;` |
| Combo resets after global Refresh (R) | `reloadNodeDefs` resets options to Python stub | Implement `refreshComboInNodes()` extension hook |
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

JavaScript:
```javascript
import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "caradat.model_selector",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "caradat.LMStudioModelSelector") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            onNodeCreated?.apply(this, arguments);

            // Add refresh button via MULTI_BUTTON
            if (typeof app.widgets?.MULTI_BUTTON === "function") {
                const node = this;
                const row = app.widgets.MULTI_BUTTON(this, "selector_actions", {
                    options: {
                        buttons: [
                            {
                                label: "🔄 Refresh Models",
                                callback: async () => {
                                    const host = node.widgets?.find(w => w.name === "host")?.value || "localhost";
                                    const port = node.widgets?.find(w => w.name === "port")?.value || 1234;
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
                                        const combo = node.widgets?.find(w => w.name === "model_key");
                                        if (combo) {
                                            combo.options.values = models.map(m => m.formatted_option);
                                            if (combo.options.values.length > 0) {
                                                combo.value = combo.options.values[0];
                                            }
                                            triggerComboReactivity(combo);
                                            node.setDirtyCanvas(true, true);
                                        }
                                    } catch (err) {
                                        console.error("[ModelSelector] Refresh failed:", err);
                                    }
                                },
                            },
                        ],
                        height: 28, gap: 10, pad: 16,
                    },
                }, app);

                this.addCustomWidget(row);
            }
        };
    },
});

function triggerComboReactivity(widget) {
    const cur = widget.value;
    widget.value = cur + "\x00";
    widget.value = cur;
}
```

### 11.2 Medium: combo + info panel (DOM widget)

```javascript
import { app } from "../../scripts/app.js";
import "./model_selector.css"; // ✅ explicitly load styles (works in Vite dev, but consider using dynamic <link> for production)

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
            triggerComboReactivity(pyCombo);
        }
    } catch (err) {
        status.textContent = `❌ ${err.message}`;
        status.style.color = "#ff6b6b";
    }
}

function syncKey(node, key) {
    const w = node.widgets?.find(w => w.name === "model_key");
    if (!w) return;
    if (Array.isArray(w.options?.values) && !w.options.values.includes(key)) {
        w.options.values.push(key);
    }
    w.value = key;
    node.setDirtyCanvas(true, true);
}

function triggerComboReactivity(widget) {
    const cur = widget.value;
    widget.value = cur + "\x00";
    widget.value = cur;
}
```

---

## ✅ Validation Checklist (Widgets)

- [ ] `addDOMWidget` called with `{ minHeight: N }` — widget is visible.
- [ ] `addDOMWidget` called inside `nodeCreated` hook, not `beforeRegisterNodeDef`.
- [ ] Double-init guard present (`node.__init` flag).
- [ ] Node type filtering checks **both** `comfyClass` and `type`/`nodeData.name`.
- [ ] `options.values` updated via **full replacement**, not incremental push.
- [ ] `triggerComboReactivity()` called after every `options.values` mutation.
- [ ] `node.setSize(node.computeSize())` called after dynamic content changes.
- [ ] Global event listeners cleaned up in `onRemoved`.
- [ ] `refreshComboInNodes()` implemented if combos are populated dynamically.
- [ ] Error handling: try/catch around fetch, error displayed in status area.
- [ ] `app.widgets.MULTI_BUTTON` guarded with `typeof` check.
- [ ] DOM widget `getValue`/`setValue` implemented for serialisation.
- [ ] If DOM widget uses CSS classes, stylesheet is loaded explicitly (via `<link>`, ES import, or inline `<style>`).