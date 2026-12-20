/**
 * LM Studio Model Selector — Custom JavaScript Widget
 *
 * Provides a custom dropdown (div-based) for selecting models
 * from LM Studio. Uses a reusable LMDropdown component.
 * Displays model info on selection.
 *
 * Registered through ComfyUI's nodeCreated hook and node.addDOMWidget().
 */

import { app } from "../../scripts/app.js";
import LMDropdown from "./widgets/lm-dropdown.js";

// Load CSS dynamically — ComfyUI does not auto-load .css files
if (!document.getElementById("lm-model-selector-css")) {
    const link = document.createElement("link");
    link.id = "lm-model-selector-css";
    link.rel = "stylesheet";
    link.href = new URL("./model_selector.css", import.meta.url).href;
    document.head.appendChild(link);
}

// Load shared dropdown CSS once
if (!document.getElementById("lm-dropdown-css")) {
    const link = document.createElement("link");
    link.id = "lm-dropdown-css";
    link.rel = "stylesheet";
    link.href = new URL("./widgets/lm-dropdown.css", import.meta.url).href;
    document.head.appendChild(link);
}

const NODE_ID = "caradat.LMStudioModelSelector";

app.registerExtension({
    name: "caradat.model_selector",

    async nodeCreated(node) {
        if (node.comfyClass !== NODE_ID && node.type !== NODE_ID) {
            return;
        }
        if (node.__lmSelectorInit) {
            return;
        }
        node.__lmSelectorInit = true;
        initModelSelectorWidget(node);
    },

    loadedGraphNode(node) {
        if (node.type === NODE_ID) {
            node._lmRefreshModels?.();
        }
    },
});

/**
 * Format label for dropdown item: "displayName (shortKey)".
 *
 * @param {object} model - Model data from API
 * @returns {string}
 */
function formatModelLabel(model) {
    const displayName = model.display_name || model.key;
    const shortKey = model.key.split("/").pop() || model.key;
    const label = displayName !== shortKey
        ? `${displayName} (${shortKey})`
        : displayName;
    return label;
}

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

    // Custom dropdown using reusable component
    const dropdown = new LMDropdown({
        inputPlaceholder: "Select a model…",
        maxLabelLength: 35,
        labelFor: formatModelLabel,
        onSelected: (item) => {
            selectModel(node, widget, infoDiv, statusDiv, item);
        },
    });

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "lm-refresh-btn";
    btn.textContent = "↻";
    btn.title = "Refresh model list";
    btn.setAttribute("aria-label", "Refresh model list");

    const dropdownContainer = dropdown.create();
    row.appendChild(dropdownContainer);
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
            onRemove: () => {
                widget._fetchController?.abort();
                node._lmRefreshModels = null;
                dropdown.destroy();
            },
        }
    );
    widget._value = "";
    widget._models = [];
    widget._fetchController = null;
    widget._populateGeneration = 0;

    btn.addEventListener("click", async () => {
        btn.classList.add("lm-loading");
        btn.textContent = "…";
        statusDiv.textContent = "Refreshing…";
        try {
            await populateCombo(node, widget, dropdown, infoDiv, statusDiv);
        } finally {
            btn.classList.remove("lm-loading");
            btn.textContent = "↻";
        }
    });

    node._lmRefreshModels = () =>
        populateCombo(node, widget, dropdown, infoDiv, statusDiv);
    node._lmRefreshModels();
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
        w.options.values = ["", ...w.options.values, key];
    }

    w.value = key + "\x00";
    w.value = key;
    node.setDirtyCanvas(true, true);
}

/**
 * Handle model selection from dropdown.
 *
 * @param {object} node - ComfyUI node instance
 * @param {object} widget - DOM widget object
 * @param {HTMLElement} infoDiv - Info panel element
 * @param {HTMLElement} statusDiv - Status element
 * @param {object} model - Selected model data
 */
function selectModel(node, widget, infoDiv, statusDiv, model) {
    widget._value = model.key;
    setSelectedKey(node, model.key);

    infoDiv.textContent = formatModelInfo(model);
    infoDiv.style.display = "block";
    statusDiv.textContent = `Selected: ${model.key}`;
    statusDiv.style.color = "";
}

/**
 * Fetch models from API and populate the dropdown list.
 *
 * @param {object} node - ComfyUI node instance
 * @param {object} widget - DOM widget object
 * @param {LMDropdown} dropdown - Dropdown component instance
 * @param {HTMLElement} infoDiv - Info panel element
 * @param {HTMLElement} statusDiv - Status element
 */
async function populateCombo(node, widget, dropdown, infoDiv, statusDiv) {
    widget._fetchController?.abort();
    const controller = new AbortController();
    const generation = widget._populateGeneration + 1;
    widget._populateGeneration = generation;
    widget._fetchController = controller;

    const host = node.widgets?.find((w) => w.name === "host")?.value || "localhost";
    const port = node.widgets?.find((w) => w.name === "port")?.value || 1234;
    const apiToken = node.widgets?.find((w) => w.name === "api_token")?.value || "";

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
            signal: controller.signal,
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
        if (widget._populateGeneration !== generation) {
            return;
        }

        const models = Array.isArray(data.models) ? data.models : [];
        const current = getSelectedKey(node);
        widget._models = models;

        if (!models.length) {
            dropdown.select("");
            dropdown.setItems([]);
            if (current) {
                dropdown.setInputPlaceholder(`Saved model unavailable: ${current}`);
                statusDiv.textContent = `Saved model not found: ${current}`;
                infoDiv.textContent =
                    `The saved model '${current}' is not available because this server ` +
                    "returned an empty catalog. The saved key has been preserved.";
                infoDiv.style.display = "block";
                setSelectedKey(node, current);
            } else {
                dropdown.setInputPlaceholder("No models available");
                statusDiv.textContent = "No models found in LM Studio";
                infoDiv.style.display = "none";
                setSelectedKey(node, "");
            }
            statusDiv.style.color = "#ff6b6b";
            return;
        }

        dropdown.setInputPlaceholder(`${models.length} model(s) available`);
        dropdown.setItems(models);

        const stillExists = models.find((m) => m.key === current);
        if (current && !stillExists) {
            dropdown.select("");
            dropdown.setInputPlaceholder(`Saved model unavailable: ${current}`);
            statusDiv.textContent = `Saved model not found: ${current}`;
            statusDiv.style.color = "#ff6b6b";
            infoDiv.textContent =
                `The saved model '${current}' is not available on this server. ` +
                "The saved key has been preserved; choose a model explicitly.";
            infoDiv.style.display = "block";
            setSelectedKey(node, current);
            return;
        }

        const target = stillExists || models[0];

        dropdown.select(target.key);
        selectModel(node, widget, infoDiv, statusDiv, target);
    } catch (error) {
        if (error.name === "AbortError" || widget._populateGeneration !== generation) {
            return;
        }
        widget._models = [];
        dropdown.setItems([]);
        infoDiv.style.display = "none";
        statusDiv.textContent = error.message;
        statusDiv.style.color = "#ff6b6b";
    } finally {
        if (widget._populateGeneration === generation) {
            widget._fetchController = null;
        }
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
