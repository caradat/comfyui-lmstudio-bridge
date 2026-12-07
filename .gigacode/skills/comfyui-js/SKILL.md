---
name: comfyui-js
description: "ComfyUI JavaScript extension infrastructure: WEB_DIRECTORY, CSS loading, official hooks, modern UI APIs, lifecycle, communication, subgraphs, cleanup and deprecated-pattern checks."
type: prompt
whenToUse: When changing web/**, extension registration, frontend lifecycle, CSS URLs, server communication, menus, commands or frontend resource cleanup.
---

# comfyui-js — JavaScript Extensions: Base Infrastructure

This document defines the rules, best practices, and modern standards for an AI code agent
when creating client‑side JavaScript extensions for ComfyUI. Following these guidelines
ensures seamless integration, avoids deprecated patterns, and guarantees compatibility
with the current ComfyUI web interface (2025–2026).

> **Companion document:** For creating custom widgets, DOM elements, buttons, and
> interactive UI controls inside nodes, see **ComfyUI_JS_Widgets.md**.

- Main documentation: https://docs.comfy.org/custom-nodes/js/javascript_overview
- Extension hooks: https://docs.comfy.org/custom-nodes/js/javascript_hooks
- Context menu migration: https://docs.comfy.org/custom-nodes/js/context-menu-migration
- Settings: https://docs.comfy.org/custom-nodes/js/javascript_settings
- Dialogs: https://docs.comfy.org/custom-nodes/js/javascript_dialog
- Toast: https://docs.comfy.org/custom-nodes/js/javascript_toast
- Subgraphs: https://docs.comfy.org/custom-nodes/js/subgraphs
- Selection Toolbox: https://docs.comfy.org/custom-nodes/js/javascript_selection_toolbox
- Annotated Examples: https://docs.comfy.org/custom-nodes/js/javascript_examples

> **Important:** The legacy monkey‑patching approach (modifying `LGraphCanvas.prototype`,
> `nodeType.prototype`) is **deprecated** and must not be used in new extensions.
> Always use the official extension hooks, the Context Menu API, the Topbar Menu API,
> and the `app.extensionManager` modern UI components.

---

## 🎯 Core Principles

- **Use official hooks:** Never hijack prototypes of `LGraphCanvas`, `ComfyNode`, or `app` methods directly. Rely on `getCanvasMenuItems`, `getNodeMenuItems`, `commands`, `menuCommands`, `app.extensionManager`, etc.
- **Unique naming:** Extension names must be globally unique (e.g., `publisher_id.feature_name`). Event names for `CustomEvent` and `api.addEventListener` must follow the same pattern.
- **Stateless and side‑effect free:** Extensions should be self‑contained. Avoid polluting the global namespace (`window.*`).
- **Clean up resources:** Always remove event listeners when nodes are deleted or graphs are cleared to prevent memory leaks. Use `AbortController` with signals.
- **Graceful degradation:** If your extension depends on specific nodes, features, or API availability, check for existence and fail silently when missing.
- **Compatibility:** Do not interfere with other extensions. Prefer composition over overriding.
- **Security:** Never use `eval()`, `new Function()`, `innerHTML` with unsanitised data, or expose sensitive information.
- **Subgraph Awareness:** Always account for nested subgraphs when traversing the workflow or listening to node events.

---

## 📁 Project Structure (Client‑Side)

```text
your-node-package/
├── __init__.py             # Must export WEB_DIRECTORY
├── web/                    # Modern recommended location for JS extensions
│   └── your-extension.js   # All .js files in WEB_DIRECTORY are loaded automatically
├── locales/                # i18n translation files
│   └── en/
│       ├── nodeDefs.json
│       ├── main.json
│       └── settings.json
└── example_workflows/      # Example workflows (optional)
    └── example.json
```

In `__init__.py`:
```python
WEB_DIRECTORY = "./web"   # or "./js" — both are supported
__all__ = ["WEB_DIRECTORY"]
```

> **Note:** The `web/` directory is the **modern recommended** location for frontend assets, but `js/` is still supported for backward compatibility. Only `.js` files are auto‑loaded by the browser. Other resources (like `.css`) must be loaded programmatically. For i18n, place translation files in `locales/` as shown above.

### Loading CSS Files

ComfyUI does not auto-load `.css` files. You must load them explicitly in your JavaScript extension.

**Recommended — dynamic `<link>` (works in all environments):**

```javascript
const link = document.createElement("link");
link.rel = "stylesheet";
link.href = new URL("./your-styles.css", import.meta.url).href;
document.head.appendChild(link);
```

Place this code at the top level of your JS extension file (inside `web/`). The `import.meta.url` approach ensures the correct relative path regardless of ComfyUI's server configuration.

**Alternative 1 — ES module import (Vite/bundler only):**

```javascript
import "./your-styles.css";
```

⚠️ This relies on the module loader supporting CSS imports (e.g., Vite dev server). It may **not work** in production builds or `--standalone` mode. Use only if you've verified it works in your environment.

**Alternative 2 — inline `<style>` (for small stylesheets):**

```javascript
const style = document.createElement("style");
style.textContent = `
  .my-widget-container { display: flex; gap: 6px; }
  .my-widget-container .combo { flex: 1; }
`;
document.head.appendChild(style);
```

This guarantees styles are applied without external files and is ideal for simple widgets.

---

## 📦 Extension Registration

Every extension must be registered via `app.registerExtension()`:

```javascript
import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "publisher_id.extension_name",   // globally unique
    async setup() { /* ... */ },
    // other hooks and options
});
```

### Extension Object Overview

| Property / Hook | Type | Description |
| --- | --- | --- |
| `name` | string | Globally unique identifier (e.g., `"myorg.myfeature"`). |
| `async setup()` | function | Called after the UI is fully initialised. Ideal for DOM listeners, menu items, and UI components. |
| `async init()` | function | Called before nodes are registered. Use sparingly, mainly for core behavior changes. |
| `async beforeRegisterNodeDef(nodeType, nodeData, app)` | function | Called for *every* node type during registration. Primary hook for modifying node templates. |
| `async nodeCreated(node)` | function | Called when an individual node instance is created. See **ComfyUI_JS_Widgets.md** for DOM widget usage. |
| `async afterConfigureGraph()` | function | Called after a workflow is loaded or fully configured. Good for traversing the graph. |
| `async beforeConfigureGraph()` | function | Called before the graph is configured. Rarely needed. |
| `loadedGraphNode(node)` | function | Called after a node instance has been loaded from a saved graph (after `nodeCreated`). |
| `getCustomWidgets()` | function | Return custom **canvas widget types** (not DOM widgets). Used to register custom controls like sliders, combos, etc. |
| `commands` | array | Register commands usable by keybindings, menus, and the selection toolbox. |
| `menuCommands` | array | Place commands in the topbar menu. |
| `keybindings` | array | Register global or focused keybindings. |
| `getCanvasMenuItems(canvas)` | function | Return custom entries for the canvas (background) right‑click menu. |
| `getNodeMenuItems(node)` | function | Return custom entries for a node's right‑click menu. |
| `settings` | array | Define settings that appear in the ComfyUI settings dialog. |
| `bottomPanelTabs` | array | Register custom tabs in the bottom panel. |
| `aboutPageBadges` | array | Add badges to the About panel in Settings. |
| `getSelectionToolboxCommands(selectedItem)` | function | Return command IDs to show in the floating selection toolbox. |

---

## 🪝 Extension Hooks (Lifecycle & Key Hooks)

### Call Sequence (Page Load)
```
init → addCustomNodeDefs → getCustomWidgets → beforeRegisterNodeDef (×N) →
registerCustomNodes → beforeConfigureGraph → nodeCreated (×N) →
loadedGraphNode (×N) → afterConfigureGraph → setup
```

When loading a workflow or adding a node, a subset of these is called.

### `setup()` — Post‑init, UI ready
Use for adding DOM event listeners, server message listeners (`app.api.addEventListener`), top‑bar menu additions, and `app.extensionManager` UI components.
Do not rely on the graph being fully loaded; use `afterConfigureGraph` for that.

### `beforeRegisterNodeDef(nodeType, nodeData, app)` — Modify Node Templates
Most common hook. Use it to customise the behaviour of nodes before any instances exist.
Filter by `nodeType.comfyClass` (the Python class name) to target your own nodes. For V3 API nodes (`io.ComfyNode` + `define_schema`), also check `nodeData.name` as a fallback, since `comfyClass` may differ:

```javascript
if (nodeType.comfyClass === "MyNodeClass" || nodeData.name === "my.custom.MyNode") {
    // modify node template
}
```

> ⚠️ **Deprecated pattern:** Do not hijack `nodeType.prototype` methods. Use official hooks (`getNodeMenuItems` for context menus, `nodeCreated` for DOM widgets, etc.) instead.

### `nodeCreated(node)` — Per‑instance Customisation
Called when a node instance is created. This is an **extension‑level hook**, NOT a method on the node prototype. Never patch `nodeType.prototype.nodeCreated` or `nodeType.prototype.onCreated` — neither exists in LiteGraph and they will never be called.

**Correct usage (extension‑level):**
```javascript
async nodeCreated(node) {
    // Filter by class — use both comfyClass and type for V3 compatibility
    if (node.comfyClass !== "MyNodeClass" && node.type !== "my.custom.MyNode") return;
    if (node.__myExtInit) return;   // guard against double init
    node.__myExtInit = true;

    // Per-node initialization logic here.
    // For DOM widgets (addDOMWidget), see ComfyUI_JS_Widgets.md.
}
```

⚠️ **Common mistake:** writing `nodeType.prototype.nodeCreated = ...` inside `beforeRegisterNodeDef`. This silently does nothing — the hook never fires.

### `afterConfigureGraph()` — Workflow Loaded
Triggers after a workflow is loaded or a new one created.
Safe to traverse the full graph (including subgraphs).

---

## 🧱 Working with Core Objects

| Object | Access | Main Purpose |
| --- | --- | --- |
| `app` | `import { app } from "../../scripts/app.js"` | Central application object. Canvas, graph, registration. |
| `LiteGraph` | global (via LiteGraph library) | Underlying graph library. Mostly internal. |
| `LGraph` | `app.graph` | Logical representation of the workflow. |
| `LGraphCanvas` | `app.canvas` | Visual canvas. Access to selected nodes, mouse pos. |
| `ComfyNode` | `node` in hooks | Instance of a graph node. |

**Important:** Never instantiate `LLink` or `LGraphNode` directly. Use LiteGraph methods on `app.graph` or `node`.

### Node Properties (useful ones)

| Property | Description |
| --- | --- |
| `node.id` | Numeric id within the graph. |
| `node.type` | Unique node type string (Python class). |
| `node.comfyClass` | Python class name (same as `type` usually). |
| `node.inputs` | Array of input slots (`name`, `type`, `link`). |
| `node.outputs` | Array of output slots. |
| `node.widgets` | Array of all widgets (active or converted to inputs). |
| `node.widgets_values` | Current widget values. |
| `node.mode` | `0` = normal, `2` = muted, `4` = bypassed. |
| `node.size` | `[width, height]`. |
| `node.pos` | `[x, y]` canvas position. |
| `node.graph` | Reference to the containing `LGraph`. |
| `node.subgraph` | If node is a subgraph, its internal `LGraph` instance. |

---

## 📋 Context Menus (Canvas & Node)

### ❌ Do NOT use deprecated monkey‑patching:
- `LGraphCanvas.prototype.getCanvasMenuOptions` ❌
- `nodeType.prototype.getExtraMenuOptions` ❌

### Canvas (background) menu — `getCanvasMenuItems(canvas)`
```javascript
getCanvasMenuItems(canvas) {
    const items = [];
    items.push(null); // divider
    items.push({
        content: "My Action",
        callback: () => { console.log("Canvas action"); }
    });
    return items;
}
```

### Node menu — `getNodeMenuItems(node)`
```javascript
getNodeMenuItems(node) {
    if (node.comfyClass !== "MyNode") return [];
    return [
        {
            content: "Reset parameters",
            callback: () => {
                // modify node.widgets_values etc.
            }
        }
    ];
}
```

### Submenus
Use the declarative `submenu` property:
```javascript
{
    content: "Advanced",
    submenu: {
        options: [
            { content: "Option A", callback: () => {} },
            { content: "Option B", callback: () => {} }
        ]
    }
}
```

---

## 🎨 Modern UI Components (Extension Manager API)

ComfyUI provides built‑in UI components via `app.extensionManager`. **Never build custom modals, toasts, or settings panels from scratch.** Use the official APIs to ensure native look and feel, proper PrimeVue theming, and cross‑platform compatibility (desktop & web).

### ⚙️ Settings API
Expose user‑configurable settings in the ComfyUI Settings panel.

```javascript
settings: [
    {
        id: "MyExt.EnableFeature", 
        category: ["MyExt", "General"], // Explicitly define category grouping
        name: "Enable Feature",
        type: "boolean", // boolean, text, number, slider, combo, color, hidden
        defaultValue: false,
        tooltip: "Helpful information about this setting",
        onChange: (newVal, oldVal) => {
            console.log(`Setting changed from ${oldVal} to ${newVal}`);
        }
    },
    {
        id: "MyExt.ApiKey",
        category: ["MyExt", "Credentials"],
        name: "API Key",
        type: "text",
        defaultValue: "",
        attrs: { type: "password" } // Pass PrimeVue props via attrs
    }
]
```

**Reading/Writing Settings programmatically:**
```javascript
const isEnabled = app.extensionManager.setting.get('MyExt.EnableFeature');
await app.extensionManager.setting.set('MyExt.EnableFeature', true);
```

### 💬 Toasts (Non‑blocking Notifications)
```javascript
app.extensionManager.toast.add({
    severity: "success", // success, info, warn, error, secondary, contrast
    summary: "Saved",
    detail: "Workflow saved successfully",
    life: 3000 // Auto‑close in ms
});
```

### 🪟 Dialogs (Blocking Prompts & Confirms)
Standardised dialogs that work consistently across desktop and web environments.

```javascript
// Prompt Dialog
app.extensionManager.dialog.prompt({
    title: "Enter Name",
    message: "Please enter your name:",
    defaultValue: "User"
}).then(result => {
    if (result !== null) console.log(`Input: ${result}`);
});

// Confirm Dialog
app.extensionManager.dialog.confirm({
    title: "Confirm Action",
    message: "Are you sure?",
    type: "delete" // default, overwrite, delete, dirtyClose, reinstall
}).then(result => {
    console.log(result ? "Confirmed" : "Cancelled");
});
```

### 📂 Sidebar Tabs
Persistent tabs on the left sidebar.

```javascript
async setup() {
    app.extensionManager.registerSidebarTab({
        id: "myExt.sidebar",
        icon: "pi pi-compass", // PrimeVue, MDI, or FontAwesome icons
        title: "My Tools",
        tooltip: "Open My Tools Panel",
        type: "custom",
        render: (el) => {
            el.innerHTML = "<h3>Custom Sidebar Content</h3>";
            // You can mount React/Vue components here too
        }
    });
}
```

### 📊 Bottom Panel Tabs
Tabs in the bottom panel (logs, debuggers, etc.).

```javascript
bottomPanelTabs: [
    {
        id: "myExt.logs",
        title: "Extension Logs",
        type: "custom",
        render: (el) => {
            el.innerHTML = "Logs go here...";
        }
    }
]
```

### 🧰 Selection Toolbox
Floating buttons that appear when nodes are selected on the canvas.

```javascript
commands: [
    {
        id: "myExt.batchProcess",
        label: "Batch Process",
        icon: "pi pi-bolt",
        function: (selectedItem) => {
            console.log("Processing selection:", app.canvas.selectedItems);
        }
    }
],
getSelectionToolboxCommands: (selectedItem) => {
    const count = app.canvas.selectedItems?.size || 0;
    if (count > 0) return ["myExt.batchProcess"];
    return [];
}
```

> **Note:** The selection toolbox must be enabled in settings: `Comfy.Canvas.SelectionToolbox`.

### 🏷️ About Panel Badges
Badges displayed on the About page in Settings.

```javascript
aboutPageBadges: [
    {
        label: "Documentation",
        url: "https://example.com/docs",
        icon: "pi pi-book"
    },
    {
        label: "GitHub",
        url: "https://github.com/username/repo",
        icon: "pi pi-github"
    }
]
```

---

## ⌨️ Commands, Keybindings & Topbar Menu

### Defining Commands
```javascript
commands: [
    {
        id: "myCommandId",          // unique command id
        label: "My Command",        // display text
        icon: "pi pi-star",         // optional icon
        function: () => { /* ... */ }
    }
]
```

### Adding to Topbar Menu
```javascript
menuCommands: [
    {
        path: ["Extensions", "My Tools"],
        commands: ["myCommandId"]
    }
]
```
Path segments create nested menus. Multiple menu entries can reference the same command.

### Keybindings
```javascript
keybindings: [
    {
        combo: { key: "r", ctrl: true, shift: true }, // Ctrl+Shift+R
        commandId: "myCommandId"
    }
]
```
> **Note:** You cannot override core ComfyUI shortcuts or browser‑reserved shortcuts (like Ctrl+F).

---

## 🌍 Internationalization (i18n)

Place translation files under `your_node/locales/` with subdirectories per language (`en`, `zh`, `fr`, `ru`, etc.).

| File | Purpose |
| --- | --- |
| `nodeDefs.json` | Translate node display name, inputs, outputs, tooltips, and combo options. |
| `main.json` | Translate settings categories (`settingsCategories`) and other UI strings. |
| `settings.json` | Translate individual setting names and tooltips. |
| `commands.json` | Translate command labels. |

### Example `nodeDefs.json` (English)
> ⚠️ **Important:** Keys must not contain trailing spaces. Node outputs use numeric index keys (`"0"`, `"1"`).

```json
{
    "MyNodeClass": {
        "display_name": "My Fancy Node",
        "description": "Does something cool.",
        "inputs": {
            "text": { "name": "Text Input", "tooltip": "Enter text here" },
            "mode": {
                "name": "Mode",
                "tooltip": "Select operation mode",
                "options": { "fast": "Fast", "quality": "Quality" }
            }
        },
        "outputs": {
            "0": { "name": "Result", "tooltip": "Processed result" }
        }
    }
}
```

For settings in `settings.json`, replace dots with underscores in the key: `"MyExt.EnableDebug"` → `"MyExt_EnableDebug"`.

---

## 🔁 Subgraphs

Subgraphs introduce nested `LGraph` instances. **Node IDs have three distinct forms:**
1. `node.id` (Number): Local to the immediate graph level.
2. Execution ID (String `"1:2:3"`): Used by backend / `UNIQUE_ID`.
3. Locator ID (String `":"`): Used for UI state, badges, and errors.

### Traversing all nodes:
Write a recursive walker that checks `node.subgraph`.

```javascript
function walkGraph(graph, callback) {
    for (const node of graph.nodes ?? []) {
        callback(node, graph);
        if (node.subgraph) walkGraph(node.subgraph, callback);
    }
}
```

### Events & Cleanup:
Use `node.subgraph.events` for widget promotion/demotion, input/output changes.
**Always attach an `AbortController` to remove listeners when a node is removed.**

```javascript
async nodeCreated(node) {
    if (!node.subgraph) return;

    const controller = new AbortController();
    const { signal } = controller;

    node.subgraph.events.addEventListener("widget-promoted", (e) => {
        console.log(`Widget promoted: ${e.detail.widget.name}`);
    }, { signal });

    const origRemoved = node.onRemoved;
    node.onRemoved = function () {
        controller.abort(); // Cleans up all listeners
        origRemoved?.apply(this, arguments);
    };
}
```

---

## 📡 Server ↔ Client Communication

### Client to Server (JS → Python)
For calling custom API endpoints registered via `@PromptServer.instance.routes.post(...)`:

```javascript
// Simple fetch — works for JSON endpoints
const response = await fetch("/api/myext/do_something", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ host: "localhost", port: 1234 })
});
if (!response.ok) {
    const err = await response.json().catch(() => null);
    throw new Error(err?.error || `HTTP ${response.status}`);
}
const data = await response.json();
```

Always wrap in try/catch and display errors to the user (e.g. in a status div).

Alternatively, use `app.api.fetchApi` (which includes the base path):
```javascript
const response = await app.api.fetchApi('/lmstudio/fetch_models', {
    method: 'POST',
    body: JSON.stringify({ host, port })
});
```

### Server to Client (Python → JS)
```python
from server import PromptServer

PromptServer.instance.send_sync(
    "myorg.my_event",
    {"data": "hello"}
)
```

In extension `setup()`:
```javascript
app.api.addEventListener("myorg.my_event", (event) => {
    console.log(event.detail); // { data: "hello" }
});
```

> 💡 **Tip:** You can access the API object directly via `app.api` without importing it separately.

### API Events (Execution Lifecycle)
Use `app.api.addEventListener` to react to workflow execution events. These are the most important events for monitoring progress and state:

| Event | Description |
|-------|-------------|
| `execution_start` | Fired when a workflow begins execution. |
| `execution_success` | Fired when execution completes successfully. |
| `execution_error` | Fired when an error occurs during execution. |
| `execution_interrupted` | Fired when the user interrupts execution. |
| `executing` | Fired when a new node is about to be executed (contains `node` ID, or `null` when finished). |
| `executed` | Fired when a node finishes and returns UI elements (contains `node` ID and `output`). |
| `progress` | Fired to report generation progress on the current node (contains `value` and `max`). |
| `graphChanged` | Fired when the graph structure changes (nodes added/removed/connected). |

**Example:**
```javascript
app.api.addEventListener("execution_start", () => {
    console.log("Workflow started");
});
app.api.addEventListener("execution_success", () => {
    app.extensionManager.toast.add({
        severity: "success",
        summary: "Done",
        detail: "Workflow executed successfully"
    });
});
app.api.addEventListener("executing", (event) => {
    const nodeId = event.detail;
    if (nodeId === null) {
        console.log("All nodes finished");
    } else {
        console.log(`Executing node: ${nodeId}`);
    }
});
```

> **Important:** Do **not** override `api.interrupt` or other API methods directly. Always use the official event listeners. Overriding these methods is deprecated and will be removed in future versions.

---

## ⚠️ Component Lifecycle & Variable Ordering

### Reusable component classes
When your extension uses reusable component classes (e.g., a custom dropdown, autocomplete, or tabbed panel), **read the component's source code before integrating it**. Many components follow a "create-then-render" lifecycle:

```javascript
const component = new MyComponent(options);
const dom = component.create();   // builds internal DOM structure
parent.appendChild(dom);          // attaches to your widget
```

Calling `render()` or `appendTo()` without first calling `create()` is a common integration bug that causes `TypeError: parameter 1 is not of type 'Node'` (internal DOM is still `null`).

### TDZ — Variable declaration order
`const` and `let` are temporally dead-zoned. A variable **must be declared before** it is referenced:

```javascript
// ❌ ReferenceError: Cannot access 'btn' before initialization
parent.appendChild(btn);
const btn = document.createElement("button");

// ✅ Declare first, use later
const btn = document.createElement("button");
parent.appendChild(btn);
```

This is a frequent hallucination pattern when agents restructure DOM-building code without preserving variable ordering.

## 🚫 Deprecated & Prohibited Patterns

```javascript
// ❌ NEVER USE:

// 1. Monkey‑patching canvas or node prototypes
LGraphCanvas.prototype.getCanvasMenuOptions = function() { ... };
nodeType.prototype.getExtraMenuOptions = function() { ... };
nodeType.prototype.onConnectionsChange = function() { ... };
nodeType.prototype.onMouseDown = function() { ... };   // also deprecated
nodeType.prototype.onCreated = function() { ... };      // NOT a LiteGraph callback — never fires
nodeType.prototype.nodeCreated = function() { ... };    // extension hook, NOT a prototype method

// 2. Manual widget injection (breaks rendering and serialisation)
node.widgets.push({ name: "x", type: "custom", ... });  // ❌ unknown type — LiteGraph can't draw it
node.canvas.appendChild(myDiv);                          // ❌ node.canvas is LGraphCanvas, not DOM

// 3. Hijacking app or api methods without official hooks
const original = app.graphToPrompt;
app.graphToPrompt = function() { ... };
const original_api_interrupt = api.interrupt;
api.interrupt = function() { ... };   // DEPRECATED

// 4. Unmanaged Event Listeners (memory leaks)
document.getElementById("queue-button").addEventListener("click", myFunc);
app.api.addEventListener("execution_start", myFunc); // Without cleanup in onRemoved

// 5. Direct DOM manipulation of ComfyUI internals (unless absolutely necessary)
// 6. Using eval(), new Function(), or innerHTML with unsanitised content
// 7. Polluting global namespace
window.myCustomVariable = "bad";
```

✅ **Always prefer:** `getCanvasMenuItems`, `getNodeMenuItems`, `commands`, `menuCommands`, `app.extensionManager`, official hooks, and API event listeners.

---

## ⚠️ Common Pitfalls & Diagnostic Table

| Symptom | Cause | Fix |
| --- | --- | --- |
| Deprecation warning: "Monkey‑patching getCanvasMenuOptions is deprecated" | Extension uses old prototype hijack. | Migrate to `getCanvasMenuItems()` hook. |
| Extension not loaded | `WEB_DIRECTORY` not exported or path incorrect. | Ensure `__init__.py` exports `WEB_DIRECTORY = "./web"` (or `"./js"`) and `.js` files are inside. |
| Node menu items missing | Using old `getExtraMenuOptions` monkey‑patching. | Implement `getNodeMenuItems` on extension object. |
| Duplicate menu entries | Another extension already added the same path. | Use unique command IDs and merge carefully. |
| `TypeError: node.subgraph.events is undefined` | The node is not a subgraph node. | Check `if (!node.subgraph) return;`. |
| Menu command not firing | Command ID mismatch between `commands` and `menuCommands`. | Ensure IDs match exactly. |
| Translated strings not showing | Missing `nodeDefs.json` or incorrect key structure / trailing spaces. | Verify JSON structure, remove spaces before closing quotes, check file location. |
| Memory Leak / Duplicate API calls | Listener added in `nodeCreated` but never removed. | Use `AbortController` and abort in `node.onRemoved`. |
| Subgraph nodes are ignored | Iterating only `app.graph.nodes`. | Use recursive `walkGraph()` helper. |
| `app.extensionManager` is undefined | Trying to use modern UI APIs in `init()`. | Move UI registration to `setup()` or `beforeRegisterNodeDef()`. |
| Keybinding doesn't trigger | Conflicts with core/browser shortcut. | Change combo (add `shift: true` or use `F-keys`). |
| Deprecation warning about `api.interrupt` | Overriding `api.interrupt` or similar methods. | Use official `execution_*` events instead. |
| DOM widget not appearing | Used `node.canvas.add()` or manual `node.widgets.push`. | Use `node.addDOMWidget()` inside `nodeCreated` hook. See **ComfyUI_JS_Widgets.md**. |
| `nodeType.prototype.nodeCreated` does nothing | Confused extension hook with prototype method. | Use `nodeCreated` as extension hook (see section above). |
| Styles not applied (CSS file exists but has no effect) | CSS file not loaded — ComfyUI does not auto-load `.css`. | Load CSS explicitly via dynamic `<link>` (recommended), ES import (Vite only), or inline `<style>`. See "Loading CSS Files" section. |

---

## ✅ Validation Checklist (JS Extensions)

- [ ] Extension uses `app.registerExtension` with a globally unique `name`.
- [ ] No prototype monkey‑patching (`LGraphCanvas.prototype`, `nodeType.prototype`).
- [ ] No overriding of `api.interrupt` or other API methods.
- [ ] Context menus implemented via `getCanvasMenuItems` / `getNodeMenuItems`.
- [ ] Topbar additions use `commands` + `menuCommands` (if applicable).
- [ ] Command IDs and event names follow `publisher_id.event` format.
- [ ] `WEB_DIRECTORY` properly exported (prefer `./web`) and `.js` files load without errors.
- [ ] CSS files loaded explicitly via dynamic `<link>` (recommended), ES import (Vite only), or inline `<style>`. ComfyUI does not auto-load `.css`.
- [ ] Graph traversal uses `node.subgraph` recursion when needed.
- [ ] Event listeners on subgraphs clean up with `AbortController` in `onRemoved`.
- [ ] Internationalization files placed in `locales/<lang>/` and follow required structure.
- [ ] Modern UI (toasts, dialogs, settings) uses `app.extensionManager` API.
- [ ] No `eval()`, no unsanitised `innerHTML`, no global namespace pollution.
- [ ] Extension works without breaking standard ComfyUI functionality.

---

## 📚 Reference Links

- [Javascript Extensions Overview](https://docs.comfy.org/custom-nodes/js/javascript_overview)
- [Extension Hooks](https://docs.comfy.org/custom-nodes/js/javascript_hooks)
- [Objects & Hijacking (deprecation notes)](https://docs.comfy.org/custom-nodes/js/javascript_objects_and_hijacking)
- [Context Menu Migration](https://docs.comfy.org/custom-nodes/js/context-menu-migration)
- [Subgraphs](https://docs.comfy.org/custom-nodes/js/subgraphs)
- [Topbar Menu](https://docs.comfy.org/custom-nodes/js/javascript_topbar_menu)
- [Dialog API](https://docs.comfy.org/custom-nodes/js/javascript_dialog)
- [Toast API](https://docs.comfy.org/custom-nodes/js/javascript_toast)
- [Settings API](https://docs.comfy.org/custom-nodes/js/javascript_settings)
- [Sidebar & Bottom Panel Tabs](https://docs.comfy.org/custom-nodes/js/javascript_sidebar_tabs)
- [Selection Toolbox](https://docs.comfy.org/custom-nodes/js/javascript_selection_toolbox)
- [Annotated Examples](https://docs.comfy.org/custom-nodes/js/javascript_examples)
- [i18n Support](https://docs.comfy.org/custom-nodes/i18n)

> **Agent Reminder:** Always generate code using the modern JavaScript extension API.
> The legacy monkey‑patching approach is deprecated. Keep extensions isolated,
> respect the official hooks, prefer `app.extensionManager` for UI elements,
> and test your code with other custom nodes to ensure compatibility.
> Never invent APIs – if a hook or method is not documented, it is not
> a stable part of the interface.
> For creating custom widgets and DOM elements inside nodes, refer to
> **ComfyUI_JS_Widgets.md**.