---
name: comfyui-ide
description: "Local development environment for this ComfyUI Desktop node: isolated uv virtualenv, Ruff, optional VS Code settings, backend PYTHONPATH, safe package installation and runtime verification."
type: prompt
whenToUse: When configuring Python, pip, uv, venv, VS Code, Ruff, imports, local checks, ComfyUI Desktop paths or runtime dependencies.
---

# comfyui-ide — Local development and runtime environments

## 1. Two environments with different purposes

**Project development:** `<project>/.venv`, managed with `uv`. Use it for Ruff,
syntax checks, lightweight imports and pure-module checks. It is local and Git-ignored.

**ComfyUI runtime:** `C:\ComfyUI\frontend\.venv`. ComfyUI Desktop runs this interpreter.
Custom-node dependencies must be available here at runtime; the project venv is not
automatically searched when ComfyUI imports the extension.

Never install project or development packages into global system Python. Do not install
Ruff or other development tools into the ComfyUI runtime merely to run checks.

## 2. Create and use the project environment

The project targets the same Python minor version as the current ComfyUI runtime (3.12).
From the repository root in Git Bash:

```bash
uv venv --python 3.12 --clear .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt ruff
```

Use `--clear` only when deliberately recreating the environment. No system-site-packages
fallback is needed. The system Python launcher (`py`) may be used for standard-library
TOML/JSON checks, but not for global package installation.

Verify the selected interpreter before Python or package commands:

```bash
.venv/Scripts/python.exe -c "import sys; print(sys.executable)"
```

Install packages only with an explicit interpreter:

```bash
uv pip install --python .venv/Scripts/python.exe <package>
```

## 3. Runtime dependencies

For this Desktop installation, the runtime interpreter is:

```text
C:\ComfyUI\frontend\.venv\Scripts\python.exe
```

If a required runtime dependency is genuinely missing, install `requirements.txt` into
that environment, not into system Python and not only into the project venv. Do not
reinstall satisfied dependencies or upgrade the runtime as a side effect of node work.

`comfy_api` is supplied by the ComfyUI backend source, not installed from PyPI. The
Desktop backend source is at `C:\ComfyUI\backend\resources\ComfyUI`.

## 4. Standalone imports and PYTHONPATH

Node files are ComfyUI plugins, not standalone applications. Do not run
`python nodes/bridge.py` and do not add `if __name__ == "__main__"` blocks.

For deliberate module checks outside the server, point the runtime interpreter at the
backend source and disable bytecode writes:

```bash
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH='C:\ComfyUI\backend\resources\ComfyUI' \
/c/ComfyUI/frontend/.venv/Scripts/python.exe -c "from comfy_api.latest import io; print(io.__name__)"
```

A successful standalone `comfy_api` import does not prove that the custom node can load:
registration and PromptServer state require the real ComfyUI startup path. Use a real
ComfyUI restart and startup log for the final integration check.

## 5. Checks and formatting

Run targeted checks from the project venv:

```bash
.venv/Scripts/python.exe -m ruff check __init__.py core nodes
.venv/Scripts/python.exe -m ruff format --check __init__.py core nodes
```

Apply formatting only to intended files and review its diff. Do not install a formatter,
linter or type checker globally. Do not claim runtime verification from Ruff, AST parsing,
py_compile or a standalone import alone.

Avoid executing commands that require interactive input. After a failed check, inspect
the actual error and relevant source before retrying; do not repeatedly guess fixes.

## 6. Optional VS Code setup

Kimi Code does not require VS Code. VS Code is optional for editing and graphical
debugging. Its `.vscode/` settings are local and Git-ignored.

The current workspace interpreter setting points to
`${workspaceFolder}\.venv\Scripts\python.exe`. `python.analysis.extraPaths` may point to
the Desktop backend source for import resolution. These settings affect editor analysis
only; they do not alter ComfyUI's runtime import path.

## 7. Code compatibility and review

- Keep source compatible with `requires-python = ">=3.10"` and the ComfyUI runtime.
- Prefer targeted edits, standard-library safe JSON parsing and explicit interpreters.
- Do not add placeholders, dead assignments or direct-run blocks to production nodes.
- Do not create a test suite or scaffolding without the user's request.
- After checks, inspect `git status` and remove generated artifacts not needed for the task.
