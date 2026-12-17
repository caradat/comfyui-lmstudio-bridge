/**
 * LM Studio Custom Dropdown Widget — Reusable Component
 *
 * A div-based dropdown that respects container width (unlike native <select>).
 * Designed for ComfyUI custom nodes with addDOMWidget().
 *
 * Usage:
 *   const dropdown = new LMDropdown({
 *       wrapperClass: "lm-dropdown-wrapper",
 *       inputPlaceholder: "Select...",
 *       onSelected: (item) => { ... }
 *   });
 *
 *   const container = dropdown.create();  // build DOM
 *   parent.appendChild(container);        // attach to DOM
 *   dropdown.setItems(models);        // populate
 *   dropdown.select("key");           // set selection
 */

/**
 * @typedef {Object} DropdownItem
 * @property {string} key - Unique identifier
 * @property {string} [label] - Display text (auto-generated if missing)
 * @property {string} [title] - Tooltip text (defaults to key)
 */

class LMDropdown {
    /**
     * @param {Object} options
     * @param {string} [options.wrapperClass="lm-dropdown-wrapper"]
     * @param {string} [options.inputClass="lm-dropdown-input"]
     * @param {string} [options.inputPlaceholder="Select…"]
     * @param {string} [options.listClass="lm-dropdown-list"]
     * @param {string} [options.itemClass="lm-dropdown-item"]
     * @param {number} [options.maxLabelLength=35] - Truncate labels to this length
     * @param {function(DropdownItem): string} [options.labelFor] - Custom label generator
     * @param {function(DropdownItem): void} options.onSelected - Called when item selected
     */
    constructor(options) {
        this.wrapperClass = options.wrapperClass || "lm-dropdown-wrapper";
        this.inputClass = options.inputClass || "lm-dropdown-input";
        this.inputPlaceholder = options.inputPlaceholder || "Select…";
        this.listClass = options.listClass || "lm-dropdown-list";
        this.itemClass = options.itemClass || "lm-dropdown-item";
        this.maxLabelLength = options.maxLabelLength || 35;
        this.labelFor = options.labelFor || this._defaultLabelFor;
        this.onSelected = options.onSelected;

        this._items = [];
        this._selectedKey = "";
        this._isOpen = false;
        this._container = null;
    }

    /**
     * Default label formatter: shows key truncated.
     * Subclasses can override this or pass custom `labelFor`.
     *
     * @param {DropdownItem} item
     * @returns {string}
     */
    _defaultLabelFor(item) {
        return truncate(item.key, this.maxLabelLength);
    }

    /**
     * Create and return the dropdown DOM structure.
     * Does NOT attach to DOM — use `render()` to attach.
     *
     * @returns {HTMLElement}
     */
    create() {
        const wrapper = document.createElement("div");
        wrapper.className = this.wrapperClass;

        const input = document.createElement("input");
        input.className = this.inputClass;
        input.readOnly = true;
        input.placeholder = this.inputPlaceholder;
        input.title = "";
        input.setAttribute("aria-label", this.inputPlaceholder);
        input.setAttribute("aria-expanded", "false");

        const arrow = document.createElement("span");
        arrow.className = "lm-dropdown-arrow";
        arrow.textContent = "▼";

        const list = document.createElement("div");
        list.className = this.listClass;
        list.style.display = "none";

        wrapper.appendChild(input);
        wrapper.appendChild(arrow);
        wrapper.appendChild(list);

        this._input = input;
        this._arrow = arrow;
        this._list = list;
        this._container = wrapper;

        // --- Event wiring ---
        const toggle = () => this._toggle();
        input.addEventListener("click", (e) => { e.stopPropagation(); toggle(); });
        arrow.addEventListener("click", (e) => { e.stopPropagation(); toggle(); });
        list.addEventListener("click", (e) => { e.stopPropagation(); });
        this._onDocumentClick = (e) => {
            if (!wrapper.contains(e.target)) this.close();
        };
        document.addEventListener("click", this._onDocumentClick);

        return wrapper;
    }

    /**
     * Attach the dropdown to a parent container.
     *
     * @param {HTMLElement} parent
     */
    render(parent) {
        parent.appendChild(this._container);
    }

    /**
     * Set the list of items and re-render the dropdown options.
     *
     * @param {DropdownItem[]} items
     */
    setItems(items) {
        this._items = items || [];
        this._renderList();
        this._updateInput();
    }

    /**
     * Update the dropdown input placeholder.
     *
     * @param {string} placeholder
     */
    setInputPlaceholder(placeholder) {
        this._input.placeholder = placeholder;
        this._input.setAttribute("aria-label", placeholder);
    }

    /**
     * Select an item by key.
     *
     * @param {string} key
     */
    select(key) {
        this._selectedKey = key || "";
        this._updateInput();
        this._renderList();
    }

    /**
     * Get the currently selected key.
     *
     * @returns {string}
     */
    getSelectedKey() {
        return this._selectedKey;
    }

    /**
     * Get the currently selected item object.
     *
     * @returns {DropdownItem | undefined}
     */
    getSelectedItem() {
        return this._items.find((m) => m.key === this._selectedKey);
    }

    /**
     * Get all current items.
     *
     * @returns {DropdownItem[]}
     */
    getItems() {
        return this._items;
    }

    /**
     * Open the dropdown list.
     */
    open() {
        if (this._isOpen || !this._items.length) return;
        this._isOpen = true;
        this._list.style.display = "block";
        this._arrow.classList.add("open");
        this._input.setAttribute("aria-expanded", "true");
    }

    /**
     * Close the dropdown list.
     */
    close() {
        this._isOpen = false;
        this._list.style.display = "none";
        this._arrow.classList.remove("open");
        this._input.setAttribute("aria-expanded", "false");
    }

    /**
     * Release global listeners owned by the dropdown.
     */
    destroy() {
        if (this._onDocumentClick) {
            document.removeEventListener("click", this._onDocumentClick);
            this._onDocumentClick = null;
        }
        this.close();
    }

    /**
     * Check if dropdown is open.
     *
     * @returns {boolean}
     */
    isOpen() {
        return this._isOpen;
    }

    /**
     * Get the root container element.
     *
     * @returns {HTMLElement}
     */
    getContainer() {
        return this._container;
    }

    // --- Private methods ---

    _toggle() {
        if (this._isOpen) {
            this.close();
        } else {
            this.open();
        }
    }

    _renderList() {
        this._list.innerHTML = "";
        for (const item of this._items) {
            const el = document.createElement("div");
            el.className = this.itemClass;
            el.textContent = this.labelFor(item);
            el.title = item.title || item.key;
            el.dataset.key = item.key;
            if (item.key === this._selectedKey) {
                el.classList.add("selected");
            }
            el.addEventListener("click", (e) => {
                e.stopPropagation();
                this._selectedKey = item.key;
                this._updateInput();
                this._renderList();
                this.close();
                if (this.onSelected) this.onSelected(item);
            });
            this._list.appendChild(el);
        }
    }

    _updateInput() {
        const selected = this._items.find((m) => m.key === this._selectedKey);
        if (selected) {
            this._input.value = truncate(selected.key, 28);
            this._input.title = selected.key;
        } else {
            this._input.value = "";
            this._input.title = "";
        }
    }
}

/**
 * Truncate a string to a maximum length with ellipsis.
 *
 * @param {string} str
 * @param {number} maxLen
 * @returns {string}
 */
function truncate(str, maxLen) {
    if (!str) return "";
    return str.length > maxLen ? str.slice(0, maxLen) + "\u2026" : str;
}

export default LMDropdown;
