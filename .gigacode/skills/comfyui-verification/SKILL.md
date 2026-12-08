---
name: comfyui-verification
description: "Reusable ComfyUI custom-node verification: static checks, real prompt validation, isolated ComfyUI server, /prompt and /history workflows, external-service mocks, live read-only checks, browser UI lifecycle, cleanup and evidence reporting."
type: prompt
whenToUse: When auditing or verifying custom nodes, starting ComfyUI, testing /prompt workflows, checking dynamic widgets, using external-service mocks, exercising frontend behavior or writing verification records.
---

# comfyui-verification — Custom-node verification and development recipes

## 1. Purpose and evidence discipline

Use this skill for repeatable verification of ComfyUI extensions in this repository and in
other custom-node projects. Adapt node IDs, folder names, endpoints and ports to the target
project; do not copy LM Studio-specific assertions as universal ComfyUI behavior.

The methods below were exercised in this repository on 2026-12-07 with ComfyUI 0.47.3,
runtime Python 3.13.12 and frontend 1.61.15. They include real server, real `/prompt`
workflows, controlled external-service mocks, real LM Studio text/vision generation and
browser UI interaction.

Never upgrade the evidence level in a report:

| Evidence | What it proves | What it does not prove |
|---|---|---|
| Ruff / syntax / formatting | Static consistency | Imports, registration or execution |
| Standalone module import | Selected imports resolve | PromptServer registration |
| `define_schema()` | Schema construction succeeds | Full node loading or prompt validation |
| Real `validate_prompt()` | Server-side validation accepts/rejects a prompt | Successful execution |
| Mocked function/session checks | A precise branch and payload contract | Real HTTP/server behavior |
| Real ComfyUI + mock service | Registration, validation, execution and HTTP integration | External service compatibility |
| Real ComfyUI + live service | Current external protocol and workflow behavior | Frontend rendering unless browser-checked |
| Browser interaction | Actual rendered lifecycle and widget synchronization | Backend paths not exercised by the workflow |

## 2. Establish the environment baseline

Identify the actual installation rather than assuming Desktop paths. Record:

- ComfyUI root containing `main.py` and `comfy_api/`;
- runtime interpreter used by that root;
- ComfyUI version from `comfyui_version.py` or package metadata;
- runtime Python version;
- installed frontend version from `importlib.metadata.version`;
- frontend requirement separately if it differs from the installed package.

Example with the runtime interpreter:

```bash
PYTHONDONTWRITEBYTECODE=1 '<ComfyUI>/.venv/Scripts/python.exe' -c \
  "import sys, importlib.metadata as m; print(sys.version); print(m.version('comfyui-frontend-package'))"
```

A manifest such as `requirements.txt` can differ from the installed runtime. Record both;
do not modify the parent installation merely to make documentation look consistent.

Check which loopback ports are occupied before starting test processes. Keep the user's
existing ComfyUI and external service running on their original ports.

## 3. Static and isolated checks

### 3.1 Standard static checks

From the custom-node repository:

```bash
.venv/Scripts/python.exe -m ruff check __init__.py core nodes
.venv/Scripts/python.exe -m ruff format --check __init__.py core nodes
node --input-type=module --check < web/model_selector.js
node --input-type=module --check < web/widgets/lm-dropdown.js
git diff --check
```

Adapt file names to the project. Apply formatting only to intended files and review the
result. If the full format check was already red in untouched files, run a passing check on
the changed set and report the pre-existing remainder instead of silently reformatting the
whole project.

For dependency review, run an isolated audit when available, for example
`uvx pip-audit -r requirements.txt`. Record the requirements/runtime scope and audit date.
A missing audit tool or failed resolution is not a clean vulnerability result; report it
explicitly rather than adding audit dependencies to the production runtime.

For documentation changes, also check fenced blocks and local links. Do not create a test
suite or scaffolding in a project without one unless the user requested it; inline runtime
checks are sufficient for targeted verification.

### 3.2 Execute every schema with the real runtime

Import each node module with the ComfyUI runtime and call `define_schema()`. Check expected
node IDs, input counts, output counts and positional output order. This catches constructor
errors that `py_compile` cannot see.

When import-time PromptServer route registration prevents standalone package import, an
inline fake package can isolate pure modules:

```python
package = types.ModuleType("audit_bridge")
package.__path__ = [str(project_root)]
sys.modules[package.__name__] = package
for name, directory in [("audit_bridge.core", project_root / "core"),
                        ("audit_bridge.nodes", project_root / "nodes")]:
    module = types.ModuleType(name)
    module.__path__ = [str(directory)]
    sys.modules[name] = module
# Load selected modules with importlib.util.spec_from_file_location().
```

This is only a schema/module check. A real server must still verify root entrypoint,
extension registration and PromptServer routes.

### 3.3 Use ComfyUI's real validator for dynamic values

For dynamic Combo inputs, calling the node's own `validate_inputs()` is not enough. Exercise
`execution.validate_prompt()` with the actual node class in `nodes.NODE_CLASS_MAPPINGS`:

```python
node_id = "example.DynamicSelector"
comfy_nodes.NODE_CLASS_MAPPINGS[node_id] = DynamicSelectorNode
prompt = {"1": {"class_type": node_id, "inputs": {
    "host": "localhost", "port": 1234, "model_key": "vendor/model",
}}}
result = asyncio.run(execution.validate_prompt("audit", prompt, None))
assert result[0] is True
```

Also assert invalid hosts, missing required values and out-of-range values are rejected.
Replace network functions with fakes for execution-boundary tests; a name such as
`example.com` must never cause a real external request during the check.

## 4. Run an isolated real ComfyUI server

Generalized Git Bash recipe:

```bash
PYTHONDONTWRITEBYTECODE=1 '<ComfyUI>/.venv/Scripts/python.exe' '<ComfyUI>/main.py' \
  --cpu --listen 127.0.0.1 --port 8189 --disable-auto-launch --disable-metadata \
  --disable-all-custom-nodes --whitelist-custom-nodes <custom_node_folder> --log-stdout
```

- Choose a free port; `8189` is an example, not a requirement.
- `--cpu` avoids unnecessary GPU allocation for API/widget tests.
- Whitelist only the target custom node when practical to reduce unrelated startup noise.
- Run it as a managed background task and stop that task during cleanup.
- Read startup errors, but use HTTP behavior as the registration proof.

Check readiness, then verify `/object_info`:

```python
with urllib.request.urlopen("http://127.0.0.1:8189/object_info") as response:
    info = json.load(response)
assert expected_node_ids <= set(info)
for node_id in expected_node_ids:
    assert len(info[node_id]["output"]) == expected_output_counts[node_id]
```

Check frontend resources without inserting `WEB_DIRECTORY` into the URL:

```text
/extensions/<custom_node_folder>/<file.js>
/extensions/<custom_node_folder>/<file.css>
```

For a `web/` directory, `/extensions/<folder>/web/file.js` is wrong.

Exercise custom PromptServer routes directly with valid and invalid JSON payloads. For a
model/catalog route, assert a controlled mock catalog is returned and a public/disallowed
host receives HTTP 400. Route-level security checks are necessary but do not replace the
execution-boundary checks in each network-capable node.

## 5. Exercise real `/prompt` workflows

POST `{"prompt": prompt}` to `/prompt`, then poll `/history/<prompt_id>` until the entry is
complete. Assert `status.status_str == "success"`; HTTP 200 from `/prompt` alone only means
the prompt was queued.

Minimal runner pattern:

```python
status, data = post_json("/prompt", {"prompt": prompt})
assert status == 200, data
prompt_id = data["prompt_id"]
for _ in range(90):
    _, history = get_json("/history/" + prompt_id)
    if prompt_id in history:
        entry = history[prompt_id]
        assert entry["status"]["status_str"] == "success", entry
        break
    time.sleep(0.25)
else:
    raise AssertionError("workflow timed out")
```

Important execution-graph rules:

- Include an output node (`is_output_node=True`) or another valid output target. A helper or
  intermediate node without an output consumer can be pruned and never execute.
- A downstream output node can consume a custom config output while causing upstream chat or
  lifecycle nodes to run.
- Inspect `history[...]["outputs"][node_id]["text"]` for `ui.PreviewText` evidence. Data
  outputs are not all serialized into history as plain values.
- Test negative prompts too: a disallowed host or invalid widget should return HTTP 400 and
  must not reach the mocked network function.
- For config chains, verify every link's output index, not only custom type names.

Useful deterministic scenarios:

1. Dynamic selector with a non-empty key.
2. Public/disallowed host rejected before execution.
3. Config producer → main node → downstream output node.
4. Explicit external load followed by fresh confirmation.
5. Destructive operation against a mock, followed by a downstream operation that proves the
   returned passthrough object is usable.
6. Real text/vision markers against a live service when authorized.

## 6. Use controlled external-service mocks

Bind mock servers to `127.0.0.1` and a free high port. A mock should implement only the
required protocol surface and keep explicit state. For an LM Studio-style service this means:

- `GET /api/v1/models` with model keys, capabilities and `loaded_instances`;
- `POST /api/v1/chat` with deterministic markers such as `MOCK_OK` and `MOCK_VISION`;
- `POST /api/v1/models/load` and `/unload` that change only mock state;
- structured 400 responses with `message`, `code` and `param` for error-path checks.

Do not log Authorization headers, tokens or full base64 bodies. Log only model key, image
count and state transitions needed for assertions.

Mock recipes worth reusing:

- Start with one loaded text model, one loaded vision model and one unloaded model.
- Verify explicit load changes `loaded_instances` and fresh polling observes it.
- Verify unload affects only the mock and downstream passthrough data can reload the mock.
- Return a validation error and assert the client does not blindly retry it.
- Return a model-loading error and assert the bounded retry policy separately.
- Simulate accepted-but-unconfirmed state and assert the UI reports a warning, not success.

A real ComfyUI workflow against a mock verifies much more than calling a client helper:
registration, validation, graph execution, HTTP transport, cache behavior and outputs.

## 7. Live external-service verification

Start read-only:

1. Query the model/service catalog.
2. Identify an already loaded suitable model or existing resource.
3. Record service version when available, model/resource ID, capabilities and date.
4. Use non-persistent modes such as `store=false` where supported.
5. Do not load, unload, delete or overwrite user resources without explicit authorization.

For generation checks use small bounded outputs and deterministic instructions. A real text
marker and a simple solid-color vision image are effective. For an uploaded image:

- generate a unique filename;
- verify no existing file is overwritten;
- use a built-in `LoadImage` node to exercise the real image pipeline;
- delete exactly that unique file in `finally`;
- assert removal.

Example evidence from this repository: the already loaded `gemma-4-12b-it@q6_k_xl` returned
`BRIDGE_LIVE_OK` and recognized a red image as `red`, both with `store=false` and no real
load/unload. This is dated repository evidence, not a universal model guarantee.

## 8. Browser verification recipe

Use the available browser on the isolated server. Show the tab when the user asked to watch.
A browser check should cover both DOM and canvas behavior.

### 8.1 Creation and initial load

- Open a blank workflow in the test server.
- Find the node in Node Library and add it to the graph.
- Confirm the custom DOM widget exists, CSS applied and initial server data loaded.
- Confirm the Python-declared widget behind the custom UI contains the same selected value.
- If Node Library creates multiple instances from a single/double-click sequence, recognize
  the test artifact; do not mistake it for a node registration duplicate.

### 8.2 Selection and refresh

- Change host/port or other connection values and refresh.
- Open the custom dropdown and select an item explicitly.
- Assert status and capability text update.
- Assert the underlying Python Combo/value also updates; rendered custom text alone is not
  sufficient.
- Close behavior matters: a single-select dropdown should close and not cover refresh.
- Trigger overlapping refreshes when practical and verify stale responses cannot overwrite
  newer state.

Canvas/Vue overlays can make DOM `fill()` fail even though the widget works for users. Use a
fresh visual snapshot and normal click/keyboard input on the visible canvas control. Record
this as an automation constraint, not automatically as an application bug.

### 8.3 Saved-state and lifecycle checks

- Save or preserve a selected key, then switch to a server where it is missing.
- Assert the old key is preserved and explained; do not silently select the first model.
- Select a valid value explicitly, reload the whole page and wait for post-configuration
  data. Assert selection is restored without a false missing/error flash.
- Repeat global node-definition refresh and subgraph navigation when the extension uses
  dynamic options or nested graphs.
- Remove a node and verify global listeners/resources are released when observable.

Do not claim console inspection unless the browser tool actually exposed the console. DOM,
visual, network and workflow evidence should be named separately.

## 9. Development recipes derived from audit findings

### 9.1 Dynamic Combo values

ComfyUI server validation compares a Combo value against the **Python schema's options**.
Changing `widget.options.values` in JavaScript does not change that server schema. A static
`options=[""]` therefore rejects every non-empty dynamic key unless the node defines an
appropriate validation contract.

Recipe:

- keep the Python widget as the serialized source of truth;
- override V3 `validate_inputs` to validate the dynamic key itself instead of the static stub;
- remember that inputs named by custom validation skip corresponding default checks;
- manually preserve host, port, range and key validation;
- revalidate in `execute` because linked values and direct calls bypass early constants-only
  validation;
- confirm through real `validate_prompt()` and a real `/prompt` workflow.

### 9.2 Security belongs at the execution boundary

Do not rely only on a DOM widget or PromptServer endpoint for host restrictions. Every
network-capable node must validate normalized execution inputs before transport.

Use one URL builder. IPv6 literals require brackets (`http://[::1]:1234`), and regex-based
private IPv4 checks still need octet range validation. Add positive and negative tests for
localhost, private IPv4, IPv6 loopback, public hosts and malformed addresses.

Reusable security checks from the 2026-12-08 audit patch:

- Disable redirects or validate every hop. Use a local redirect endpoint plus a second local
  listener and assert the second listener receives no request after a 3xx response.
- Test server-side environment auth with an empty widget token and a mock that requires the
  expected Bearer value. Assert the token does not appear in logs or serialized widget values.
- If an environment scheme is supported, assert `https` URL construction and invalid-scheme
  rejection; do not claim live TLS verification without a real TLS server.
- Require `application/json` and a top-level object on custom PromptServer routes. Verify
  wrong media types and `[]`, `null`, string bodies return controlled 4xx responses.
- Exercise both declared (`Content-Length`) and chunked/streaming responses over the limit.
  Confirm bounded readers stop reading and error diagnostics can safely reuse cached bodies.
- Enable debug mode with small and large image data URLs and assert neither complete nor
  partial base64 content is printed.
- Treat Origin/CORS middleware as a separate layer. Test with and without Origin, but do not
  claim CSRF solely because a route parses JSON when the host middleware rejects cross-origin
  requests.

### 9.3 `AnyType` erases wire-type identity

An `AnyType` input can carry unrelated dictionaries with the same common key. Never treat a
dictionary as a specific typed config merely because it contains `model_key`, `id` or another
shared field.

For behavior tied to a typed config, accept the actual dataclass or an exact dictionary shape
matching its fields. Otherwise pass the value through unchanged. Test an inference-shaped or
arbitrary dictionary explicitly to prove it cannot trigger lifecycle side effects.

### 9.4 External lifecycle state and caches

- `load accepted` is not `model loaded and confirmed`.
- Return success only after a fresh confirmation read; expose unconfirmed state as a warning.
- Before unload/delete operations, bypass cached state and obtain a fresh snapshot.
- Invalidate relevant caches after state changes and use fresh reads for confirmation.
- Do not create duplicate external instances because a stale cache said “not loaded”.

### 9.5 HTTP errors and retries

Preserve bounded server details (`message`, `code`, `param`) without secrets. Retry only
identifiable transient/model-loading responses; do not retry every HTTP 400, because invalid
reasoning, payload and enum values are permanent validation errors. Close retry responses
before repeating a streaming request.

### 9.6 Frontend creation versus workflow restoration

`nodeCreated` / `onNodeCreated` can run before saved widget values are restored. A fast fetch
can therefore select a default and overwrite the workflow before configuration completes.

Recipe:

- initialize the widget during creation;
- use `loadedGraphNode(node)` or the appropriate post-configuration hook for a refresh that
  must see saved values;
- abort the initial request when the post-configuration refresh starts;
- use `AbortController` plus a monotonically increasing generation guard;
- ignore stale responses in both success and error paths;
- do not fix lifecycle races with arbitrary `setTimeout` delays.

### 9.7 Widget persistence and UX

- Use DOM `getValue`/`setValue` when the DOM widget's own value must round-trip.
- Use `node.properties` / `graph.extra` for other persisted extension data.
- Treat ad hoc `node._data` as a runtime cache, not persistence.
- A missing saved selection should produce an actionable error and preserve user intent.
- Close single-select popups after selection and remove global listeners on owner removal.
- Load CSS with module-relative URLs; do not hardcode a `/web/` segment.

### 9.8 Progress and output nodes

Keep progress state scoped to an execution when concurrent runs are possible. Module-global
progress dictionaries can leak state between requests. Do not add artificial sleeps merely
to make a progress bar visible. Set `is_output_node=True` for side effects or explicit
partial-execution targets, not simply because a node is last in a branch.

## 10. Cleanup is part of verification

After checks:

- stop only the background server/mock tasks created for the audit;
- close only browser tabs created for the audit;
- delete unique uploaded fixtures and temporary files created by the checks;
- verify test ports are free and the user's original servers remain available;
- run `git status` and remove generated artifacts not needed for the task;
- do not revert unrelated user changes or documentation edits.

## 11. Verification record template

Record concise evidence in the owning project skill:

```text
Date and repository:
ComfyUI / Python / frontend versions:
External service and model/resource IDs:
Static checks:
Real validator scenarios:
Real ComfyUI /object_info and asset checks:
Real /prompt workflows (mark mock or live):
Browser creation/selection/reload/cleanup scenarios:
Real state-changing operations (or explicitly “none”):
Temporary files/processes cleanup:
Remaining unverified or known gaps:
```

Distinguish “environment inspected”, “mocked runtime checks”, “real server with mock service”,
“real live service” and “browser verified”. Preserve historical reports with their original
versions; never relabel them as current verification.

## 12. Official references

- Custom nodes: https://docs.comfy.org/custom-nodes/intro
- V3 migration: https://docs.comfy.org/custom-nodes/v3_migration
- JavaScript hooks: https://docs.comfy.org/custom-nodes/js/javascript_hooks
- Widget system migration: https://docs.comfy.org/custom-nodes/js/widgets-migration
- Serialization migration: https://docs.comfy.org/custom-nodes/js/serialization-callbacks-migration
- Connection callbacks: https://docs.comfy.org/custom-nodes/js/connection-callbacks-migration
- Subgraphs: https://docs.comfy.org/custom-nodes/js/subgraphs
