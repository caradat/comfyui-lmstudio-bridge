---
apply: off
mode: all
---

# ComfyUI_IDE.md — project environment and bootstrap routing

**Kind:** compact routing rule. Load `skill:comfyui-ide` when starting a ComfyUI custom-node
project or changing Python, venv, packages, interpreter, import paths, secrets or IDE setup.

- Keep two environments separate: a Git-ignored project `.venv` for development tools/checks
  and the actual ComfyUI runtime environment for node dependencies. Installing into the
  project venv never makes a package available to ComfyUI.
- Discover the actual ComfyUI root, runtime interpreter, Python, ComfyUI and installed
  frontend versions before choosing paths or commands. Do not assume a Desktop layout.
- Manage the project venv with `uv`, match the runtime Python major.minor and use explicit
  interpreter paths. Never install project tools globally or Ruff into the ComfyUI runtime.
- Keep one authoritative node-pack working copy under `custom_nodes` or a verified single
  linked copy. ComfyUI loads the folder/`comfy_entrypoint`; editable pip installation and
  direct node-file execution are not the runtime mechanism.
- Runtime dependencies belong in `requirements.txt` and the actual runtime only when missing.
  Do not install `comfy_api` from PyPI, auto-install at import time or modify the parent
  ComfyUI manifest.
- Editor interpreter/analysis paths do not change runtime imports. Standalone imports are not
  registration verification.
- Secrets belong to the ComfyUI server process environment. Widget credentials may be
  serialized into workflows; `.env` is not auto-loaded by default.
- Load `skill:comfyui-verification` for isolated startup, `/object_info`, `/prompt`, mocks,
  browser checks and cleanup after static/schema checks.

Current local snapshot (2026-12-17): ComfyUI root and backend source are
`F:\ComfyUI-Installs\ComfyUI (Dec26)\ComfyUI`; runtime Python is 3.13.12, ComfyUI 0.47.5 and
installed frontend 1.59.15. The project venv remains Python 3.12.11. These are local facts,
not defaults for other projects.

The complete reusable bootstrap commands, layout, checklist and common mistakes are in
`.gigacode/skills/comfyui-ide/SKILL.md`.
