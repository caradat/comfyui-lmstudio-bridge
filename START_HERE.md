# Start here — ComfyUI LM Studio Bridge

This is the task plan for the next work session. It contains remaining optional work and the
current handoff. The audited Selector, SSRF, typed-config, lifecycle, progress, formatting,
transport-security and publication-cleanup fixes are implemented; use Git history for details.

## 1. Session-start protocol

At the start of every session:

1. Read `AGENTS.md`, `gitea-agent-rules-kimi-code-gray-pc.md` and the canonical
   `.gigacode/skills/lmstudio-bridge/SKILL.md`.
2. Read `.gigacode/skills/comfyui-verification/SKILL.md` before runtime checks.
3. Load only the other skills relevant to the task.
4. Inspect Git state and preserve user changes:

   ```bash
   git status -sb
   git log -1 --oneline
   git remote -v
   .venv/Scripts/python.exe -c "import sys; print(sys.version); print(sys.executable)"
   ```

5. Compare this plan with the actual repository and verification records before using it as
   task instructions.

## 2. Current state

- The implementation baseline before this publication stage was `a7d8618`
  (`docs: add session handoff and unified Gitea rules`). Use `git log -1` for the resulting
  commit after the stage is committed; do not hardcode an unknown future hash.
- `main` tracks `gitea/main`. GitHub and Gitverse contain an ancestor version and can be
  updated with a normal fast-forward push when publication is explicitly requested.
- The publication stage adds version 1.0.2 metadata, current screenshots, a Russian user guide,
  a Caradat page brief and an importable example workflow.
- Runtime cleanup centralizes unload transport, closes HTTP responses, preserves configs,
  removes sentinel model text and artificial delays, distinguishes load rejection from pending
  confirmation, migrates Selector to `nodeCreated`, preserves empty-catalog selections and
  exposes model-key input sockets on both config nodes.
- Real models were not loaded or unloaded. Runtime workflow checks used controlled local mocks;
  Selector screenshots also used a read-only live catalog.
- Actual verification environment on 2026-12-17: ComfyUI 0.47.5, runtime Python 3.13.12 and
  frontend 1.59.15. The project development venv remains Python 3.12.11 and is not the runtime.
- ComfyUI and LM Studio normally use ports 8188 and 1234. Use isolated test servers on
  different ports and stop them during cleanup.

## 3. Remaining optional tasks

### Task 1 — Recreate the project venv only when version matching is needed

**Priority:** low

The project venv uses Python 3.12.11 while the runtime uses 3.13.12. Recreate it deliberately
only if development checks need the same minor version:

```bash
uv venv --python 3.13 --clear .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt ruff
```

Use `--clear` only after confirming that replacement is intended.

### Task 2 — Verify live HTTPS/TLS

**Priority:** optional / requires an authorized TLS endpoint

`LMSTUDIO_SCHEME=https` and URL construction are checked, but no live TLS server was tested.
Use an authorized reverse proxy on an allowed host and verify authentication, certificate
validation and chat without disabling verification. Record endpoint/version and test date.

### Task 3 — Verify real Unload with explicit user approval

**Priority:** optional / destructive

Lifecycle load/unload verification is mock-only. Run it only when the user explicitly selects
a model instance that may be unloaded. Record its instance ID before and after, preserve all
other models and never unload the user's working instance implicitly.

### Task 4 — Streaming only if requested

**Priority:** optional / not a defect

The active Bridge path is non-streaming. Do not turn dormant SSE helpers into a user-facing
mode unless the user asks for streaming.

## 4. Verification contract

Run relevant checks for changed files:

```bash
.venv/Scripts/python.exe -m ruff check __init__.py core nodes
.venv/Scripts/python.exe -m ruff format --check __init__.py core nodes
node --input-type=module --check < web/model_selector.js
node --input-type=module --check < web/widgets/lm-dropdown.js
git diff --check
```

For runtime changes:

- Start isolated ComfyUI with this node in a whitelist and verify `/object_info`.
- Exercise real `/prompt` workflows against a controlled mock and inspect `/history`.
- Repeat live text/vision only when authorized and relevant.
- Use browser checks for frontend changes, including explicit selection, save and reload.
- Record exact versions and mock/live distinction in
  `.gigacode/skills/lmstudio-bridge/SKILL.md`.
- Stop test processes, close test tabs, delete unique fixtures and inspect `git status`.

For documentation changes, validate local links and example JSON. Keep the Caradat page brief
and screenshots synchronized with user-visible behavior.

## 5. Preparing a transition to a new session

When the user asks to prepare a transition, handoff or new session:

1. Finish the coherent stage and its checks. Do not commit partial or blocked work.
2. Stop test processes, close created tabs and remove generated fixtures.
3. Update this plan: remove completed items, preserve verification evidence in the owning
   skills, describe remaining work and the current tree.
4. Review status, diff and secrets; stage only files belonging to the stage and handoff.
5. Create one English commit and push to `gitea/main` under the canonical Gitea rules.
6. Verify local and remote `main` match and report checks, remaining tasks and unverified work.

The next agent must be able to start from `AGENTS.md`, this file and Git state without
reconstructing the previous conversation.

## 6. Completion rule

After a coherent stage and its checks, stage only that stage's files, write an English commit
message and push to `gitea/main` under `gitea-agent-rules-kimi-code-gray-pc.md`. Do not commit
partial implementation, unrelated user changes, secrets or generated artifacts.
