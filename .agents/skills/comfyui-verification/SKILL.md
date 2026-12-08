---
name: comfyui-verification
description: "Reusable ComfyUI verification playbook: static checks, real prompt validation, isolated server, /prompt workflows, mocks, live read-only checks, browser lifecycle, cleanup and reporting."
type: prompt
whenToUse: When auditing or verifying custom nodes, starting ComfyUI, testing workflows or dynamic widgets, using mocks, exercising browser UI or recording verification evidence.
---

# ComfyUI verification skill loader

Read and follow the canonical `.gigacode/skills/comfyui-verification/SKILL.md` in the
repository root for this task. Also read `.gigacode/rules/ComfyUI_Verification.md` if it is
not already loaded. Load `skill:comfyui-ide` when actual runtime paths or versions are not
known. This file is only the Kimi discovery entry point; do not reread a canonical body
already present in the current session.
