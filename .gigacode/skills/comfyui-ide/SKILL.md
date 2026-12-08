---
name: comfyui-ide
description: "Reusable ComfyUI custom-node environment bootstrap: runtime discovery, project uv venv, runtime dependencies, repository layout, IDE and PYTHONPATH, process secrets, isolated verification and current local installation snapshot."
type: prompt
whenToUse: When starting a ComfyUI node project, configuring Python, pip, uv, venv, VS Code, Ruff, imports, runtime dependencies, secrets, ComfyUI paths or local checks.
---

# comfyui-ide — ComfyUI project environment and bootstrap

## 1. Core policy: two environments, two owners

Every ComfyUI custom-node project has two independent Python environments:

| Environment | Owner and purpose | May contain |
|---|---|---|
| Project `.venv` | Repository-local development checks | Ruff, optional type/tools, lightweight project dependencies |
| ComfyUI runtime venv | The interpreter that actually imports and executes nodes | Runtime dependencies required by custom nodes |

**The project `.venv` is not automatically searched when ComfyUI imports a custom node.**
Installing a package only in the project venv does not make it available to the running
ComfyUI server.

Default rules:

- Manage the project venv with `uv`; keep it inside the repository and Git-ignored.
- Match the project venv Python major.minor to the actual ComfyUI runtime when practical.
- Never install project or development packages into global system Python.
- Do not install Ruff, test runners or other development tools into ComfyUI merely to run
  checks.
- Install runtime dependencies into the ComfyUI runtime only when they are genuinely missing.
- Do not upgrade ComfyUI, torch or already satisfied runtime packages as a side effect of
  custom-node work.
- Use explicit interpreter paths for package and verification commands; shell activation is
  optional and must not decide which environment receives packages.

## 2. Discover the actual ComfyUI runtime first

Do not assume `C:\ComfyUI`, a Desktop layout, a portable layout or a particular Python
version. Find and record:

1. ComfyUI root containing `main.py` and `comfy_api/`.
2. Runtime interpreter used by that installation, normally from its startup log or documented
   installation layout.
3. Runtime Python version.
4. ComfyUI version from `comfyui_version.py` or package metadata.
5. Installed frontend package version.
6. Frontend requirement separately if the manifest and installed package differ.

Example using the discovered runtime interpreter:

```bash
PYTHONDONTWRITEBYTECODE=1 '<runtime-python>' -c \
  "import sys, importlib.metadata as m; print(sys.version); print(m.version('comfyui-frontend-package'))"
```

Record this dated snapshot in the project's agent/environment documentation. Recheck it after
ComfyUI updates. A version inspection is not node runtime verification.

## 3. Repository location and initial layout

The simplest runtime layout is one authoritative repository directly in:

```text
<ComfyUI>/custom_nodes/<custom_node_folder>/
```

Avoid maintaining two independently edited copies. If development happens elsewhere and uses
a symlink/junction, verify that ComfyUI loads that exact working copy and that no second copy
of the node pack is registered.

Recommended starting layout:

```text
<custom_node_folder>/
├── __init__.py                 # comfy_entrypoint and optional WEB_DIRECTORY
├── nodes/                      # One V3 node per file + explicit aggregator
│   └── __init__.py
├── core/                       # Optional complex shared logic
├── web/                        # Optional JS/CSS frontend assets
├── requirements.txt            # Runtime dependencies only
├── pyproject.toml              # Package metadata and Ruff configuration
├── .gitignore
├── README.md
└── AGENTS.md                   # Optional project-specific agent routing
```

Use `skill:comfyui-backend` and `skill:comfyui-data` for node structure and schemas. Frontend
work additionally requires `skill:comfyui-js` and `skill:comfyui-widgets`.

Minimum `.gitignore` entries:

```text
.venv/
__pycache__/
*.py[cod]
.ruff_cache/
.pytest_cache/
.coverage
.vscode/
.idea/
.gigaide/
.env
*.log
```

Add project-specific generated outputs and credential-bearing local workflows. Do not ignore
canonical agent rules/skills merely because IDE state is ignored.

## 4. Create and use the project venv

Replace `3.13` with the discovered runtime major.minor. From the repository root in Windows
Git Bash:

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt ruff
.venv/Scripts/python.exe -c "import sys; print(sys.version); print(sys.executable)"
```

On POSIX, use `.venv/bin/python` in the explicit interpreter arguments.

Rules:

- Use `uv venv --python <version> .venv` for a new environment.
- Use `--clear` only when deliberately replacing an existing environment.
- Do not add system-site-packages as a hidden fallback.
- An existing `.venv` may have an older Python; verify rather than assuming it matches.
- Install each additional development tool explicitly:

```bash
uv pip install --python .venv/Scripts/python.exe <development-tool>
```

The system Python launcher may run standard-library TOML/JSON checks, but must not become a
global package-install target.

## 5. Dependencies and package metadata

`requirements.txt` is the runtime dependency manifest. Keep it minimal and canonical. Do not
request `comfy_api` or torch from PyPI: ComfyUI supplies its API and runtime ML stack.

Expose the same list through `pyproject.toml` rather than maintaining two diverging lists:

```toml
[project]
name = "your-comfyui-node-pack"
version = "0.1.0"
requires-python = ">=3.10"
dynamic = ["dependencies"]

[tool.setuptools.dynamic]
dependencies = { file = ["requirements.txt"] }

[tool.ruff]
target-version = "py310"
line-length = 88

[tool.ruff.lint]
select = ["E4", "E7", "E9", "F", "I"]
```

Adjust `requires-python` and Ruff target to project compatibility requirements. Registry
`[tool.comfy]` metadata is needed for publication, not for local node loading.

Install missing runtime dependencies with the discovered ComfyUI interpreter:

```bash
uv pip install --python '<runtime-python>' -r requirements.txt
```

Before doing so, check whether the runtime already provides the dependency. Never install
packages dynamically at node import/execution time and never edit the parent ComfyUI
installation's manifest just to document a custom-node requirement.

`pip install -e .` is not required for ComfyUI to load a repository from `custom_nodes`.
ComfyUI loads the folder and its `comfy_entrypoint`, not the project venv installation.

## 6. IDE, import resolution and standalone checks

Use the **project** `.venv` as the editor interpreter. Add the actual ComfyUI root to editor
analysis paths (`python.analysis.extraPaths` in optional VS Code settings) so `comfy_api`
resolves. IDE settings affect analysis only; they do not change runtime import paths.

VS Code is optional. Kimi Code does not require it. Keep `.vscode/` local unless a project
explicitly chooses shared editor configuration.

Node modules are ComfyUI plugins, not standalone applications:

- Do not run `python nodes/example.py` as the integration test.
- Do not add direct-run `if __name__ == "__main__"` blocks to production nodes.
- Do not expect standalone imports to initialize PromptServer or extension registration.

For deliberate pure-module checks, use the runtime interpreter and backend source:

```bash
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH='<ComfyUI-root>' \
'<runtime-python>' -c "from comfy_api.latest import io; print(io.__name__)"
```

A successful standalone import proves only that selected imports resolve. Real registration
requires ComfyUI startup.

## 7. Secrets and process environment

Environment variables consumed by nodes belong to the **ComfyUI server process**, not to the
project venv activation shell unless that same shell starts ComfyUI.

- Prefer server-side environment credentials over tokens stored in widget values.
- Widget tokens can be serialized into workflow JSON and read by other frontend extensions.
- Do not commit `.env`, real tokens or credential-bearing workflows.
- An extension does not load `.env` automatically unless it explicitly implements that
  behavior; document any such behavior and its security implications.
- Process-wide settings such as API token, transport scheme or CA bundle affect every node in
  that server process. Do not describe them as per-node settings.
- Keep TLS verification enabled. Use the standard `REQUESTS_CA_BUNDLE` for a custom CA rather
  than disabling verification.

For this repository's implementation, see `LMSTUDIO_API_TOKEN` and `LMSTUDIO_SCHEME` in the
README. Other projects should provide equivalent explicit contracts rather than silently
reading undeclared environment variables.

## 8. Interacting with ComfyUI during development

ComfyUI loads the custom-node folder and its V3 `comfy_entrypoint`. Python backend changes
normally require a ComfyUI restart. Frontend changes require a fresh extension load and often
a page reload; verify the actual served asset instead of assuming cache behavior.

Use two levels of runtime interaction:

1. **Isolated development server** on a free loopback port with only the target custom node in
   a whitelist. Use it for registration, `/object_info`, `/prompt`, mocks and browser checks.
2. **Normal user server** for the final intended scenario after isolated checks pass. Do not
   stop, reconfigure or mutate its models/services without authorization.

Load `skill:comfyui-verification` for the exact server command, workflow runner, mock-service,
live read-only, browser and cleanup recipes. Do not treat Ruff, `py_compile`, standalone
imports or `define_schema()` as real runtime verification.

## 9. Standard checks

Run static checks from the project venv:

```bash
.venv/Scripts/python.exe -m ruff check __init__.py core nodes
.venv/Scripts/python.exe -m ruff format --check __init__.py core nodes
```

Apply formatting only to intended files and review its diff. Run every node `define_schema()`
with the real runtime, then verify real ComfyUI registration and workflows.

Avoid interactive commands during automated checks. After a failure, inspect the actual error
and relevant source before retrying; do not repeatedly guess fixes. Inspect `git status` after
checks and remove only generated artifacts created by the task.

## 10. New-project bootstrap checklist

1. Discover and record the actual ComfyUI root, runtime Python, ComfyUI and frontend versions.
2. Create one authoritative node-pack repository under `custom_nodes` or configure a verified
   single linked working copy.
3. Create the minimal V3 package layout, `.gitignore`, `requirements.txt` and `pyproject.toml`.
4. Create a Git-ignored project `.venv` matching the runtime Python major.minor.
5. Install Ruff and development tools only into the project venv.
6. Verify that runtime dependencies already exist; install only missing ones into the actual
   ComfyUI runtime with an explicit interpreter.
7. Configure optional IDE interpreter/analysis paths; do not confuse them with runtime state.
8. Define secrets as ComfyUI process environment contracts and keep them out of workflows.
9. Implement one minimal V3 node and explicit extension registration.
10. Run Ruff and execute all schemas with the real runtime.
11. Start an isolated ComfyUI server; verify `/object_info`, assets and one real `/prompt`.
12. If the pack has frontend code, exercise creation, selection, reload and cleanup in a
    browser.
13. Record the verification evidence and remaining gaps in project documentation.
14. Stop test processes, close test tabs, remove temporary fixtures and inspect `git status`.

## 11. Common setup mistakes

| Mistake | Correct rule |
|---|---|
| Installing runtime packages only into project `.venv` | Install missing runtime dependencies into ComfyUI's interpreter |
| Installing Ruff into ComfyUI | Keep development tools in project `.venv` |
| Using global `pip install` | Always use an explicit uv/interpreter target |
| Assuming the venv Python matches | Print and record the actual versions |
| `pip install comfy_api` | Use the API supplied by the ComfyUI backend source |
| Running a node file directly | Start ComfyUI and exercise the registered node |
| Editing IDE paths to fix runtime imports | IDE analysis and runtime import paths are separate |
| Editing the parent ComfyUI dependency manifest | Keep custom-node requirements in the node repository |
| Keeping two editable copies in `custom_nodes` | Maintain one authoritative loaded working copy |
| Putting real credentials in widgets/workflows | Prefer server-process environment secrets |
| Claiming a successful import is runtime verification | Verify real server registration and `/prompt` execution |
| Auto-installing packages during node import | Declare and deliberately install dependencies beforehand |

## 12. Current repository installation snapshot

This section is local to `comfyui-lmstudio-bridge`; do not copy its paths into unrelated
projects as defaults.

Environment inspected on 2026-12-07:

| Component | Location or version |
|---|---|
| ComfyUI root and backend source | `F:\ComfyUI-Installs\ComfyUI (Dec26)\ComfyUI` |
| ComfyUI runtime interpreter | `F:\ComfyUI-Installs\ComfyUI (Dec26)\ComfyUI\.venv\Scripts\python.exe` |
| ComfyUI version | 0.47.3 (`comfyui_version.py`) |
| Runtime Python | 3.13.12 |
| Installed frontend package | 1.61.15 (`importlib.metadata.version`) |
| Frontend requirement in this installation | 1.59.15 (`requirements.txt`) |
| Project development interpreter | `<project>\.venv\Scripts\python.exe`, currently Python 3.12.11 |

The installed frontend version and the parent installation's requirement differ. Treat the
inspected package version as the runtime fact; do not change the parent installation's
manifest as part of custom-node documentation work.

For this installation, a standalone API import can be checked with:

```bash
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH='F:\ComfyUI-Installs\ComfyUI (Dec26)\ComfyUI' \
'/f/ComfyUI-Installs/ComfyUI (Dec26)/ComfyUI/.venv/Scripts/python.exe' \
  -c "from comfy_api.latest import io; print(io.__name__)"
```

Recheck this snapshot after updates. Do not turn it into a claim that a node pack has passed
runtime verification on these versions.
