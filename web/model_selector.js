/**
 * LM Studio Model Selector — Custom JavaScript Widget
 *
 * Provides a combobox with refresh button for selecting models
 * from LM Studio. Displays model info on selection.
 *
 * Registered via node.addDOMWidget() — the ONLY way to get DOM elements
 * rendered inside a ComfyUI node.
 */

import { app } from "../../scripts/app.js";

const NODE_ID = "caradat.LMStudioModelSelector";

app.registerExtension({
    name: "caradat.model_selector",

    /**
     * ComfyUI V3 extension hook — fired when a node class is registered.
     * This is the ONLY reliable way to hook into LMStudioModelSelector
     * instances created via the V3 API.
     */
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_ID) {
            return;
        }

        // Save original onNodeCreated (if any)
        const originalOnNodeCreated = nodeType.prototype.onNodeCreated;

        // Patch onNodeCreated to initialize our DOM widget
        nodeType.prototype.onNodeCreated = function () {
            // Call original hook
            originalOnNodeCreated?.apply(this, arguments);

            // Prevent double-initialization
            if (this.__lmSelectorInit) {
                return;
            }
            this.__lmSelectorInit = true;

            // Initialize widget (this = node instance)
            initModelSelectorWidget(this);
        };
    },
});

/**
 * Build and register the DOM widget inside the node.
 *
 * @param {object} node - ComfyUI node instance
 */
function initModelSelectorWidget(node) {
    if (typeof node.addDOMWidget !== "function") {
        console.error(
            "[caradat.model_selector] addDOMWidget is not available"
        );
        return;
    }

    // --- DOM elements ---
    const container = document.createElement("div");
    container.className = "lmstudio-model-selector";
    container.style.width = "100%";

    const row = document.createElement("div");
    row.className = "lm-model-row";

    const combo = document.createElement("select");
    combo.className = "lm-model-combo";
    combo.title = "Select a model from the list";

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "lm-refresh-btn";
    btn.textContent = "🔄";
    btn.title = "Refresh model list";

    row.appendChild(combo);
    row.appendChild(btn);
    container.appendChild(row);

    const infoDiv = document.createElement("div");
    infoDiv.className = "lm-model-info";
    infoDiv.style.display = "none";
    container.appendChild(infoDiv);

    const statusDiv = document.createElement("div");
    statusDiv.className = "lm-status";
    statusDiv.textContent = "Loading models…";
    container.appendChild(statusDiv);

    // --- Register with ComfyUI's official API ---
    const widget = node.addDOMWidget(
        "lm_model_selector",
        "custom",
        container,
        {
            minHeight: 120,
            getValue: () => widget._value || "",
            setValue: (v) => { widget._value = v; },
        }
    );
    widget._value = "";
    widget._models = [];

    // --- Shared state ---
    const state = { combo, infoDiv, statusDiv, widget };

    // --- Event handlers ---
    btn.addEventListener("click", async () => {
        btn.classList.add("lm-loading");
        btn.textContent = "⏳";
        statusDiv.textContent = "Refreshing…";
        try {
            await populateCombo(node, state);
        } finally {
            btn.classList.remove("lm-loading");
            btn.textContent = "🔄";
        }
    });

    combo.addEventListener("change", () => {
        const opt = combo.options[combo.selectedIndex];
        if (!opt || !opt.value) {
            setSelectedKey(node, "");
            infoDiv.style.display = "none";
            return;
        }

        const modelData = widget._models.find(
            (m) => m.formatted_option === opt.value
        );
        if (modelData) {
            setSelectedKey(node, modelData.key);
            infoDiv.textContent = formatModelInfo(modelData);
            infoDiv.style.display = "block";
            statusDiv.textContent = `Selected: ${modelData.key}`;
        }
    });

    // --- Initial load ---
    populateCombo(node, state);
}

/**
 * Get the Python `model_key` widget reference.
 *
 * @param {object} node - ComfyUI node instance
 * @returns {object|undefined}
 */
function getModelKeyWidget(node) {
    return node.widgets?.find((w) => w.name === "model_key");
}

/**
 * Get currently selected key from Python widget.
 *
 * @param {object} node - ComfyUI node instance
 * @returns {string}
 */
function getSelectedKey(node) {
    return getModelKeyWidget(node)?.value ?? "";
}

/**
 * Sync selection back to Python `model_key` widget.
 *
 * Rebuilds options.values from the current model list to avoid
 * stale entries accumulating over time.
 *
 * Vue reactivity workaround: toggling a null byte forces the
 * ComfyUI frontend to re-render the combo widget.
 *
 * @param {object} node - ComfyUI node instance
 * @param {string} key - Model key to set
 */
function setSelectedKey(node, key) {
    const w = getModelKeyWidget(node);
    if (!w) {
        return;
    }

    // Rebuild options.values from the current model list
    const selectorWidget = node.widgets?.find(
        (wd) => wd.name === "lm_model_selector"
    );
    if (
        selectorWidget &&
        Array.isArray(selectorWidget._models)
    ) {
        w.options.values = ["", ...selectorWidget._models.map((m) => m.key)];
    } else if (
        Array.isArray(w.options?.values) &&
        key &&
        !w.options.values.includes(key)
    ) {
        w.options.values.push(key);
    }

    // Vue reactivity workaround: toggle null byte to force re-render
    const cur = w.value;
    w.value = cur + "\x00";
    w.value = cur;

    w.value = key;
    node.setDirtyCanvas(true, true);
}

/**
 * Fetch models from API and populate the combo box.
 *
 * @param {object} node - ComfyUI node instance
 * @param {object} state - Widget state object
 */
async function populateCombo(node, state) {
    const { combo, infoDiv, statusDiv, widget } = state;

    const host =
        node.widgets?.find((w) => w.name === "host")?.value || "localhost";
    const port =
        node.widgets?.find((w) => w.name === "port")?.value || 1234;
    const apiToken =
        node.widgets?.find((w) => w.name === "api_token")?.value || "";

    try {
        const response = await fetch("/api/lmstudio/fetch_models", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                host: host,
                port: port,
                api_token: apiToken,
            }),
        });

        if (!response.ok) {
            const errData = await response.json().catch(() => null);
            throw new Error(
                errData?.error || `HTTP ${response.status} ${response.statusText}`
            );
        }

        const data = await response.json();
        if (data.error) {
            throw new Error(data.error);
        }

        const models = Array.isArray(data.models) ? data.models : [];
        widget._models = models;
        combo.innerHTML = "";

        if (!models.length) {
            statusDiv.textContent =
                "ℹ️ No models found — load a model in LM Studio";
            statusDiv.style.color = "#ff6b6b";
            infoDiv.style.display = "none";
            setSelectedKey(node, "");
            return;
        }

        for (const model of models) {
            const option = document.createElement("option");
            option.value = model.formatted_option;
            option.textContent = model.formatted_option;
            combo.appendChild(option);
        }

        // Sync Python combo options with the fresh model list
        const pyWidget = getModelKeyWidget(node);
        if (pyWidget && pyWidget.options) {
            pyWidget.options.values = [
                "",
                ...models.map((m) => m.key),
            ];
        }

        // Keep current selection if it still exists, otherwise pick first
        const current = getSelectedKey(node);
        const stillExists = models.find((m) => m.key === current);
        const target = stillExists || models[0];

        combo.value = target.formatted_option;
        setSelectedKey(node, target.key);
        infoDiv.textContent = formatModelInfo(target);
        infoDiv.style.display = "block";
        statusDiv.textContent = `Selected: ${target.key}`;
        statusDiv.style.color = "#888";
    } catch (error) {
        widget._models = [];
        combo.innerHTML = "";
        infoDiv.style.display = "none";
        statusDiv.textContent = `❌ ${error.message}`;
        statusDiv.style.color = "#ff6b6b";
    }
}

/**
 * Format model data as multi-line info string.
 *
 * @param {object} m - Model data from API
 * @returns {string}
 */
function formatModelInfo(m) {
    return (
        `Type:               ${m.type || "N/A"}\n` +
        `Publisher:          ${m.publisher || "N/A"}\n` +
        `Key:                ${m.key || "N/A"}\n` +
        `Display Name:       ${m.display_name || "N/A"}\n` +
        `Format:             ${m.format || "N/A"}\n` +
        `Max Context Length: ${m.max_context_length || "N/A"}\n` +
        `Size:               ${m.size_human || "N/A"}\n` +
        `Quantization:       ${m.quantization || "N/A"}\n` +
        `Vision:             ${m.vision ? "Yes" : "No"}\n` +
        `Reasoning:          ${m.reasoning ? "Yes" : "No"}\n` +
        `Architecture:       ${m.architecture || "N/A"}`
    );
}
