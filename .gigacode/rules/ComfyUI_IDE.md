---
apply: off
mode: all
---

# ComfyUI_IDE.md — local environment routing

**Kind:** compact routing rule. Load `skill:comfyui-ide` for Python, venv, package,
interpreter, import-path or IDE work.

- Keep development packages in the Git-ignored project `.venv`, managed with `uv`; never
  install them into global system Python.
- ComfyUI Desktop runs `C:\ComfyUI\frontend\.venv`. Runtime dependencies must be available
  there; the project `.venv` is not automatically used by custom-node imports.
- The backend source providing `comfy_api` is `C:\ComfyUI\backend\resources\ComfyUI`.
- Kimi Code does not require VS Code. VS Code settings are optional, local and unrelated to
  the ComfyUI runtime.

The complete commands and verification rules are in
`.gigacode/skills/comfyui-ide/SKILL.md`.
