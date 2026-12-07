---
name: lmstudio-api
description: "LM Studio native REST API reference (/api/v1/*): chat and vision payloads, sampling and reasoning, model lifecycle, stored chats, SSE, errors and compatible API surfaces. Use for LM Studio integration, debugging, or changes to core/client.py, core/models.py and related nodes."
type: prompt
whenToUse: When working with LM Studio, port 1234, native /api/v1/* endpoints, model loading, chat payloads, reasoning, stateful responses, or SSE streaming.
---

# LM Studio API skill loader

The canonical skill body is versioned at `.gigacode/skills/lmstudio-api/SKILL.md` in the
repository root. Read that file in full and follow it for this task. This loader is only
the Kimi Code discovery entry point; it is not a replacement for the reference.

Also read the compact `.gigacode/rules/LMSTUDIO-API.md` digest when it has not already
been loaded. Project-specific behavior and known implementation gaps are in
`.gigacode/rules/LMBridge_Notes.md`.

If the canonical body is already present in the current session, use it directly instead
of reading it again. Do not import verification claims or conventions from other projects.
