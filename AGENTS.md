# AGENTS.md — ComfyUI LM Studio Bridge

## Purpose and source of truth

This file is the agent entry point for the repository. Keep it concise: detailed rules
live in `.gigacode/rules/`, and detailed skills live in `.gigacode/skills/`.

- `.gigacode/` is the canonical, versioned source for rules and skill bodies.
- `.agents/skills/` contains small Kimi Code loaders that point to the canonical skill
  bodies. It must not become a second, diverging copy of the documentation.
- Paths in this file are relative to the repository root.
- Remaining tasks and the next-session handoff are in `START_HERE.md`.
- Gitea operations use the repository-root `gitea-agent-rules-kimi-code-gray-pc.md` as their
  only canonical contract.
- Code, comments, logs and user-facing node strings are English. Agent-facing rules and
  skills are also English; conversation with the user follows the user's language.

## Required reading before changes

Read `.gigacode/rules/LMBridge_Notes.md` and invoke `skill:lmstudio-bridge` before changing
node behavior, transport, configuration objects or frontend integration. In addition, load
every row that matches the work area. Do not make design decisions from memory or from
another project's rules.

| Work area | Required reading or action |
|---|---|
| Root `__init__.py`, `nodes/**`, backend structure | `.gigacode/rules/ComfyUI_Base.md`, then `skill:comfyui-backend` — relevant sections |
| `core/types.py`, node schemas, custom types, `NodeOutput` | `.gigacode/rules/ComfyUI_DATA.md`, then `skill:comfyui-data` — relevant sections |
| `core/client.py`, `core/models.py`, LM Studio payloads, loading, reasoning, SSE | `.gigacode/rules/LMSTUDIO-API.md`, then `skill:lmstudio-api` |
| `core/api.py`, `core/validation.py`, authentication or host handling | `.gigacode/rules/LMSTUDIO-API.md`, `skill:lmstudio-api`, and LMBridge security rules |
| `core/image.py` | LMBridge image-processing rules and `skill:lmstudio-api` for image input format |
| `web/**`, widgets, CSS, JS ↔ Python communication | Both ComfyUI JS digests, then `skill:comfyui-js` and `skill:comfyui-widgets` — relevant sections including cleanup |
| New project environment/bootstrap, IDE, Python, venv and interpreter configuration | `.gigacode/rules/ComfyUI_IDE.md`, then `skill:comfyui-ide` |
| Runtime audits, real ComfyUI startup, `/prompt`, mocks or browser verification | `.gigacode/rules/ComfyUI_Verification.md`, `skill:comfyui-ide` for paths, then `skill:comfyui-verification` |
| Commits, stage completion and commit messages | `gitea-agent-rules-kimi-code-gray-pc.md` |
| `AGENTS.md`, `.gigacode/**`, `.agents/**` | This file and LMBridge documentation-maintenance rules |

When a task explicitly requires a full audit, broader reading is allowed. Otherwise use
targeted skill sections instead of loading the entire ruleset or every node file at once.

## Skills

Project skills are `lmstudio-bridge`, `lmstudio-api`, `comfyui-backend`, `comfyui-data`,
`comfyui-js`, `comfyui-widgets`, `comfyui-ide` and `comfyui-verification`. Invoke the relevant
ones through the Skill tool when present in the available-skills catalog.

Each Kimi loader lives at `.agents/skills/<name>/SKILL.md` and points to the canonical body
at `.gigacode/skills/<name>/SKILL.md`. If the Skill tool or catalog entry is unavailable,
read the canonical body directly before doing work in that domain. Do not claim that a
skill was invoked when it was only read manually, and do not invoke names absent from the
current catalog.

## Engineering rules

- Preserve the layered architecture and typed config contracts documented in
  `LMBridge_Notes.md`.
- Keep reads targeted and changes scoped. Match the existing V3 ComfyUI idioms.
- Do not treat the known gaps documented in `skill:lmstudio-bridge` as intended behavior.
- Run the available relevant checks after changes. Do not claim a live ComfyUI or LM
  Studio verification unless the real scenario was executed.
- Do not create tests or other scaffolding in a project without an established test
  suite unless the user asks for it.
- After a completed stage, you may commit and push under the conditions in
  `gitea-agent-rules-kimi-code-gray-pc.md`. Never force-push or rewrite history without a separate direct
  user instruction.

## Session boundaries

- At session start, read `START_HERE.md` and inspect current Git state before changing code.
- On an explicit transition/new-session preparation request, follow `START_HERE.md` §6:
  finish the stage, update the plan, verify, commit/push and leave a reliable clean handoff.

## Documentation maintenance

- Update the owning rule and skill in the same change as the corresponding behavior.
  Keep adapted/live verification claims dated and identify where they were verified.
- Commit `.gigacode/` and `.agents/` documentation together with the related code when a
  commit is requested. `.gigaide/`, `.vscode/` and other local IDE state remain untracked.
- To add a skill, create the canonical `.gigacode/skills/<name>/SKILL.md`, then a loader
  at `.agents/skills/<name>/SKILL.md` with the same `name` and a pointer to the canonical
  body. Add the skill to the routing table above.
- To remove or rename a rule or skill, update every reference in this file, the loaders,
  `.gigacode/`, and the owning documentation in the same change.
