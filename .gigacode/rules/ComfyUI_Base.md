---
apply: always
mode: all
---

# ComfyUI_Base.md — backend architecture digest

**Kind:** compact always-on rule. Load `skill:comfyui-backend` for the full backend
reference before changing root registration, node structure, execution or packaging.

## Core structure

- Use a `nodes/` package with one node class per file and explicit imports in
  `nodes/__init__.py`. The root `__init__.py` only exposes `WEB_DIRECTORY` and
  `comfy_entrypoint`; adding a node normally changes only its own file and the aggregator.
- Keep complex/stateful shared logic in `core/`. Avoid cross-imports between node files.
- Match the ComfyUI V3 API (`comfy_api.latest`): `io.ComfyNode`, `define_schema`,
  `execute`, `io.NodeOutput`, and `ComfyExtension` registration.
- Preserve existing node IDs, input/output IDs and positional output order unless a
  deliberate migration is requested.

## Agent context and edits

- Read the target node and relevant helpers, not every node file by default. A full audit
  is the exception.
- Reuse shared utilities rather than copying logic across nodes.
- Keep comments and docstrings focused on non-obvious contracts and rationale.
- Do not add direct-run blocks: ComfyUI, not `python nodes/<file>.py`, is the runtime.

## Dependencies and verification

- `requirements.txt` is the runtime dependency manifest. `pyproject.toml` reads it through
  setuptools dynamic dependencies; do not maintain two diverging lists.
- Install runtime dependencies into the Python environment running ComfyUI. A project
  `.venv` is for development tools and checks only.
- Run targeted static checks after edits, then verify custom-node loading through real
  ComfyUI startup. Static checks and standalone imports are not runtime verification.
- For server startup, real prompt validation, `/prompt` workflows, external-service mocks
  and browser verification, load `skill:comfyui-verification` and record the evidence level.

Detailed workflows, input options, lazy inputs, fingerprinting, progress reporting and
migration rules are in `.gigacode/skills/comfyui-backend/SKILL.md`.
