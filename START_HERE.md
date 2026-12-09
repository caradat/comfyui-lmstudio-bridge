# Start here — ComfyUI LM Studio Bridge

This is the task plan for the next work session. It contains only remaining, optional or
low-priority work. The audited Selector, SSRF, typed-config, lifecycle, progress, formatting
and transport-security fixes are already implemented and verified; do not repeat them.

## 1. Session-start protocol

At the start of every session, read the documents below before changing code. Use the plan to
restore context quickly, then verify it against the actual repository and runtime. Do not read
every source file merely to “get oriented”.

1. `AGENTS.md` — project routing and engineering boundaries.
2. `gitea-agent-rules-kimi-code-gray-pc.md` — Git/Gitea workflow and publication rules.
3. `.gigacode/skills/lmstudio-bridge/SKILL.md` — implementation contracts and verification
   records.
4. `.gigacode/skills/comfyui-verification/SKILL.md` — reusable verification recipes.
5. Relevant skills from the current task only: `comfyui-backend`, `comfyui-data`,
   `comfyui-ide`, `comfyui-js`, `comfyui-widgets`, `lmstudio-api`.

Then:

- inspect `git status -sb`, the latest commit and remotes;
- identify committed versus uncommitted work and preserve all user changes;
- compare this plan with the current code and verification records;
- correct stale plan items before using them as task instructions;
- inspect actual runtime paths/versions only when the task needs execution.

## 2. Current state

- Implementation baseline before the documentation handoff:
  `412a998d68d6c27f218f3f0465f9123370ea870d`
  (`fix: harden node workflows and transport security`).
- The transition stage unifies Git/Gitea guidance, removes redundant companions and adds this
  session protocol. The latest transition commit is obtained with `git log -1`; do not hardcode
  an unknown future hash here.
- `main` tracks `gitea/main`. After the transition, verify that local and remote `main` match
  and that no implementation changes remain uncommitted.
- Do not recreate `GIT.md`, `Git.md` or `Gitea.md` companion documents.
- ComfyUI 0.47.3, runtime Python 3.13.12, frontend 1.61.15.
- Project `.venv` is Python 3.12.11 and is not the ComfyUI runtime.
- ComfyUI and LM Studio normally use ports 8188 and 1234. Use isolated test servers on
  different ports and stop them during cleanup.
- Real user models must not be loaded or unloaded without explicit permission.

Before editing, run:

```bash
git status -sb
git log -1 --oneline
git remote -v
.venv/Scripts/python.exe -c "import sys; print(sys.version); print(sys.executable)"
```

## 3. Recommended next stage

### Task 1 — Centralize unload transport

**Priority:** medium
**Location:** `nodes/unload_models.py`, `core/client.py`

Move unload HTTP request construction and execution into the transport layer while preserving
the public node schema, output order, keep-model behavior, fresh reads, error messages and
`finally` response cleanup.

Acceptance:

- Node orchestration and transport responsibilities match `LMBridge_Notes.md`.
- `allow_redirects=False`, Bearer auth, bounded connect/read timeouts and 3xx rejection remain.
- Unload returns the same declared outputs and preserves valid full Load Config passthrough.
- Mock unload and downstream reload pass on real ComfyUI `/prompt` workflows.

### Task 2 — Replace sentinel model output

**Priority:** medium
**Location:** `nodes/bridge.py:879`

Replace `No reasoning generated.` and `No message generated.` with an empty string or a
separate explicit diagnostic that cannot be mistaken for model output. Preserve six declared
outputs and response/error dictionary contracts.

Acceptance:

- Empty reasoning/message cases are distinguishable from real model text and critical errors.
- No new sentinel prose is emitted as model content.
- Text, vision, reasoning-off and error workflows return the expected shapes.

### Task 3 — Review artificial delays

**Priority:** low
**Location:** `nodes/bridge.py`, `nodes/unload_models.py`

Bridge sleeps for about 0.5 seconds after every ensure-loaded path, and Unload waits 10 seconds
by default. Review whether each delay has a demonstrated lifecycle requirement. Progress
should represent actual work rather than artificial waiting.

Acceptance:

- No unnecessary delay is added to an already-loaded model path.
- Any retained delay has a concrete reason and does not fabricate progress.
- Loaded, loading-accepted, unconfirmed and unloaded states remain distinguishable.

## 4. Optional tasks

### Task 4 — Recreate the project venv with runtime-matched Python

**Priority:** low / only for version-matched checks

Recreate `.venv` deliberately with Python 3.13 if development checks need to match the current
runtime. Do not recreate it merely as a cleanup ritual and do not install development tools
into ComfyUI's runtime.

Acceptance:

```bash
uv venv --python 3.13 --clear .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt ruff
.venv/Scripts/python.exe -c "import sys; print(sys.version); print(sys.executable)"
```

Use `--clear` only after confirming that replacement is intended.

### Task 5 — Verify live HTTPS/TLS

**Priority:** optional / requires a real TLS endpoint

`LMSTUDIO_SCHEME=https` and URL construction are verified, but no live TLS server was tested.
Set up an authorized TLS reverse proxy on an allowed host and verify authentication, certificate
validation and chat without disabling verification. Record endpoint/version and test date.

### Task 6 — Verify real Unload with explicit user approval

**Priority:** optional / destructive

Current load/unload verification is mock-only. Do this only when the user explicitly selects a
model instance that may be unloaded. Record its instance ID before and after, preserve all
other models and never unload the user's working instance implicitly.

### Task 7 — Streaming only if requested

**Priority:** optional / not a defect by itself

The active Bridge path is non-streaming. Do not turn dormant SSE helpers into a user-facing
mode unless the user asks for streaming. Existing SSE work covers fallback event types,
bounded event data, dynamic progress and terminal-only 1.0.

## 5. Verification contract for the next stage

Run the relevant checks for the files changed:

```bash
.venv/Scripts/python.exe -m ruff check __init__.py core nodes
.venv/Scripts/python.exe -m ruff format --check __init__.py core nodes
node --input-type=module --check < web/model_selector.js
node --input-type=module --check < web/widgets/lm-dropdown.js
git diff --check
```

For runtime changes:

- Execute all affected `define_schema()` functions with the real runtime.
- Start isolated ComfyUI with this node in a whitelist and verify `/object_info`.
- Exercise real `/prompt` workflows against a controlled mock and inspect `/history`.
- Repeat live text/vision only when behavior affecting those paths changes.
- Use browser checks for frontend changes, including saved selection and page reload.
- Record exact versions, mock/live distinction and remaining unverified behavior in
  `.gigacode/skills/lmstudio-bridge/SKILL.md`.
- Stop test processes, close test tabs, delete unique uploaded fixtures and inspect
  `git status` for generated artifacts.

## 6. Preparing a transition to a new session

When the user asks to prepare a transition, handoff or new session, do more than write a
summary. Close the current work stage and leave the next session a reliable starting point.

1. Finish the coherent stage completely. If implementation or required verification is
   blocked, report the blocker and do not commit partial work.
2. Run relevant checks and clean up test processes, browser tabs, uploaded fixtures and other
   generated artifacts.
3. Update `START_HERE.md` before committing:
   - mark completed tasks and move their verification evidence into the owning records;
   - remove stale completed items from the pending task list;
   - list remaining tasks with priorities and any blockers;
   - describe the current working tree and intended next task;
   - use `git log -1` as the source for the exact commit ID rather than inserting an unknown
     future hash into the document.
4. Review `git status`, diffs and secrets; stage only files belonging to this stage and handoff.
5. Create one English commit for the completed stage and updated plan, then push to
   `gitea/main` under the canonical Gitea rules.
6. Verify that local and remote `main` point to the same commit and that the working tree is
   clean except for explicitly preserved unrelated user changes.
7. Report the commit ID, remote match, checks performed, remaining tasks and any unverified or
   intentionally destructive work not performed.

The next agent must be able to start from `AGENTS.md`, `START_HERE.md` and Git state without
reconstructing the previous conversation. If no pending work remains, state that explicitly in
`START_HERE.md` instead of inventing follow-up tasks.

## 7. Completion rule

After a coherent stage and its checks, stage only that stage's files, write an English commit
message and push to `gitea/main` under `gitea-agent-rules-kimi-code-gray-pc.md`. Do not commit
partial implementation, unrelated user changes, secrets or generated artifacts.
