---
apply: off
mode: all
---

# ComfyUI_Verification.md — runtime verification routing

**Kind:** compact routing rule. Load `skill:comfyui-verification` before runtime audits,
real ComfyUI startup, `/prompt` workflow checks, external-service mocks or browser UI
verification. Load `skill:comfyui-ide` as well when runtime paths or versions are unknown.

- Record the actual ComfyUI root, runtime Python, ComfyUI version and installed frontend
  package version. A requirement pin is not proof of the installed version.
- Do not call Ruff, `py_compile`, standalone imports or `define_schema()` runtime
  verification. They are preliminary evidence only.
- Test dynamic Combo values through ComfyUI's real prompt validator. Updating options in
  JavaScript does not update the Python schema used by server-side validation.
- Enforce host/security checks again at the execution boundary. UI and PromptServer route
  validation do not protect direct or linked workflow inputs. Disable or revalidate every
  redirect, test environment-only auth without serialized secrets and exercise response-size
  limits with both declared and chunked bodies.
- Use a real isolated ComfyUI server on a free loopback port with the custom node in a
  whitelist. Check `/object_info`, extension assets, `/prompt`, `/history` and negative
  validation responses.
- Use a controlled loopback mock for external load/unload or other destructive operations.
  Do not mutate real user models or services without explicit authorization.
- In browser checks verify both rendered DOM and the underlying Python widget. Exercise
  creation, explicit selection, missing saved values, refresh and full page reload.
- Close created tabs, stop test servers, delete unique uploaded fixtures and inspect
  `git status`. Confirm pre-existing user servers remain available.
- Report exact versions, dates, model/service IDs and which scenarios used mocks. Never
  convert historical or mocked checks into claims about the current live environment.

The full commands, workflow recipes, browser checklist, development pitfalls and reporting
template are in `.gigacode/skills/comfyui-verification/SKILL.md`.
